#!/usr/bin/env python3
"""Cópia do painel para o servidor. Só biblioteca padrão; fica atrás do Caddy, que cuida do HTTPS.

Guarda as respostas prontas que o Mac manda (sem texto de conversa) e mostra a mesma página. Com o Mac ligado,
repassa a ele cada pedido da página; a resposta passa pela memória e não é guardada.

  python3 nuvem.py          liga o servidor
  python3 nuvem.py codigo   gera o link de 30 minutos que cria o primeiro usuário e a senha

PAINEL_DADOS: pasta dos dados. PORT: porta (4778). PAINEL_ESCUTA: endereço (127.0.0.1).
"""
import gzip
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import zlib
from collections import defaultdict
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlencode, urlparse

import relatorio
import sistema
from envio import LER, MEXER

AQUI = os.path.dirname(os.path.abspath(__file__))
DADOS = os.environ.get('PAINEL_DADOS', os.path.expanduser('~/.local/share/agentes-do-claude'))
PORTA = int(os.environ.get('PORT') or 4778)
ESCUTA = os.environ.get('PAINEL_ESCUTA', '127.0.0.1')
BISCOITO = '__Host-painel'
DIAS_ENTRADA, VOLTAS, MAXIMO = 30, 600_000, 24_000_000
SEUS = ('cfg', 'meta', 'vista', 'lembrete', 'medalhas')  # ajustes que podem ser diferentes no servidor
trava = threading.Lock()
contas_em_curso = threading.Semaphore(2)  # conferir senha é caro de propósito


def banco():
    con = sqlite3.connect(DADOS + '/nuvem.sqlite', timeout=30)
    con.execute('PRAGMA secure_delete=ON')  # apagar é apagar
    return con


