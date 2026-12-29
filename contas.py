"""Contas sobre o histórico: cada pedido seu com o custo e o tempo que gerou, estimativas e diário."""
import bisect
import datetime as dt
import math
import re
from collections import Counter, defaultdict

PAUSA = 15 * 60_000
MINIMO = 25  # "ok, pode fazer" não diz nada sobre o tamanho da tarefa
VAZIAS = set('para com que uma por nao dos das isso ele ela mais tem como esta ser voce pra pode fazer quero agora aqui tudo bem '
             'foi vai the and mas sim tambem'.split())


def montar_pedidos(falas, msgs, projeto):
    """Junta cada pedido às mensagens que vieram até o pedido seguinte da mesma conversa.

    falas: (cli, ts, texto); msgs: (cli, ts, custo, projeto) em ordem de ts; projeto(cli, p) diz o dono.
    """
    por_cli, m = defaultdict(list), defaultdict(list)
    for cli, ts, texto in falas:
        por_cli[cli].append((ts, texto))
    for cli, ts, custo, p in msgs:
        m[cli].append((ts, custo, p))
    saida = []
    for cli, f in por_cli.items():
        f.sort()
        tempos = [x[0] for x in m.get(cli, ())]
        for n, (ts, texto) in enumerate(f):
            fim = bisect.bisect_left(tempos, f[n + 1][0]) if n + 1 < len(f) else len(tempos)
            trecho = m[cli][bisect.bisect_left(tempos, ts):fim] if tempos else []
            if not trecho:
                continue
            donos = Counter()
            for _, custo, p in trecho:
                donos[p] += custo
            marcas = [ts] + [x[0] for x in trecho]
            saida.append({'cli': cli, 'ts': ts, 'texto': texto, 'projeto': projeto(cli, donos.most_common(1)[0][0]),
                          'custo': sum(x[1] for x in trecho),
                          'tempo': sum(min(b - a, PAUSA) for a, b in zip(marcas, marcas[1:])) / 1000})
    saida.sort(key=lambda x: x['ts'])
    return saida


def faixa(v):
    """Primeiro quarto, meio e terceiro quarto."""
    v = sorted(v)
    return [v[min(len(v) - 1, int(len(v) * q))] for q in (.25, .5, .75)]


def palavras(texto, limpa):
    return {w[:6] for w in re.findall(r'[a-z0-9]{3,}', limpa(texto)) if w not in VAZIAS}


def estimar(pedidos, projeto, texto, limpa):
    """Faixa comum dos pedidos do projeto e os que mais se parecem com este.

    No histórico, os parecidos não acertam mais do que a faixa do projeto; por isso aparecem só como referência.
    """
    base = [p for p in pedidos if p['projeto'] == projeto and len(p['texto']) >= MINIMO and p['custo'] > 0]
    if len(base) < 8:
        return {'n': len(base), 'custo': None, 'tempo': None, 'parecidas': []}
    quero, parecidas = palavras(texto, limpa), []
    if len(quero) >= 2:
        conta, sacos = Counter(), [palavras(p['texto'][:600], limpa) for p in base]
        for s in sacos:
            conta.update(s)
        peso = lambda s: sum(math.log(1 + len(base) / (1 + conta[w])) for w in s)
        for p, s in zip(base, sacos):
            comum = quero & s
            if len(comum) >= 2:
                nota = peso(comum) / math.sqrt((peso(quero) or 1) * (peso(s) or 1))
                if nota >= .3:
                    parecidas.append((nota, p))
        parecidas.sort(key=lambda x: -x[0])
    vistos, lista = set(), []
    for _, p in parecidas:
        if p['cli'] not in vistos and len(lista) < 3:
            vistos.add(p['cli'])
            lista.append({**{k: p[k] for k in ('cli', 'ts', 'custo', 'tempo')}, 'texto': p['texto'][:160]})
    return {'n': len(base), 'custo': faixa([p['custo'] for p in base]), 'tempo': faixa([p['tempo'] for p in base]), 'parecidas': lista}


def dia_de(ts):
    return str(dt.datetime.fromtimestamp(ts / 1000).date())


