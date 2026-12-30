#!/usr/bin/env python3
"""Painel local dos agentes do Claude Code. Só biblioteca padrão; escuta apenas em 127.0.0.1.

Lê (nunca altera) as transcrições em ~/.claude/projects, o estado ao vivo em ~/.claude/sessions
e os metadados das sessões do app. Guarda os números num SQLite próprio, para que o histórico
continue disponível mesmo depois que o Claude Code apagar transcrições antigas.
"""
import datetime as dt
import glob
import html
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
import unicodedata
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlencode, urlparse
from urllib.request import build_opener

import conta
import contas
import envio
import relatorio
import sistema
import vigia
from sistema import BAIXAR, CASA, barras

AQUI = barras(os.path.dirname(os.path.abspath(__file__)))
PROJETOS = CASA + '/.claude/projects/'
AO_VIVO = CASA + '/.claude/sessions/'
DADOS = barras(os.environ.get('PAINEL_DADOS', sistema.DADOS))
PORTA = int(os.environ.get('PORT') or 4777)
PAUSA_MAX = 15 * 60  # um intervalo maior que isso dentro de um turno conta só até aqui

with open(AQUI + '/precos.json', encoding='utf-8') as f:
    PRECOS = json.load(f)

ESQUEMA = """
CREATE TABLE IF NOT EXISTS arquivo(caminho TEXT PRIMARY KEY, pos INTEGER, ultimo INTEGER, pergunta TEXT, janela TEXT);
CREATE TABLE IF NOT EXISTS escolha(sessao TEXT PRIMARY KEY, projeto TEXT);
CREATE TABLE IF NOT EXISTS modelo(id INTEGER PRIMARY KEY, nome TEXT, texto TEXT);
CREATE TABLE IF NOT EXISTS msg(id TEXT PRIMARY KEY, cli TEXT, sub INTEGER, ts INTEGER, modelo TEXT,
  ent INTEGER, c5 INTEGER, c1 INTEGER, lido INTEGER, saida INTEGER, custo REAL, projeto TEXT);
CREATE INDEX IF NOT EXISTS msg_ts ON msg(ts);
CREATE TABLE IF NOT EXISTS visto(k INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS atividade(cli TEXT, sub INTEGER, hora INTEGER, seg REAL, pedidos INTEGER,
  projeto TEXT NOT NULL DEFAULT '', PRIMARY KEY(cli, sub, hora, projeto));
CREATE TABLE IF NOT EXISTS sessao(id TEXT PRIMARY KEY, titulo TEXT, projeto TEXT);
CREATE TABLE IF NOT EXISTS cli(cli TEXT PRIMARY KEY, sessao TEXT, projeto TEXT);
CREATE TABLE IF NOT EXISTS fila(id INTEGER PRIMARY KEY, projeto TEXT, texto TEXT, criada INTEGER, feita INTEGER);
CREATE TABLE IF NOT EXISTS resumo(dia TEXT PRIMARY KEY, dados TEXT);
CREATE TABLE IF NOT EXISTS apelido(id TEXT PRIMARY KEY, nome TEXT);
CREATE TABLE IF NOT EXISTS ajuste(chave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE IF NOT EXISTS aviso(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, sessao TEXT, tipo TEXT, projeto TEXT,
  titulo TEXT, texto TEXT, retido INTEGER);
CREATE TABLE IF NOT EXISTS entrega(url TEXT PRIMARY KEY, ts INTEGER);
CREATE TABLE IF NOT EXISTS dispensada(id TEXT PRIMARY KEY, marca INTEGER);
"""


def banco():
    con = sqlite3.connect(DADOS + '/historico.sqlite', timeout=30)
    con.execute('PRAGMA journal_mode=WAL')
    con.execute('PRAGMA synchronous=NORMAL')
    return con


