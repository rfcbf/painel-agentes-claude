#!/usr/bin/env python3
"""Abre o painel com conversas inventadas, para conhecer antes de instalar. Não lê nada do seu computador.

    python3 demo/demo.py            abre em http://localhost:4795
    python3 demo/demo.py --porta N  usa outra porta

Control+C encerra e apaga os dados de exemplo.
"""
import datetime as dt
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORTA = int(sys.argv[sys.argv.index('--porta') + 1]) if '--porta' in sys.argv else 4795
WIN = os.name == 'nt'
sorte = random.Random(7)
casa = tempfile.mkdtemp(prefix='agentes-demo-')
APP = casa + ('/AppData/Roaming/Claude' if WIN else '/Library/Application Support/Claude') + '/claude-code-sessions/a/b/'
AGORA = int(time.time() * 1000)
MIN, HORA, DIA = 60_000, 3_600_000, 86_400_000
MODELOS = ('claude-opus-5-6', 'claude-opus-5-6', 'claude-sonnet-5-6', 'claude-haiku-5-5')
PROJETOS = ('loja-virtual', 'app-receitas', 'site-cafeteria', 'api-pagamentos', 'jogo-da-memoria')

# projeto, título, situação, minutos atrás, o que pede, como terminou, passos [(texto, estado)], últimas ações
VIVAS = [
    ('loja-virtual', 'Refazer o carrinho de compras', 'trabalhando', 14, '', '',
     [('Mapear o carrinho atual', 'completed'), ('Criar o novo resumo do pedido', 'completed'), ('Calcular o frete por CEP', 'in_progress'),
      ('Testar no celular', 'pending'), ('Abrir o pull request', 'pending')],
     [('Read', {'file_path': 'frete.ts'}), ('Edit', {'file_path': 'carrinho.tsx'}), ('Bash', {'description': 'Rodando os testes do frete'}), ('Edit', {'file_path': 'frete.ts'})]),
    ('app-receitas', 'Lista de compras a partir da receita', 'trabalhando', 6, '', '',
     [('Ler os ingredientes', 'completed'), ('Somar as quantidades', 'in_progress'), ('Tela da lista', 'pending'), ('Testes', 'pending')],
     [('Read', {'file_path': 'Receita.swift'}), ('Write', {'file_path': 'ListaDeCompras.swift'}), ('Bash', {'description': 'Compilando o app'})]),
    ('api-pagamentos', 'Trocar o provedor de Pix', 'esperando', 9, 'Posso aplicar a migração no banco de testes?', 'migração pronta, falta aplicar',
     [('Ler a documentação do provedor', 'completed'), ('Escrever a integração', 'completed'), ('Aplicar a migração', 'in_progress'), ('Testar um pagamento', 'pending')], []),
    ('site-cafeteria', 'Nova página do cardápio', 'revisar', 48, 'Veja a página e diga se posso publicar', 'página pronta para revisar, com fotos e preços', [], []),
    ('app-receitas', 'Corrigir o modo escuro', 'nova', 65, '', 'cores corrigidas em 6 telas; testes passaram', [], []),
    ('jogo-da-memoria', 'Animação das cartas', 'nova', 130, '', 'cartas viram em 300 ms, sem travar', [], []),
    ('loja-virtual', 'Atualizar as dependências', 'nova', 210, '', '14 pacotes atualizados, nada quebrou', [], []),
]
TITULOS = ('Tela de login', 'Busca por nome', 'Cupom de desconto', 'Relatório de vendas', 'Fotos mais leves', 'Traduzir para o inglês', 'Corrigir o fuso horário',
           'Exportar para planilha', 'Aviso por e-mail', 'Página de contato', 'Testes do cadastro', 'Limpar o código antigo', 'Cache das imagens', 'Filtro por preço',
           'Tela de perfil', 'Melhorar a velocidade', 'Ícones novos', 'Recuperar a senha', 'Histórico de pedidos', 'Favoritos', 'Compartilhar receita', 'Placar do jogo')

