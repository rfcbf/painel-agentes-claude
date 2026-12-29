#!/bin/sh
# Instala ou atualiza a cópia do painel em um servidor Linux (Debian ou Ubuntu).
#   sudo sh servidor/instalar.sh painel.exemplo.com
set -eu
END="${1:-}"; DEST=/opt/agentes-do-claude; ENV=/etc/agentes-do-claude.env
[ "$(id -u)" = 0 ] || { echo "Rode com sudo."; exit 1; }
[ -n "$END" ] || END="$(sed -n 's#^PAINEL_URL=https://##p' "$ENV" 2>/dev/null || true)"
case "$END" in ''|*[!A-Za-z0-9.-]*) echo "Diga só o endereço, sem https://. Exemplo: sudo sh servidor/instalar.sh painel.exemplo.com"; exit 1;; esac
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null || { echo "Falta o Python 3.9 ou mais novo: sudo apt install python3"; exit 1; }
cd "$(dirname "$0")/.."

id agentes-claude >/dev/null 2>&1 || useradd --system --user-group --no-create-home --shell /usr/sbin/nologin agentes-claude
mkdir -p "$DEST"
cp -R nuvem.py envio.py relatorio.py sistema.py index.html entrar.html novidades.json img servidor "$DEST/"
chown -R root:root "$DEST"; chmod -R u=rwX,go=rX "$DEST"
NOVO=1; [ -f "$ENV" ] && NOVO=
echo "PAINEL_URL=https://$END" > "$ENV"
cp servidor/agentes-do-claude.service /etc/systemd/system/
systemctl daemon-reload; systemctl enable --quiet agentes-do-claude; systemctl restart agentes-do-claude

# HTTPS: acrescenta o endereço ao Caddy, sem mexer no que já existe
C=/etc/caddy/Caddyfile
if ! command -v caddy >/dev/null || [ ! -f "$C" ]; then
  echo "O Caddy não está instalado aqui. Instale com: sudo apt install caddy"
  echo "Depois rode este comando de novo, ou use o seu proxy com HTTPS apontando para 127.0.0.1:4778."
elif ! grep -qF "$END" "$C"; then
  cp "$C" "$C.antes-do-painel"
  printf '\n%s {\n  reverse_proxy 127.0.0.1:4778\n}\n' "$END" >> "$C"
  if caddy validate --config "$C" --adapter caddyfile >/dev/null 2>&1; then systemctl reload-or-restart caddy
  else mv "$C.antes-do-painel" "$C"; echo "O Caddy recusou a mudança, então o Caddyfile ficou como estava. Junte o bloco de servidor/Caddyfile à mão."; fi
fi

for i in 1 2 3 4 5 6 7 8 9 10; do systemctl is-active --quiet agentes-do-claude && [ -f /var/lib/agentes-do-claude/nuvem.sqlite ] && break; sleep 1; done
systemctl is-active --quiet agentes-do-claude || { echo "O serviço não ligou. Veja: journalctl -u agentes-do-claude"; exit 1; }
echo "Painel instalado em https://$END"
[ -z "$NOVO" ] || sh "$DEST/servidor/codigo.sh"
