"""Sobe o painel numa casa inventada e confere o que ele mostra. Roda no Mac e no Windows, sem tocar em dados de verdade."""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIN = os.name == 'nt'
PORTA = 4793
casa = tempfile.mkdtemp(prefix='painel-teste-')
feitas = 0


def confere(nome, veio, esperado):
    global feitas
    assert veio == esperado, '%s: veio %r, esperava %r' % (nome, veio, esperado)
    feitas += 1


def grava(caminho, linhas):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, 'w', encoding='utf-8', newline='\n') as f:
        f.write(linhas)


def pede(caminho, corpo=None, **cab):
    r = urllib.request.Request('http://127.0.0.1:%d%s' % (PORTA, caminho), json.dumps(corpo).encode() if corpo is not None else None,
                               {**({'X-Painel': '1'} if corpo is not None else {}), **cab})
    try:
        with urllib.request.urlopen(r, timeout=20) as x:
            return x.status, x.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


mae = casa + (r'\Desenv\Pessoal' if WIN else '/Desenv/Pessoal')
sep = '\\' if WIN else '/'
for p in ('Alfa', 'Ação Beta'):
    os.makedirs(os.path.join(mae, p))
app = (casa + '/AppData/Roaming/Claude' if WIN else casa + '/Library/Application Support/Claude') + '/claude-code-sessions/a/b/'
agora = int(time.time() * 1000)
quando = lambda s: dt.datetime.fromtimestamp(agora / 1000 - s, dt.timezone.utc).isoformat().replace('+00:00', 'Z')
linha = lambda o: json.dumps(o, ensure_ascii=False, separators=(',', ':')) + '\n'


def sessao(n, cwd, titulo, primeira, ferramenta=None):
    cli = '00000000-0000-4000-8000-00000000000%d' % n
    conteudo = [{'type': 'text', 'text': 'Olá, já começo.'}] + ([{'type': 'tool_use', 'id': 't%d' % n, 'name': 'Edit', 'input': {'file_path': ferramenta}}] if ferramenta else [])
    texto = linha({'cwd': cwd, 'type': 'user', 'timestamp': quando(90 + n), 'message': {'role': 'user', 'content': primeira}, 'uuid': 'u%d' % n})
    texto += linha({'cwd': cwd, 'message': {'id': 'm%d' % n, 'model': 'claude-opus-5-6', 'role': 'assistant', 'content': conteudo, 'stop_reason': 'tool_use',
                    'usage': {'input_tokens': 1000, 'output_tokens': 2000, 'cache_read_input_tokens': 0, 'cache_creation_input_tokens': 0}},
                    'type': 'assistant', 'timestamp': quando(60 + n), 'uuid': 'a%d' % n})
    grava(casa + '/.claude/projects/pasta-%d/%s.jsonl' % (n, cli), texto)
    grava(app + 'local_%d.json' % n, json.dumps({'sessionId': 'local_%d' % n, 'cliSessionId': cli, 'cwd': cwd, 'originCwd': cwd, 'title': titulo,
          'model': 'claude-opus-5-6', 'effort': 'medium', 'isArchived': False, 'createdAt': agora - 100000, 'lastActivityAt': agora - 5000}, ensure_ascii=False))
    return cli


a = sessao(1, mae + sep + 'Ação Beta', 'Tarefa com acento', 'faça isso')
b = sessao(2, mae, 'Na pasta-mãe', 'mexa no Alfa', mae + sep + 'Alfa' + sep + 'main.py')
c = sessao(3, mae + sep + 'Alfa', 'Local session (from a project)',
           '<relay from="coordinator" session="x" reason="spawn">\n<note>\nEm %s, rode os testes. Só isso.\n</note></relay>' % (mae + sep + 'Alfa'))
morto = subprocess.Popen([sys.executable, '-c', 'pass'])
morto.wait()
for n, cli, pid in ((1, a, os.getpid()), (3, c, morto.pid)):
    grava(casa + '/.claude/sessions/%d.json' % (100 + n), json.dumps({'pid': pid, 'sessionId': cli, 'hostSessionId': 'local_%d' % n, 'status': 'busy', 'cwd': mae}))

