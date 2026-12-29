"""Relatório do mês em PDF e CSV, sem nenhuma biblioteca de fora."""
import unicodedata

# Larguras da Helvetica (milésimos do corpo) para alinhar números à direita
LARG = {**{c: 556 for c in '0123456789$'}, ' ': 278, '.': 278, ',': 278, 'R': 722, 'U': 722, 'S': 667, '-': 333, 'h': 556, 'm': 833, 'i': 222,
        'n': 556, '%': 889, '+': 584, 'j': 222, 'l': 222, 't': 278, 'f': 278, 'r': 333, 'I': 278, 'M': 833, 'W': 944, 'w': 722, 'c': 500, 's': 500, 'k': 500}


def largura(texto, corpo):
    return sum(LARG.get(c, 556) for c in texto) * corpo / 1000


def corta(texto, corpo, limite):
    if largura(texto, corpo) <= limite:
        return texto
    while texto and largura(texto + '...', corpo) > limite:
        texto = texto[:-1]
    return texto.rstrip() + '...'


class Pdf:
    L, A, M = 595, 842, 48  # folha A4 e margem

    def __init__(self):
        self.paginas, self.y = [], 0
        self.pagina()

    def pagina(self):
        self.paginas.append([])
        self.y = self.A - self.M

    def desce(self, n):
        self.y -= n
        if self.y < self.M + 20:
            self.pagina()
            self.y -= n

    def texto(self, x, t, corpo=10, negrito=False, cor=(.06, .13, .11), direita=False):
        if direita:
            x -= largura(t, corpo) * (1.06 if negrito else 1)
        dado = t.encode('cp1252', 'replace').replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')
        self.paginas[-1].append(b'BT /F%d %g Tf %g %g %g rg %.1f %.1f Td (%s) Tj ET' % (2 if negrito else 1, corpo, *cor, x, self.y, dado))

    def barra(self, x, larg, alt, cor):
        self.paginas[-1].append(b'%g %g %g rg %.1f %.1f %.1f %.1f re f' % (*cor, x, self.y, larg, alt))

    def bytes(self):
        n = len(self.paginas)
        obj = [b'<</Type/Catalog/Pages 2 0 R>>',
               b'<</Type/Pages/Count %d/Kids[%s]>>' % (n, b' '.join(b'%d 0 R' % (5 + 2 * i) for i in range(n)))]
        obj += [b'<</Type/Font/Subtype/Type1/BaseFont/%s/Encoding/WinAnsiEncoding>>' % f for f in (b'Helvetica', b'Helvetica-Bold')]
        for i, p in enumerate(self.paginas):
            corpo = b'\n'.join(p)
            obj.append(b'<</Type/Page/Parent 2 0 R/MediaBox[0 0 %d %d]/Resources<</Font<</F1 3 0 R/F2 4 0 R>>>>/Contents %d 0 R>>'
                       % (self.L, self.A, 6 + 2 * i))
            obj.append(b'<</Length %d>>stream\n%s\nendstream' % (len(corpo), corpo))
        saida, pos = b'%PDF-1.4\n', []
        for i, o in enumerate(obj):
            pos.append(len(saida))
            saida += b'%d 0 obj\n%s\nendobj\n' % (i + 1, o)
        fim = len(saida)
        saida += b'xref\n0 %d\n0000000000 65535 f \n' % (len(obj) + 1) + b''.join(b'%010d 00000 n \n' % p for p in pos)
        return saida + b'trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF' % (len(obj) + 1, fim)


def numero(v, casas=2):
    return ('{:,.%df}' % casas).format(v).replace(',', 'x').replace('.', ',').replace('x', '.')


def horas(seg):
    m = round(seg / 60)
    return '%d min' % m if m < 60 else '%d h %02d min' % divmod(m, 60)


def muda(agora, antes):
    if not antes:
        return 'sem uso no anterior'
    v = (agora - antes) / antes * 100
    return 'igual ao anterior' if abs(v) < 1 else 'mais de 10 vezes o anterior' if v > 999 else '%s%% %s' % (numero(abs(v), 0), 'a mais' if v > 0 else 'a menos')


MESES = ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro')
MOTIVOS = {'longa': 'Conversa longa', 'regravou': 'Conversa regravada', 'sub': 'Muitos subagentes', 'escrever': 'Muito texto escrito', 'trabalho': 'Muito trabalho'}


