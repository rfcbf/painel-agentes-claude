# Painel no servidor: outros casos

O passo a passo normal está no [README](../README.md#instalar-em-um-servidor). Aqui ficam as situações diferentes.

## Já uso outro proxy (nginx, Traefik)

Rode `sudo sh servidor/instalar.sh painel.exemplo.com` mesmo sem o Caddy. O serviço fica em `127.0.0.1:4778`; aponte o seu proxy para lá, com HTTPS. O proxy precisa mandar o cabeçalho `X-Forwarded-For`, usado para bloquear quem erra a senha muitas vezes, e aceitar respostas de até 30 segundos.

## Uso o túnel da Cloudflare

Aponte o túnel para o Caddy e use o segundo bloco do [`Caddyfile`](Caddyfile), que lê o endereço de quem acessa pelo cabeçalho da Cloudflare.

## O Caddy está em outra máquina ou contêiner

Diga ao serviço para ouvir na rede interna, com o IP do servidor nela:

```bash
sudo systemctl edit agentes-do-claude
```

```ini
[Service]
Environment=PAINEL_ESCUTA=192.0.2.10
```

Reinicie com `sudo systemctl restart agentes-do-claude` e feche a porta 4778 para o resto. **Nunca deixe essa porta aberta para a internet.**

## Oferecer os apps para baixar

Crie `/opt/agentes-do-claude/baixar` e coloque lá o `mac.zip` e o `windows.exe` da [página de versões](https://github.com/rfcbf/painel-agentes-claude/releases/latest). Eles aparecem em Ajustes.

## Bom saber

- Cinco senhas erradas em 15 minutos bloqueiam aquele endereço pelo mesmo tempo. A entrada vale 30 dias.
- Programa em `/opt/agentes-do-claude`, dados em `/var/lib/agentes-do-claude`, endereço em `/etc/agentes-do-claude.env`.
- Algo deu errado? `sudo journalctl -u agentes-do-claude -n 50`

## Remover

Apaga o painel do servidor e tudo o que foi enviado para ele. O histórico no seu computador não muda.

```bash
sudo systemctl disable --now agentes-do-claude
```

```bash
sudo rm -rf /opt/agentes-do-claude /var/lib/agentes-do-claude /etc/agentes-do-claude.env /etc/systemd/system/agentes-do-claude.service
```

Depois, tire o bloco do seu endereço de `/etc/caddy/Caddyfile`.
