"""Conta do Claude e limites do plano, lidos só do que o próprio Claude Code já guarda neste Mac.

Nenhum login é lido, copiado ou enviado: os limites vêm do arquivo ~/.claude.json, e a situação
da conta vem do comando oficial `claude auth status`.
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import time

import sistema

ARQUIVO = os.path.expanduser('~/.claude.json')
PLANOS = {'max_5x': 'Max 5x', 'max_20x': 'Max 20x', 'max': 'Max', 'pro': 'Pro', 'ultra': 'Ultra', 'team': 'Team', 'enterprise': 'Enterprise'}
cache = {'marca': None, 'dados': None, 'status': None, 'quando': 0}
JANELA, JANELA_GRANDE = 400_000, 1_000_000


def ms(texto):
    try:
        return int(dt.datetime.fromisoformat(str(texto).replace('Z', '+00:00')).timestamp() * 1000)
    except ValueError:
        return None


def ler():
    """Só o que interessa do ~/.claude.json; relê quando ele muda."""
    try:
        marca = os.stat(ARQUIVO).st_mtime_ns
        if marca != cache['marca']:
            with open(ARQUIVO, encoding='utf-8') as f:
                j = json.load(f)
            cache['dados'] = {'uso': j.get('cachedUsageUtilization') or {}, 'conta': j.get('oauthAccount') or {},
                              'janelas': ((j.get('cachedFeatureFlags') or {}).get('tengu_glimmering_blanket') or {}).get('windows') or {}}
            cache['marca'] = marca
    except (OSError, ValueError, AttributeError):
        pass  # o Claude pode estar gravando: vale a última leitura
    return cache['dados'] or {'uso': {}, 'conta': {}, 'janelas': {}}


def montar_limites(uso, agora_ms):
    """Percentual das 5 horas e da semana. Depois que a janela vira, o número só volta quando o Claude ler de novo."""
    lidos, quando = uso.get('utilization') or {}, uso.get('fetchedAtMs')
    saida = {}
    for chave, nome in (('cinco', 'five_hour'), ('semana', 'seven_day')):
        x = lidos.get(nome)
        if not isinstance(x, dict) or not isinstance(x.get('utilization'), (int, float)):
            continue
        fim = ms(x.get('resets_at')) if x.get('resets_at') else None
        virou = bool(fim and fim <= agora_ms)
        saida[chave] = {'pct': 0 if virou else round(x['utilization']), 'zera': fim, 'virou': virou}
    return {**saida, 'lido': quando} if saida else None


def limites():
    return montar_limites(ler()['uso'], int(time.time() * 1000))


def contexto(tokens, modelo):
    """Quanto da janela a conversa ocupa. O Claude não grava o tamanho por conversa: vale o do modelo."""
    if not tokens:
        return None
    janela = ler()['janelas'].get((modelo or '').split('[')[0])
    janela = janela if isinstance(janela, int) and janela > 0 else JANELA
    if tokens > janela:
        janela = max(JANELA_GRANDE, tokens)
    return {'pct': round(tokens / janela * 100), 'tokens': tokens, 'janela': janela}


def situacao(forca=False):
    if forca or time.time() - cache['quando'] > 900 or not cache['status']:
        prog = shutil.which('claude') or os.path.expanduser('~/.local/bin/claude')
        try:
            r = subprocess.run([prog, 'auth', 'status'], capture_output=True, timeout=25, **sistema.SEM_JANELA)
            j = json.loads(r.stdout)
            cache['status'] = {'dentro': bool(j.get('loggedIn')), 'vence': ms(j['loginExpiresAt']) if j.get('loginExpiresAt') else None,
                               'email': j.get('email'), 'plano': PLANOS.get(j.get('planTier')) or PLANOS.get(j.get('subscriptionType')) or j.get('subscriptionType')}
        except (OSError, ValueError, subprocess.TimeoutExpired):
            cache['status'] = {'dentro': None, 'vence': None, 'email': ler()['conta'].get('emailAddress'), 'plano': None}
        cache['quando'] = time.time()
    return {**cache['status'], 'conferida': int(cache['quando'] * 1000)}
