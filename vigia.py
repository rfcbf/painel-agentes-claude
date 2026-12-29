"""Regras dos avisos: o que mudou, previsão de término, choque de arquivos e modo foco.

Aqui não há leitura de disco nem de banco: tudo chega por parâmetro, para dar para testar.
"""
import os

GERAL = 1.6 * 60_000  # duração média de uma etapa, medida no histórico em 28/12/2026
JUNTOS = 60 * 60_000  # duas edições no mesmo arquivo dentro disso contam como "ao mesmo tempo"
CALMA = {'esperando': 6_000, 'terminou': 12_000}  # o estado precisa durar isso antes de virar aviso
URGENTE = ('Pergunta aberta', 'Pede autorização')


# ---- previsão

def ativo(turnos, a, b):
    """Tempo de trabalho entre a e b, sem contar as pausas entre um turno e outro."""
    return sum(max(0, min(b, y) - max(a, x)) for x, y, _ in turnos)


def etapa_atual(plano):
    return next((i['t'] for i in plano['itens'] if i['s'] == 'agora'), None) if plano else None


def anota_ritmo(ritmo, antes, depois, ts, turnos, novo_pedido):
    """Guarda quanto durou cada etapa pronta. `ritmo` é {'ini', 'durs'} ou None."""
    if ts is None or not depois:
        return ritmo
    if not ritmo or novo_pedido:
        return {'ini': ts, 'durs': []}
    velha = etapa_atual(antes)
    if velha == etapa_atual(depois):
        return ritmo
    durs = ritmo['durs']
    if velha and any(i['t'] == velha and i['s'] == 'feito' for i in depois['itens']):
        durs = durs + [ativo(turnos, ritmo['ini'], ts)]
    return {'ini': ts, 'durs': durs}


def media_geral(todas):
    return sum(todas) / len(todas) if len(todas) >= 20 else GERAL


def previsao(itens, ritmo, turnos, agora, geral=GERAL):
    """Quanto falta (ms), ou None sem base. A média geral entra como se fosse mais uma etapa."""
    faltam = sum(i['s'] != 'feito' for i in itens)
    if not ritmo or not ritmo['durs'] or not faltam:
        return None
    cada = (sum(ritmo['durs']) + geral) / (len(ritmo['durs']) + 1)
    abertos = [list(t) for t in turnos]
    if abertos:
        abertos[-1][1] = max(abertos[-1][1], agora)
    gasto = ativo(abertos, ritmo['ini'], agora)
    return int(max(cada - gasto, cada * 0.3) + cada * (faltam - 1))


# ---- choque

def choques(edicoes, agora):
    """{sessão: {outra: [arquivos]}} para quem mexeu no mesmo arquivo há pouco. `edicoes` é {sessão: {caminho: ts}}."""
    quem = {}
    for sid, arqs in edicoes.items():
        for caminho, ts in arqs.items():
            if agora - ts < JUNTOS and '/.claude/' not in caminho and '/scratchpad/' not in caminho:
                quem.setdefault(caminho, []).append(sid)
    saida = {}
    for caminho, sids in sorted(quem.items()):
        for a in sids if len(sids) > 1 else []:
            for b in sids:
                if a != b:
                    saida.setdefault(a, {}).setdefault(b, []).append(os.path.basename(caminho))
    return saida


# ---- o que virou aviso

class Vigia:
    def __init__(self):
        self.dito, self.visto, self.travados, self.brigas = None, {}, set(), set()

    def passo(self, itens, agora, travado_min=10):
        """Compara com a leitura anterior e devolve os avisos novos. A primeira leitura só serve de base."""
        novos, vivos = [], {i['id'] for i in itens}
        inicio = self.dito is None
        if inicio:
            self.dito = {i['id']: (i['estado'], i['motivo']) for i in itens}
        for i in itens:
            sid, e = i['id'], (i['estado'], i['motivo'])
            if i['estado'] == 'trabalhando':
                self.dito[sid] = e
                self.visto.pop(sid, None)
                continue
            antes = self.dito.get(sid)
            if antes == e:
                self.visto.pop(sid, None)
                continue
            if self.visto.get(sid, (None,))[0] != e:
                self.visto[sid] = (e, agora)
            if agora - self.visto[sid][1] < CALMA[i['estado']]:
                continue
            self.visto.pop(sid)
            self.dito[sid] = e
            era = antes[0] if antes else None
            if i['estado'] == 'esperando':
                if era != 'esperando' or i['motivo'] in URGENTE:
                    novos.append(self.aviso(i, 'precisa', ': '.join(x for x in (i['motivo'], i['pede'] or i['detalhe']) if x)))
            elif era == 'trabalhando' and not (i['arquivada'] or i['dispensada'] or i['agendada']):
                novos.append(self.aviso(i, 'terminou', i['detalhe'] or 'Terminou'))
        parados = {i['id'] for i in itens if i['estado'] == 'trabalhando' and travado_min and i['sinal']
                   and agora - i['sinal'] > travado_min * 60_000}
        brigas = {tuple(sorted((i['id'], c['id']))) for i in itens for c in i.get('choque') or []}
        if not inicio:
            por_id = {i['id']: i for i in itens}
            for sid in parados - self.travados:
                novos.append(self.aviso(por_id[sid], 'travado', 'Pode estar travado: %d min sem novidade' % travado_min))
            for a, b in sorted(brigas - self.brigas):
                c = next(x for x in por_id[a]['choque'] if x['id'] == b)
                novos.append(self.aviso(por_id[a], 'choque', 'Mexe em %s junto com "%s"' % (lista(c['arquivos']), c['titulo'])))
        self.travados, self.brigas = parados, brigas
        for d in (self.dito, self.visto):
            for sid in set(d) - vivos:
                del d[sid]
        return novos

    @staticmethod
    def aviso(i, tipo, texto):
        return {'sessao': i['id'], 'tipo': tipo, 'projeto': i['projeto'], 'titulo': i['titulo'], 'texto': texto[:300]}


def lista(nomes):
    return nomes[0] if len(nomes) == 1 else '%s e mais %d' % (nomes[0], len(nomes) - 1)


# ---- foco

def em_foco(foco, agora):
    return bool(foco) and not foco.get('fim') and agora < foco['ate']


def guarda(foco, aviso, agora):
    """No foco, avisos dos outros projetos ficam para depois."""
    return em_foco(foco, agora) and aviso['projeto'] != foco['projeto']


def balanco(guardados):
    """'2 precisam de você, 1 terminou', contando cada sessão uma vez, pelo aviso mais novo."""
    ultimo = {g['sessao']: g['tipo'] for g in guardados}
    n = lambda *t: sum(x in t for x in ultimo.values())
    p, f, o = n('precisa'), n('terminou'), n('travado', 'choque')
    partes = [p and ('1 precisa de você' if p == 1 else '%d precisam de você' % p),
              f and ('1 terminou' if f == 1 else '%d terminaram' % f),
              o and ('1 pede atenção' if o == 1 else '%d pedem atenção' % o)]
    return ', '.join(x for x in partes if x) or 'Nada aconteceu nos outros projetos'
