# Painel no servidor (opcional)

Serve para ver o painel pelo celular ou por outro computador, com usuário e senha. O seu Mac ou PC envia os dados; nenhuma porta é aberta nele.

Precisa de um Linux com Python 3.9 ou mais novo (sem nenhuma dependência), um endereço seu e o Caddy, que cuida do HTTPS.

1. Crie o usuário do serviço e copie os arquivos, na pasta do projeto:

   ```bash
   sudo useradd --system --user-group --shell /usr/sbin/nologin agentes-claude
   sudo mkdir -p /opt/agentes-do-claude
   sudo cp -R nuvem.py envio.py relatorio.py sistema.py index.html entrar.html novidades.json img servidor /opt/agentes-do-claude/
   ```

2. Diga qual é o seu endereço e ligue o serviço:

   ```bash
   echo 'PAINEL_URL=https://painel.exemplo.com' | sudo tee /etc/agentes-do-claude.env
   sudo cp servidor/agentes-do-claude.service /etc/systemd/system/
   sudo systemctl daemon-reload && sudo systemctl enable --now agentes-do-claude
   ```

3. Junte o bloco de `servidor/Caddyfile` ao seu Caddyfile, com o seu endereço, e recarregue: `sudo systemctl reload caddy`.
4. Gere o link de primeiro acesso, que vale 30 minutos: `sudo sh /opt/agentes-do-claude/servidor/codigo.sh`
5. Abra o link no navegador e crie o usuário e a senha.
6. No painel do seu computador: **Ajustes → Local ou remoto → Remoto → Conectar**.

Para oferecer os apps em Ajustes, crie `/opt/agentes-do-claude/baixar` com `mac.zip` e `windows.exe`, da página de versões do projeto.

## Bom saber

- Se o Caddy estiver em outra máquina ou contêiner, defina `PAINEL_ESCUTA` no serviço com o endereço da rede interna e feche a porta 4778 para o resto. Nunca deixe essa porta aberta para a internet.
- Cinco senhas erradas em 15 minutos bloqueiam aquele endereço pelo mesmo tempo. A entrada vale 30 dias.
- Os dados ficam em `/var/lib/agentes-do-claude`.
- Esqueceu a senha: repita os passos 4 e 5.