def preparar():
    os.umask(0o077)
    os.makedirs(DADOS, mode=0o700, exist_ok=True)
    con = banco()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS parte(chave TEXT PRIMARY KEY, dados BLOB, ts INTEGER);
    CREATE TABLE IF NOT EXISTS guarda(chave TEXT PRIMARY KEY, valor TEXT);
    CREATE TABLE IF NOT EXISTS entrada(marca TEXT PRIMARY KEY, criada INTEGER, vista INTEGER);
    """)
    con.commit()
    con.close()


def le(con, chave):
    x = con.execute('SELECT valor FROM guarda WHERE chave=?', (chave,)).fetchone()
    return json.loads(x[0]) if x else None


def poe(con, chave, valor):
    if valor is None:
        con.execute('DELETE FROM guarda WHERE chave=?', (chave,))
    else:
        con.execute('INSERT OR REPLACE INTO guarda VALUES(?,?)', (chave, json.dumps(valor, ensure_ascii=False)))


def com_banco(f):
    with trava:
        con = banco()
        try:
            r = f(con)
            con.commit()
            return r
        finally:
            con.close()


marca = lambda t: hashlib.sha256(t.encode()).hexdigest()


def embaralha(senha, sal):
    with contas_em_curso:
        return hashlib.pbkdf2_hmac('sha256', senha.encode(), bytes.fromhex(sal), VOLTAS).hex()


def confere(usuario, senha):
    dono = com_banco(lambda c: le(c, 'dono')) or {}
    # Faz a conta mesmo com o usuário errado, para o tempo de resposta não contar quem existe
    certo = hmac.compare_digest(embaralha(senha, dono.get('sal') or '00' * 16), dono.get('senha') or '0' * 64)
    return bool(dono) and hmac.compare_digest(usuario.strip().lower().encode(), dono['usuario'].lower().encode()) and certo


class Porteiro:
    """Cinco erros em 15 minutos fecham a porta para aquele endereço até o prazo passar."""

    def __init__(self, limite=5, prazo=900):
        self.limite, self.prazo, self.erros, self.trava = limite, prazo, defaultdict(list), threading.Lock()

    def espera(self, quem, agora=None):
        agora = agora or time.time()
        with self.trava:
            v = self.erros[quem] = [t for t in self.erros.get(quem, []) if t > agora - self.prazo]
            if not v:
                del self.erros[quem]
            return int(v[0] + self.prazo - agora) + 1 if len(v) >= self.limite else 0

    def errou(self, quem, agora=None):
        with self.trava:
            self.erros[quem].append(agora or time.time())
            if len(self.erros) > 5000:
                del self.erros[next(iter(self.erros))]

    def acertou(self, quem):
        with self.trava:
            self.erros.pop(quem, None)


porteiro, geral = Porteiro(), Porteiro(100)  # o geral segura quem troca de endereço a cada tentativa


class Ponte:
    """Pedidos da página esperando o Mac. Tudo em memória: nada daqui vai para o disco."""

    def __init__(self):
        self.vez, self.fila, self.abertos, self.escutas, self.vista = threading.Condition(), [], {}, 0, 0.0

    def viva(self):
        return self.escutas > 0 or time.time() - self.vista < 8

    def pedir(self, caminho, corpo=None, prazo=20):
        """(código, dados), None se o Mac está fora, ou False se ele não respondeu a tempo."""
        with self.vez:
            if not self.viva() or len(self.abertos) > 60:
                return None
            i = secrets.token_hex(8)
            self.abertos[i] = None
            self.fila.append({'id': i, 'caminho': caminho, 'corpo': corpo})
            self.vez.notify_all()
            self.vez.wait_for(lambda: self.abertos[i] is not None, prazo)
            pegou = all(p['id'] != i for p in self.fila)
            self.fila = [p for p in self.fila if p['id'] != i]  # ninguém executa depois que você desistiu
            return self.abertos.pop(i) or (False if pegou else None)

    def esperar(self, prazo=20):
        with self.vez:
            self.escutas += 1
            try:
                self.vez.wait_for(lambda: self.fila, prazo)
                lote, self.fila = self.fila[:8], self.fila[8:]
                return lote
            finally:
                self.escutas -= 1
                self.vista = time.time()

    def entregar(self, i, codigo, dados):
        with self.vez:
            if i in self.abertos:
                self.abertos[i] = (codigo, dados)
                self.vez.notify_all()

    def cortar(self):
        with self.vez:
            self.vista = 0.0


ponte = Ponte()


class Falha(Exception):
    def __init__(self, codigo, texto):
        super().__init__(texto)
        self.codigo = codigo


def edicao():
    return '-'.join(str(os.stat(AQUI + '/' + n).st_mtime_ns) for n in ('index.html', 'novidades.json'))


def pega_parte(chave):
    x = com_banco(lambda c: c.execute('SELECT dados, ts FROM parte WHERE chave=?', (chave,)).fetchone())
    return (json.loads(gzip.decompress(x[0])), x[1]) if x else (None, None)


def seus(con):
    return {k: v for k, v in ((k, le(con, 'ajuste:' + k)) for k in SEUS) if v is not None}


def pagina():
    salvos = {**(pega_parte('ajustes')[0] or {}), **com_banco(seus)}
    with open(AQUI + '/index.html', encoding='utf-8') as f:
        html = f.read()
    with open(AQUI + '/novidades.json', encoding='utf-8') as f:
        novidades = json.load(f)
    for m, valor in (('/*AJUSTES*/{}', salvos), ('/*NOVIDADES*/[]', novidades), ("/*EDICAO*/''", edicao()), ('/*REMOTO*/false', True),
                     ('/*APPS*/[]', [k for k, v in sistema.BAIXAR.items() if os.path.exists(AQUI + '/baixar/' + v[0])])):
        html = html.replace(m, json.dumps(valor, ensure_ascii=False).replace('<', '\\u003c'), 1)
    if (pega_parte('/api/agora')[0] or {}).get('sis') == 'win':
        html = sistema.textos(html)
    return html.encode()


def canonica(caminho, q):
    return caminho + ('?' + urlencode(sorted(q.items())) if q else '')


class Pedido(BaseHTTPRequestHandler):
    timeout = 40
    server_version, sys_version = 'painel', ''

    def log_message(self, *a):
        pass

    def responder(self, codigo, corpo, tipo='application/json; charset=utf-8', baixar=None, biscoito=None):
        if not isinstance(corpo, bytes):
            corpo = json.dumps(corpo, ensure_ascii=False).encode()
        comprime = len(corpo) > 1400 and tipo not in ('image/webp', 'application/zip', 'application/octet-stream') and 'gzip' in (self.headers.get('Accept-Encoding') or '')
        if comprime:
            corpo = gzip.compress(corpo, 4)
        self.send_response(codigo)
        cab = {'Content-Type': tipo, 'Content-Length': str(len(corpo)), 'Cache-Control': 'max-age=86400' if tipo == 'image/webp' else 'no-store',
               'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'no-referrer', 'X-Robots-Tag': 'noindex, nofollow',
               'Content-Security-Policy': "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                                          "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}
        if comprime:
            cab['Content-Encoding'] = 'gzip'
        if baixar:
            cab['Content-Disposition'] = 'attachment; filename="%s"' % baixar
        if biscoito is not None:
            cab['Set-Cookie'] = '%s=%s; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=%d' % (BISCOITO, biscoito, DIAS_ENTRADA * 86400 if biscoito else 0)
        for k, v in cab.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def quem(self):
        """Endereço de quem pede. Só acredita no cabeçalho do proxy quando o pedido vem de um endereço interno."""
        ip = self.client_address[0]
        proxy = (self.headers.get('X-Forwarded-For') or '').split(',')[-1].strip()
        try:
            if proxy and ipaddress.ip_address(ip).is_private:
                x = ipaddress.ip_address(proxy)
                return str(ipaddress.ip_network('%s/64' % x, False)) if x.version == 6 else str(x)
        except ValueError:
            pass
        return ip

    def entrada(self):
        try:
            b = SimpleCookie(self.headers.get('Cookie') or '').get(BISCOITO)
        except CookieError:
            return None
        if not b or not b.value:
            return None
        m, agora = marca(b.value), int(time.time())

        def f(c):
            x = c.execute('SELECT vista FROM entrada WHERE marca=? AND criada > ?', (m, agora - DIAS_ENTRADA * 86400)).fetchone()
            if x and agora - x[0] > 3600:
                c.execute('UPDATE entrada SET vista=? WHERE marca=?', (agora, m))
            return m if x else None
        return com_banco(f)

    def corpo(self, maximo):
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            raise Falha(400, 'pedido inválido')
        if not 0 <= n <= maximo:
            self.close_connection = True
            raise Falha(413, 'grande demais')
        dados = self.rfile.read(n)
        try:
            if self.headers.get('Content-Encoding') == 'gzip':
                d = zlib.decompressobj(31)
                dados = d.decompress(dados, maximo * 4)
                if d.unconsumed_tail:
                    raise Falha(413, 'grande demais')
            x = json.loads(dados)
        except (ValueError, zlib.error):
            raise Falha(400, 'pedido inválido')
        if not isinstance(x, dict):
            raise Falha(400, 'pedido inválido')
        return x

    def senha_ou_falha(self, c):
        quem = self.quem()
        falta = porteiro.espera(quem) or geral.espera('todos')
        if falta:
            raise Falha(429, 'muitas tentativas. Tente de novo em %d min' % (falta // 60 + 1))
        if not confere(str(c.get('usuario') or '')[:80], str(c.get('senha') or '')[:200]):
            porteiro.errou(quem)
            geral.errou('todos')
            raise Falha(401, 'usuário ou senha não conferem')
        porteiro.acertou(quem)

    def abrir_entrada(self):
        t, agora = secrets.token_urlsafe(32), int(time.time())

        def f(c):
            c.execute('DELETE FROM entrada WHERE criada < ?', (agora - DIAS_ENTRADA * 86400,))
            c.execute('INSERT INTO entrada VALUES(?,?,?)', (marca(t), agora, agora))
        com_banco(f)
        self.responder(200, {'ok': True}, biscoito=t)

    # ---------------------------------------------------------------- páginas e dados

    def do_GET(self):
        try:
            self.ver()
        except Falha as e:
            self.responder(e.codigo, {'erro': str(e)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as e:
            print('%s: %s' % (type(e).__name__, e), flush=True)
            self.responder(500, {'erro': 'o servidor não conseguiu responder'})

    def ver(self):
        u = urlparse(self.path)
        q = dict(parse_qsl(u.query, keep_blank_values=True))
        if u.path == '/saude':
            return self.responder(200, {'ok': True})
        if re.fullmatch(r'/img/\d-(corpo|bd|be|ba)\.webp', u.path):
            with open(AQUI + u.path, 'rb') as f:
                return self.responder(200, f.read(), 'image/webp')
        dentro = self.entrada()
        if u.path == '/':
            if dentro and 'novo' not in q:
                return self.responder(200, pagina(), 'text/html; charset=utf-8')
            falta_dono = not com_banco(lambda c: le(c, 'dono') or None)
            with open(AQUI + '/entrar.html', encoding='utf-8') as f:
                return self.responder(200, f.read().replace('/*CRIAR*/false', 'true' if falta_dono else 'false', 1).encode(), 'text/html; charset=utf-8')
        if not dentro:
            raise Falha(401, 'entre de novo')
        if u.path[:8] == '/baixar/' and u.path[8:] in sistema.BAIXAR:
            arq, tipo, nome = sistema.BAIXAR[u.path[8:]]
            try:
                with open(AQUI + '/baixar/' + arq, 'rb') as f:
                    return self.responder(200, f.read(), tipo, nome)
            except OSError:
                raise Falha(404, 'o app não foi copiado para este servidor')
        if u.path in LER:
            r = ponte.pedir(self.path, prazo=12)
            if r and r[0] < 500:
                if u.path == '/api/agora' and r[0] == 200:
                    return self.responder(200, {**r[1], 'edicao': edicao(), 'recebido': int(time.time() * 1000), 'vivo': True})
                return self.responder(*r)
            if u.path in ('/api/item', '/api/conta'):
                raise Falha(503, 'o Mac está desligado ou sem internet')
        if u.path == '/api/agora':
            d, ts = pega_parte('/api/agora')
            if d is None:
                raise Falha(503, 'ainda não chegou nada do Mac')
            cfg = com_banco(lambda c: le(c, 'ajuste:cfg'))
            return self.responder(200, {**d, 'cfg': json.loads(cfg) if cfg else d['cfg'], 'edicao': edicao(), 'recebido': ts})
        if u.path in ('/api/mes.pdf', '/api/mes.csv'):
            taxa = q.get('taxa', '1')
            if not re.fullmatch(r'\d{1,3}(\.\d{1,8})?', taxa) or not float(taxa) or not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])', q.get('mes', '')):
                raise Falha(400, 'mês inválido')
            d, _ = pega_parte('/api/mes?mes=' + q['mes'])
            if not d:
                raise Falha(404, 'este mês ainda não chegou do Mac')
            simbolo, nome = 'R$' if 'taxa' in q else 'US$', 'agentes-do-claude-' + q['mes']
            if u.path.endswith('pdf'):
                return self.responder(200, relatorio.pdf(d, simbolo, float(taxa)), 'application/pdf', nome + '.pdf')
            return self.responder(200, relatorio.csv(d, simbolo, float(taxa)), 'text/csv; charset=utf-8', nome + '.csv')
        d, _ = pega_parte(canonica(u.path, q)) if u.path.startswith('/api/') else (None, None)
        if d is None:
            if u.path == '/api/diario':  # página antiga que o Mac não mandou: encerra a lista
                base, _ = pega_parte(canonica(u.path, {'projeto': q.get('projeto', ''), 'antes': ''}))
                if base:
                    return self.responder(200, {**base, 'dias': [], 'mais': False})
            if u.path == '/api/resumo':
                return self.responder(200, {'dias': [q.get('dia', '')], 'resumo': None})
            raise Falha(404, 'estes dados ainda não chegaram do Mac')
        return self.responder(200, d)

    # ---------------------------------------------------------------- entrada, ajustes e envio do Mac

    def do_POST(self):
        try:
            if self.headers.get('X-Painel') != '1':
                self.close_connection = True
                raise Falha(403, 'não permitido')
            self.receber()
        except Falha as e:
            self.responder(e.codigo, {'erro': str(e)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as e:
            print('%s: %s' % (type(e).__name__, e), flush=True)
            self.responder(500, {'erro': 'o servidor não conseguiu concluir'})

    def receber(self):
        if self.path == '/entrar':
            self.senha_ou_falha(self.corpo(4096))
            return self.abrir_entrada()
        if self.path == '/criar':
            return self.criar(self.corpo(4096))
        if self.path == '/envio/conectar':
            c = self.corpo(4096)
            self.senha_ou_falha(c)
            chave = secrets.token_urlsafe(32)
            com_banco(lambda b: poe(b, 'mac', {'marca': marca(chave), 'nome': str(c.get('nome') or 'Mac')[:80], 'desde': int(time.time() * 1000)}))
            return self.responder(200, {'chave': chave})
        if self.path.startswith('/envio'):
            return self.do_mac()
        dentro = self.entrada()
        if not dentro:
            self.close_connection = True
            raise Falha(401, 'entre de novo')
        c = self.corpo(65536)
        if self.path == '/sair':
            if c.get('todos'):
                com_banco(lambda b: b.execute('DELETE FROM entrada'))
            else:
                com_banco(lambda b: b.execute('DELETE FROM entrada WHERE marca=?', (dentro,)))
            return self.responder(200, {'ok': True}, biscoito='')
        if self.path == '/senha':
            return self.trocar_senha(c, dentro)
        if self.path == '/api/ajustes':
            if not isinstance(c.get('chave'), str) or not isinstance(c.get('valor'), str):
                raise Falha(400, 'ajuste inválido')
            if c['chave'] == 'cfg':
                try:
                    if not isinstance(json.loads(c['valor']), dict):
                        raise ValueError
                except ValueError:
                    raise Falha(400, 'ajuste inválido')
            r = ponte.pedir(self.path, c)
            if r and r[0] == 200:  # quem manda é o Mac; aqui fica só a cópia, para a página abrir certa
                salvos = {**(pega_parte('ajustes')[0] or {}), c['chave']: c['valor']}

                def f(b):
                    poe(b, 'ajuste:' + c['chave'], None)
                    b.execute('INSERT OR REPLACE INTO parte VALUES(?,?,?)', ('ajustes', gzip.compress(json.dumps(salvos).encode()), int(time.time() * 1000)))
                com_banco(f)
            elif c['chave'] in SEUS:
                com_banco(lambda b: poe(b, 'ajuste:' + c['chave'], c['valor']))
            else:
                raise Falha(503, 'o Mac está desligado ou sem internet')
            return self.responder(200, {'ok': True})
        if self.path not in MEXER:
            raise Falha(404, 'só dá para fazer isso no Mac')
        r = ponte.pedir(self.path, c)
        if r is None:
            raise Falha(503, 'o Mac está desligado ou sem internet. Tente de novo quando ele voltar')
        if r is False:
            raise Falha(504, 'o Mac demorou a responder. Confira se funcionou antes de repetir')
        return self.responder(*r)

    def trocar_senha(self, c, dentro):
        nova, dono = str(c.get('nova') or ''), com_banco(lambda b: le(b, 'dono')) or {}
        if not 10 <= len(nova) <= 200:
            raise Falha(400, 'escolha uma senha com 10 letras ou mais')
        try:
            self.senha_ou_falha({'usuario': dono.get('usuario'), 'senha': c.get('atual')})
        except Falha as e:
            raise Falha(400, 'a senha atual não confere') if e.codigo == 401 else e  # 401 aqui faria a página achar que você saiu
        sal = secrets.token_hex(16)
        feito = embaralha(nova, sal)

        def f(b):
            if (le(b, 'dono') or {}).get('senha') != dono['senha']:
                raise Falha(409, 'a senha mudou em outro lugar. Entre de novo')
            poe(b, 'dono', {**dono, 'sal': sal, 'senha': feito})
            poe(b, 'codigo', None)
            b.execute('DELETE FROM entrada WHERE marca<>?', (dentro,))
        com_banco(f)
        self.responder(200, {'ok': True})

    def criar(self, c):
        falta = porteiro.espera(self.quem()) or geral.espera('todos')
        if falta:
            raise Falha(429, 'muitas tentativas. Tente de novo em %d min' % (falta // 60 + 1))
        usuario, senha = ' '.join(str(c.get('usuario') or '').split())[:80], str(c.get('senha') or '')
        codigo = re.sub(r'[^A-Z0-9]', '', str(c.get('codigo') or '').upper())
        if not usuario or not 10 <= len(senha) <= 200:
            raise Falha(400, 'escolha um usuário e uma senha com 10 letras ou mais')
        sal = secrets.token_hex(16)
        feito = embaralha(senha, sal)

        def f(b):
            x = le(b, 'codigo')
            if not x or x['ate'] < time.time() or not hmac.compare_digest(x['marca'], marca(codigo)):
                return False
            poe(b, 'dono', {'usuario': usuario, 'sal': sal, 'senha': feito})
            poe(b, 'codigo', None)
            if not x.get('mac'):
                poe(b, 'mac', None)  # link feito no servidor: o Mac também entra de novo
            b.execute('DELETE FROM entrada')
            return True
        if not com_banco(f):
            porteiro.errou(self.quem())
            geral.errou('todos')
            raise Falha(401, 'este link já foi usado ou venceu. Peça outro')
        self.abrir_entrada()

    def do_mac(self):
        chave = (self.headers.get('Authorization') or '')[7:]
        mac = com_banco(lambda b: le(b, 'mac'))
        if not mac or not hmac.compare_digest(mac['marca'], marca(chave)):
            self.close_connection = True
            raise Falha(401, 'o servidor não reconhece mais este Mac. Conecte de novo')
        c, agora = self.corpo(MAXIMO), int(time.time() * 1000)

        def ainda(b):
            x = le(b, 'mac')
            if not x or x['marca'] != mac['marca']:
                raise Falha(401, 'o servidor não reconhece mais este Mac. Conecte de novo')

        if self.path == '/envio/espera':
            lote = ponte.esperar()
            com_banco(ainda)
            return self.responder(200, {'pedidos': lote})
        if self.path == '/envio/resposta':
            if not isinstance(c.get('id'), str) or not isinstance(c.get('codigo'), int) or not 200 <= c['codigo'] <= 599 or not isinstance(c.get('dados'), dict):
                raise Falha(400, 'resposta inválida')
            ponte.entregar(c['id'], c['codigo'], c['dados'])
            return self.responder(200, {'ok': True})
        if self.path == '/envio':
            partes = c.get('partes')
            if not isinstance(partes, dict) or len(partes) > 500 or any(len(k) > 600 or not isinstance(v, dict) for k, v in partes.items()):
                raise Falha(400, 'envio inválido')
            prontas = [(k, gzip.compress(json.dumps(v, ensure_ascii=False).encode(), 5), agora) for k, v in partes.items()]

            def f(b):
                ainda(b)
                b.executemany('INSERT OR REPLACE INTO parte VALUES(?,?,?)', prontas)
                b.execute("UPDATE parte SET ts=? WHERE chave='/api/agora'", (agora,))  # mesmo sem novidade, o Mac deu sinal
                return b.execute('SELECT COUNT(*) FROM parte').fetchone()[0]
            return self.responder(200, {'partes': com_banco(f)})
        if self.path == '/envio/codigo':  # quem já manda os dados pode trocar a senha esquecida
            return self.responder(200, {'codigo': novo_codigo(True)})
        if self.path in ('/envio/desconectar', '/envio/apagar'):
            def g(b):
                ainda(b)
                poe(b, 'mac', None)
                if self.path == '/envio/apagar':
                    b.execute('DELETE FROM parte')
                    b.execute("DELETE FROM guarda WHERE chave LIKE 'ajuste:%'")
            com_banco(g)
            ponte.cortar()
            return self.responder(200, {'ok': True})
        raise Falha(404, 'não encontrado')


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128


def novo_codigo(mac=False):
    letras = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    c = ''.join(secrets.choice(letras) for _ in range(12))
    com_banco(lambda b: poe(b, 'codigo', {'marca': marca(c), 'ate': time.time() + 1800, 'mac': mac}))
    return '-'.join((c[:4], c[4:8], c[8:]))


if __name__ == '__main__':
    preparar()
    if sys.argv[1:] == ['codigo']:
        print('Abra este link em até 30 minutos para criar o usuário e a senha:')
        print(os.environ.get('PAINEL_URL', 'http://localhost:%d' % PORTA).rstrip('/') + '/?novo#' + novo_codigo())
    else:
        print('Painel do servidor em http://%s:%d' % (ESCUTA, PORTA), flush=True)
        Servidor((ESCUTA, PORTA), Pedido).serve_forever()
