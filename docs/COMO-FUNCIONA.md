# Como funciona por dentro

Notas para quem vai mexer no código. Para instalar e usar, veja o [README](../README.md).

Painel local das sessões do Claude Code: o que espera você, o que está rodando, o que terminou, e custo, tempo e tokens por período.

- Abrir: http://localhost:4777 (só este Mac acessa). Liga sozinho no login.
- Instalado em `~/Library/Application Support/PainelAgentes/app`; início automático em `~/Library/LaunchAgents/net.renatoferraz.painel-agentes.plist`; erros em `painel.log`, na pasta PainelAgentes.
- Reiniciar, depois de mudar o código instalado: `launchctl kickstart -k gui/$(id -u)/net.renatoferraz.painel-agentes`
- Desligar o início automático: `launchctl bootout gui/$(id -u)/net.renatoferraz.painel-agentes` e apagar o `.plist`.
- Lê, sem alterar: `~/.claude/projects`, `~/.claude/sessions` e os metadados das sessões do app do Claude.
- Histórico próprio: `~/Library/Application Support/PainelAgentes/historico.sqlite`. Guarda números, títulos, projetos e a frase de situação de cada sessão no resumo do dia, não o texto das conversas (esse fica só no índice de busca, veja abaixo). Só acumula com o painel ligado.
- Preços: `precos.json`. Mudança de preço vale para mensagens lidas dali em diante; para recalcular tudo, desligue, apague o SQLite e ligue de novo (perde o que já não existe nas transcrições e as marcações "Já resolvi").
- Custo é estimativa pelo preço de tabela da API, cerca de 5% abaixo do real, porque as compactações não ficam registradas.
- Tempo soma os intervalos de trabalho dentro de cada turno, com teto de 15 min por intervalo, e ignora a espera pela resposta.
- Ajustes (tema, tamanho, movimento, moeda, meta, robôs) ficam na tabela `ajuste` do SQLite e valem para todos os navegadores deste Mac.
- Robôs: `img/<n>-<camada>.webp` (corpo, braço esquerdo `be`, direito `bd`, direito levantado `ba`); o movimento é CSS.
- Versões: `novidades.json`, a mais nova primeiro. A versão do topo é a que aparece no painel; mudar a página ou esse arquivo faz as telas abertas se recarregarem.
- Dólar: PTAX de venda do Banco Central, buscada a cada hora; sem internet, vale a última guardada.
- Barra de menus: código em `barra/`; `barra/montar.sh` compila e instala em `~/Applications/Agentes do Claude.app` (início automático `net.renatoferraz.agentes-barra`); `--so-testar` só imprime o que o menu mostraria.
- Agente parado: conta desde a última gravação na conversa ou em um subagente. Gasto fora do normal: a partir de 3x a mediana do projeto, com pelo menos 4 outras sessões e US$ 10.
- Níveis dos robôs: 25, 75, 150, 300, 600 e 1000 pedidos no projeto.
- Busca: `busca.sqlite`, ao lado do histórico, guarda o texto dos seus pedidos e das respostas dos agentes (sem saídas de ferramentas), com senhas e chaves trocadas por `[oculto]`. Só este usuário do Mac pode ler. Para refazer, desligue o painel e apague os arquivos `busca.sqlite*`.
- Fila: tabela `fila` do histórico. Previsão do mês: gasto até agora mais a média dos 14 dias completos anteriores, pelos dias que faltam.
- Nome do projeto: o repositório Git em que a conversa abriu. Quem usa `raiz/grupo/projeto` escreve o nome da raiz em `raiz.txt`, na pasta dos dados (o padrão é `Desenv`).
- Divisão por projeto: em sessão aberta na pasta que reúne vários projetos, cada mensagem conta para o projeto mais citado nos últimos 10 passos do agente. A tabela `escolha` guarda os projetos que você fixou nos detalhes da sessão.
- Cópias do histórico: `copias/`, ao lado do histórico, uma por semana, as 8 mais novas. Para voltar uma: desligue o painel e ponha a cópia no lugar de `historico.sqlite` (apague antes os `-wal` e `-shm`).
- Anotar na fila: Control + Option + N, pelo app da barra de menus.

## Versões 3.4 a 3.6

- **Avisos do Mac, previsão, choque e foco** (`vigia.py`): o aviso sai pelo app da barra de menus e depende da permissão do macOS.
- **Abrir no Claude**: a fila abre `claude://code/new` com o texto e a pasta. Nada é enviado sozinho; a tarefa sai da fila quando a sua mensagem aparece no histórico.
- **Estimativa e diário** (`contas.py`): a estimativa é a faixa comum dos pedidos do projeto. Os pedidos parecidos são só referência: no teste com o histórico, não acertaram mais do que a faixa.
- **Fechamento do mês** (`contas.py` e `relatorio.py`): tela em Uso, com PDF e CSV. Entregas são pull requests aceitos, contados na data em que foram abertos.
- **Conquistas**: calculadas do histórico a cada consulta; a chave `medalhas` guarda só o que já foi comemorado.

## Versão 3.7: limites, contexto e servidor

- **Limites do plano** (`conta.py`): vêm de `cachedUsageUtilization`, no `~/.claude.json`, que o próprio Claude Code atualiza. O painel não lê nem usa o login. Depois que uma janela vira, aparece `…` até o Claude ler de novo.
- **Contexto**: tokens da última resposta da conversa divididos pela janela do modelo (400 mil; 1 milhão quando passa disso). Depois de uma compactação, vale o tamanho que sobrou.
- **Conta**: `claude auth status`. Desconectar grava `conta=fora` nos ajustes e só esconde os dados; não sai do Claude.
- **Servidor** (`envio.py` no Mac, `nuvem.py` e `entrar.html` no servidor): o Mac manda respostas prontas, só o que mudou, a cada 10 segundos. O filtro é um só (`peneira`): todo texto é barrado, a não ser o dos campos em `TEXTOS`. Instalação em `servidor/LEIA-ME.md`.
- A chave do envio fica em `servidor.json`, ao lado do histórico, legível só por este usuário. A senha não é guardada no Mac.

## Versão 3.8: local ou remoto

- **Modo** (`servidor.json`, chave `modo`): em `local`, nada é enviado. Em `remoto`, `localhost:4777` leva ao servidor enquanto ele estiver recebendo; se o envio falhar por 2 minutos, volta a abrir o painel daqui. `localhost:4777/?local` sempre abre o daqui.
- **Repasse**: o Mac mantém um pedido aberto em `/envio/espera`; o servidor entrega por ali os pedidos da página e recebe a resposta em `/envio/resposta`. Nenhuma porta é aberta no Mac. Só valem os caminhos em `LER` e `MEXER` (`envio.py`). As respostas ficam só na memória do servidor.
- **Conversa terminada** chega sem texto; ele vem por `/api/item` quando você abre.
- **App para baixar**: `barra/montar.sh --pacote` gera `baixar/mac.zip`, com o painel dentro do app. Gere de novo a cada versão. Ao abrir em um Mac sem painel, ou com um mais antigo, o app instala o painel e o início automático. Com um certificado Developer ID no Mac, o app sai assinado e verificado pela Apple; sem ele, a assinatura é só local.
