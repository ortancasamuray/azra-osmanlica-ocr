#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Azra arabirimini WSL içinde başlatır (BASLAT.bat çağırır).
cd /opt/azra
if ! curl -s http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
  (nohup ollama serve >/var/log/ollama.log 2>&1 &)
  sleep 2
fi
export AZRA_TARAYICI=0
exec /opt/azra/venv/bin/python /opt/azra/azra_arayuz.py