def nome_mes(mes):
    return '%s de %s' % (MESES[int(mes[5:]) - 1], mes[:4])


def nome_p(n):
    # Nome de pasta vem do macOS com o acento separado da letra
    return 'Avulsas' if n == 'Sem projeto' else unicodedata.normalize('NFC', n)


def pdf(m, simbolo, taxa):
    d, dinheiro, cinza, azul = Pdf(), lambda v: simbolo + ' ' + numero(v * taxa), (.3, .4, .38), (.15, .49, .88)
    fim, t, a = d.L - d.M, m['total'], m['anterior']
    d.y -= 14
    d.texto(d.M, 'Fechamento de ' + nome_mes(m['mes']), 21, True)
    d.desce(18)
    d.texto(d.M, 'Agentes do Claude. Custo estimado pelo preço de tabela da API, não é o que você paga.' + (' Mês ainda em andamento.' if m['parcial'] else ''), 9, cor=cinza)
    d.desce(34)
    for i, (n, k, f) in enumerate((('Custo', 'custo', dinheiro), ('Tempo dos agentes', 'tempo', horas), ('Pedidos', 'pedidos', lambda v: numero(v, 0)), ('Entregas', 'entregas', lambda v: numero(v, 0)))):
        x, y = d.M + i * 127, d.y
        d.texto(x, n, 9, cor=cinza)
        d.y -= 19
        d.texto(x, f(t[k]), 15, True)
        d.y -= 13
        d.texto(x, muda(t[k], a[k]) if a else '', 8, cor=cinza)
        d.y = y
    d.desce(68)
    if a and m['parcial']:
        d.texto(d.M, 'A comparação usa o mesmo trecho do mês anterior.', 8.5, cor=cinza)
        d.desce(20)
    d.texto(d.M, 'Por projeto', 13, True)
    d.desce(20)
    colunas = ((fim - 178, 'Custo'), (fim - 100, 'Tempo'), (fim - 48, 'Pedidos'), (fim, 'Entregas'))
    for x, n in colunas:
        d.texto(x, n, 8.5, cor=cinza, direita=True)
    d.desce(15)
    maior = max([p['custo'] for p in m['projetos']] or [1]) or 1
    for p in m['projetos']:
        d.texto(d.M, corta(nome_p(p['nome']), 10, 180), 10, True)
        for (x, _), v in zip(colunas, (dinheiro(p['custo']), horas(p['tempo']), numero(p['pedidos'], 0), numero(p['entregas'], 0))):
            d.texto(x, v, 9.5, direita=True)
        d.y -= 7
        d.barra(d.M, max(1, (fim - d.M) * p['custo'] / maior), 2.5, azul)
        d.desce(16)
    d.desce(14)
    d.texto(d.M, 'Conversas que mais gastaram', 13, True)
    d.desce(20)
    for s in m['gasto']['sessoes']:
        d.texto(d.M, corta(unicodedata.normalize('NFC', s['titulo']), 10, 300), 10, True)
        d.texto(fim, dinheiro(s['custo']), 10, True, direita=True)
        d.desce(12)
        d.texto(d.M, '%s. %s' % (nome_p(s['projeto']), MOTIVOS[s['motivo']]), 8.5, cor=cinza)
        d.desce(18)
    return d.bytes()


def csv(m, simbolo, taxa):
    """Ponto e vírgula e vírgula decimal: abre direto no Excel e no Numbers em português."""
    # Um nome começado por =, +, - ou @ viraria fórmula na planilha
    limpo = lambda t: '"' + (("'" + t) if t[:1] in '=+-@' else t).replace('"', '""') + '"'
    v = lambda x: ('%.2f' % x).replace('.', ',')
    linhas = ['Projeto;Custo (%s);Custo no mês anterior (%s);Horas dos agentes;Pedidos;Conversas;Entregas' % (simbolo, simbolo)]
    for p in m['projetos'] + [{**m['total'], 'nome': 'Total', 'antes': (m['anterior'] or {}).get('custo', 0)}]:
        linhas.append(';'.join([limpo(nome_p(p['nome'])), v(p['custo'] * taxa), v(p['antes'] * taxa), v(p['tempo'] / 3600),
                                str(p['pedidos']), str(p['sessoes']), str(p['entregas'])]))
    return ('\ufeff' + '\r\n'.join(linhas) + '\r\n').encode()