def montar_diario(msgs, atividade, pedidos, sessao, titulos, textos, antes, quantos=10):
    """Dias do projeto, do mais novo para o mais antigo.

    msgs: (cli, ts, custo) e atividade: (cli, hora, seg) já só do projeto; textos: {(dia, sessão): frase pronta}.
    """
    dias = defaultdict(lambda: {'custo': 0.0, 'tempo': 0.0, 'pedidos': 0, 'sessoes': defaultdict(lambda: {'custo': 0.0, 'pedido': ''})})
    for cli, ts, custo in msgs:
        d = dias[dia_de(ts)]
        d['custo'] += custo
        d['sessoes'][sessao(cli)]['custo'] += custo
    for cli, hora, seg in atividade:
        d = dia_de(hora * 3_600_000)
        if d in dias:
            dias[d]['tempo'] += seg
    for p in pedidos:
        d = dias.get(dia_de(p['ts']))
        if d:
            d['pedidos'] += 1
            if len(p['texto']) >= MINIMO:
                d['sessoes'][sessao(p['cli'])]['pedido'] = p['texto'][:240]
    ordem = sorted(dias, reverse=True)
    pagina = [d for d in ordem if not antes or d < antes][:quantos]
    saida = []
    for d in pagina:
        x = dias[d]
        ss = sorted(x['sessoes'].items(), key=lambda y: -y[1]['custo'])
        lista = [{'id': i, 'titulo': titulos.get(i) or 'Sem título', 'custo': v['custo'], 'texto': textos.get((d, i), ''),
                  'pedido': '' if textos.get((d, i)) else v['pedido']} for i, v in ss]
        saida.append({'dia': d, 'custo': x['custo'], 'tempo': x['tempo'], 'pedidos': x['pedidos'], 'sessoes': lista})
    return {'dias': saida, 'mais': bool(pagina) and pagina[-1] != ordem[-1], 'ativos': len(ordem),
            'desde': ordem[-1] if ordem else None, 'custo': sum(x['custo'] for x in dias.values()),
            'tempo': sum(x['tempo'] for x in dias.values())}


# ---------------------------------------------------------------- fechamento do mês

LONGA = 100_000  # tokens relidos por mensagem a partir dos quais a conversa já é longa
GRANDE = 50_000  # gravação que indica conversa regravada, e não só o trecho novo


def onde_foi(msgs, preco, sessao, barato):
    """Por que cada sessão custou o que custou.

    msgs em ordem de ts: (cli, ts, modelo, ent, c5, c1, lido, saida, custo, sub). preco(modelo) = [entrada, c5, c1, leitura, saída].
    """
    s = defaultdict(lambda: defaultdict(float))
    antes, por_cli, modelos = {}, defaultdict(lambda: defaultdict(float)), defaultdict(Counter)
    for cli, ts, modelo, ent, c5, c1, lido, saida, custo, sub in msgs:
        p = preco(modelo)
        if not p:
            continue
        sid = sessao(cli)
        # O custo guardado já tem os acréscimos (modo rápido, contexto grande): as partes acompanham
        cheio = (ent * p[0] + c5 * p[1] + c1 * p[2] + lido * p[3] + saida * p[4]) / 1e6
        k = custo / cheio if cheio else 0
        x, gravou = s[sid], k * (c5 * p[1] + c1 * p[2]) / 1e6
        modelos[sid][modelo] += custo
        x['custo'] += custo
        x['ler'] += k * lido * p[3] / 1e6
        x['gravar'] += gravou
        x['escrever'] += k * saida * p[4] / 1e6
        x['longa'] += k * max(0, lido - LONGA) * p[3] / 1e6
        x['contexto'] = max(x['contexto'], ent + c5 + c1 + lido)
        if sub:
            x['sub'] += custo
        else:
            if cli in antes and c5 + c1 > GRANDE:
                x['regravou'] += gravou
                x['vezes'] += 1
                x['pausas'] += ts - antes[cli] > 3_600_000
            antes[cli] = ts
        y, b = por_cli[cli], preco(barato)
        y['n'] += 1
        y['saida'] += saida
        y['contexto'] = max(y['contexto'], ent + c5 + c1 + lido)
        y['custo'] += custo
        y['caro'] += custo if p[4] > b[4] else 0
        y['economia'] += max(0, custo - (ent * b[0] + c5 * b[1] + c1 * b[2] + lido * b[3] + saida * b[4]) / 1e6) if p[4] > b[4] else 0
    simples = [y for y in por_cli.values() if y['n'] <= 25 and y['saida'] < 8000 and y['contexto'] < 120_000 and y['caro'] > 0]
    total = lambda k: sum(x[k] for x in s.values())
    lista = []
    for sid, x in sorted(s.items(), key=lambda y: -y[1]['custo'])[:10]:
        partes = {'longa': (x['longa'], .25), 'regravou': (x['regravou'], .25), 'sub': (x['sub'], .4), 'escrever': (x['escrever'], .3)}
        achou = [k for k, (v, corte) in partes.items() if x['custo'] and v / x['custo'] >= corte]
        motivo = max(achou, key=lambda k: partes[k][0]) if achou else 'trabalho'
        lista.append({'id': sid, 'motivo': motivo, 'peso': partes[motivo][0] if achou else 0, 'modelo': modelos[sid].most_common(1)[0][0],
                      **{k: x[k] for k in ('custo', 'ler', 'gravar', 'escrever', 'vezes', 'pausas', 'contexto')}})
    return {**{k: total(k) for k in ('custo', 'ler', 'gravar', 'escrever', 'longa', 'regravou')}, 'sessoes': lista,
            'simples': {'n': len(simples), 'custo': sum(y['custo'] for y in simples), 'economia': sum(y['economia'] for y in simples)}}