def ler_json(caminho):
    try:
        with open(caminho, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# Quem organiza as pastas como raiz/grupo/projeto (ex.: ~/Desenv/Pessoal/loja) diz aqui o nome da raiz.
# Nos outros casos vale o repositório Git em que a pasta está. O nome vem de PAINEL_RAIZ ou do arquivo raiz.txt, na pasta dos dados.
def nome_da_raiz():
    try:
        with open(DADOS + '/raiz.txt', encoding='utf-8') as f:
            escrito = f.readline().strip().strip('/')
    except OSError:
        escrito = ''
    return os.environ.get('PAINEL_RAIZ') or escrito or 'Desenv'


RAIZ = nome_da_raiz()
cache_git = {}


def tem_git(pasta):
    quando, sim = cache_git.get(pasta, (0, False))
    if time.time() - quando > 300:
        sim = os.path.exists(pasta + '/.git')
        cache_git[pasta] = (time.time(), sim)
    return sim


def repositorio(cwd):
    """Pasta do repositório Git que contém este caminho, sem subir além da sua pasta pessoal."""
    p = cwd.rstrip('/')
    while p.startswith(CASA + '/'):
        if tem_git(p):
            return p
        p = p.rsplit('/', 1)[0]
    return None


def nome_projeto(cwd):
    cwd = barras(cwd)
    if not cwd or 'scratch-workspaces' in cwd or cwd.rstrip('/') == CASA:
        return 'Sem projeto'
    p = [x for x in cwd.split('/') if x]
    if RAIZ in p:
        resto = p[p.index(RAIZ) + 1:]
        if len(resto) >= 2:
            return resto[1]
        if resto:
            return resto[0]
    if '.claude' in p and 'worktrees' in p and p.index('worktrees') >= 2:
        return p[p.index('worktrees') - 2]
    return (repositorio(cwd) or cwd.rstrip('/')).split('/')[-1]


def preco(modelo):
    for linha in PRECOS['modelos']:
        if modelo.startswith(linha[0]):
            return linha[1:]
    return None


def custo(modelo, ent, c5, c1, lido, saida, buscas, rapido):
    p = preco(modelo)
    if not p:
        return 0.0
    mult = 2 if rapido else 1
    # Haiku 5.5 cobra 5x acima de 100 mil tokens de prompt
    if modelo.startswith('claude-haiku-5-5') and ent + c5 + c1 + lido > 100_000:
        mult *= 5
    soma = ent * p[0] + c5 * p[1] + c1 * p[2] + lido * p[3] + saida * p[4]
    return soma * mult / 1e6 + buscas * PRECOS['busca_web']


def epoch_ms(texto):
    try:
        return int(dt.datetime.fromisoformat(texto.replace('Z', '+00:00')).timestamp() * 1000)
    except (AttributeError, ValueError):
        return None


# ---------------------------------------------------------------- indexação

progresso = {'feitos': 0, 'total': 0, 'pronto': False, 'erro': None}
trava_indice = threading.Lock()
TIPOS_UTEIS = (b'"type":"assistant"', b'"type":"user"')


cache_pastas = {}


def subpastas(base):
    """Projetos dentro da pasta-mãe, dos nomes mais longos para os mais curtos."""
    quando, nomes = cache_pastas.get(base, (0, []))
    if time.time() - quando > 60:
        try:
            nomes = sorted((d.name for d in os.scandir(base) if d.is_dir() and not d.name.startswith('.')),
                           key=len, reverse=True)
        except OSError:
            nomes = []
        cache_pastas[base] = (time.time(), nomes)
    return nomes


def pasta_mae(cwd):
    """A pasta que reúne vários projetos (ex.: ~/Projetos), ou None se a sessão já abriu em um só."""
    cwd = (barras(cwd) or '').rstrip('/')
    p = [x for x in cwd.split('/') if x]
    if RAIZ in p:
        return ('' if sistema.WIN else '/') + '/'.join(p) if p.index(RAIZ) == len(p) - 2 else None
    if not cwd.startswith(CASA + '/') or repositorio(cwd):
        return None
    return cwd if sum(tem_git(cwd + '/' + n) for n in subpastas(cwd)) >= 2 else None


def em_barras(linha):
    """No JSON do Windows cada barra do caminho vem dobrada."""
    return linha.replace('\\\\', '/') if sistema.WIN else linha


def projetos_na_linha(texto, base, nomes):
    """Projetos citados por caminho nesta linha, na ordem em que aparecem."""
    achados = []
    for m in re.finditer(re.escape(base) + r'/([^/"\\\n]{1,80})', texto):
        resto = m[1]
        nome = next((n for n in nomes if resto.startswith(n) and not re.match(r'[\w.-]', resto[len(n):len(n) + 1])), None)
        if nome is None:  # pasta que já não existe: só aceita nome simples, para não confundir com arquivo
            solto = re.match(r'[\w-]+(?=$|[\s;&|\')])', resto)
            nome = solto[0] if solto and m.end() < len(texto) and texto[m.end()] in '/"' and solto[0] == resto else None
        if nome:
            achados.append(nome)
    return achados


def projeto_da_vez(janela):
    """O mais citado nos últimos passos; no empate, o mais recente. Uma leitura avulsa não troca o projeto."""
    if not janela:
        return None
    conta = defaultdict(int)
    for n in janela:
        conta[n] += 1
    maior = max(conta.values())
    return next(n for n in reversed(janela) if conta[n] == maior)


def anota_entrega(con, crua):
    try:
        o = json.loads(crua)
    except ValueError:
        return
    ts = epoch_ms(o.get('timestamp'))
    if ts and o.get('prUrl'):
        con.execute('INSERT INTO entrega VALUES(?,?) ON CONFLICT(url) DO UPDATE SET ts=MIN(ts, excluded.ts)', (o['prUrl'], ts))


def entregas_antigas(con):
    """Uma vez só: acha os pull requests nas conversas lidas antes de o painel guardar entregas."""
    if con.execute("SELECT 1 FROM ajuste WHERE chave='entregas_lidas'").fetchone():
        return
    if sistema.WIN:
        for c in glob.glob(PROJETOS + '**/*.jsonl', recursive=True):
            with open(c, 'rb') as f:
                for crua in f:
                    if crua.startswith(b'{"type":"pr-link"'):
                        anota_entrega(con, crua)
    else:
        r = subprocess.run(['/usr/bin/grep', '-rh', '--include=*.jsonl', '^{"type":"pr-link"', PROJETOS], capture_output=True,
                           env={'LC_ALL': 'C'}, timeout=600)
        for crua in r.stdout.splitlines():
            anota_entrega(con, crua)
    con.execute("INSERT OR REPLACE INTO ajuste VALUES('entregas_lidas','1')")
    con.commit()


def indexar_arquivo(con, caminho, tamanho):
    linha = con.execute('SELECT pos, ultimo, pergunta, janela FROM arquivo WHERE caminho=?', (caminho,)).fetchone()
    pos, ultimo, pergunta, guardada = linha or (0, None, None, None)
    passo = json.loads(guardada) if guardada else {'base': '', 'j': []}
    if pos == tamanho:
        return False
    if pos > tamanho:
        pos, ultimo, pergunta, passo = 0, None, None, {'base': '', 'j': []}
    partes = barras(caminho[len(PROJETOS):]).split('/')
    sub = 1 if 'subagents' in partes else 0
    cli = partes[partes.index('subagents') - 1] if sub else partes[-1][:-6]
    ativ = defaultdict(lambda: [0.0, 0])
    with open(caminho, 'rb') as f:
        f.seek(pos)
        for crua in f:
            if not crua.endswith(b'\n'):
                break  # linha ainda sendo escrita
            pos += len(crua)
            if crua.startswith(b'{"type":"pr-link"'):
                anota_entrega(con, crua)
            if crua.startswith(b'{"type":"') or not any(t in crua for t in TIPOS_UTEIS):
                continue
            try:
                o = json.loads(crua)
            except ValueError:
                continue
            tipo = o.get('type')
            ts = epoch_ms(o.get('timestamp'))
            if tipo not in ('assistant', 'user') or ts is None:
                continue
            if not passo['base'] and o.get('cwd'):
                passo['base'] = pasta_mae(o['cwd']) or '-'
            if tipo == 'assistant' and passo['base'] != '-' and passo['base'] and b'"type":"tool_use"' in crua:
                vistos = projetos_na_linha(em_barras(crua.decode('utf-8', 'replace')), passo['base'], subpastas(passo['base']))
                if vistos:
                    passo['j'] = (passo['j'] + [max(set(vistos), key=vistos.count)])[-10:]
            onde = projeto_da_vez(passo['j'])
            m = o.get('message') or {}
            blocos = m.get('content')
            lista = blocos if isinstance(blocos, list) else []
            if tipo == 'user':
                resultados = [b for b in lista if isinstance(b, dict) and b.get('type') == 'tool_result']
                if any(b.get('tool_use_id') == pergunta for b in resultados):
                    pergunta = None
                texto = blocos if isinstance(blocos, str) else ''.join(
                    b.get('text', '') for b in lista if isinstance(b, dict) and b.get('type') == 'text')
                novo_turno = not resultados and not o.get('isMeta')
                humano = novo_turno and not sub and not texto.lstrip().startswith('<')
                if novo_turno:
                    pergunta = None
            else:
                novo_turno = humano = False
                for b in lista:
                    if isinstance(b, dict) and b.get('type') == 'tool_use' and \
                            b.get('name') in ('AskUserQuestion', 'ExitPlanMode'):
                        pergunta = b.get('id')
            # A mesma linha reaparece quando uma sessão é bifurcada: conta uma vez só
            novo = con.execute('INSERT OR IGNORE INTO visto VALUES(?)',
                               (ts * 2 + (tipo == 'user'),)).rowcount
            if novo:
                a = ativ[ts // 3_600_000, onde or '']
                if ultimo and not novo_turno and ts > ultimo:
                    a[0] += min((ts - ultimo) / 1000, PAUSA_MAX)
                if humano:
                    a[1] += 1
            ultimo = max(ultimo or 0, ts)
            u = m.get('usage')
            modelo = m.get('model') or ''
            if tipo == 'assistant' and u and m.get('id') and modelo != '<synthetic>':
                cc = u.get('cache_creation') or {}
                criado = u.get('cache_creation_input_tokens') or 0
                c1 = cc.get('ephemeral_1h_input_tokens') or 0
                c5 = max(criado - c1, 0)
                ent, lido = u.get('input_tokens') or 0, u.get('cache_read_input_tokens') or 0
                saida = u.get('output_tokens') or 0
                buscas = (u.get('server_tool_use') or {}).get('web_search_requests') or 0
                valor = custo(modelo, ent, c5, c1, lido, saida, buscas, u.get('speed') == 'fast')
                con.execute(
                    'INSERT INTO msg VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET projeto=excluded.projeto, '
                    'ent=excluded.ent, c5=excluded.c5, c1=excluded.c1, lido=excluded.lido, '
                    'saida=excluded.saida, custo=excluded.custo WHERE excluded.saida > msg.saida',
                    (m['id'], cli, sub, ts, modelo, ent, c5, c1, lido, saida, valor, onde))
            if o.get('cwd'):
                con.execute('INSERT OR IGNORE INTO cli VALUES(?,NULL,?)', (cli, nome_projeto(o['cwd'])))
    for (hora, onde), (seg, pedidos) in ativ.items():
        con.execute('INSERT INTO atividade VALUES(?,?,?,?,?,?) ON CONFLICT(cli,sub,hora,projeto) DO UPDATE SET '
                    'seg=seg+excluded.seg, pedidos=pedidos+excluded.pedidos', (cli, sub, hora, seg, pedidos, onde))
    con.execute('INSERT OR REPLACE INTO arquivo VALUES(?,?,?,?,?)',
                (caminho, pos, ultimo, pergunta, json.dumps(passo, ensure_ascii=False)))
    con.commit()
    return True


def nascimento(st):
    return getattr(st, 'st_birthtime', st.st_mtime)


def indexar(con):
    arquivos = []
    for c in glob.glob(PROJETOS + '**/*.jsonl', recursive=True):
        try:
            st = os.stat(c)
        except OSError:
            continue
        arquivos.append((nascimento(st), c, st.st_size))
    arquivos.sort()  # a sessão original antes das bifurcadas
    progresso['total'] = len(arquivos)
    for i, (_, c, tamanho) in enumerate(arquivos):
        try:
            indexar_arquivo(con, c, tamanho)
        except OSError:
            con.rollback()
        progresso['feitos'] = i + 1
    progresso['pronto'] = True


def ciclo():
    con = banco()
    proximo = 0
    while True:
        try:
            sincronizar_app(con)
            atualizar_planos()
            indexar(con)
            entregas_antigas(con)
            if time.time() > proximo:
                guardar_resumo(con)
                proximo = time.time() + 60
            progresso['erro'] = None
        except Exception as e:  # o ciclo não pode morrer; o painel mostra o erro
            con.rollback()
            progresso['erro'] = '%s: %s' % (type(e).__name__, e)
        time.sleep(5)


# ---------------------------------------------------------------- sessões do app

cache_app = {}
trava_app = threading.Lock()
CAMPOS = ('sessionId', 'cliSessionId', 'lastAssistantCliSessionId', 'originCwd', 'cwd', 'title', 'model',
          'effort', 'isArchived', 'createdAt', 'lastActivityAt', 'lastTurnEdgeAt', 'lastFocusedAt',
          'postTurnSummary', 'scheduledTaskId', 'lastTurnCutShort', 'prs', 'writtenRepositories', 'shellFolders')


def projeto_de(s):
    """Projeto da sessão. Aberta na pasta-mãe, vale o repositório em que ela de fato mexeu."""
    base = barras(s['originCwd'] or s['cwd'] or '')
    nome = nome_projeto(base)
    for pasta in (s['writtenRepositories'] or []) + (s['shellFolders'] or []):
        pasta = barras(pasta)
        if isinstance(pasta, str) and pasta.startswith(base.rstrip('/') + '/') and nome_projeto(pasta) != nome:
            if nome != 'Sem projeto' and (RAIZ in pasta.split('/') or pasta_mae(base)):
                return nome_projeto(pasta)
    # Conversa do coordenador que ainda não mexeu em nada: vale o projeto que a nota dele cita primeiro
    if s.get('coordenador') and nome != 'Sem projeto' and (RAIZ in base.split('/') or pasta_mae(base)):
        return projeto_citado(notas.get(s['cliSessionId'], ''), base) or nome
    return nome


def projeto_citado(nota, base):
    """Subpasta da pasta-mãe citada primeiro na nota; no empate, a de nome mais comprido."""
    try:
        pastas = [e.name for e in os.scandir(base) if e.is_dir() and not e.name.startswith('.')]
    except OSError:
        return None
    achadas = []
    for n in pastas:
        m = re.search(r'(?<![\w-])' + re.escape(n) + r'(?![\w-])', nota)
        if m and nome_projeto(base.rstrip('/') + '/' + n) == n:
            achadas.append((m.start(), -len(n), n))
    return min(achadas)[2] if achadas else None


RELATO = re.compile(r'<relay from="coordinator"[^>]*reason="spawn".*?<note>(.*?)</note>', re.S)
SEM_NOME = re.compile(r'(Local|Cloud|Remote) session \(from a project\)$')
do_coordenador = {}
notas = {}  # só na memória: diz de que projeto é a conversa


def resumo_da_tarefa(nota):
    """Uma frase que diga o que foi pedido: a do próprio usuário, quando o coordenador a repete, ou o começo da nota."""
    nota = ' '.join(html.unescape(nota).split())
    m = re.search(r'asked(?: in this thread)?: ?["“](.+?)["”]', nota)
    frase = m[1] if m else re.split(r'(?<=[.!?])\s', re.sub(r'^Answer in \w+\.\s*', '', nota), maxsplit=1)[0]
    # Caminho vira só o último nome: o título também vai para o servidor
    frase = re.sub(r'(?<![\w.])(?:[A-Za-z]:|~)?(?:[\\/][^\\/\s`"\',;:()]+){2,}[\\/]?', lambda m: re.split(r'[\\/]', m[0].rstrip('\\/'))[-1], frase)
    frase = re.sub(r'\S+@\S+\.\w+', 'e-mail', frase)
    if len(frase) > 90:
        frase = frase[:89].rsplit(' ', 1)[0].rstrip(' ,;:(') + '…'
    return frase[:1].upper() + frase[1:]


def nao_vista(s, marca, dispensada=False):
    """Terminou depois da última vez que você abriu. A do coordenador, que você nunca abriu, conta por um dia."""
    if s['isArchived'] or dispensada:
        return False
    if s['lastFocusedAt']:
        return marca > s['lastFocusedAt']
    return bool(s.get('coordenador')) and marca > (time.time() - 86400) * 1000


def tarefa_do_coordenador(cli):
    """None quando a conversa não foi aberta pelo coordenador de um projeto do Claude."""
    if not cli or cli in do_coordenador:
        return do_coordenador.get(cli)
    for c in glob.glob(PROJETOS + '*/' + glob.escape(cli) + '.jsonl'):
        try:
            with open(c, 'rb') as f:
                for crua in f.read(400_000).split(b'\n'):
                    if b'"type":"user"' not in crua:
                        continue
                    conteudo = (json.loads(crua).get('message') or {}).get('content')
                    texto = conteudo if isinstance(conteudo, str) else ''.join(
                        b.get('text', '') for b in conteudo or [] if isinstance(b, dict) and b.get('type') == 'text')
                    m = RELATO.search(texto)
                    do_coordenador[cli] = resumo_da_tarefa(m[1]) if m else None
                    if m:
                        notas[cli] = m[1]
                    return do_coordenador[cli]
        except (OSError, ValueError):
            pass  # a conversa acabou de abrir: tenta na próxima leitura
    return None


def sessoes_app():
    """Metadados das sessões; só relê os arquivos que mudaram."""
    with trava_app:
        existentes = set()
        for c in (c for raiz in sistema.APPS for c in glob.glob(raiz + '/**/local_*.json', recursive=True)):
            try:
                marca = os.stat(c).st_mtime_ns
            except OSError:
                continue
            existentes.add(c)
            if c in cache_app and cache_app[c][0] == marca:
                continue
            j = ler_json(c)
            if j and j.get('sessionId'):
                s = {k: j.get(k) for k in CAMPOS}
                tarefa = tarefa_do_coordenador(s['cliSessionId'])
                s['coordenador'] = bool(tarefa)
                if tarefa and SEM_NOME.match(s['title'] or ''):
                    s['title'] = tarefa
                sabe = not SEM_NOME.match(s['title'] or '') or s['cliSessionId'] in do_coordenador
                cache_app[c] = (marca if sabe else None, s)
        for c in set(cache_app) - existentes:
            del cache_app[c]
        todas = [v[1] for v in cache_app.values()]
    # O app às vezes mantém um segundo registro, sem título, da mesma conversa
    unicas = {}
    for s in sorted(todas, key=lambda s: (bool(s['title']), s['lastActivityAt'] or 0)):
        unicas[s['sessionId']] = s  # fica o registro com título e mais recente
    todas = list(unicas.values())
    chaves = ('cliSessionId', 'lastAssistantCliSessionId')
    com_titulo = {s[k] for s in todas if s['title'] for k in chaves if s[k]}
    return [s for s in todas if s['title'] or not any(s[k] in com_titulo for k in chaves)]


def sincronizar_app(con):
    for s in sessoes_app():
        proj = projeto_de(s)
        con.execute('INSERT INTO sessao VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET titulo=excluded.titulo, '
                    'projeto=excluded.projeto WHERE titulo IS NOT excluded.titulo OR projeto IS NOT excluded.projeto',
                    (s['sessionId'], s['title'], proj))
        for k in ('lastAssistantCliSessionId', 'cliSessionId'):
            if s[k]:
                con.execute('INSERT INTO cli VALUES(?,?,?) ON CONFLICT(cli) DO UPDATE SET '
                            'sessao=excluded.sessao, projeto=excluded.projeto WHERE sessao IS NOT excluded.sessao OR projeto IS NOT excluded.projeto',
                            (s[k], s['sessionId'], proj))
    con.commit()


class Donos:
    """Liga cada mensagem à sessão e ao projeto. A sua escolha vale mais do que a divisão automática."""

    def __init__(self, con):
        self.cli = {c: (x, p) for c, x, p in con.execute('SELECT cli, sessao, projeto FROM cli')}
        self.base, self.titulo = {}, {}
        for i, t, p in con.execute('SELECT s.id, COALESCE(a.nome, s.titulo), s.projeto FROM sessao s '
                                   'LEFT JOIN apelido a ON a.id = s.id'):
            self.base[i], self.titulo[i] = p, t
        self.escolha = dict(con.execute('SELECT sessao, projeto FROM escolha'))
        self.partes, self.gasto = defaultdict(lambda: defaultdict(float)), defaultdict(lambda: [0.0, 0])
        soltos = defaultdict(float)
        for c, p, valor, tokens in con.execute(
                'SELECT cli, projeto, SUM(custo), SUM(ent+c5+c1+lido+saida) FROM msg GROUP BY cli, projeto'):
            sid = self.sessao(c)
            self.gasto[sid][0] += valor
            self.gasto[sid][1] += tokens
            if p:
                self.partes[sid][p] += valor
            else:
                soltos[sid] += valor
        for sid, valor in soltos.items():
            if sid in self.partes:
                self.partes[sid][self.principal(sid)] += valor

    def sessao(self, cli):
        return self.cli.get(cli, (None, None))[0] or cli

    def principal(self, sid, cli=None):
        if sid in self.escolha:
            return self.escolha[sid]
        if self.partes.get(sid):
            return max(self.partes[sid].items(), key=lambda x: x[1])[0]
        return self.base.get(sid) or self.cli.get(cli or sid, (None, None))[1] or 'Sem projeto'

    def projeto(self, cli, p=None):
        sid = self.sessao(cli)
        return self.escolha.get(sid) or p or self.principal(sid, cli)

    def divisao(self, sid):
        """[[projeto, fração]] quando a sessão mexeu de verdade em mais de um."""
        v = self.partes.get(sid) or {}
        total = sum(v.values())
        lista = sorted(([k, round(x / total, 3)] for k, x in v.items() if total and x / total >= 0.03), key=lambda x: -x[1])
        return lista if len(lista) > 1 else []


def processos_vivos():
    vivos = {}
    for c in glob.glob(AO_VIVO + '*.json'):
        j = ler_json(c)
        if not j or not j.get('pid'):
            continue
        if not sistema.vivo(j['pid']):
            continue
        vivos[j.get('hostSessionId') or j.get('sessionId')] = j
    return vivos


FUNDO = {'pais': None, 'visto': 0.0, 'inicio': {}}


def comandos_em_fundo(pais):
    """{pid do Claude: quando começou (ms) o comando que ele deixou rodando}. Listar processos pesa: vale por 10 s."""
    if pais != FUNDO['pais'] or time.time() - FUNDO['visto'] > 10:
        agora_s, antes = time.time(), FUNDO['inicio']
        novo = {}
        for pid, seg in sistema.em_segundo_plano(pais).items():
            comeco = int((agora_s - seg) * 1000) if seg is not None else None
            velho = antes.get(pid)  # o sistema conta em segundos inteiros; sem isto a hora mudaria a cada leitura
            novo[pid] = velho if velho and comeco and abs(velho - comeco) < 5000 else comeco
        FUNDO.update(pais=pais, visto=time.time(), inicio=novo)
    return FUNDO['inicio']


def subagentes_ativos(cli):
    saida = []
    for c in glob.glob(PROJETOS + '*/' + glob.escape(cli) + '/subagents/**/*.jsonl', recursive=True):
        try:
            recente = time.time() - os.stat(c).st_mtime < 120
        except OSError:
            continue
        meta = (ler_json(c[:-6] + '.meta.json') or {}) if recente else {}
        if recente and not meta.get('finished'):
            saida.append(meta.get('description') or meta.get('agentType') or 'Subagente')
    return saida


VERBOS = {'Read': 'Lendo', 'Edit': 'Editando', 'Write': 'Escrevendo', 'NotebookEdit': 'Editando'}
IGNORA = ('toolsearch', 'update_plan', 'progress', 'checklist', 'todowrite', 'taskcreate', 'taskupdate', 'tasklist', 'markchapter')
AMIGAVEIS = (  # pedaço do nome da ferramenta (minúsculo) e o que aparece no painel
    ('simulator', 'Testando no simulador'), ('xcodebuild', 'Compilando o app'),
    ('browser', 'Conferindo no navegador'), ('chrome', 'Conferindo no navegador'),
    ('ctx_search', 'Buscando nas anotações'), ('ctx_', 'Analisando dados'), ('computer-use', 'Usando um app do Mac'),
    ('notion', 'Mexendo no Notion'), ('ha_', 'Mexendo no Home Assistant'), ('websearch', 'Pesquisando na web'),
    ('webfetch', 'Lendo uma página'), ('sendmessage', 'Falando com outro agente'), ('terminal', 'Usando o terminal'),
)
cache_passos = {}


def descreve(b):
    """Uma linha sobre o que o agente fez. Nunca mostra o comando, só a descrição dele."""
    if b.get('type') == 'text':
        linhas = [x.strip(' #*->`') for x in (b.get('text') or '').splitlines()]
        return next((x for x in linhas if x), '')[:160]
    if b.get('type') != 'tool_use' or any(x in (b.get('name') or '').lower() for x in IGNORA):
        return ''
    nome, e = b.get('name') or '', b.get('input') if isinstance(b.get('input'), dict) else {}
    if nome in VERBOS:
        return '%s %s' % (VERBOS[nome], os.path.basename(str(e.get('file_path') or e.get('notebook_path') or 'arquivo')))
    if isinstance(e.get('description'), str) and e['description'].strip():
        return ('Subagente: ' if nome == 'Agent' else '') + e['description'].strip()[:160]
    if nome == 'Bash':
        return 'Rodando um comando'
    if nome == 'Skill':
        return 'Usando a skill ' + str(e.get('skill') or '')
    for pedaco, frase in AMIGAVEIS:
        if pedaco in nome.lower():
            return frase
    return 'Usando ' + nome.split('__')[-1].replace('_', ' ')


def passos(cli, alcance=1_500_000):
    """Últimos passos da conversa, lendo só o fim do arquivo."""
    achados = glob.glob(PROJETOS + '*/' + glob.escape(cli) + '.jsonl')
    if not achados:
        return []
    try:
        st = os.stat(achados[0])
        if cli in cache_passos and cache_passos[cli][0] == st.st_mtime_ns:
            return cache_passos[cli][1]
        with open(achados[0], 'rb') as f:
            f.seek(max(0, st.st_size - alcance))
            linhas = f.read().split(b'\n')
    except OSError:
        return []
    saida = []
    for crua in reversed(linhas):
        if len(saida) >= 5:
            break
        if crua.startswith(b'{"type":"') or b'"type":"assistant"' not in crua:
            continue
        try:
            o = json.loads(crua)
        except ValueError:
            continue
        if o.get('type') != 'assistant' or o.get('isSidechain'):
            continue
        blocos = (o.get('message') or {}).get('content')
        for b in reversed(blocos if isinstance(blocos, list) else []):
            texto = descreve(b) if isinstance(b, dict) else ''
            if texto and (not saida or saida[-1]['txt'] != texto):
                saida.append({'t': epoch_ms(o.get('timestamp')), 'txt': texto})
    if len(saida) < 5 and alcance < 12_000_000 and st.st_size > alcance:
        return passos(cli, 12_000_000)  # imagens lidas pelo agente enchem o fim do arquivo
    if len(cache_passos) > 50:
        cache_passos.clear()
    cache_passos[cli] = (st.st_mtime_ns, saida[:5])
    return saida[:5]


# ---- lista de tarefas que o próprio agente mantém

planos = {}  # conversa -> {'pos', 'plano', 'fechado', 'turnos', 'ritmo', 'arquivos'}
subs = {}  # arquivo de subagente -> [posição, {caminho editado: ts}]
NOVO = {'pos': 0, 'plano': None, 'fechado': False, 'turnos': [], 'ritmo': None, 'arquivos': {}}
EDITA = re.compile(rb'"name":"(?:Edit|Write|MultiEdit|NotebookEdit)"')
HORA_LINHA = re.compile(rb'(?<!\\)"timestamp":"([^"\\]{10,40})"')
QUEBRA = 30 * 60_000  # silêncio maior que isso dentro de um turno: o processo parou no meio


def anota_turno(turnos, crua, usuario, fim):
    """Guarda [início, fim, fechado] de cada rodada de trabalho do agente."""
    achados = HORA_LINHA.findall(crua)
    ts = epoch_ms(achados[-1].decode()) if achados else None
    if ts is None:
        return
    comeca = usuario and b'"tool_result"' not in crua and b'"isMeta":true' not in crua
    atual = turnos[-1] if turnos else None
    if atual is None or (comeca and atual[2]) or ts - atual[1] > QUEBRA:
        if not comeca and atual is not None and atual[2]:
            return  # sobra de escrita depois do fim do turno
        turnos.append([ts, ts, False])
    else:
        atual[1] = max(atual[1], ts)
    if fim:
        turnos[-1][2] = True
MARCAS = {'feito': '✓✔☑✅', 'agora': '✱✳●◐◉▶➤⏳', 'falta': '○◯☐◌'}
SITUACAO = {'completed': 'feito', 'in_progress': 'agora', 'pending': 'falta'}


def aplica_plano(plano, nome, e):
    """Aplica uma chamada da ferramenta de lista sobre o plano atual."""
    if nome.endswith('update_progress_checklist'):
        titulo, itens = '', []
        for linha in str(e.get('text') or '').splitlines():
            linha = linha.strip(' -*\t')
            s = next((k for k, m in MARCAS.items() if linha and linha[0] in m), None)
            if s:
                itens.append({'t': linha[1:].lstrip('\ufe0f ').strip()[:240], 's': s})
            elif linha and not itens and not titulo:
                titulo = linha[:120]
        return {'fonte': 'lista', 'titulo': titulo, 'itens': itens} if itens else plano
    if isinstance(e.get('items'), list):
        itens = [{'t': str(i.get('content') or '')[:240], 's': SITUACAO.get(i.get('status'), 'falta')}
                 for i in e['items'] if isinstance(i, dict)]
        return {'fonte': 'turno', 'titulo': '', 'itens': itens} if itens else plano
    if not plano or plano['fonte'] != 'turno':
        return plano
    itens = [dict(i) for i in plano['itens']]
    if e.get('advance'):
        atual = next((n for n, i in enumerate(itens) if i['s'] == 'agora'), -1)
        if atual >= 0:
            itens[atual]['s'] = 'feito'
        prox = next((i for i in itens if i['s'] == 'falta'), None)
        if prox:
            prox['s'] = 'agora'
    for n in e.get('done') if isinstance(e.get('done'), list) else []:
        if isinstance(n, int) and 1 <= n <= len(itens):
            itens[n - 1]['s'] = 'feito'
    n = e.get('start')
    if isinstance(n, int) and 1 <= n <= len(itens):
        for i in itens:
            if i['s'] == 'agora':
                i['s'] = 'falta'
        itens[n - 1]['s'] = 'agora'
    return {**plano, 'itens': itens}


def anota_edicoes(o, arquivos):
    blocos = (o.get('message') or {}).get('content')
    for b in blocos if isinstance(blocos, list) else []:
        if isinstance(b, dict) and b.get('type') == 'tool_use' and b.get('name') in ('Edit', 'Write', 'MultiEdit', 'NotebookEdit'):
            c = (b.get('input') or {}).get('file_path') or (b.get('input') or {}).get('notebook_path')
            if isinstance(c, str):
                arquivos[barras(c)] = epoch_ms(o.get('timestamp')) or 0


def edicoes_dos_subagentes(cli):
    """Arquivos editados pelos subagentes desta conversa; só lê o que é novo."""
    todas = {}
    for c in glob.glob(PROJETOS + '*/' + glob.escape(cli) + '/subagents/**/*.jsonl', recursive=True):
        try:
            if time.time() - os.stat(c).st_mtime > 3600:
                subs.pop(c, None)
                continue
            pos, arqs = subs.get(c) or [0, {}]
            with open(c, 'rb') as f:
                f.seek(pos)
                for crua in f:
                    if not crua.endswith(b'\n'):
                        break
                    pos += len(crua)
                    if EDITA.search(crua):
                        try:
                            anota_edicoes(json.loads(crua), arqs)
                        except ValueError:
                            pass
            subs[c] = [pos, arqs]
        except OSError:
            continue
        for k, v in arqs.items():
            todas[k] = max(v, todas.get(k, 0))
    return todas


def ler_plano(cli):
    achados = glob.glob(PROJETOS + '*/' + glob.escape(cli) + '.jsonl')
    if not achados:
        return
    e = dict(planos.get(cli) or NOVO)
    e['turnos'], e['arquivos'] = [list(x) for x in e['turnos']], dict(e['arquivos'])
    with open(achados[0], 'rb') as f:
        if os.fstat(f.fileno()).st_size < e['pos']:
            e = {**NOVO, 'turnos': [], 'arquivos': {}}
        f.seek(e['pos'])
        for crua in f:
            if not crua.endswith(b'\n'):
                break
            e['pos'] += len(crua)
            if b'"subtype":"compact_boundary"' in crua:
                try:
                    o = json.loads(crua)
                    e['compacto'] = [epoch_ms(o.get('timestamp')) or 0, (o.get('compactMetadata') or {}).get('postTokens')]
                except (ValueError, AttributeError):
                    pass
            if crua.startswith(b'{"type":"'):
                continue
            agente = b'"type":"assistant"' in crua
            if not agente and b'"type":"user"' not in crua:
                continue
            anota_turno(e['turnos'], crua, not agente, agente and b'"stop_reason":"end_turn"' in crua)
            if not agente:
                continue
            if EDITA.search(crua):
                try:
                    anota_edicoes(json.loads(crua), e['arquivos'])
                except ValueError:
                    pass
            if b'update_plan"' in crua or b'update_progress_checklist"' in crua:
                try:
                    o = json.loads(crua)
                except ValueError:
                    continue
                blocos = (o.get('message') or {}).get('content')
                for b in blocos if isinstance(blocos, list) else []:
                    if isinstance(b, dict) and b.get('type') == 'tool_use' and isinstance(b.get('input'), dict) and \
                            str(b.get('name')).endswith(('update_plan', 'update_progress_checklist')):
                        depois = aplica_plano(e['plano'], b['name'], b['input'])
                        e['ritmo'] = vigia.anota_ritmo(e['ritmo'], e['plano'], depois, epoch_ms(o.get('timestamp')), e['turnos'], e['fechado'])
                        e['plano'], e['fechado'] = depois, False
            if b'"stop_reason":"end_turn"' in crua:
                e['fechado'] = True
    corte = (time.time() - 36 * 3600) * 1000
    e['turnos'] = [x for x in e['turnos'] if x[1] > corte] or e['turnos'][-1:]
    e['arquivos'] = {c: ts for c, ts in e['arquivos'].items() if ts > time.time() * 1000 - 2 * vigia.JUNTOS}
    planos[cli] = e


def atualizar_planos():
    """Só as sessões que podem aparecer na tela Agora; o resto não vale a leitura."""
    vivos, limite, usados = processos_vivos(), (time.time() - 3 * 86400) * 1000, set()
    for s in sessoes_app():
        if s['cliSessionId'] and not s['isArchived'] and (s['sessionId'] in vivos or (s['lastActivityAt'] or 0) > limite):
            usados.add(s['cliSessionId'])
            try:
                ler_plano(s['cliSessionId'])
            except OSError:
                pass
    for cli in set(planos) - usados:
        del planos[cli]


def plano_de(cli, trabalhando):
    e = planos.get(cli)
    if not e or not e['plano']:
        return None
    p, itens = e['plano'], e['plano']['itens']
    pronto = all(i['s'] == 'feito' for i in itens)
    if p['fonte'] == 'turno' and e['fechado']:
        if trabalhando:
            return None  # a lista era do pedido anterior
        if not any(i['s'] == 'falta' for i in itens):
            itens = [{**i, 's': 'feito'} for i in itens]  # o último passo se fecha com o turno
    elif pronto and trabalhando:
        return None
    if all(i['s'] == 'feito' for i in itens):
        return None  # lista toda pronta não ajuda a decidir nada
    return {'titulo': p['titulo'], 'itens': itens}


def quanto_contexto(cli, ultima, modelo):
    """Percentual da janela em uso; depois de uma compactação, vale o tamanho que sobrou dela."""
    corte = (planos.get(cli) or NOVO).get('compacto')
    if corte and corte[1] and (not ultima or corte[0] > ultima[0]):
        return conta.contexto(corte[1], modelo)
    return conta.contexto(ultima[1], modelo) if ultima else None


def quanto_falta(cli, plano, geral):
    e = planos.get(cli)
    return vigia.previsao(plano['itens'], e['ritmo'], e['turnos'], int(time.time() * 1000), geral) if e and plano else None


def ultimo_sinal(cli):
    """Quando a conversa, ou um subagente dela, gravou algo pela última vez (ms)."""
    marcas = []
    for c in glob.glob(PROJETOS + '*/' + glob.escape(cli) + '.jsonl') + \
            glob.glob(PROJETOS + '*/' + glob.escape(cli) + '/subagents/**/*.jsonl', recursive=True):
        try:
            marcas.append(os.stat(c).st_mtime)
        except OSError:
            pass
    return int(max(marcas) * 1000) if marcas else None


def mediana(v):
    v = sorted(v)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def quanto_acima(custo_sessao, outras):
    """Quantas vezes a sessão custa mais que o comum do projeto; None se está normal ou falta base."""
    outras = [c for c in outras if c >= 0.5]
    if len(outras) < 4 or custo_sessao < 10:
        return None
    vezes = custo_sessao / mediana(outras)
    return round(vezes, 1) if vezes >= 3 else None


def agora():
    con = banco()
    try:
        apelidos = dict(con.execute('SELECT id, nome FROM apelido'))
        guardado = dict(con.execute('SELECT chave, valor FROM ajuste'))
        dispensadas = dict(con.execute('SELECT id, marca FROM dispensada'))
        perguntas = {os.path.basename(c)[:-6] for (c,) in con.execute(
            'SELECT caminho FROM arquivo WHERE pergunta IS NOT NULL') if '/subagents/' not in c}
        dn = Donos(con)
        gasto = dn.gasto
        # Tamanho da conversa na última resposta: o que foi relido, gravado e escrito
        ocupa = {cli: (ts, n) for cli, ts, n in con.execute(
            'SELECT cli, MAX(ts), ent+c5+c1+lido+saida FROM msg WHERE sub=0 GROUP BY cli')}
        tempo = defaultdict(float)
        for cli, seg in con.execute('SELECT cli, SUM(seg) FROM atividade WHERE sub=0 GROUP BY cli'):
            tempo[dn.sessao(cli)] += seg
        modelos = [dict(zip(('id', 'nome', 'texto'), x)) for x in con.execute(
            'SELECT id, nome, texto FROM modelo ORDER BY nome COLLATE NOCASE')]
        fila = [dict(zip(('id', 'projeto', 'texto', 'criada', 'feita', 'aberta'), x)) for x in con.execute(
            'SELECT id, projeto, texto, criada, feita, aberta FROM fila WHERE feita IS NULL OR feita > ? ORDER BY criada',
            (int((time.time() - 7 * 86400) * 1000),))]
        # Nível do robô: pedidos seus já atendidos em cada projeto
        niveis = defaultdict(int)
        for cli, pj, n in con.execute('SELECT cli, projeto, SUM(pedidos) FROM atividade WHERE sub=0 GROUP BY cli, projeto'):
            niveis[dn.projeto(cli, pj)] += n or 0
        # Pulso: mensagens dos agentes em blocos de 30 min nas últimas 24 h
        bloco = 1_800_000
        ultimo = int(time.time() * 1000) // bloco
        contagem = defaultdict(lambda: defaultdict(int))
        for b, cli, pj, n in con.execute('SELECT ts/?, cli, projeto, COUNT(*) FROM msg WHERE ts >= ? GROUP BY 1, 2, 3',
                                     (bloco, (ultimo - 47) * bloco)):
            contagem[b][dn.projeto(cli, pj)] += n
        pulso = [{'t': b * bloco, 'n': sum(contagem[b].values()), 'p': contagem[b]}
                 for b in range(ultimo - 47, ultimo + 1)]
        hoje = dt.date.today()
        por_dia = dict(con.execute("SELECT date(ts/1000,'unixepoch','localtime'), SUM(custo) FROM msg "
                                   'WHERE ts >= ? GROUP BY 1', (int((time.time() - 15 * 86400) * 1000),)))
        gasto_dias = [por_dia.get(str(hoje - dt.timedelta(days=d)), 0) for d in range(13, -1, -1)]
    finally:
        con.close()
    por_projeto = defaultdict(dict)
    for sid, g in gasto.items():
        por_projeto[dn.principal(sid)][sid] = g[0]
    vivos, fora = processos_vivos(), guardado.get('conta') == 'fora'
    itens = []
    # `goes_on`: a conversa parou, mas o próprio Claude disse que o trabalho não acabou. Tarefa agendada fica de fora
    segue = {s['sessionId'] for s in sessoes_app() if (s['postTurnSummary'] or {}).get('goes_on') is True
             and not s['scheduledTaskId'] and not s['isArchived']}
    fundo = comandos_em_fundo({v['pid'] for k, v in vivos.items() if k in segue and v.get('status') == 'idle'})
    for s in sessoes_app():
        sid, cli = s['sessionId'], s['cliSessionId']
        vivo = vivos.get(sid)
        situacao = (vivo or {}).get('status')
        r = s['postTurnSummary'] or {}
        cat, pede = r.get('status_category'), (r.get('needs_action') or '').strip()
        marca = s['lastTurnEdgeAt'] or s['lastActivityAt'] or 0
        motivo = None
        if vivo and cli in perguntas:
            estado, motivo = 'esperando', 'Pergunta aberta'
        elif situacao and situacao not in ('busy', 'idle', 'shell'):
            estado, motivo = 'esperando', 'Pede autorização'
        elif situacao in ('busy', 'shell'):
            estado = 'trabalhando'
        elif sid in segue and (vivo or {}).get('pid') in fundo:
            estado, motivo = 'trabalhando', 'Em segundo plano'
        elif s['isArchived'] or dispensadas.get(sid, -1) >= marca:
            estado = 'terminou'
        elif cat == 'blocked':
            estado, motivo = 'esperando', 'Travada'
        elif cat == 'review_ready' and pede:  # sem pedido, é só trabalho pronto: vai para as que você ainda não viu
            estado, motivo = 'esperando', 'Para revisar'
        elif pede:
            estado, motivo = 'esperando', 'Precisa de você'
        elif s['lastTurnCutShort']:
            estado, motivo = 'esperando', 'Interrompida'
        elif sid in segue and time.time() * 1000 - marca < 3 * 86_400_000:
            estado, motivo = 'esperando', 'Parou no meio'
        else:
            estado = 'terminou'
        g = gasto.get(sid) or [0.0, 0]
        pj = dn.principal(sid) if sid in dn.escolha or dn.partes.get(sid) else projeto_de(s)
        if not g[1] and estado == 'terminou':
            continue  # aberta e nunca usada
        prs = [p.get('url') for p in (s['prs'] or []) if isinstance(p, dict)
               and str(p.get('url')).startswith('https://')]
        itens.append({
            'id': sid, 'titulo': apelidos.get(sid) or s['title'] or 'Sem título',
            'original': s['title'] or 'Sem título', 'coord': s['coordenador'], 'projeto': pj,
            'partes': dn.divisao(sid), 'fixo': dn.escolha.get(sid),
            'estado': estado, 'motivo': motivo, 'pede': pede if estado == 'esperando' else '',
            'detalhe': '' if estado == 'trabalhando' else (r.get('status_detail') or ''),
            'desde': (motivo and fundo[vivo['pid']] or (vivo or {}).get('statusUpdatedAt')) if estado == 'trabalhando' else marca,
            'modelo': s['model'], 'esforco': s['effort'], 'arquivada': bool(s['isArchived']),
            'dispensada': dispensadas.get(sid, -1) >= marca, 'agendada': bool(s['scheduledTaskId']),
            'nao_vista': estado == 'terminou' and nao_vista(s, marca, dispensadas.get(sid, -1) >= marca),
            'sinal': ultimo_sinal(cli) if estado == 'trabalhando' and cli else None,
            'caro': quanto_acima(g[0], [c for k, c in por_projeto[pj].items() if k != sid])
            if estado != 'terminou' and pj != 'Sem projeto' else None,
            'plano': plano_de(cli, estado == 'trabalhando') if estado != 'terminou' else None,
            'passos': passos(cli) if estado == 'trabalhando' and cli else [],
            'agentes': subagentes_ativos(cli) if estado == 'trabalhando' and cli else [],
            'prs': prs[-1:], 'custo': g[0], 'tokens': g[1], 'tempo': tempo.get(sid, 0),
            'ctx': quanto_contexto(cli, ocupa.get(cli), s['model']),
            'link': 'claude://claude.ai/epitaxy/' + sid,
        })
    itens.sort(key=lambda i: -(i['desde'] or 0))
    # Previsão de término e arquivos disputados, só entre quem está trabalhando
    clis = {s['sessionId']: s['cliSessionId'] for s in sessoes_app()}
    rodando = [i for i in itens if i['estado'] == 'trabalhando' and clis.get(i['id'])]
    geral = vigia.media_geral([d for e in list(planos.values()) if e['ritmo'] for d in e['ritmo']['durs']])
    disputa = vigia.choques({i['id']: {**(planos.get(clis[i['id']]) or NOVO)['arquivos'], **edicoes_dos_subagentes(clis[i['id']])}
                             for i in rodando}, int(time.time() * 1000)) if len(rodando) > 1 else {}
    nomes = {i['id']: i['titulo'] for i in rodando}
    for i in rodando:
        i['falta'] = quanto_falta(clis[i['id']], i['plano'], geral)
        i['choque'] = [{'id': b, 'titulo': nomes[b], 'arquivos': a} for b, a in disputa.get(i['id'], {}).items()]
    return {'sis': 'win' if sistema.WIN else 'mac', 'limites': None if fora else conta.limites(), 'foco': ver_foco(guardado.get('foco')), 'mac': barra['permissao'] if time.time() - barra['vista'] < 40 else None, 'itens': itens, 'pulso': pulso, 'gasto_dias': gasto_dias, 'niveis': niveis, 'fila': fila, 'modelos': modelos,
            'copia': {'quantas': len(copias()), 'quando': int(os.stat(copias()[-1]).st_mtime * 1000) if copias() else None}, 'edicao': edicao(), 'dolar': json.loads(guardado.get('dolar') or 'null'),
            'cfg': json.loads(guardado.get('cfg') or '{}'), 'robos': json.loads(guardado.get('robos') or '{}'),
            'avulsas': json.loads(guardado.get('avulsas') or '{}'), 'indice': progresso, 'agora': int(time.time() * 1000)}


# ---------------------------------------------------------------- avisos e modo foco

def ler_avisos(con, onde, valores):
    campos = ('id', 'ts', 'sessao', 'tipo', 'projeto', 'titulo', 'texto')
    return [dict(zip(campos, x)) for x in con.execute(
        'SELECT %s FROM aviso WHERE %s ORDER BY id' % (', '.join(campos), onde), valores)]


def ver_foco(texto):
    """O foco em andamento, ou o que acabou e você ainda não olhou."""
    foco = json.loads(texto or 'null')
    if not foco:
        return None
    con = banco()
    try:
        g = ler_avisos(con, 'retido=1 AND ts >= ? AND ts <= ?', (foco['desde'], foco['ate']))
    finally:
        con.close()
    ultimos = {x['sessao']: x for x in g}
    ativo = vigia.em_foco(foco, int(time.time() * 1000))
    return {**foco, 'ativo': ativo, 'balanco': vigia.balanco(g) if g or not ativo else '',
            'guardados': sorted(ultimos.values(), key=lambda x: (x['tipo'] != 'precisa', -x['ts']))}


def gravar_foco(con, foco):
    if foco:
        con.execute('INSERT OR REPLACE INTO ajuste VALUES(?,?)', ('foco', json.dumps(foco, ensure_ascii=False)))
    else:
        con.execute("DELETE FROM ajuste WHERE chave='foco'")


def mexer_no_foco(corpo):
    agora_ms, con = int(time.time() * 1000), banco()
    try:
        if corpo.get('acao') == 'teste':
            con.execute('INSERT INTO aviso(ts, sessao, tipo, projeto, titulo, texto, retido) VALUES(?,?,?,?,?,?,0)',
                        (agora_ms, '', 'teste', '', 'Aviso de exemplo', 'É assim que um agente chama você.'))
        elif corpo.get('acao') == 'permitir':
            sistema.abrir(sistema.AVISOS)
        elif corpo.get('acao') == 'visto':
            gravar_foco(con, None)
        elif corpo.get('acao') == 'encerrar':
            linha = con.execute("SELECT valor FROM ajuste WHERE chave='foco'").fetchone()
            foco = json.loads(linha[0]) if linha else None
            if foco and not foco.get('fim'):
                tem = con.execute('SELECT 1 FROM aviso WHERE retido=1 AND ts >= ?', (foco['desde'],)).fetchone()
                gravar_foco(con, {**foco, 'ate': min(foco['ate'], agora_ms), 'fim': True} if tem else None)
        else:
            nome, minutos = ' '.join(str(corpo['projeto']).split())[:120], int(corpo['minutos'])
            if not nome or not 1 <= minutos <= 720:
                raise ValueError
            gravar_foco(con, {'projeto': nome, 'desde': agora_ms, 'ate': agora_ms + minutos * 60_000})
        con.commit()
    finally:
        con.close()


barra = {'permissao': None, 'vista': 0}  # o que o robozinho da barra contou na última leitura


def avisos_novos(depois):
    """Para o robozinho da barra: avisos depois do último que ele mostrou, já filtrados pelos ajustes."""
    con = banco()
    try:
        ultimo = con.execute('SELECT MAX(id) FROM aviso').fetchone()[0] or 0
        cfg = json.loads((con.execute("SELECT valor FROM ajuste WHERE chave='cfg'").fetchone() or ['{}'])[0])
        lista = [] if depois is None or cfg.get('mac') is False else ler_avisos(
            con, 'id > ? AND retido=0 AND ts > ?', (depois, int((time.time() - 300) * 1000)))
    finally:
        con.close()
    if cfg.get('macTer') is False:
        lista = [a for a in lista if a['tipo'] != 'terminou']
    focadas = max(sessoes_app(), key=lambda s: s['lastFocusedAt'] or 0, default=None)
    return {'ultimo': ultimo, 'avisos': lista, 'na_tela': focadas and focadas['sessionId']}


def vigiar(guarda, con, d):
    """Uma leitura: grava os avisos novos e fecha o foco que venceu."""
    agora_ms, cfg = int(time.time() * 1000), d['cfg']
    foco = json.loads((con.execute("SELECT valor FROM ajuste WHERE chave='foco'").fetchone() or ['null'])[0])
    novos = guarda.passo(d['itens'], agora_ms, cfg.get('travado', 10))
    poe = lambda a, retido: con.execute('INSERT INTO aviso(ts, sessao, tipo, projeto, titulo, texto, retido) VALUES(?,?,?,?,?,?,?)',
                                        (agora_ms, a['sessao'], a['tipo'], a['projeto'], a['titulo'], a['texto'], int(retido)))
    for a in novos:
        poe(a, vigia.guarda(foco, a, agora_ms))
    if foco and not foco.get('fim') and agora_ms >= foco['ate']:
        g = ler_avisos(con, 'retido=1 AND ts >= ? AND ts <= ?', (foco['desde'], foco['ate']))
        poe({'sessao': '', 'tipo': 'foco', 'projeto': foco['projeto'], 'titulo': 'Foco em %s terminou' % foco['projeto'],
             'texto': vigia.balanco(g)}, False)
        gravar_foco(con, {**foco, 'fim': True} if g else None)
    con.execute('DELETE FROM aviso WHERE ts < ?', (agora_ms - 7 * 86_400_000,))
    con.commit()


def ciclo_vigia():
    con, guarda = banco(), vigia.Vigia()
    while True:
        time.sleep(4)
        if not progresso['pronto']:
            continue  # antes disso os estados ainda estão mudando por causa da leitura
        try:
            vigiar(guarda, con, agora())
            conferir_fila(con)
        except Exception as e:
            con.rollback()
            print('vigia: %s: %s' % (type(e).__name__, e), flush=True)


# ---------------------------------------------------------------- o dia: linha do tempo e resumo

def linha_do_tempo():
    """Rodadas de trabalho de hoje, por sessão."""
    meia = int(dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)
    fim = int(time.time() * 1000)
    saida = []
    itens = {i['id']: i for i in agora()['itens']}
    for s in sessoes_app():
        i, e = itens.get(s['sessionId']), planos.get(s['cliSessionId'])
        if not i or not e:
            continue
        turnos = [[max(a, meia), b] for a, b, _ in e['turnos'] if b > meia]
        if not turnos:
            continue
        if i['estado'] == 'trabalhando':
            turnos[-1][1] = fim
        saida.append({**{k: i[k] for k in ('id', 'titulo', 'projeto', 'estado')}, 'turnos': turnos})
    saida.sort(key=lambda x: x['turnos'][0][0])
    return {'inicio': meia, 'agora': fim, 'sessoes': saida}


def montar_resumo():
    """O que cada projeto fez hoje, com os textos que o app do Claude já escreveu para cada sessão."""
    ativas = {x['id']: x for x in linha_do_tempo()['sessoes']}
    m = metricas(1)
    gasto = {p['nome']: p for p in m['projetos']}
    projetos = defaultdict(list)
    for i in agora()['itens']:
        if i['id'] in ativas:
            projetos[i['projeto']].append({
                'id': i['id'], 'titulo': i['titulo'], 'estado': i['estado'],
                'texto': i['pede'] or i['detalhe'] or (i['passos'][0]['txt'] if i['passos'] else '')})
    for n, g in gasto.items():
        if n not in projetos and g['custo'] >= 0.5:
            projetos[n] = []
    lista = [{'nome': n, 'sessoes': v, 'custo': gasto.get(n, {}).get('custo', 0),
              'tempo': gasto.get(n, {}).get('tempo', 0)} for n, v in projetos.items()]
    lista.sort(key=lambda p: -p['custo'])
    return {'dia': str(dt.date.today()), 'custo': m['total']['custo'], 'tempo': m['total']['tempo'],
            'pedidos': m['total']['pedidos'], 'parado': parados_hoje(), 'projetos': lista}


def guardar_resumo(con):
    """Regrava o resumo de hoje; à meia-noite ele fica como histórico."""
    r = montar_resumo()
    if r['projetos']:
        con.execute('INSERT OR REPLACE INTO resumo VALUES(?,?)', (r['dia'], json.dumps(r, ensure_ascii=False)))
        con.commit()


def parados_hoje():
    """Tempo (s) entre o fim de um turno e o próximo pedido, hoje."""
    return sum(max(0, b[0] - a[1]) for x in linha_do_tempo()['sessoes']
               for a, b in zip(x['turnos'], x['turnos'][1:])) / 1000


def semana(volta):
    """Semana de segunda a domingo, comparada com o mesmo trecho da anterior."""
    agora_dt = dt.datetime.now()
    hoje = agora_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    ini = hoje - dt.timedelta(days=hoje.weekday() + 7 * volta)
    fim = agora_dt if volta == 0 else ini + dt.timedelta(days=7)
    ms = lambda d: int(d.timestamp() * 1000)
    con = banco()
    try:
        dn = Donos(con)
        desde = con.execute('SELECT MIN(ts) FROM msg').fetchone()[0] or 0

        def trecho(a, b):
            p = defaultdict(lambda: {'custo': 0.0, 'tempo': 0.0, 'pedidos': 0})
            dias, sessoes = [0.0] * 7, set()
            for cli, ts, valor, pj in con.execute('SELECT cli, ts, custo, projeto FROM msg WHERE ts >= ? AND ts < ?',
                                                  (ms(a), ms(b))):
                p[dn.projeto(cli, pj)]['custo'] += valor
                dias[min(6, (dt.datetime.fromtimestamp(ts / 1000).date() - a.date()).days)] += valor
                sessoes.add(dn.sessao(cli))
            for cli, pj, seg, n in con.execute('SELECT cli, projeto, SUM(seg), SUM(pedidos) FROM atividade WHERE sub=0 '
                                               'AND hora >= ? AND hora < ? GROUP BY cli, projeto', (ms(a) // 3_600_000, -(-ms(b) // 3_600_000))):
                p[dn.projeto(cli, pj)]['tempo'] += seg
                p[dn.projeto(cli, pj)]['pedidos'] += n
            tot = {k: sum(x[k] for x in p.values()) for k in ('custo', 'tempo', 'pedidos')}
            tot['sessoes'] = len(sessoes)
            return p, dias, tot

        p, dias, total = trecho(ini, fim)
        antes_ini = ini - dt.timedelta(days=7)
        pa, _, anterior = trecho(antes_ini, antes_ini + (fim - ini))
        guardados = {}
        for d, x in con.execute('SELECT dia, dados FROM resumo WHERE dia >= ? AND dia < ?',
                                (str(ini.date()), str((ini + dt.timedelta(days=7)).date()))):
            v = json.loads(x).get('parado')
            if v is not None:
                guardados[d] = v
    finally:
        con.close()
    if volta == 0:
        guardados[str(hoje.date())] = parados_hoje()
    projetos = [{'nome': k, **v, 'antes': pa[k]['custo'] if k in pa else 0} for k, v in p.items()]
    projetos.sort(key=lambda x: -x['custo'])
    return {'volta': volta, 'inicio': str(ini.date()), 'fim': str((ini + dt.timedelta(days=6)).date()),
            'dias': dias, 'total': total, 'anterior': anterior if ms(antes_ini) >= desde else None,
            'projetos': projetos, 'parado': sum(guardados.values()) if guardados else None,
            'parado_dias': len(guardados), 'tem_antes': ms(ini) > desde}


def ler_resumo(dia):
    con = banco()
    try:
        dias = [d for (d,) in con.execute('SELECT dia FROM resumo ORDER BY dia')]
        linha = con.execute('SELECT dados FROM resumo WHERE dia=?', (dia,)).fetchone()
    finally:
        con.close()
    hoje = str(dt.date.today())
    dados = montar_resumo() if dia == hoje else json.loads(linha[0]) if linha else None
    return {'dias': sorted(set(dias) | {hoje}), 'resumo': dados}


# ---------------------------------------------------------------- métricas

def familia(modelo):
    for f in ('opus', 'fable', 'sonnet', 'haiku'):
        if f in modelo:
            return f.capitalize()
    return 'Outros'


def faixas(dias, fim):
    """Início de cada barra: hora (hoje), dia (até 30), semana (até 182) ou mês (365)."""
    hoje = fim.replace(hour=0, minute=0, second=0, microsecond=0)
    ini = hoje - dt.timedelta(days=dias - 1)
    if dias == 1:
        return ini, 'hora', [ini + dt.timedelta(hours=h) for h in range(24)]
    if dias <= 30:
        return ini, 'dia', [ini + dt.timedelta(days=d) for d in range(dias)]
    if dias <= 182:
        n = -(-dias // 7)
        ini = hoje - dt.timedelta(days=7 * n - 1)
        return ini, 'semana', [ini + dt.timedelta(days=7 * k) for k in range(n)]
    meses, a, m = [], hoje.year, hoje.month
    for _ in range(12):
        meses.append(dt.datetime(a, m, 1))
        a, m = (a - 1, 12) if m == 1 else (a, m - 1)
    meses.reverse()
    return meses[0], 'mes', meses


def metricas(dias):
    fim = dt.datetime.now()
    ini, unidade, cortes = faixas(dias, fim)
    ini_ms, fim_ms = int(ini.timestamp() * 1000), int(fim.timestamp() * 1000)
    marcos = [int(c.timestamp() * 1000) for c in cortes]
    vao = fim_ms - ini_ms
    # Compara com o trecho anterior de mesma duração (hoje até agora x ontem até esta hora)
    ant_ini = int((ini - (dt.timedelta(days=(fim.date() - ini.date()).days + 1))).timestamp() * 1000)

    def barra(ts):
        lo, hi = 0, len(marcos)
        while hi - lo > 1:
            meio = (lo + hi) // 2
            lo, hi = (meio, hi) if marcos[meio] <= ts else (lo, meio)
        return lo

    con = banco()
    try:
        dn = Donos(con)
        desde = con.execute('SELECT MIN(ts) FROM msg').fetchone()[0]

        def dono(cli, p):
            sid = dn.sessao(cli)
            return sid, (dn.titulo.get(sid) or 'Sem título') if sid in dn.titulo else 'Sessão fora do app', dn.projeto(cli, p)

        vazio = lambda: {'custo': 0.0, 'tokens': 0, 'tempo': 0.0}
        serie = [{'t': m, 'custo': defaultdict(float), 'tokens': defaultdict(int), 'tempo': defaultdict(float),
                  'pedidos': 0} for m in marcos]
        proj = defaultdict(lambda: {'custo': 0.0, 'tokens': 0, 'tempo': 0.0, 'serie': [0.0] * len(marcos)})
        modelo, sessao = defaultdict(vazio), defaultdict(vazio)
        total = {'custo': 0.0, 'tokens': 0, 'saida': 0, 'tempo': 0.0, 'tempo_sub': 0.0, 'pedidos': 0}
        sem_preco = set()
        for cli, ts, md, ent, c5, c1, lido, saida, valor, pm in con.execute(
                'SELECT cli, ts, modelo, ent, c5, c1, lido, saida, custo, projeto FROM msg WHERE ts BETWEEN ? AND ?',
                (ini_ms, fim_ms)):
            tk = ent + c5 + c1 + lido + saida
            sid, titulo, pj = dono(cli, pm)
            total['custo'] += valor
            total['tokens'] += tk
            total['saida'] += saida
            if not preco(md):
                sem_preco.add(md)
            n = barra(ts)
            b = serie[n]
            proj[pj]['serie'][n] += valor
            b['custo'][familia(md)] += valor
            for nome, q in (('Cache lido', lido), ('Cache gravado', c5 + c1), ('Entrada nova', ent), ('Saída', saida)):
                b['tokens'][nome] += q
            for alvo in (proj[pj], modelo[md], sessao[sid]):
                alvo['custo'] += valor
                alvo['tokens'] += tk
            sessao[sid].update(titulo=titulo, projeto=dn.principal(sid, cli))
        for cli, sub, hora, seg, pedidos, pm in con.execute(
                'SELECT cli, sub, hora, seg, pedidos, projeto FROM atividade WHERE hora BETWEEN ? AND ?',
                (ini_ms // 3_600_000, fim_ms // 3_600_000)):
            sid, titulo, pj = dono(cli, pm)
            b = serie[barra(hora * 3_600_000)]
            b['tempo']['Subagentes' if sub else 'Sessões'] += seg
            b['pedidos'] += pedidos
            total['tempo_sub' if sub else 'tempo'] += seg
            total['pedidos'] += pedidos
            if not sub:
                proj[pj]['tempo'] += seg
                sessao[sid]['tempo'] += seg
                sessao[sid].update(titulo=titulo, projeto=dn.principal(sid, cli))
        mes_ini = fim.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        mes = con.execute('SELECT SUM(custo) FROM msg WHERE ts >= ?', (int(mes_ini.timestamp() * 1000),)).fetchone()[0] or 0
        # Previsão: o que já foi gasto mais a média dos 14 dias completos anteriores, pelos dias que faltam
        zero = fim.replace(hour=0, minute=0, second=0, microsecond=0)
        media = (con.execute('SELECT SUM(custo) FROM msg WHERE ts >= ? AND ts < ?', (
            int((zero - dt.timedelta(days=14)).timestamp() * 1000), int(zero.timestamp() * 1000))).fetchone()[0] or 0) / 14
        prox = (mes_ini + dt.timedelta(days=32)).replace(day=1)
        previsao = mes + media * ((prox - zero).days - 1) if desde and desde < (time.time() - 15 * 86400) * 1000 else None
        anterior = None
        if desde and desde <= ant_ini:
            q = con.execute('SELECT SUM(custo), SUM(ent+c5+c1+lido+saida), COUNT(DISTINCT cli) FROM msg '
                            'WHERE ts BETWEEN ? AND ?', (ant_ini, ant_ini + vao)).fetchone()
            t = con.execute('SELECT SUM(seg) FROM atividade WHERE sub=0 AND hora BETWEEN ? AND ?',
                            (ant_ini // 3_600_000, (ant_ini + vao) // 3_600_000)).fetchone()
            anterior = {'custo': q[0] or 0, 'tokens': q[1] or 0, 'tempo': t[0] or 0}
    finally:
        con.close()

    def lista(d):
        return sorted(({'nome': k, **v} for k, v in d.items()), key=lambda x: -x['custo'])

    total['sessoes'] = len(sessao)
    return {'dias': dias, 'unidade': unidade, 'inicio': ini_ms, 'desde': desde, 'total': total, 'mes': mes, 'previsao': previsao,
            'anterior': anterior, 'serie': serie, 'projetos': lista(proj), 'modelos': lista(modelo),
            'sessoes': lista(sessao)[:15], 'sem_preco': sorted(sem_preco)}


# ---------------------------------------------------------------- busca nas conversas

ESQUEMA_BUSCA = """
CREATE TABLE IF NOT EXISTS lido(caminho TEXT PRIMARY KEY, pos INTEGER);
CREATE TABLE IF NOT EXISTS visto(k INTEGER PRIMARY KEY);
CREATE VIRTUAL TABLE IF NOT EXISTS fala USING fts5(texto, cli UNINDEXED, ts UNINDEXED, quem UNINDEXED,
  tokenize='unicode61 remove_diacritics 2');
"""
SEGREDO = re.compile(
    r'(?:sk|pk|rk|ghp|gho|ghs|github_pat|xox[abp]|AKIA|AIza|glpat|ntn|secret)[-_][\w-]{12,}|eyJ[\w-]{10,}\.[\w.-]{10,}'
    r'|-----BEGIN[\s\S]*?-----END[^-]*-----|\b(?=\w*\d)(?=\w*[a-zA-Z])[A-Za-z0-9+/_=-]{40,}'
    r'|(?i:\b(?:senha|password|passwd|token|api[ _-]?key|secret)\b\s*(?:é|eh|is|=|:)\s*)\S+')
progresso_busca = {'feitos': 0, 'total': 0, 'pronto': False}


def banco_busca():
    con = sqlite3.connect(DADOS + '/busca.sqlite', timeout=30)
    con.execute('PRAGMA journal_mode=WAL')
    con.execute('PRAGMA synchronous=NORMAL')
    return con


def fala_de(o):
    """O que foi dito numa linha: seu pedido ou a resposta do agente. Ferramentas e raciocínio ficam de fora."""
    blocos = (o.get('message') or {}).get('content')
    if o.get('type') == 'user':
        if o.get('isMeta') or o.get('isSidechain') or o.get('isCompactSummary'):
            return ''
        if isinstance(blocos, list) and any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in blocos):
            return ''
    texto = blocos if isinstance(blocos, str) else '\n'.join(
        b.get('text') or '' for b in blocos or [] if isinstance(b, dict) and b.get('type') == 'text')
    texto = texto.strip()
    if o.get('type') == 'user' and texto.startswith(('<', 'This session is being continued')):
        return ''
    return SEGREDO.sub('[oculto]', texto[:20000])


def indexar_busca(con):
    arquivos = []
    for c in glob.glob(PROJETOS + '*/*.jsonl'):
        try:
            st = os.stat(c)
        except OSError:
            continue
        arquivos.append((nascimento(st), c, st.st_size))
    arquivos.sort()
    progresso_busca['total'] = len(arquivos)
    posicoes = dict(con.execute('SELECT caminho, pos FROM lido'))
    for n, (_, c, tamanho) in enumerate(arquivos):
        pos = posicoes.get(c, 0)
        if pos != tamanho:
            cli = os.path.basename(c)[:-6]
            try:
                with open(c, 'rb') as f:
                    f.seek(pos if pos <= tamanho else 0)
                    pos = f.tell()
                    for crua in f:
                        if not crua.endswith(b'\n'):
                            break
                        pos += len(crua)
                        if crua.startswith(b'{"type":"'):
                            continue
                        agente = b'"type":"assistant"' in crua and b'"type":"text"' in crua
                        if not agente and (b'"type":"user"' not in crua or b'"type":"tool_result"' in crua):
                            continue
                        try:
                            o = json.loads(crua)
                        except ValueError:
                            continue
                        ts = epoch_ms(o.get('timestamp'))
                        if o.get('type') not in ('user', 'assistant') or ts is None:
                            continue
                        texto = fala_de(o)
                        quem = 'voce' if o['type'] == 'user' else 'agente'
                        if texto and con.execute('INSERT OR IGNORE INTO visto VALUES(?)',
                                                 (ts * 2 + (quem == 'voce'),)).rowcount:
                            con.execute('INSERT INTO fala VALUES(?,?,?,?)', (texto, cli, ts, quem))
                con.execute('INSERT OR REPLACE INTO lido VALUES(?,?)', (c, pos))
                con.commit()
            except OSError:
                con.rollback()
        progresso_busca['feitos'] = n + 1
    progresso_busca['pronto'] = True


def ciclo_busca():
    con = banco_busca()
    con.executescript(ESQUEMA_BUSCA)
    while True:
        try:
            if progresso['pronto']:  # a tela principal tem prioridade
                indexar_busca(con)
        except Exception as e:
            con.rollback()
            print('busca: %s: %s' % (type(e).__name__, e), flush=True)
        time.sleep(20 if progresso_busca['pronto'] else 2)


def buscar(texto):
    termos = re.findall(r'\w+', texto, re.UNICODE)[:12]
    vazio = {'sessoes': [], 'indice': progresso_busca}
    if not termos or len(''.join(termos)) < 2:
        return vazio
    pergunta = ' '.join('"%s"*' % x for x in termos)  # todas as palavras; a última pode estar pela metade
    con = banco_busca()
    try:
        linhas = con.execute(
            "SELECT cli, ts, quem, snippet(fala, 0, char(2), char(3), '…', 26) FROM fala WHERE fala MATCH ? "
            'ORDER BY rank LIMIT 400', (pergunta,)).fetchall()
    finally:
        con.close()
    con = banco()
    try:
        dn = Donos(con)
    finally:
        con.close()
    grupos = {}
    for cli, ts, quem, trecho in linhas:
        sid = dn.sessao(cli)
        g = grupos.setdefault(sid, {'id': sid, 'titulo': dn.titulo.get(sid) or 'Sessão fora do app',
                                    'projeto': dn.principal(sid, cli), 'total': 0, 'ultima': 0, 'trechos': []})
        g['total'] += 1
        g['ultima'] = max(g['ultima'], ts)
        if len(g['trechos']) < 3:
            g['trechos'].append({'ts': ts, 'quem': quem, 'txt': trecho})
    # título que bate vale mais do que uma menção solta
    def bate(g):
        alvo = sem_acento(g['titulo'])
        return all(sem_acento(x) in alvo for x in termos)
    lista = sorted(grupos.values(), key=lambda g: not bate(g))
    return {'sessoes': lista[:40], 'indice': progresso_busca}


def sem_acento(t):
    return ''.join(c for c in unicodedata.normalize('NFD', t.lower()) if unicodedata.category(c) != 'Mn')


# ---------------------------------------------------------------- fila de próximas tarefas

def mexer_na_fila(corpo):
    acao, agora_ms = corpo.get('acao'), int(time.time() * 1000)
    con = banco()
    try:
        if acao == 'nova':
            texto = str(corpo.get('texto') or '').strip()[:4000]
            if not texto:
                raise ValueError
            con.execute('INSERT INTO fila(projeto, texto, criada) VALUES(?,?,?)',
                        (str(corpo.get('projeto') or 'Sem projeto')[:120], texto, agora_ms))
        else:
            n = int(corpo['id'])
            if acao == 'feita':
                con.execute('UPDATE fila SET feita=? WHERE id=?', (agora_ms, n))
            elif acao == 'volta':
                con.execute('UPDATE fila SET feita=NULL, aberta=NULL WHERE id=?', (n,))
            elif acao == 'editar':
                texto = str(corpo.get('texto') or '').strip()[:4000]
                if not texto:
                    raise ValueError
                con.execute('UPDATE fila SET texto=?, aberta=NULL WHERE id=?', (texto, n))
            elif acao == 'apagar':
                con.execute('DELETE FROM fila WHERE id=?', (n,))
            else:
                raise ValueError
        con.commit()
    finally:
        con.close()


def mexer_no_modelo(corpo):
    """Pedidos prontos: textos que você manda sempre."""
    con = banco()
    try:
        if corpo.get('acao') == 'apagar':
            con.execute('DELETE FROM modelo WHERE id=?', (int(corpo['id']),))
        else:
            nome, texto = ' '.join(str(corpo.get('nome') or '').split())[:80], str(corpo.get('texto') or '').strip()[:4000]
            if not nome or not texto:
                raise ValueError
            if corpo.get('id'):
                con.execute('UPDATE modelo SET nome=?, texto=? WHERE id=?', (nome, texto, int(corpo['id'])))
            else:
                con.execute('INSERT INTO modelo(nome, texto) VALUES(?,?)', (nome, texto))
        con.commit()
    finally:
        con.close()


def pasta_do_projeto(projeto):
    """Pasta da sessão mais recente aberta no próprio projeto; na falta, a de onde ele costuma ser trabalhado."""
    con = banco()
    try:
        dn = Donos(con)
    finally:
        con.close()
    recentes = sorted(sessoes_app(), key=lambda s: -(s['lastActivityAt'] or 0))
    diretas = [s['originCwd'] for s in recentes if s['originCwd'] and nome_projeto(s['originCwd']) == projeto]
    outras = [s['originCwd'] for s in recentes if s['originCwd'] and dn.principal(s['sessionId']) == projeto]
    # Uma cópia de trabalho (worktree) some depois; a pasta de verdade vem antes
    diretas.sort(key=lambda c: 'worktrees' in c)
    return next((c for c in diretas + outras if projeto != 'Sem projeto' and 'scratch-workspaces' not in c and os.path.isdir(c)), None)


def comecar(corpo):
    """Abre uma conversa nova no app do Claude com o texto pronto. Quem envia é você."""
    con = banco()
    try:
        if corpo.get('id'):
            linha = con.execute('SELECT texto, projeto FROM fila WHERE id=?', (int(corpo['id']),)).fetchone()
            if not linha:
                raise ValueError
            texto, projeto = linha
        else:
            texto, projeto = str(corpo['texto']).strip()[:4000], str(corpo.get('projeto') or 'Sem projeto')
        if not texto:
            raise ValueError
        pasta = pasta_do_projeto(projeto)
        campos = [('q', texto)] + ([('folder', os.path.normpath(pasta))] if pasta else [])
        if not sistema.abrir('claude://code/new?' + urlencode(campos, quote_via=quote)):
            raise OSError('o %s não abriu o Claude' % ('Windows' if sistema.WIN else 'macOS'))
        if corpo.get('id'):
            con.execute('UPDATE fila SET aberta=? WHERE id=?', (int(time.time() * 1000), int(corpo['id'])))
            con.commit()
        return {'ok': True, 'pasta': os.path.basename(pasta) if pasta else None}
    finally:
        con.close()


def conferir_fila(con):
    """Tarefa aberta no Claude e enviada por você sai da fila sozinha."""
    abertas = con.execute('SELECT id, texto, aberta FROM fila WHERE feita IS NULL AND aberta > ?',
                          (int((time.time() - 86400) * 1000),)).fetchall()
    if not abertas:
        return
    junta = lambda t: ' '.join(t.split())
    b = banco_busca()
    try:
        for n, texto, aberta in abertas:
            termos = re.findall(r'\w{3,}', texto)[:6]
            if not termos:
                continue
            for dito, cli, ts in b.execute("SELECT substr(texto,1,5000), cli, ts FROM fala WHERE fala MATCH ? AND quem='voce'",
                                           (' '.join('"%s"' % x for x in termos),)):
                if ts >= aberta and junta(SEGREDO.sub('[oculto]', texto))[:80] in junta(dito):
                    con.execute('UPDATE fila SET feita=? WHERE id=?', (ts, n))
                    break
    finally:
        b.close()
    con.commit()


# ---------------------------------------------------------------- estimativa e diário

guardados = {'quando': 0, 'pedidos': []}
trava_pedidos = threading.Lock()


def pedidos_seus():
    with trava_pedidos:
        if time.time() - guardados['quando'] > 180:
            b, con = banco_busca(), banco()
            try:
                dn = Donos(con)
                falas = b.execute("SELECT cli, ts, substr(texto,1,600) FROM fala WHERE quem='voce'").fetchall()
                guardados['pedidos'] = contas.montar_pedidos(
                    falas, con.execute('SELECT cli, ts, custo, projeto FROM msg ORDER BY ts'), dn.projeto)
                guardados['quando'] = time.time()
            finally:
                b.close()
                con.close()
        return guardados['pedidos']


def estimar(corpo):
    r = contas.estimar(pedidos_seus(), str(corpo['projeto']), str(corpo.get('texto') or '')[:4000], sem_acento)
    con = banco()
    try:
        dn = Donos(con)
    finally:
        con.close()
    for p in r['parecidas']:
        p['id'] = dn.sessao(p.pop('cli'))
        p['titulo'] = dn.titulo.get(p['id']) or 'Sem título'
    return r


def diario(projeto, antes):
    con = banco()
    try:
        dn = Donos(con)
        msgs = [(c, ts, v) for c, ts, v, p in con.execute('SELECT cli, ts, custo, projeto FROM msg') if dn.projeto(c, p) == projeto]
        ativ = [(c, h, seg) for c, h, seg, p in con.execute('SELECT cli, hora, seg, projeto FROM atividade WHERE sub=0')
                if dn.projeto(c, p) == projeto]
        textos = {}
        for dia, x in con.execute('SELECT dia, dados FROM resumo'):
            for p in json.loads(x)['projetos']:
                for s in p['sessoes']:
                    if s['texto']:
                        textos[dia, s['id']] = s['texto']
    finally:
        con.close()
    # O app guarda só a última frase de cada sessão: ela vale para o último dia em que a sessão andou
    ultimo = {}
    for c, ts, _ in msgs:
        sid = dn.sessao(c)
        ultimo[sid] = max(ts, ultimo.get(sid, 0))
    frases = {i['id']: i['pede'] or i['detalhe'] for i in agora()['itens']}
    for sid, ts in ultimo.items():
        if frases.get(sid):
            textos.setdefault((contas.dia_de(ts), sid), frases[sid])
    pedidos = [p for p in pedidos_seus() if p['projeto'] == projeto]
    return contas.montar_diario(msgs, ativ, pedidos, dn.sessao, dn.titulo, textos, antes)


# ---------------------------------------------------------------- fechamento do mês e conquistas

MODELO_BARATO = 'claude-sonnet-5-6'


def entregas(con, dn):
    """[(quando, projeto)] dos pull requests aceitos, em ordem. Vale a data em que o pedido foi aberto."""
    abertos, achados = dict(con.execute('SELECT url, ts FROM entrega')), {}
    for s in sessoes_app():
        for p in s['prs'] or []:
            if isinstance(p, dict) and p.get('state') == 'MERGED' and not p.get('onlySeen') and p.get('url') not in achados:
                ts = abertos.get(p['url']) or s['lastActivityAt']
                if ts:
                    achados[p['url']] = (ts, dn.principal(s['sessionId']))
    return sorted(achados.values())


def mes_mais(mes, n):
    a, m = divmod(int(mes[:4]) * 12 + int(mes[5:]) - 1 + n, 12)
    return '%04d-%02d' % (a, m + 1)


def inicio_do_mes(mes):
    return int(dt.datetime(int(mes[:4]), int(mes[5:]), 1).timestamp() * 1000)


def fechamento(mes):
    agora_ms, ini, fim = int(time.time() * 1000), inicio_do_mes(mes), inicio_do_mes(mes_mais(mes, 1))
    ini_a = inicio_do_mes(mes_mais(mes, -1))
    parcial = ini <= agora_ms < fim
    fim_a = min(ini, ini_a + agora_ms - ini) if parcial else ini
    con = banco()
    try:
        dn = Donos(con)
        prontas = entregas(con, dn)
        primeiro = con.execute('SELECT MIN(ts) FROM msg').fetchone()[0] or agora_ms

        def janela(a, b):
            p = defaultdict(lambda: {'custo': 0.0, 'tempo': 0.0, 'pedidos': 0, 'entregas': 0, 'sessoes': set()})
            for cli, onde, valor in con.execute('SELECT cli, projeto, SUM(custo) FROM msg WHERE ts>=? AND ts<? GROUP BY cli, projeto', (a, b)):
                x = p[dn.projeto(cli, onde)]
                x['custo'] += valor
                x['sessoes'].add(dn.sessao(cli))
            for cli, onde, seg, n in con.execute('SELECT cli, projeto, SUM(seg), SUM(pedidos) FROM atividade WHERE sub=0 AND hora>=? AND hora<? '
                                                 'GROUP BY cli, projeto', (a // 3_600_000, -(-b // 3_600_000))):
                x = p[dn.projeto(cli, onde)]
                x['tempo'] += seg
                x['pedidos'] += n
            for ts, onde in prontas:
                if a <= ts < b:
                    p[onde]['entregas'] += 1
            total = {k: sum(x[k] for x in p.values()) for k in ('custo', 'tempo', 'pedidos', 'entregas')}
            total['sessoes'] = len(set().union(*[x['sessoes'] for x in p.values()]))
            return p, total

        agora_p, total = janela(ini, fim)
        antes_p, antes = janela(ini_a, fim_a)
        gasto = contas.onde_foi(con.execute('SELECT cli, ts, modelo, ent, c5, c1, lido, saida, custo, sub FROM msg WHERE ts>=? AND ts<? '
                                            'ORDER BY ts', (ini, fim)), preco, dn.sessao, MODELO_BARATO)
    finally:
        con.close()
    for s in gasto['sessoes']:
        s['titulo'], s['projeto'] = dn.titulo.get(s['id']) or 'Sem título', dn.principal(s['id'])
    projetos = [{**x, 'nome': n, 'sessoes': len(x['sessoes']), 'antes': antes_p[n]['custo'] if n in antes_p else 0.0}
                for n, x in agora_p.items() if x['custo'] >= .01 or x['entregas']]
    return {'mes': mes, 'parcial': parcial, 'primeiro': time.strftime('%Y-%m', time.localtime(primeiro / 1000)), 'total': total,
            # Mês em que o histórico já existia só em parte não serve de comparação
            'anterior': antes if antes['custo'] and primeiro <= ini_a + 86_400_000 else None,
            'projetos': sorted(projetos, key=lambda x: -x['custo']), 'gasto': gasto}


def conquistas():
    pedidos = pedidos_seus()
    con = banco()
    try:
        prontas = entregas(con, Donos(con))
        horas = [(h * 3_600_000, seg) for h, seg in con.execute('SELECT hora, SUM(seg) FROM atividade WHERE sub=0 GROUP BY hora ORDER BY hora')]
    finally:
        con.close()
    return contas.conquistas(pedidos, [ts for ts, _ in prontas], horas, str(dt.date.today()))


# ---------------------------------------------------------------- cópia de segurança do histórico

COPIAS = DADOS + '/copias'


def copias():
    return sorted(glob.glob(COPIAS + '/historico-*.sqlite'))


def copiar_historico():
    os.makedirs(COPIAS, mode=0o700, exist_ok=True)
    destino = '%s/historico-%s.sqlite' % (COPIAS, dt.date.today())
    origem, nova = banco(), sqlite3.connect(destino + '.parte')
    try:
        origem.backup(nova)
        nova.execute('PRAGMA journal_mode=DELETE')  # tudo num arquivo só, sem -wal ao lado
        if nova.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise ValueError('a cópia saiu com defeito')
    finally:
        nova.close()
        origem.close()
    os.replace(destino + '.parte', destino)
    for resto in glob.glob(glob.escape(destino) + '.parte-*'):
        os.remove(resto)
    for velha in copias()[:-8]:
        os.remove(velha)


def ciclo_copia():
    while True:
        try:
            ultima = copias()[-1:]
            if progresso['pronto'] and (not ultima or time.time() - os.stat(ultima[0]).st_mtime > 7 * 86400 - 3600):
                copiar_historico()
        except Exception as e:
            print('cópia: %s: %s' % (type(e).__name__, e), flush=True)
        time.sleep(3600 if progresso['pronto'] else 20)


# ---------------------------------------------------------------- dólar oficial

PTAX = ('https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/'
        'CotacaoDolarPeriodo(dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)?')


def buscar_dolar():
    """Última PTAX de venda publicada pelo Banco Central. A consulta só leva as datas."""
    hoje = dt.date.today()
    datas = [d.strftime("'%m-%d-%Y'") for d in (hoje - dt.timedelta(days=12), hoje)]
    q = urlencode({'@dataInicial': datas[0], '@dataFinalCotacao': datas[1], '$top': 1,
                   '$orderby': 'dataHoraCotacao desc', '$format': 'json'}, quote_via=quote)
    with build_opener(envio.PorHttps).open(PTAX + q, timeout=20) as r:
        c = json.loads(r.read(65536))['value'][0]
    venda = float(c['cotacaoVenda'])
    if not 0.5 < venda < 100:
        raise ValueError('cotação fora do esperado')
    return {'venda': venda, 'quando': str(c['dataHoraCotacao'])[:16]}


def ciclo_dolar():
    while True:
        espera = 3600
        try:
            d = buscar_dolar()
            con = banco()
            try:
                con.execute("INSERT OR REPLACE INTO ajuste VALUES('dolar',?)", (json.dumps(d),))
                con.commit()
            finally:
                con.close()
        except Exception as e:  # sem internet: vale a última cotação guardada
            espera = 600
            print('dólar: %s: %s' % (type(e).__name__, e), flush=True)
        time.sleep(espera)


# ---------------------------------------------------------------- conta do Claude e envio ao servidor

def ver_conta(forca=False):
    con = banco()
    try:
        fora = con.execute("SELECT 1 FROM ajuste WHERE chave='conta' AND valor='fora'").fetchone()
    finally:
        con.close()
    return {'conta': {'ligada': False} if fora else {'ligada': True, **conta.situacao(forca)},
            'limites': None if fora else conta.limites(), 'servidor': correio.ver(), 'apps': [k for k, v in BAIXAR.items() if os.path.exists(AQUI + '/baixar/' + v[0])]}


def mexer_na_conta(corpo):
    """Desligar só faz o painel parar de ler a conta; o Claude deste Mac continua conectado."""
    con = banco()
    try:
        if corpo.get('acao') == 'desligar':
            con.execute("INSERT OR REPLACE INTO ajuste VALUES('conta','fora')")
        elif corpo.get('acao') == 'ligar':
            con.execute("DELETE FROM ajuste WHERE chave='conta'")
        else:
            raise ValueError
        con.commit()
    finally:
        con.close()
    return ver_conta(True)


def mexer_no_servidor(corpo):
    acao, avisou, link = corpo.get('acao'), True, None
    try:
        if acao == 'conectar':
            correio.conectar(corpo['url'], str(corpo['usuario']).strip()[:80], str(corpo['senha'])[:200])
        elif acao == 'desconectar':
            avisou = correio.desconectar()
        elif acao == 'apagar':
            correio.desconectar(True)
        elif acao == 'modo':
            avisou = correio.modo(corpo.get('valor'))
        elif acao == 'senha':
            link = correio.link_da_senha()
        elif acao == 'enviar':
            correio.estado['recusado'] = False
            correio.acorda.set()
        else:
            raise KeyError
    except (envio.Recusado, OSError, ValueError) as e:
        return {'erro': str(e), 'servidor': correio.ver()}
    return {'avisou': avisou, 'link': link, 'servidor': correio.ver()}


def o_que_enviar(horas):
    """Partes para o servidor, das mais novas às mais lentas. `horas` guarda quando cada grupo foi entregue."""
    limpa = lambda d: envio.peneira(d, SEGREDO)
    hoje, mes = str(dt.date.today()), time.strftime('%Y-%m')

    def vence(nome, seg):
        return time.time() - horas.get(nome, 0) >= seg

    d = agora()
    yield {'/api/agora': envio.agora_enxuto(d, SEGREDO)}
    if vence('dia', 30):
        con = banco()
        try:
            salvos = {k: v for k, v in con.execute('SELECT chave, valor FROM ajuste') if k in AJUSTES + ('dolar',)}
        finally:
            con.close()
        yield {'ajustes': salvos, '/api/linha': limpa(linha_do_tempo()), '/api/metricas?dias=1': limpa(metricas(1))}
        horas['dia'] = time.time()
    if vence('periodos', 180):
        yield {'/api/metricas?dias=%d' % n: limpa(metricas(n)) for n in (7, 15, 30, 90, 182, 365)}
        yield {'/api/semana?volta=0': limpa(semana(0)), '/api/resumo?dia=' + hoje: limpa(ler_resumo(hoje)),
               '/api/mes?mes=' + mes: limpa(fechamento(mes)), '/api/conquistas': limpa(conquistas())}
        horas['periodos'] = time.time()
    tudo = vence('tudo', 6 * 3600)
    if tudo or vence('diarios', 900):
        recentes = {i['projeto'] for i in d['itens'] if tudo or (i['desde'] or 0) > (time.time() - 86400) * 1000}
        for nome in sorted(recentes | (set(d['niveis']) if tudo else set())):
            antes = ''
            for _ in range(6 if tudo else 1):
                p = diario(nome, antes)
                yield {'/api/diario?' + urlencode({'antes': antes, 'projeto': nome}): limpa(p)}
                if not p['mais']:
                    break
                antes = p['dias'][-1]['dia']
        horas['diarios'] = time.time()
    if tudo:
        for n in range(1, 60):
            w = semana(n)
            yield {'/api/semana?volta=%d' % n: limpa(w)}
            if not w['tem_antes']:
                break
        for dia in ler_resumo(hoje)['dias']:
            yield {'/api/resumo?dia=' + dia: limpa(ler_resumo(dia))}
        m = fechamento(mes)
        while m['mes'] > m['primeiro']:
            m = fechamento(mes_mais(m['mes'], -1))
            yield {'/api/mes?mes=' + m['mes']: limpa(m)}
        horas['tudo'] = time.time()


correio = envio.Envio(DADOS, o_que_enviar, 'Mac')


# ---------------------------------------------------------------- ajustes

AJUSTES = ('cfg', 'meta', 'robos', 'avulsas', 'vista', 'lembrete', 'medalhas')


def edicao():
    """Muda quando a página ou as novidades mudam; a tela aberta usa isso para se recarregar."""
    return '-'.join(str(os.stat(AQUI + '/' + n).st_mtime_ns) for n in ('index.html', 'novidades.json'))


def pagina():
    """A página já sai com os ajustes, para abrir no tema certo e igual em todo navegador."""
    ed = edicao()
    con = banco()
    try:
        salvos = {k: v for k, v in con.execute('SELECT chave, valor FROM ajuste') if k in AJUSTES + ('dolar',)}
    finally:
        con.close()
    with open(AQUI + '/index.html', encoding='utf-8') as f:
        tela = f.read()
    novidades = ler_json(AQUI + '/novidades.json') or []
    for marca, valor in (('/*AJUSTES*/{}', salvos), ('/*NOVIDADES*/[]', novidades), ("/*EDICAO*/''", ed)):
        tela = tela.replace(marca, json.dumps(valor, ensure_ascii=False).replace('<', '\\u003c'), 1)
    return (sistema.textos(tela) if sistema.WIN else tela).encode()


# ---------------------------------------------------------------- HTTP

class Pedido(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def responder(self, codigo, corpo, tipo='application/json; charset=utf-8', baixar=None):
        if not isinstance(corpo, bytes):
            corpo = json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header('Content-Type', tipo)
        self.send_header('Content-Length', str(len(corpo)))
        if baixar:
            self.send_header('Content-Disposition', 'attachment; filename="%s"' % baixar)
        self.send_header('Cache-Control', 'max-age=86400' if tipo == 'image/webp' else 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.end_headers()
        self.wfile.write(corpo)

    def local(self):
        # Barra outro site que aponte um domínio para 127.0.0.1 e tente ler o painel
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0]
        return host in ('localhost', '127.0.0.1')

    def do_GET(self):
        if not self.local():
            return self.responder(403, {'erro': 'host não permitido'})
        u = urlparse(self.path)
        try:
            if u.path == '/':
                casa = correio.ver()
                if casa['so'] and 'local' not in parse_qs(u.query, keep_blank_values=True):
                    # Modo remoto; /?local continua abrindo este painel
                    self.send_response(302)
                    self.send_header('Location', casa['url'] + '/')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Content-Length', '0')
                    return self.end_headers()
                return self.responder(200, pagina(), 'text/html; charset=utf-8')
            if re.fullmatch(r'/img/\d-(corpo|bd|be|ba)\.webp', u.path):
                with open(AQUI + u.path, 'rb') as f:
                    return self.responder(200, f.read(), 'image/webp')
            if u.path[:8] == '/baixar/' and u.path[8:] in BAIXAR:
                arq, tipo, nome = BAIXAR[u.path[8:]]
                with open(AQUI + '/baixar/' + arq, 'rb') as f:
                    return self.responder(200, f.read(), tipo, nome)
            if u.path == '/api/agora':
                return self.responder(200, agora())
            if u.path == '/api/item':
                sid = parse_qs(u.query).get('id', [''])[0]
                item = next((i for i in agora()['itens'] if i['id'] == sid), None)
                return self.responder(200 if item else 404, item or {'erro': 'sessão não encontrada'})
            if u.path == '/api/avisos':
                q = parse_qs(u.query)
                depois = q.get('depois', [''])[0]
                if q.get('permissao', [''])[0] in ('ok', 'negado', 'pendente'):
                    barra.update(permissao=q['permissao'][0], vista=time.time())
                return self.responder(200, avisos_novos(int(depois) if re.fullmatch(r'\d{1,15}', depois) else None))
            if u.path == '/api/linha':
                return self.responder(200, linha_do_tempo())
            if u.path == '/api/semana':
                volta = parse_qs(u.query).get('volta', ['0'])[0]
                if not re.fullmatch(r'\d{1,3}', volta):
                    return self.responder(400, {'erro': 'semana inválida'})
                return self.responder(200, semana(int(volta)))
            if u.path == '/api/resumo':
                dia = parse_qs(u.query).get('dia', [str(dt.date.today())])[0]
                if not re.fullmatch(r'\d{4}-\d\d-\d\d', dia):
                    return self.responder(400, {'erro': 'dia inválido'})
                return self.responder(200, ler_resumo(dia))
            if u.path == '/api/conta':
                return self.responder(200, ver_conta())
            if u.path == '/api/conquistas':
                return self.responder(200, conquistas())
            if u.path in ('/api/mes', '/api/mes.pdf', '/api/mes.csv'):
                q = parse_qs(u.query)
                mes, taxa = q.get('mes', [time.strftime('%Y-%m')])[0], q.get('taxa', ['1'])[0]
                if not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])', mes) or not re.fullmatch(r'\d{1,3}(\.\d{1,8})?', taxa) or not float(taxa):
                    return self.responder(400, {'erro': 'mês inválido'})
                dados = fechamento(mes)
                if u.path == '/api/mes':
                    return self.responder(200, dados)
                simbolo, nome = 'R$' if 'taxa' in q else 'US$', 'agentes-do-claude-' + mes
                if u.path == '/api/mes.pdf':
                    return self.responder(200, relatorio.pdf(dados, simbolo, float(taxa)), 'application/pdf', nome + '.pdf')
                return self.responder(200, relatorio.csv(dados, simbolo, float(taxa)), 'text/csv; charset=utf-8', nome + '.csv')
            if u.path == '/api/diario':
                q = parse_qs(u.query)
                antes = q.get('antes', [''])[0]
                if not q.get('projeto') or not re.fullmatch(r'(\d{4}-\d\d-\d\d)?', antes):
                    return self.responder(400, {'erro': 'pedido inválido'})
                return self.responder(200, diario(q['projeto'][0], antes))
            if u.path == '/api/metricas':
                dias = int(parse_qs(u.query).get('dias', ['7'])[0])
                if dias not in (1, 7, 15, 30, 90, 182, 365):
                    return self.responder(400, {'erro': 'período inválido'})
                return self.responder(200, metricas(dias))
        except BrokenPipeError:
            return None
        except Exception as e:
            return self.responder(500, {'erro': '%s: %s' % (type(e).__name__, e)})
        return self.responder(404, {'erro': 'não encontrado'})

    def ajustar(self):
        try:
            tamanho = int(self.headers.get('Content-Length') or 0)
            if tamanho > 65536:
                return self.responder(413, {'erro': 'ajuste grande demais'})
            corpo = json.loads(self.rfile.read(tamanho))
            chave, valor = corpo['chave'], corpo['valor']
            if chave not in AJUSTES or not isinstance(valor, str):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self.responder(400, {'erro': 'ajuste inválido'})
        con = banco()
        try:
            con.execute('INSERT OR REPLACE INTO ajuste VALUES(?,?)', (chave, valor))
            con.commit()
        finally:
            con.close()
        return self.responder(200, {'ok': True})

    def do_POST(self):
        # O cabeçalho próprio obriga o navegador a pedir permissão (CORS) se vier de outro site
        if not self.local() or self.headers.get('X-Painel') != '1':
            return self.responder(403, {'erro': 'não permitido'})
        if self.path == '/api/ajustes':
            return self.ajustar()
        if self.path in ('/api/buscar', '/api/fila', '/api/modelo', '/api/copia', '/api/foco', '/api/comecar', '/api/estimar', '/api/conta', '/api/servidor'):
            try:
                tamanho = int(self.headers.get('Content-Length') or 0)
                corpo = json.loads(self.rfile.read(min(tamanho, 65536)))
                if self.path == '/api/buscar':
                    return self.responder(200, buscar(str(corpo['texto'])[:200]))
                if self.path == '/api/comecar':
                    return self.responder(200, comecar(corpo))
                if self.path == '/api/conta':
                    return self.responder(200, mexer_na_conta(corpo))
                if self.path == '/api/servidor':
                    return self.responder(200, mexer_no_servidor(corpo))
                if self.path == '/api/estimar':
                    return self.responder(200, estimar(corpo))
                if self.path == '/api/copia':
                    if corpo.get('acao') == 'abrir':
                        os.makedirs(COPIAS, mode=0o700, exist_ok=True)
                        sistema.abrir(COPIAS)
                    else:
                        copiar_historico()
                elif self.path == '/api/foco':
                    mexer_no_foco(corpo)
                elif self.path == '/api/modelo':
                    mexer_no_modelo(corpo)
                else:
                    mexer_na_fila(corpo)
                return self.responder(200, {'ok': True})
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.responder(400, {'erro': 'pedido inválido'})
            except Exception as e:
                return self.responder(500, {'erro': '%s: %s' % (type(e).__name__, e)})
        if self.path not in ('/api/dispensar', '/api/abrir', '/api/renomear', '/api/projeto'):
            return self.responder(404, {'erro': 'não encontrado'})
        try:
            corpo = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length') or 0), 4096)))
            sid, ativo = str(corpo['id']), bool(corpo.get('ativo'))
        except (ValueError, KeyError, TypeError):
            return self.responder(400, {'erro': 'pedido inválido'})
        s = next((x for x in sessoes_app() if x['sessionId'] == sid), None)
        if not s:
            return self.responder(404, {'erro': 'sessão não encontrada'})
        if self.path == '/api/abrir':
            # O navegador embutido do Claude não segue links claude://; o macOS segue
            if not sistema.abrir('claude://claude.ai/epitaxy/' + sid):
                return self.responder(500, {'erro': 'o sistema não abriu a sessão'})
            return self.responder(200, {'ok': True})
        if self.path == '/api/projeto':
            nome = ' '.join(str(corpo.get('projeto') or '').split())[:120]
            con = banco()
            try:
                if nome:
                    con.execute('INSERT OR REPLACE INTO escolha VALUES(?,?)', (sid, nome))
                else:
                    con.execute('DELETE FROM escolha WHERE sessao=?', (sid,))
                con.commit()
            finally:
                con.close()
            return self.responder(200, {'ok': True})
        if self.path == '/api/renomear':
            # O apelido vale só no painel: os arquivos do Claude não são alterados
            nome = ' '.join(str(corpo.get('nome') or '').split())[:120]
            con = banco()
            try:
                if nome and nome != s['title']:
                    con.execute('INSERT OR REPLACE INTO apelido VALUES(?,?)', (sid, nome))
                else:
                    con.execute('DELETE FROM apelido WHERE id=?', (sid,))
                con.commit()
            finally:
                con.close()
            return self.responder(200, {'ok': True})
        con = banco()
        try:
            if ativo:
                con.execute('INSERT OR REPLACE INTO dispensada VALUES(?,?)',
                            (sid, s['lastTurnEdgeAt'] or s['lastActivityAt'] or 0))
            else:
                con.execute('DELETE FROM dispensada WHERE id=?', (sid,))
            con.commit()
        finally:
            con.close()
        return self.responder(200, {'ok': True})


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = not sistema.WIN  # lá, essa opção deixaria outro programa ouvir na mesma porta
    request_queue_size = 128  # o padrão (5) recusa conexões quando a página pede as imagens juntas


def acompanha(pai):
    """No Windows, quem liga o painel é o app da barra de tarefas; sem ele, o painel também sai."""
    while sistema.vivo(pai):
        time.sleep(3)
    os._exit(0)


if __name__ == '__main__':
    if os.environ.get('PAINEL_PAI'):
        threading.Thread(target=acompanha, args=(int(os.environ['PAINEL_PAI']),), daemon=True).start()
    os.umask(0o077)  # os bancos só podem ser lidos por você
    os.makedirs(DADOS, mode=0o700, exist_ok=True)
    os.chmod(DADOS, 0o700)
    c = banco()
    if c.execute('PRAGMA user_version').fetchone()[0] < 2:
        # A divisão por projeto precisa reler as conversas; o resto (apelidos, fila, ajustes) fica como está
        for tabela in ('msg', 'visto', 'atividade', 'arquivo'):
            c.execute('DROP TABLE IF EXISTS ' + tabela)
        c.execute('PRAGMA user_version=2')
        c.commit()
    c.executescript(ESQUEMA)
    if 'aberta' not in [x[1] for x in c.execute('PRAGMA table_info(fila)')]:
        c.execute('ALTER TABLE fila ADD COLUMN aberta INTEGER')
        c.commit()
    c.close()
    threading.Thread(target=ciclo, daemon=True).start()
    threading.Thread(target=ciclo_dolar, daemon=True).start()
    threading.Thread(target=ciclo_busca, daemon=True).start()
    threading.Thread(target=ciclo_copia, daemon=True).start()
    threading.Thread(target=ciclo_vigia, daemon=True).start()
    threading.Thread(target=correio.ciclo, args=(lambda: progresso['pronto'],), daemon=True).start()
    threading.Thread(target=correio.escuta, args=(PORTA,), daemon=True).start()
    print('Painel em http://localhost:%d' % PORTA, flush=True)
    Servidor(('127.0.0.1', PORTA), Pedido).serve_forever()
