<div align="center">

<img src="docs/imagens/robo.webp" width="130" alt="Robô azul do Agentes do Claude">

# Agentes do Claude

**Saiba qual agente do Claude Code está esperando você, qual está trabalhando e quanto cada um custou.**

[![Versão](https://img.shields.io/github/v/release/rfcbf/painel-agentes-claude?label=vers%C3%A3o&color=6cc02b)](https://github.com/rfcbf/painel-agentes-claude/releases/latest)
[![CI](https://github.com/rfcbf/painel-agentes-claude/actions/workflows/ci.yml/badge.svg)](https://github.com/rfcbf/painel-agentes-claude/actions/workflows/ci.yml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue)](LICENSE)

[Instalar no Mac](#mac) · [Instalar no Windows](#windows) · [Experimentar sem instalar](#experimente-sem-instalar) · [Ver no celular](#ver-no-celular) · [English](README.en.md)

<img src="docs/imagens/agora.webp" alt="Tela Agora: dois agentes esperam uma resposta e dois estão trabalhando">

</div>

> As imagens desta página usam dados inventados.

## O que ele faz

- **Agora:** quem espera você, com a pergunta que o agente fez; quem trabalha, com a lista de tarefas e a previsão de término; e quem terminou sem você ver.
- **Telão:** tudo em tela cheia, para deixar em um monitor.
- **Uso:** custo, tempo e tokens por dia, projeto e modelo, com meta do mês e fechamento em PDF e CSV.
- **Limites e contexto:** quanto falta das 5 horas e da semana do seu plano, e quanto da conversa já está cheia.
- **Fila:** anote a próxima tarefa e abra no Claude com o texto pronto. Nada é enviado sozinho.
- **Buscar:** ache qualquer conversa antiga pelo texto.
- **Avisos:** o computador avisa quando um agente para, termina ou mexe no mesmo arquivo que outro.
- **Barra de menus do Mac e barra de tarefas do Windows:** o resumo a um clique.
- **Robôs:** cada projeto tem o seu, que sobe de nível conforme você usa.

<img src="docs/imagens/robos.webp" alt="Os dez robôs, um para cada projeto">

### Telão

<img src="docs/imagens/telao.webp" alt="Telão com os agentes, os que terminaram e o gráfico das últimas 24 horas">

### Uso

<img src="docs/imagens/uso.webp" alt="Tela Uso com o custo de cada dia, separado por modelo">

### Modo escuro

<img src="docs/imagens/escuro.webp" alt="Tela Agora no modo escuro">

### Celular

<img src="docs/imagens/celular.webp" alt="Telas Agora, detalhes de um agente e Uso no celular">

### Barra de menus do Mac e barra de tarefas do Windows

<img src="docs/imagens/barra-mac.webp" height="430" alt="Janela da barra de menus do Mac, clara e escura"> <img src="docs/imagens/barra-windows.webp" height="430" alt="Janela da barra de tarefas do Windows">

## Do que você precisa

- O [Claude Code](https://claude.com/claude-code), usado pelo **app do Claude** para computador.
- **Mac** com macOS 15 ou mais novo, ou **Windows** 10 ou 11 de 64 bits.

A tela Agora mostra as conversas abertas no app do Claude. As do Claude Code no terminal entram só em Uso.

## Instalar

### Mac

1. Baixe o **`mac.zip`** na [página de versões](https://github.com/rfcbf/painel-agentes-claude/releases/latest) e abra.
2. Arraste **Agentes do Claude** para a pasta **Aplicativos**.
3. Abra o app. Se o macOS oferecer as ferramentas de linha de comando, instale e abra o app de novo.
4. Clique no robô, na barra de menus, e em **Abrir o painel**. O endereço é <http://localhost:4777>.

O app é assinado e verificado pela Apple.

### Windows

1. Baixe o **`windows.exe`** na [página de versões](https://github.com/rfcbf/painel-agentes-claude/releases/latest) e abra.
2. Se aparecer o aviso azul "O Windows protegeu o computador", clique em **Mais informações** e em **Executar assim mesmo**. Ele aparece porque o programa ainda não tem assinatura.
3. Clique no robô, na barra de tarefas, e abra o painel em <http://localhost:4777>.

> A versão do Windows passa por testes automáticos a cada mudança, mas ainda foi pouco usada no dia a dia. Achou um problema? [Conte aqui](https://github.com/rfcbf/painel-agentes-claude/issues).

### Pelo código

Só precisa do Python 3.9 ou mais novo, sem instalar mais nada:

```bash
git clone https://github.com/rfcbf/painel-agentes-claude.git
cd painel-agentes-claude
python3 servidor.py
```

Para compilar e instalar o app do Mac, com o Xcode instalado: `./barra/montar.sh`

Na primeira vez, o painel lê as conversas que já existem. Com muito histórico, isso leva alguns minutos.

## Experimente sem instalar

Abre o painel com conversas inventadas, as mesmas das imagens. Ele não lê nada do seu computador e apaga tudo ao fechar.

```bash
python3 demo/demo.py
```

Depois, abra <http://localhost:4795>.

## Configurar

Quase tudo fica em **Ajustes**, dentro do painel:

| O quê | Onde |
| --- | --- |
| Tema, tamanho do texto e movimento | Aparência |
| Dólar ou real | Valores |
| Quando avisar | Avisos |
| Robô de cada projeto | Robôs |
| Só neste computador ou também em um servidor seu | Local ou remoto |

### Nome dos projetos

O nome do projeto é o do repositório Git em que a conversa foi aberta. Se você abre o Claude em uma pasta com vários repositórios, cada mensagem conta para o projeto em que o agente mexeu.

Quem organiza as pastas como `~/Codigo/Clientes/loja` pode dizer o nome da raiz. No Mac:

```bash
echo Codigo > "$HOME/Library/Application Support/PainelAgentes/raiz.txt"
```

No Windows, crie o mesmo arquivo em `%LOCALAPPDATA%\PainelAgentes`. Vale quando o painel reiniciar.

### Variáveis, para quem roda pelo código

| Variável | Para que serve | Padrão |
| --- | --- | --- |
| `PORT` | Porta do painel | `4777` |
| `PAINEL_DADOS` | Pasta do histórico | `PainelAgentes`, na pasta de dados do sistema |
| `PAINEL_RAIZ` | O mesmo que `raiz.txt` | `Desenv` |

### Preços

O custo é uma **estimativa** pelo preço de tabela da API. Quem usa um plano Pro ou Max não paga esse valor: ele serve para comparar projetos. Os preços ficam em [`precos.json`](precos.json).

## Ver no celular

Por padrão, o painel só abre no próprio computador. Para ver de fora, instale a cópia do servidor em um Linux seu, com endereço, usuário e senha. O computador envia os dados e nenhuma porta é aberta nele.

O passo a passo está em [`servidor/LEIA-ME.md`](servidor/LEIA-ME.md).

## Privacidade

- O painel **só lê** os arquivos do Claude. Nunca altera, e não lê nem usa o seu login.
- Sem conta, sem estatística de uso, sem anúncio. A única consulta à internet é a cotação do dólar, no Banco Central.
- A busca guarda, só no seu computador, o texto dos seus pedidos e das respostas, trocando senhas e chaves reconhecidas por `[oculto]`.
- Com o servidor ligado, ficam guardados nele títulos, projetos e números. O texto das conversas só passa por ele enquanto você está com a página aberta, e não é gravado.

## Problemas comuns

**O painel não abre.** Outro programa pode estar usando a porta 4777. No Mac, o motivo fica em `~/Library/Application Support/PainelAgentes/painel.log`.

**A tela Agora está vazia.** Ela mostra as conversas do app do Claude. Abra uma por lá e espere alguns segundos.

**Os limites do plano não aparecem.** Eles vêm do Claude Code, que só os guarda depois de algum uso.

**Os avisos não chegam.** Libere em **Ajustes → Avisos** e nas notificações do sistema.

## Desinstalar

**Mac:** saia do app, rode os comandos abaixo e apague **Agentes do Claude** da pasta Aplicativos.

```bash
launchctl bootout gui/$(id -u)/net.renatoferraz.painel-agentes
```

```bash
rm -f ~/Library/LaunchAgents/net.renatoferraz.{painel-agentes,agentes-barra}.plist
```

**Windows:** Configurações → Aplicativos → Agentes do Claude → Desinstalar.

Nos dois, o histórico continua na pasta `PainelAgentes`. Apague-a se não quiser guardar.

## Para quem quer ajudar

O painel é Python puro e uma página só, sem dependências. O app do Mac é Swift e o do Windows é C#.

| Pasta | O que tem |
| --- | --- |
| `servidor.py`, `index.html` | O painel |
| `barra/` | App do Mac |
| `windows/` | App do Windows |
| `nuvem.py`, `servidor/` | Cópia para o servidor |
| `demo/` | Demonstração com dados inventados |
| `testes/` | Testes: `python3 testes/painel_teste.py` |

Os detalhes estão em [`docs/COMO-FUNCIONA.md`](docs/COMO-FUNCIONA.md). Abra uma [issue](https://github.com/rfcbf/painel-agentes-claude/issues) com a ideia ou mande um pull request para a `develop`.

## Licença

[MIT](LICENSE). Use, mude e distribua à vontade.

Projeto independente, sem ligação com a Anthropic. Claude e Claude Code são marcas da Anthropic.