hora = lambda ms: dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
linha = lambda o: json.dumps(o, ensure_ascii=False, separators=(',', ':')) + '\n'
usados, total = set(), 0


def unico(ms):
    while ms in usados:
        ms += 1
    usados.add(ms)
    return ms


def grava(caminho, texto):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, 'w', encoding='utf-8', newline='\n') as f:
        f.write(texto)


def resposta(cwd, ms, modelo, contexto, blocos, fim=False):
    ms = unico(ms)
    return linha({'cwd': cwd, 'message': {'id': 'msg_%d' % ms, 'model': modelo, 'role': 'assistant', 'content': blocos, 'stop_reason': 'end_turn' if fim else 'tool_use',
                  'usage': {'input_tokens': 400, 'output_tokens': sorte.randint(300, 2600), 'cache_read_input_tokens': contexto,
                            'cache_creation_input_tokens': sorte.randint(500, 5000)}}, 'type': 'assistant', 'timestamp': hora(ms), 'uuid': 'a%d' % ms})


def pedido(cwd, ms, texto):
    ms = unico(ms)
    return linha({'cwd': cwd, 'type': 'user', 'timestamp': hora(ms), 'message': {'role': 'user', 'content': texto}, 'uuid': 'u%d' % ms})


def sessao(projeto, titulo, ultimo, rodadas, situacao='vista', pede='', fim='', plano=(), acoes=()):
    global total
    total += 1
    n, cwd, modelo = total, casa + '/Projetos/' + projeto, sorte.choice(MODELOS) if situacao == 'vista' else 'claude-opus-5-6'
    cli, texto, contexto = '00000000-0000-4000-8000-%012d' % n, '', sorte.randint(20_000, 60_000)
    t = ultimo - rodadas * 9 * MIN
    comeco = t
    for r in range(rodadas):
        texto += pedido(cwd, t, titulo if not r else sorte.choice(('Ficou bom, pode seguir.', 'Ajuste o espaçamento.', 'Agora faça os testes.', 'Mostre como ficou.')))
        for _ in range(sorte.randint(4, 9)):
            t += sorte.randint(15_000, 55_000)
            contexto = min(contexto + sorte.randint(2000, 9000), 340_000)
            texto += resposta(cwd, t, modelo, contexto, [{'type': 'text', 'text': 'Seguindo com: ' + titulo.lower() + '.'}])
        t = max(t + MIN, comeco + (r + 1) * 9 * MIN)
    vivo = situacao == 'trabalhando'
    if vivo or plano:
        texto += pedido(cwd, ultimo, titulo)
    if plano:
        texto += resposta(cwd, ultimo + 2000, modelo, contexto, [{'type': 'tool_use', 'id': 'p%d' % n, 'name': 'update_plan',
                          'input': {'items': [{'content': c, 'status': s} for c, s in plano]}}])
    for k, (nome, entrada) in enumerate(acoes):
        texto += resposta(cwd, AGORA - (len(acoes) - k) * 25_000, modelo, contexto, [{'type': 'tool_use', 'id': 'f%d-%d' % (n, k), 'name': nome,
                          'input': {**entrada, **({'file_path': cwd + '/' + entrada['file_path']} if 'file_path' in entrada else {})}}])
    if not vivo:
        texto += resposta(cwd, ultimo + 30_000, modelo, contexto, [{'type': 'text', 'text': fim or 'Pronto.'}], fim=True)
    arquivo = casa + '/.claude/projects/%s/%s.jsonl' % (projeto, cli)
    grava(arquivo, texto)
    categoria = {'esperando': 'blocked', 'revisar': 'review_ready'}.get(situacao, 'done')
    grava(APP + 'local_%d.json' % n, json.dumps({
        'sessionId': 'local_%d' % n, 'cliSessionId': cli, 'cwd': cwd, 'originCwd': cwd, 'title': titulo, 'model': modelo, 'effort': 'medium', 'isArchived': False,
        'createdAt': comeco, 'lastActivityAt': ultimo + 30_000, 'lastTurnEdgeAt': ultimo + 30_000, 'lastFocusedAt': comeco if situacao == 'nova' else ultimo + MIN,
        'postTurnSummary': {'status_category': categoria, 'needs_action': pede, 'status_detail': fim}}, ensure_ascii=False))
    if vivo:
        grava(casa + '/.claude/sessions/%d.json' % n, json.dumps({'pid': os.getpid(), 'sessionId': cli, 'hostSessionId': 'local_%d' % n, 'status': 'busy',
              'cwd': cwd, 'statusUpdatedAt': ultimo}))
    return (arquivo, cwd, modelo, contexto) if vivo else None


