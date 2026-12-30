"""Envio dos números do painel para a sua cópia no servidor.

O que sai: títulos, projetos, situação, tempos, tokens, custos e percentuais. A cópia guardada lá nunca tem texto
de conversa: todo texto é barrado, a não ser o dos campos listados em TEXTOS.

Com o Mac ligado, o servidor também repassa os pedidos da página (`escuta`). A resposta sai direto do painel
deste Mac, passa pelo servidor e não fica guardada lá. Só valem os caminhos listados em LER e MEXER.
"""
import gzip
import hashlib
import json
import os
import re
import socket
import threading
import time
from http.client import HTTPSConnection
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

TEXTOS = {'id', 'titulo', 'original', 'nome', 'projeto', 'fixo', 'estado', 'motivo', 'mes', 'dia', 'dias', 'inicio', 'fim', 'unidade',
          'modelo', 'esforco', 'primeiro', 'desde', 'pedidos_no_dia', 'entregas_no_dia', 'partes', 'sem_preco', 's', 'quando'}

# Identificador de conversa parece uma chave para o filtro, mas não é segredo e precisa chegar inteiro
CODIGO = re.compile(r'(?:local_)?[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')


def peneira(x, segredo, campo=''):
    """Cópia dos dados em que só passam números e os textos permitidos, com senhas e chaves ocultas."""
    if isinstance(x, dict):
        return {str(k): peneira(v, segredo, str(k)) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [peneira(v, segredo, campo) for v in x]
    if isinstance(x, str):
        if campo not in TEXTOS:
            return ''
        return x if CODIGO.fullmatch(x) else segredo.sub('[oculto]', x)[:200]
    return x


def agora_enxuto(d, segredo):
    """A tela Agora sem nada que venha de dentro das conversas, da fila ou dos arquivos."""
    itens = []
    for i in d['itens']:
        plano = i.get('plano') and {'titulo': '', 'itens': [{'t': 'Etapa %d' % (n + 1), 's': str(p['s'])} for n, p in enumerate(i['plano']['itens'])]}
        limpo = peneira({k: v for k, v in i.items() if k not in ('plano', 'passos', 'agentes', 'choque', 'prs', 'link', 'pede', 'detalhe')}, segredo)
        itens.append({**limpo, 'plano': plano, 'passos': [], 'agentes': [], 'choque': [], 'prs': [], 'pede': '', 'detalhe': ''})
    return {'sis': d.get('sis', 'mac'), 'itens': itens, 'pulso': peneira(d['pulso'], segredo), 'gasto_dias': d['gasto_dias'], 'niveis': d['niveis'], 'limites': d.get('limites'),
            'dolar': d['dolar'], 'cfg': d['cfg'], 'robos': d['robos'], 'avulsas': d['avulsas'], 'fila': [], 'modelos': [], 'foco': None, 'mac': None,
            'copia': {'quantas': 0, 'quando': None}, 'indice': {'feitos': 1, 'total': 1, 'pronto': True, 'erro': None}, 'agora': d['agora']}


LER = {'/api/' + x for x in ('agora', 'item', 'linha', 'semana', 'resumo', 'diario', 'metricas', 'mes', 'conquistas', 'conta')}
MEXER = {'/api/' + x for x in ('ajustes', 'renomear', 'dispensar', 'projeto', 'abrir', 'buscar', 'fila', 'modelo', 'copia', 'foco',
                               'comecar', 'estimar', 'conta')}


def agora_aberto(d, tem):
    """Tela Agora para quem está com a página aberta. Conversa terminada vai sem texto, até você abrir."""
    corte = (time.time() - 3 * 86400) * 1000
    itens = [i if i['estado'] != 'terminou' or i['nao_vista'] and (i['desde'] or 0) > corte
             else {**i, 'pede': '', 'detalhe': '', 'passos': [], 'agentes': []} for i in d['itens']]
    v = hashlib.sha256(json.dumps([itens, {k: x for k, x in d.items() if k not in ('itens', 'agora')}], sort_keys=True).encode()).hexdigest()[:20]
    return {'igual': True, 'agora': d['agora']} if v == tem else {**d, 'itens': itens, 'v': v}


def endereco(texto):
    """Só https, sem caminho. http vale apenas neste Mac, para testes."""
    t = str(texto).strip()
    u = urlparse(t if '://' in t else 'https://' + t)
    if not u.hostname or u.username or u.path not in ('', '/') or u.query or u.fragment:
        raise ValueError('endereço inválido. Use algo como agentes.seudominio.com')
    if u.scheme != 'https' and not (u.scheme == 'http' and u.hostname in ('localhost', '127.0.0.1')):
        raise ValueError('o endereço precisa ser https')
    return '%s://%s' % (u.scheme, u.netloc.lower())


def liga(destino, prazo=None, origem=None, *, cada=5, **_):
    """Abre a conexão por IPv4 e, se não der, por IPv6. Cada caminho tem só `cada` segundos: há rede que anuncia IPv6
    sem saída para a internet, e o Python esperaria o prazo inteiro em cada endereço antes de tentar o seguinte."""
    erro = None
    casas = sorted(socket.getaddrinfo(*destino[:2], type=socket.SOCK_STREAM), key=lambda c: c[0] != socket.AF_INET)
    for familia, tipo, proto, _nome, casa in casas:
        s = None
        try:
            s = socket.socket(familia, tipo, proto)
            s.settimeout(cada)
            if origem:
                s.bind(origem)
            s.connect(casa)
            s.settimeout(prazo if isinstance(prazo, (int, float)) else None)
            return s
        except OSError as e:
            erro = e
            if s:
                s.close()
    raise erro or OSError('endereço não encontrado')


class Ligacao(HTTPSConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = liga


class PorHttps(HTTPSHandler):
    def https_open(self, req):
        return self.do_open(Ligacao, req)


class SemDesvio(HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None  # a chave nunca segue para outro endereço


class Recusado(Exception):
    pass


class Envio:
    def __init__(self, pasta, fonte, nome):
        self.arquivo, self.fonte, self.nome = pasta + '/servidor.json', fonte, nome
        self.trava, self.acorda, self.abre = threading.RLock(), threading.Event(), build_opener(SemDesvio, PorHttps)
        self.estado = {'ultimo': None, 'erro': None, 'recusado': False, 'bytes': 0, 'conversas': 0}
        self.marcas, self.vez = {}, 0
        try:
            with open(self.arquivo, encoding='utf-8') as f:
                self.cfg = json.load(f)
        except (OSError, ValueError):
            self.cfg = {}

    def gravar(self, cfg):
        self.cfg = cfg
        with os.fdopen(os.open(self.arquivo + '.parte', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
            json.dump(cfg, f)
        os.replace(self.arquivo + '.parte', self.arquivo)

    def chamar(self, url, caminho, corpo, chave=None):
        dados = gzip.compress(json.dumps(corpo, ensure_ascii=False).encode(), 6)
        cab = {'Content-Type': 'application/json', 'Content-Encoding': 'gzip', 'X-Painel': '1', 'User-Agent': 'agentes-do-claude'}
        if chave:
            cab['Authorization'] = 'Bearer ' + chave
        try:
            with self.abre.open(Request(url + caminho, dados, cab), timeout=30) as r:
                return json.loads(r.read(2_000_000)), len(dados)
        except HTTPError as e:
            try:
                erro = str(json.loads(e.read(4096))['erro'])[:200]
            except (ValueError, KeyError, TypeError):
                erro = 'o endereço respondeu com o erro %d, e não parece ser o painel' % e.code
            if e.code in (401, 403, 429):
                raise Recusado(erro)
            raise OSError(erro)
        except (URLError, OSError) as e:
            motivo = str(getattr(e, 'reason', e))
            raise OSError('o certificado do endereço não é reconhecido por este Mac' if 'CERTIFICATE' in motivo else 'o servidor não respondeu')
        except ValueError:
            raise OSError('o endereço respondeu, mas não parece ser o painel')

    def conectar(self, url, usuario, senha):
        url = endereco(url)
        r, _ = self.chamar(url, '/envio/conectar', {'usuario': usuario, 'senha': senha, 'nome': self.nome})
        with self.trava:
            self.gravar({'url': url, 'usuario': usuario, 'chave': r['chave'], 'modo': 'remoto', 'desde': int(time.time() * 1000)})
            self.marcas, self.vez = {}, self.vez + 1
            self.estado.update(ultimo=None, erro=None, recusado=False, bytes=0)
        self.acorda.set()

    def desconectar(self, apagar=False):
        """Sem apagar, o servidor continua mostrando os últimos dados. Devolve se o servidor confirmou."""
        with self.trava:
            cfg, avisou = self.cfg, True
            if cfg.get('chave'):
                try:
                    self.chamar(cfg['url'], '/envio/apagar' if apagar else '/envio/desconectar', {}, cfg['chave'])
                except (OSError, Recusado):
                    if apagar:
                        raise OSError('não consegui apagar: o servidor não confirmou. A conexão foi mantida para você tentar de novo')
                    avisou = False
            self.gravar({k: cfg[k] for k in ('url', 'usuario', 'modo') if k in cfg})
            self.vez += 1
            self.estado.update(erro=None, recusado=False)
            return avisou

    def link_da_senha(self):
        cfg = self.cfg
        if not cfg.get('chave'):
            raise ValueError('conecte este Mac antes')
        r, _ = self.chamar(cfg['url'], '/envio/codigo', {}, cfg['chave'])
        if not re.fullmatch(r'[A-Z0-9-]{14}', str(r.get('codigo'))):
            raise OSError('o servidor não mandou o link')
        return cfg['url'] + '/?novo#' + r['codigo']

    def ver(self):
        c = self.cfg
        return {'url': c.get('url', ''), 'usuario': c.get('usuario', ''), 'ligado': bool(c.get('chave')), 'desde': c.get('desde'), 'modo': c.get('modo') or ('remoto' if c.get('chave') else 'local'),
                # O endereço local só leva ao servidor enquanto ele está recebendo; se cair, abre o painel daqui
                'so': bool(c.get('chave')) and not self.estado['recusado'] and time.time() * 1000 - (self.estado['ultimo'] or 0) < 120_000,
                **self.estado}

    def modo(self, valor):
        """local: nada sai deste computador. remoto: o painel abre no servidor."""
        if valor not in ('local', 'remoto'):
            raise ValueError('escolha inválida')
        avisou = self.desconectar() if valor == 'local' else True
        with self.trava:
            self.gravar({**self.cfg, 'modo': valor})
        return avisou

    def executar(self, cfg, p, porta):
        try:
            caminho, corpo = str(p['caminho']), p.get('corpo')
            rota = caminho.split('?')[0]
            if rota not in (LER if corpo is None else MEXER):
                codigo, saida = 404, {'erro': 'só dá para fazer isso no Mac'}
            else:
                tem = caminho.partition('?v=')[2] if rota == '/api/agora' else None
                r = Request('http://127.0.0.1:%d%s' % (porta, rota if tem is not None else caminho),
                            None if corpo is None else json.dumps(corpo).encode(), {'X-Painel': '1'})
                try:
                    with build_opener(ProxyHandler({})).open(r, timeout=25) as x:
                        codigo, saida = x.status, json.loads(x.read())
                except HTTPError as e:
                    codigo, saida = e.code, json.loads(e.read())
                if tem is not None and codigo == 200:
                    saida = agora_aberto(saida, tem)
        except Exception:
            codigo, saida = 500, {'erro': 'o Mac não conseguiu responder'}
        try:
            self.chamar(cfg['url'], '/envio/resposta', {'id': p.get('id'), 'codigo': codigo, 'dados': saida}, cfg['chave'])
        except (OSError, Recusado):
            pass  # quem pediu recebe o aviso de demora do próprio servidor

    def escuta(self, porta):
        """Fica à espera dos pedidos da página do servidor. É o Mac que liga para lá: nenhuma porta é aberta aqui."""
        falhas = 0
        while True:
            cfg = self.cfg
            if not cfg.get('chave') or self.estado['recusado']:
                time.sleep(1)
                continue
            try:
                r, _ = self.chamar(cfg['url'], '/envio/espera', {}, cfg['chave'])
                falhas = 0
                for p in r.get('pedidos', []):
                    threading.Thread(target=self.executar, args=(cfg, p, porta), daemon=True).start()
            except Exception:  # chave recusada aparece no envio normal, que também usa a chave
                falhas = min(falhas + 1, 5)
                time.sleep(2 ** falhas)

    def mandar(self, partes, agora_ms=None):
        """Manda só o que mudou. Se o servidor perdeu alguma parte, manda tudo na próxima volta."""
        novas, marcas = {}, {}
        for k, v in partes.items():
            base = {a: b for a, b in v.items() if a != 'agora'} if k in ('/api/agora', '/api/linha') else v
            m = hashlib.sha256(json.dumps(base, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            if self.marcas.get(k) != m:
                novas[k], marcas[k] = v, m
        with self.trava:
            cfg, vez = self.cfg, self.vez
            if not cfg.get('chave'):
                return
            r, n = self.chamar(cfg['url'], '/envio', {'partes': novas}, cfg['chave'])
            if vez != self.vez:
                return
            self.marcas.update(marcas)
            if r.get('partes', 0) < len(self.marcas):
                self.marcas = {}
            self.estado.update(ultimo=int(time.time() * 1000), erro=None, bytes=self.estado['bytes'] + n)

    def ciclo(self, pronto):
        falhas, vez, horas = 0, None, {}
        while True:
            self.acorda.wait(10 if not falhas else min(300, 10 * 2 ** falhas))
            self.acorda.clear()
            if not self.cfg.get('chave') or not pronto() or self.estado['recusado']:
                continue
            if vez != self.vez or not self.marcas:
                vez, horas = self.vez, {}
            try:
                for partes in self.fonte(horas):
                    if vez != self.vez:
                        break
                    if '/api/agora' in partes:
                        self.estado['conversas'] = len(partes['/api/agora']['itens'])
                    self.mandar(partes)
                falhas = 0
            except Recusado as e:
                self.estado.update(erro=str(e), recusado=True)
            except Exception as e:
                falhas = min(falhas + 1, 5)
                self.estado['erro'] = str(e) if isinstance(e, OSError) else type(e).__name__
