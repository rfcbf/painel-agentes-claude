"""Depois de servidor/instalar.sh em um Linux limpo: cria o acesso pelo link, conecta um computador de exemplo e atualiza."""
import json
import os
import re
import secrets
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request

AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FORA, DENTRO, COMPUTADOR = 'https://painel.localhost', 'http://localhost:4778', 'http://localhost:4795'
sem_ca = ssl.create_default_context()  # em .localhost o Caddy usa um certificado próprio
sem_ca.check_hostname, sem_ca.verify_mode = False, ssl.CERT_NONE
feitas = 0


def confere(nome, veio, esperado):
    global feitas
    assert veio == esperado, '%s: veio %r, esperava %r' % (nome, veio, esperado)
    feitas += 1
    print('ok:', nome)


def pede(url, corpo=None, cookie=''):
    r = urllib.request.Request(url, json.dumps(corpo).encode() if corpo is not None else None,
                               {**({'X-Painel': '1'} if corpo is not None else {}), **({'Cookie': cookie} if cookie else {})})
    try:
        with urllib.request.urlopen(r, timeout=30, context=sem_ca if url.startswith('https') else None) as x:
            return x.status, x.read().decode(), x.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), e.headers


def espera(teste, vezes=40):
    for _ in range(vezes):
        try:
            if teste():
                return True
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(1)
    return False


saida = open(sys.argv[1], encoding='utf-8').read()
codigo = re.search(re.escape(FORA) + r'/\?novo#([A-Z0-9-]{14})', saida)
confere('instalador mostra o link', bool(codigo), True)
confere('HTTPS responde', espera(lambda: pede(FORA + '/')[0] == 200), True)
confere('sem senha não entra', pede(FORA + '/api/agora')[0], 401)
senha = secrets.token_urlsafe(12)
r = pede(FORA + '/criar', {'usuario': 'teste', 'senha': senha, 'codigo': codigo[1]})
confere('cria o usuário pelo link', r[0], 200)
cookie = r[2]['Set-Cookie'].split(';')[0]
portas = subprocess.run(['ss', '-ltnH', 'sport = :4778'], capture_output=True, text=True).stdout
confere('porta 4778 só por dentro', '127.0.0.1:4778' in portas and '0.0.0.0' not in portas.split()[3], True)

demo = subprocess.Popen([sys.executable, AQUI + '/demo/demo.py'])
try:
    confere('computador de exemplo abre', espera(lambda: json.loads(pede(COMPUTADOR + '/api/agora')[1])['indice']['pronto']), True)
    pede(COMPUTADOR + '/api/servidor', {'acao': 'modo', 'valor': 'remoto'})
    r = pede(COMPUTADOR + '/api/servidor', {'acao': 'conectar', 'url': DENTRO, 'usuario': 'teste', 'senha': senha})
    confere('computador conecta', (r[0], json.loads(r[1]).get('servidor', {}).get('ligado')), (200, True))
    confere('agentes aparecem no servidor', espera(lambda: 'Trocar o provedor de Pix' in pede(FORA + '/api/agora', cookie=cookie)[1]), True)
    r = subprocess.run(['sudo', 'sh', AQUI + '/servidor/instalar.sh'], capture_output=True, text=True)
    confere('atualiza sem repetir o endereço', (r.returncode, '?novo#' in r.stdout), (0, False))
    confere('acesso continua depois de atualizar', espera(lambda: pede(FORA + '/api/agora', cookie=cookie)[0] == 200), True)
    caddy = open('/etc/caddy/Caddyfile', encoding='utf-8').read()
    confere('endereço entra uma vez no Caddy', caddy.count('painel.localhost'), 1)
finally:
    demo.terminate()
    demo.wait()
print(feitas, 'conferências certas')