def monta():
    for p in PROJETOS:
        os.makedirs(casa + '/Projetos/' + p + '/.git')
    for d in range(75, 0, -1):
        dia = dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - dt.timedelta(days=d)
        for k in range(sorte.choice((1, 2, 2, 3, 4)) if dia.weekday() < 5 else sorte.choice((0, 0, 1))):
            fim = int(dia.timestamp() * 1000) + sorte.randint(10, 21) * HORA + sorte.randint(0, 50) * MIN
            sessao(sorte.choices(PROJETOS, (5, 4, 3, 3, 2))[0], sorte.choice(TITULOS), min(fim, AGORA - 5 * HORA), sorte.randint(6, 15))
    ativas = []
    for projeto, titulo, situacao, minutos, pede, fim, plano, acoes in VIVAS:
        x = sessao(projeto, titulo, AGORA - minutos * MIN, sorte.randint(4, 8), situacao, pede, fim, plano, acoes)
        if x:
            ativas.append(x)
    grava(casa + '/.claude.json', json.dumps({'cachedUsageUtilization': {'fetchedAtMs': AGORA, 'utilization': {
        'five_hour': {'utilization': 38, 'resets_at': hora(AGORA + 2 * HORA)}, 'seven_day': {'utilization': 54, 'resets_at': hora(AGORA + 3 * DIA)}}}}))
    # No lugar do programa do Claude, um de mentira: o painel não chega à sua conta
    falso = casa + '/bin/claude' + ('.cmd' if WIN else '')
    conta = json.dumps({'loggedIn': True, 'email': 'voce@exemplo.com', 'planTier': 'max_5x'})
    grava(falso, '@echo ' + conta + '\n' if WIN else "#!/bin/sh\necho '%s'\n" % conta)
    os.chmod(falso, 0o755)
    return ativas


def main():
    ativas = monta()
    amb = {**os.environ, 'HOME': casa, 'USERPROFILE': casa, 'APPDATA': casa + '/AppData/Roaming', 'LOCALAPPDATA': casa + '/AppData/Local', 'PORT': str(PORTA),
           'PAINEL_DADOS': casa + '/dados', 'PAINEL_PAI': str(os.getpid()), 'PATH': casa + '/bin' + os.pathsep + os.environ.get('PATH', ''),
           'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUTF8': '1'}
    painel = subprocess.Popen([sys.executable, RAIZ + '/servidor.py'], env=amb, stdout=subprocess.DEVNULL)
    print('Demonstração em http://localhost:%d (Control+C encerra)' % PORTA, flush=True)
    try:
        while painel.poll() is None:  # os agentes de exemplo seguem trabalhando
            time.sleep(20)
            for arquivo, cwd, modelo, contexto in ativas:
                nome = sorte.choice(('Conferindo os testes', 'Ajustando o layout', 'Rodando os testes', 'Compilando de novo'))
                with open(arquivo, 'a', encoding='utf-8', newline='\n') as f:
                    f.write(resposta(cwd, int(time.time() * 1000), modelo, contexto, [{'type': 'tool_use', 'id': 'v%d' % time.time(), 'name': 'Bash', 'input': {'description': nome}}]))
        sys.exit('O painel não abriu: a porta %d pode estar em uso.' % PORTA)
    except KeyboardInterrupt:
        pass
    finally:
        painel.terminate()
        painel.wait()
        shutil.rmtree(casa, ignore_errors=True)


if __name__ == '__main__':
    import signal
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    main()
