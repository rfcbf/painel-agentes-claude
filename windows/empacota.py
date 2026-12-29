"""Junta o painel e o Python oficial em windows/painel.zip, que vai dentro do programa. Roda em qualquer sistema."""
import hashlib
import io
import json
import os
import urllib.request
import zipfile

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
PY = 'https://www.python.org/ftp/python/3.13.9/python-3.13.9-embed-amd64.zip'
SHA = '91d828c2da3a029b41699e918674a0cb379c02cf20dab9c501306885f837402a'  # do python-3.13.9-embed-amd64.zip.spdx.json

with urllib.request.urlopen(PY, timeout=120) as r:
    py = r.read()
if hashlib.sha256(py).hexdigest() != SHA:
    raise SystemExit('o Python baixado não confere com o oficial')

with zipfile.ZipFile(os.path.join(AQUI, 'painel.zip'), 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    with zipfile.ZipFile(io.BytesIO(py)) as p:
        for n in p.namelist():
            dado = p.read(n)
            if n.endswith('._pth'):
                dado = dado.rstrip() + b'\r\n..\\app\r\n'  # deixa importar os arquivos do painel
            z.writestr('python/' + n, dado)
    for f in sorted(os.listdir(RAIZ)):
        if f.endswith(('.py', '.html', '.json')):
            z.write(os.path.join(RAIZ, f), 'app/' + f)
    for f in sorted(os.listdir(os.path.join(RAIZ, 'img'))):
        z.write(os.path.join(RAIZ, 'img', f), 'app/img/' + f)
print(json.load(open(os.path.join(RAIZ, 'novidades.json'), encoding='utf-8'))[0]['versao'])
