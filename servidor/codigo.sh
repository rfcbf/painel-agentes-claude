#!/bin/sh
# Gera o link de 30 minutos que cria o usuário e a senha.
# O endereço fica em /etc/agentes-do-claude.env: PAINEL_URL=https://painel.exemplo.com
[ -f /etc/agentes-do-claude.env ] && . /etc/agentes-do-claude.env
cd / && exec runuser -u agentes-claude -- env PAINEL_DADOS=/var/lib/agentes-do-claude PAINEL_URL="${PAINEL_URL:-http://localhost:4778}" PYTHONDONTWRITEBYTECODE=1 python3 /opt/agentes-do-claude/nuvem.py codigo