# ---------------------------------------------------------------- conquistas

METAIS = ('Bronze', 'Prata', 'Ouro', 'Diamante')
FAMILIAS = (
    ('sequencia', 'Embalado', 'dias seguidos com trabalho', (3, 7, 14, 30)),
    ('pedidos', 'Mandão', 'pedidos feitos', (100, 1000, 5000, 10000)),
    ('entregas', 'Entregador', 'pull requests aceitos', (10, 50, 200, 500)),
    ('projetos', 'Polvo', 'projetos diferentes', (3, 10, 20, 40)),
    ('horas', 'Incansável', 'horas de trabalho dos agentes', (10, 100, 250, 500)),
    ('folego', 'Fôlego', 'minutos num pedido só', (15, 30, 60, 120)),
    ('equipe', 'Time cheio', 'conversas no mesmo dia', (5, 10, 20, 30)),
)


def sequencias(dias):
    """[(dia, tamanho da sequência até ele)]"""
    saida, n, ant = [], 0, None
    for d in sorted(dias):
        x = dt.date.fromisoformat(d)
        n = n + 1 if ant and (x - ant).days == 1 else 1
        saida.append((d, n))
        ant = x
    return saida


def conquistas(pedidos, entregas, horas, hoje):
    """Medalhas e recordes, só a partir do histórico. entregas: [ts]; horas: [(ts, segundos)], os dois em ordem."""
    por_dia, conversas = Counter(), defaultdict(set)
    for p in pedidos:
        d = dia_de(p['ts'])
        por_dia[d] += 1
        conversas[d].add(p['cli'])
    seq = sequencias(por_dia)
    fim_do_dia = lambda d: int(dt.datetime.fromisoformat(d + 'T12:00').timestamp() * 1000)
    vistos, projetos = set(), []
    for p in pedidos:
        if p['projeto'] != 'Sem projeto' and p['projeto'] not in vistos:
            vistos.add(p['projeto'])
            projetos.append(p['ts'])
    soma, acumulado = 0.0, []
    for ts, seg in horas:
        soma += seg / 3600
        acumulado.append((ts, soma))
    # cada família vira uma lista de (quando, valor) em ordem de tempo
    trilha = {
        'sequencia': [(fim_do_dia(d), n) for d, n in seq],
        'pedidos': [(p['ts'], n + 1) for n, p in enumerate(pedidos)],
        'entregas': [(ts, n + 1) for n, ts in enumerate(entregas)],
        'projetos': [(ts, n + 1) for n, ts in enumerate(projetos)],
        'horas': acumulado,
        'folego': [(p['ts'], p['tempo'] / 60) for p in pedidos],
        'equipe': [(fim_do_dia(d), len(conversas[d])) for d in sorted(conversas)],
    }
    medalhas = []
    for chave, nome, unidade, alvos in FAMILIAS:
        t = trilha[chave]
        quando = [next((ts for ts, v in t if v >= a), None) for a in alvos]
        medalhas.append({'id': chave, 'nome': nome, 'unidade': unidade, 'alvos': alvos, 'valor': max((v for _, v in t), default=0),
                         'nivel': sum(q is not None for q in quando), 'quando': quando})
    ontem = str(dt.date.fromisoformat(hoje) - dt.timedelta(days=1))
    dias_e = Counter(dia_de(ts) for ts in entregas)
    maior = lambda c: list(max(c.items(), key=lambda x: (x[1], x[0]))) if c else None
    return {'medalhas': medalhas, 'recordes': {
        'sequencia_atual': seq[-1][1] if seq and seq[-1][0] in (hoje, ontem) else 0,
        'sequencia_maior': max((n for _, n in seq), default=0),
        'pedidos_no_dia': maior(por_dia), 'entregas_no_dia': maior(dias_e)}}