amb = {**os.environ, 'HOME': casa, 'USERPROFILE': casa, 'APPDATA': casa + '/AppData/Roaming', 'LOCALAPPDATA': casa + '/AppData/Local',
       'PORT': str(PORTA), 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUTF8': '1'}
amb.pop('PAINEL_DADOS', None)
registro = open(casa + '/saida.log', 'w+', encoding='utf-8')
pai = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(600)'])
painel = subprocess.Popen([sys.executable, AQUI + '/servidor.py'], env={**amb, 'PAINEL_PAI': str(pai.pid)}, stdout=registro, stderr=registro)
try:
    d = None
    for _ in range(80):
        time.sleep(.5)
        assert painel.poll() is None, 'o painel fechou sozinho'
        try:
            d = json.loads(pede('/api/agora')[1])
            if d['indice']['pronto'] and len(d['itens']) == 3:
                break
        except OSError:
            pass
    it = {i['id']: i for i in d['itens']}
    confere('conversas', sorted(it), ['local_1', 'local_2', 'local_3'])
    confere('projeto com acento', it['local_1']['projeto'], 'Ação Beta')
    confere('processo vivo', it['local_1']['estado'], 'trabalhando')
    confere('processo morto', it['local_3']['estado'] != 'trabalhando', True)
    confere('projeto pela pasta em que mexeu', it['local_2']['projeto'], 'Alfa')
    confere('título do coordenador', (it['local_3']['titulo'], it['local_3']['coord']), ('Em Alfa, rode os testes.', True))
    confere('custo lido', it['local_1']['custo'] > 0, True)
    confere('sem erro', d['indice']['erro'], None)
    confere('sistema', d['sis'], 'win' if WIN else 'mac')
    tela = pede('/?local')[1].decode()
    confere('página', ('const SALVO=' in tela, 'deste Mac' in tela), (True, not WIN))
    confere('imagem', pede('/img/4-corpo.webp')[0], 200)
    confere('fila', pede('/api/fila', {'acao': 'nova', 'projeto': 'Alfa', 'texto': 'testar o ônibus'})[0], 200)
    confere('fila lida', [f['texto'] for f in json.loads(pede('/api/agora')[1])['fila']], ['testar o ônibus'])
    confere('outro site', pede('/api/agora', Host='exemplo.com')[0], 403)
    confere('sem o cabeçalho', pede('/api/fila', {'acao': 'nova'}, **{'X-Painel': ''})[0], 403)
    for rota in ('/api/linha', '/api/metricas?dias=7', '/api/conquistas', '/api/avisos?permissao=ok', '/api/conta', '/api/diario?projeto=Alfa',
                 '/api/semana', '/api/resumo', '/api/mes', '/api/mes.pdf', '/api/mes.csv'):
        confere(rota, pede(rota)[0], 200)
    confere('cópia', pede('/api/copia', {'acao': 'agora'})[0], 200)
    # pronta para revisar: só espera você quando há um pedido; aberta, sai da lista das não vistas
    ficha = app + 'local_2.json'
    with open(ficha, encoding='utf-8') as f:
        s = json.load(f)
    for nome, pedido, aberta, espera in (('sem pedido', '', 60_000, ('terminou', None, True)), ('sem pedido e aberta', '', 0, ('terminou', None, False)),
                                         ('com pedido', 'posso publicar?', 0, ('esperando', 'Para revisar', False))):
        s.update(lastTurnEdgeAt=agora - 5000, lastFocusedAt=agora - 4000 - aberta,
                 postTurnSummary={'status_category': 'review_ready', 'needs_action': pedido, 'status_detail': 'pronto'})
        grava(ficha, json.dumps(s, ensure_ascii=False))
        i = next(x for x in json.loads(pede('/api/agora')[1])['itens'] if x['id'] == 'local_2')
        confere('revisar ' + nome, (i['estado'], i['motivo'], i['nao_vista']), espera)
    # a conversa parou e o Claude disse que o trabalho continua: ou há um comando rodando, ou ela parou no meio
    fundo = subprocess.Popen(['cmd.exe', '/c', 'ping -n 60 127.0.0.1 >nul'] if WIN else
                             ['/bin/sh', '-c', ': /shell-snapshots/snapshot-x; sleep 60; :'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    dono = casa + '/.claude/sessions/102.json'
    grava(dono, json.dumps({'pid': os.getpid(), 'sessionId': b, 'hostSessionId': 'local_2', 'status': 'idle', 'cwd': mae}))
    for nome, idade, agendada, espera in (('com comando rodando', 5000, None, ('trabalhando', 'Em segundo plano')), ('sem comando', 5000, None, ('esperando', 'Parou no meio')),
                                          ('de quatro dias atrás', 4 * 86_400_000, None, ('terminou', None)), ('agendada', 5000, 'x', ('terminou', None))):
        s.update(lastTurnEdgeAt=agora - idade, scheduledTaskId=agendada, postTurnSummary={
            'status_category': 'review_ready', 'needs_action': '', 'status_detail': 'faltam os testes', 'goes_on': True})
        grava(ficha, json.dumps(s, ensure_ascii=False))
        i = next(x for x in json.loads(pede('/api/agora')[1])['itens'] if x['id'] == 'local_2')
        confere('continua, ' + nome, (i['estado'], i['motivo']), espera)
        if fundo.poll() is None:
            fundo.kill()
            fundo.wait()
            os.remove(dono)
    # quem ligou o painel fechou: ele também sai
    pai.kill()
    pai.wait()
    painel.wait(timeout=15)
    confere('sai junto com o app', painel.returncode, 0)
    registro.seek(0)
    erros = [x for x in registro.read().splitlines() if 'Traceback' in x or 'Error' in x and 'dólar' not in x]
    confere('registro limpo', erros, [])
    print('%d conferências certas em %s' % (feitas, sys.platform))
except BaseException:
    registro.seek(0)
    print(registro.read()[-3000:])
    raise
finally:
    for p in (painel, pai):
        if p.poll() is None:
            p.kill()
            p.wait()
    registro.close()
    shutil.rmtree(casa, ignore_errors=True)
