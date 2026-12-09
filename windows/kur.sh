#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Azra OCR - WSL (Ubuntu) içinde tüm paketleri indirip kurar. KUR.bat tarafından root olarak çalıştırılır.
set -euo pipefail
HEDEF=/opt/azra
KAYNAK="$(cd "$(dirname "$0")" && pwd)"
KOK="$(cd "$KAYNAK/.." && pwd)"
export DEBIAN_FRONTEND=noninteractive

adim() { echo; echo "==== $* ===="; }

adim "1/7 Sistem paketleri (Python, poppler, curl)"
apt-get update -q
apt-get install -y -q python3 python3-venv python3-pip poppler-utils curl ca-certificates zstd

adim "2/7 Uygulama dosyaları $HEDEF klasörüne kopyalanıyor"
mkdir -p "$HEDEF"
cp "$KOK"/azra_ocr.py "$KOK"/azra_sayfa.py "$KOK"/azra_arayuz.py "$KAYNAK"/baslat.sh "$HEDEF"/
chmod +x "$HEDEF"/*.py "$HEDEF"/baslat.sh

# NVIDIA ekran kartı varsa CUDA'lı PyTorch, yoksa işlemci (CPU) sürümü
if command -v nvidia-smi >/dev/null 2>&1 || [ -x /usr/lib/wsl/lib/nvidia-smi ]; then
  TORCH_INDEX=https://download.pytorch.org/whl/cu128; echo "NVIDIA ekran kartı bulundu: CUDA sürümü kurulacak."
else
  TORCH_INDEX=https://download.pytorch.org/whl/cpu; echo "NVIDIA ekran kartı bulunamadı: CPU sürümü kurulacak (yavaş çalışır)."
fi

adim "3/7 Azra ortamı (PyTorch, transformers, Gradio, Anthropic)"
python3 -m venv "$HEDEF/venv"
"$HEDEF/venv/bin/pip" install -q --upgrade pip
"$HEDEF/venv/bin/pip" install -q torch==2.11.0 torchvision==0.26.0 --index-url "$TORCH_INDEX"
"$HEDEF/venv/bin/pip" install -q transformers==5.27.0 accelerate==1.16.0 qwen-vl-utils==0.0.14 \
  pillow huggingface_hub gradio==6.33.0 anthropic==2.18.0

adim "4/7 Kraken ortamı (satır bulma)"
python3 -m venv "$HEDEF/kraken-venv"
"$HEDEF/kraken-venv/bin/pip" install -q --upgrade pip
"$HEDEF/kraken-venv/bin/pip" install -q kraken==7.3

adim "5/7 Azra 1-Mini modeli indiriliyor (~1,7 GB)"
HF_HUB_DISABLE_TELEMETRY=1 "$HEDEF/venv/bin/hf" download OttomanNLP/Azra-1-Mini-0.8b --local-dir "$HEDEF/model"

adim "6/7 Ollama ve çeviri modeli qwen3:14b (~9,3 GB)"
if ! command -v ollama >/dev/null 2>&1; then
  curl -fsSL https://ollama.com/install.sh | sh
fi
if ! curl -s http://127.0.0.1:11434/api/version >/dev/null; then
  (nohup ollama serve >/var/log/ollama.log 2>&1 &)
  for i in $(seq 30); do curl -s http://127.0.0.1:11434/api/version >/dev/null && break; sleep 1; done
fi
ollama pull qwen3:14b

adim "7/7 Kontrol"
"$HEDEF/venv/bin/python" -c "import torch; print('PyTorch', torch.__version__, '| GPU:', torch.cuda.is_available())"
"$HEDEF/kraken-venv/bin/kraken" --version
ls "$HEDEF/model/model.safetensors" >/dev/null && echo "Azra modeli hazır."
echo
echo "KURULUM TAMAMLANDI. Başlatmak için BASLAT.bat dosyasına çift tıklayın."
