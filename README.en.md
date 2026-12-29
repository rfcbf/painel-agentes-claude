# Agentes do Claude

A local dashboard for Claude Code agents: who is waiting for you, who is working, what finished while you were away, and what each one cost. The interface is in Brazilian Portuguese.

<img src="docs/imagens/agora.webp" alt="Main screen, with made-up data">

- **Mac** (macOS 15+): download `mac.zip` from the [latest release](https://github.com/rfcbf/painel-agentes-claude/releases/latest), move the app to Applications and open it. Signed and notarized.
- **Windows** (10/11, 64-bit): download `windows.exe`. It is not signed yet, so choose **More info → Run anyway**.
- **From source:** `python3 servidor.py`, then open <http://localhost:4777>. Python 3.9+, no dependencies.
- **Demo with made-up data:** `python3 demo/demo.py`, then open <http://localhost:4795>.

It only reads Claude's files, runs on your computer and sends no usage statistics. Its only outside request is the US dollar rate from Brazil's Central Bank. Optionally, you can [host a copy](README.md#instalar-em-um-servidor) to follow your agents from your phone.

The full guide, in Portuguese, is in [README.md](README.md). [MIT](LICENSE) licensed. Independent project, not affiliated with Anthropic.
