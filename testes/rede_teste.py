"""A ligação com o servidor precisa sobreviver a um IPv6 anunciado mas sem saída."""
import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import envio  # noqa: E402

porta = socket.socket()
porta.bind(('127.0.0.1', 0))
porta.listen(5)
VIVO = (socket.AF_INET, socket.SOCK_STREAM, 6, '', porta.getsockname())
MORTO6 = (socket.AF_INET6, socket.SOCK_STREAM, 6, '', ('2001:db8::1', 443, 0, 0))
MORTO4 = (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.0.2.1', 443))


def tenta(casas, **k):
    antes, socket.getaddrinfo = socket.getaddrinfo, lambda *a, **b: casas
    t = time.time()
    try:
        return envio.liga(('exemplo', 443), 30, **k), time.time() - t
    finally:
        socket.getaddrinfo = antes


s, t = tenta([MORTO6, MORTO6, VIVO])
assert t < 1 and s.gettimeout() == 30, 'IPv4 vem antes do IPv6 (%.1f s)' % t
s.close()
s, t = tenta([MORTO4, VIVO], cada=1)
assert t < 3, 'caminho morto não segura o prazo inteiro (%.1f s)' % t
s.close()
try:
    tenta([MORTO4], cada=1)
    raise SystemExit('devia falhar sem nenhum caminho')
except OSError:
    pass
c = envio.Ligacao('exemplo', 443, timeout=30)
assert c._create_connection is envio.liga, 'o https usa a ligação nova'
porta.close()
print('4 conferências certas de rede')
