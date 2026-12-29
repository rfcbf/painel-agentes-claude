#!/bin/bash
# Compila e instala o robozinho da barra de menus, com o painel dentro.
#   --so-testar  só imprime o que o menu mostraria
#   --fotos X    desenha as janelas em X, com dados inventados
#   --pacote     gera baixar/mac.zip, para instalar em outro Mac
set -euo pipefail
cd "$(dirname "$0")"
APP="$HOME/Applications/Agentes do Claude.app"; ID=net.renatoferraz.agentes-barra
V="$(/usr/bin/python3 -c "import json;print(json.load(open('../novidades.json'))[0]['versao'])")"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
B="$T/Agentes do Claude.app/Contents"; mkdir -p "$B/MacOS" "$B/Resources"
for a in arm64 x86_64; do swiftc -O -swift-version 5 -target $a-apple-macos15 *.swift -o "$T/$a" & done; wait
lipo -create "$T/arm64" "$T/x86_64" -output "$B/MacOS/agentes-barra"
mkdir "$B/Resources/painel"; (cd ..; cp -R *.py *.html *.json img "$B/Resources/painel/")
cp robos/*.png "$B/Resources/"
xcrun actool "$PWD/Robo.icon" --compile "$B/Resources" --app-icon Robo --platform macosx --minimum-deployment-target 15.0 \
  --output-partial-info-plist "$T/icone.plist" >/dev/null
cat > "$B/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>$ID</string>
<key>CFBundleName</key><string>Agentes do Claude</string>
<key>CFBundleExecutable</key><string>agentes-barra</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleIconFile</key><string>Robo</string>
<key>CFBundleIconName</key><string>Robo</string>
<key>CFBundleShortVersionString</key><string>$V</string>
<key>CFBundleVersion</key><string>$V</string>
<key>LSMinimumSystemVersion</key><string>15.0</string>
<key>LSUIElement</key><true/>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
P
plutil -lint -s "$B/Info.plist"
# Com o certificado Developer ID no Mac, assina com ele; sem, a assinatura é só local
QUEM="$(security find-identity -v -p codesigning | awk '/Developer ID Application/{print $2; exit}')"
if [ -n "$QUEM" ]; then codesign --force --options runtime --timestamp --sign "$QUEM" "$T/Agentes do Claude.app"
else codesign --force --options runtime --sign - "$T/Agentes do Claude.app"; fi
codesign --verify --strict "$T/Agentes do Claude.app"
[ "${1:-}" = "--so-testar" ] && { "$B/MacOS/agentes-barra" --teste; exit; }
[ "${1:-}" = "--fotos" ] && { "$B/MacOS/agentes-barra" --fotos "$2"; exit; }
if [ "${1:-}" = "--pacote" ]; then
  if [ -n "$QUEM" ]; then  # a Apple verifica o app e o recibo vai grudado nele; sem isso, não gera o pacote
    CH="$(ls "$HOME"/.appstoreconnect/private_keys/AuthKey_*.p8 | head -1)"; ID_CH="$(basename "$CH" .p8)"
    : "${ASC_ISSUER:=$(cat "$HOME/.appstoreconnect/issuer" 2>/dev/null || true)}"
    [ -n "$ASC_ISSUER" ] || { echo "falta o Issuer ID em ~/.appstoreconnect/issuer"; exit 1; }
    ditto -c -k --keepParent "$T/Agentes do Claude.app" "$T/envio.zip"
    xcrun notarytool submit "$T/envio.zip" --key "$CH" --key-id "${ID_CH#AuthKey_}" --issuer "$ASC_ISSUER" --wait --timeout 20m | tee "$T/nota.txt"
    grep -q "status: Accepted" "$T/nota.txt" || { echo "a Apple não aceitou"; exit 1; }
    xcrun stapler staple "$T/Agentes do Claude.app"; spctl --assess --type execute -v "$T/Agentes do Claude.app"
  fi
  mkdir -p ../baixar; rm -f ../baixar/mac.zip; ditto -c -k --keepParent "$T/Agentes do Claude.app" ../baixar/mac.zip
  ls -lh ../baixar/mac.zip | awk '{print "pacote:", $5}'; exit
fi
mkdir -p "$HOME/Applications"; launchctl bootout "gui/$(id -u)/$ID" 2>/dev/null || true
rm -rf "$APP"; mv "$T/Agentes do Claude.app" "$APP"
AG="$HOME/Library/LaunchAgents/$ID.plist"
cat > "$AG" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>$ID</string>
<key>ProgramArguments</key><array><string>$APP/Contents/MacOS/agentes-barra</string></array>
<key>RunAtLoad</key><true/>
<key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
<key>LimitLoadToSessionType</key><string>Aqua</string>
</dict></plist>
P
plutil -lint -s "$AG"; sleep 1; launchctl bootstrap "gui/$(id -u)" "$AG"
[ "$(defaults read $ID abrirComMac 2>/dev/null)" = 0 ] && rm -f "$AG"  # a pessoa desligou nos ajustes
echo "instalado em $APP"
