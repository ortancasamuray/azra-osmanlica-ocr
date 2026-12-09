#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Azra Osmanlıca OCR - Debian / Ubuntu kurulum betiği
#
# Kullanım:
#   ./kur-debian.sh                 # etkileşimli kurulum (~/ai/azra)
#   ./kur-debian.sh -y              # tüm sorulara "evet"
#   ./kur-debian.sh --ceviri-yok    # Ollama ve qwen3:14b kurulmaz (sadece Claude API çevirisi)
#   AZRA_DIR=/baska/yer ./kur-debian.sh
#
# Normal kullanıcı olarak çalıştırın; sistem paketleri için sudo parolası istenir.
set -euo pipefail

AZRA_DIR="${AZRA_DIR:-$HOME/ai/azra}"
KAYNAK="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EVET=0
CEVIRI=1
for a in "$@"; do
  case "$a" in
    -y|--evet) EVET=1 ;;
    --ceviri-yok) CEVIRI=0 ;;
    -h|--yardim) sed -n '3,11p' "$0"; exit 0 ;;
    *) echo "Bilinmeyen seçenek: $a"; exit 1 ;;
  esac
done

adim() { echo; echo -e "\e[1;34m==== $* ====\e[0m"; }
sor() {  # sor "soru" -> 0=evet
  [ "$EVET" = 1 ] && return 0
  read -r -p "$1 [E/h] " c; [[ -z "$c" || "$c" =~ ^[EeYy] ]]
}

[ "$(id -u)" = 0 ] && { echo "Bu betiği root olarak değil, normal kullanıcı olarak çalıştırın."; exit 1; }
command -v apt-get >/dev/null || { echo "Bu betik Debian/Ubuntu (apt) içindir."; exit 1; }
for f in azra_ocr.py azra_sayfa.py azra_arayuz.py; do
  [ -f "$KAYNAK/$f" ] || { echo "$f bulunamadı; betiği depo klasöründen çalıştırın."; exit 1; }
done

echo "Azra Osmanlıca OCR kurulacak: $AZRA_DIR"
echo "İndirilecek: ~5 GB (PyTorch, Kraken, Azra modeli)$([ $CEVIRI = 1 ] && echo ' + ~9,3 GB (qwen3:14b çeviri modeli)')"
sor "Devam edilsin mi?" || exit 0

adim "1/7 Sistem paketleri"
GEREKLI=(python3 python3-venv python3-pip poppler-utils curl ca-certificates)
EKSIK=()
for p in "${GEREKLI[@]}"; do dpkg -s "$p" >/dev/null 2>&1 || EKSIK+=("$p"); done
if [ ${#EKSIK[@]} -gt 0 ]; then
  echo "Kurulacak: ${EKSIK[*]}"
  sudo apt-get update -q
  sudo apt-get install -y -q "${EKSIK[@]}"
else
  echo "Hepsi zaten kurulu."
fi

adim "2/7 Uygulama dosyaları"
mkdir -p "$AZRA_DIR"
if [ "$(realpath "$KAYNAK")" != "$(realpath "$AZRA_DIR")" ]; then
  cp "$KAYNAK"/azra_ocr.py "$KAYNAK"/azra_sayfa.py "$KAYNAK"/azra_arayuz.py "$KAYNAK"/README.md "$KAYNAK"/LICENSE "$AZRA_DIR"/
fi
echo "Dosyalar: $AZRA_DIR"

if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
  TORCH_INDEX=https://download.pytorch.org/whl/cu128
  echo "NVIDIA ekran kartı bulundu: CUDA'lı PyTorch kurulacak."
else
  TORCH_INDEX=https://download.pytorch.org/whl/cpu
  echo "NVIDIA ekran kartı/sürücüsü bulunamadı: CPU sürümü kurulacak (yavaş çalışır)."
fi

adim "3/7 Azra ortamı (PyTorch, transformers, Gradio, anthropic)"
[ -x "$AZRA_DIR/venv/bin/python" ] || python3 -m venv "$AZRA_DIR/venv"
"$AZRA_DIR/venv/bin/pip" install -q --upgrade pip
"$AZRA_DIR/venv/bin/pip" install -q torch==2.11.0 torchvision==0.26.0 --index-url "$TORCH_INDEX"
"$AZRA_DIR/venv/bin/pip" install -q transformers==5.27.0 accelerate==1.16.0 qwen-vl-utils==0.0.14 \
  pillow huggingface_hub gradio==6.33.0 anthropic==2.18.0

adim "4/7 Kraken ortamı (satır bulma)"
[ -x "$AZRA_DIR/kraken-venv/bin/python" ] || python3 -m venv "$AZRA_DIR/kraken-venv"
"$AZRA_DIR/kraken-venv/bin/pip" install -q --upgrade pip
"$AZRA_DIR/kraken-venv/bin/pip" install -q kraken==7.3

adim "5/7 Azra 1-Mini modeli (~1,7 GB, Apache-2.0, OttomanNLP)"
HF_HUB_DISABLE_TELEMETRY=1 "$AZRA_DIR/venv/bin/hf" download OttomanNLP/Azra-1-Mini-0.8b \
  --local-dir "$AZRA_DIR/model"

adim "6/7 Çeviri modeli (Ollama + qwen3:14b)"
if [ "$CEVIRI" = 1 ]; then
  if ! command -v ollama >/dev/null 2>&1; then
    if sor "Ollama kurulu değil. Resmi kurulum betiğiyle (ollama.com) kurulsun mu?"; then
      curl -fsSL https://ollama.com/install.sh | sh
    else
      echo "Ollama atlandı; yerel çeviri çalışmaz (Claude API kullanılabilir)."; CEVIRI=0
    fi
  fi
  if [ "$CEVIRI" = 1 ]; then
    if ! curl -s http://127.0.0.1:11434/api/version >/dev/null; then
      (nohup ollama serve >/dev/null 2>&1 &)
      for i in $(seq 30); do curl -s http://127.0.0.1:11434/api/version >/dev/null && break; sleep 1; done
    fi
    ollama pull qwen3:14b
  fi
else
  echo "Atlandı (--ceviri-yok)."
fi

adim "7/7 Komutlar ve menü kısayolu"
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
for k in ocr sayfa arayuz; do
  printf '#!/bin/sh\nexec "%s/venv/bin/python" "%s/azra_%s.py" "$@"\n' "$AZRA_DIR" "$AZRA_DIR" "$k" \
    > "$HOME/.local/bin/azra-$k"
  chmod +x "$HOME/.local/bin/azra-$k"
done
cat > "$HOME/.local/share/applications/azra-arayuz.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Azra Osmanlıca OCR
Comment=Osmanlıca belge okuma ve günümüz Türkçesine çeviri
Exec=$HOME/.local/bin/azra-arayuz
Icon=accessories-dictionary
Terminal=false
Categories=Office;
EOF
MASAUSTU="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
if [ -n "$MASAUSTU" ] && [ -d "$MASAUSTU" ] && [ "$MASAUSTU" != "$HOME" ]; then
  cp "$HOME/.local/share/applications/azra-arayuz.desktop" "$MASAUSTU/"
  chmod +x "$MASAUSTU/azra-arayuz.desktop"
  command -v gio >/dev/null && gio set "$MASAUSTU/azra-arayuz.desktop" metadata::trusted true 2>/dev/null || true
  echo "Masaüstü kısayolu: $MASAUSTU/azra-arayuz.desktop"
fi
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *)
  echo "UYARI: ~/.local/bin PATH'te değil. ~/.profile'a şunu ekleyin:  export PATH=\"\$HOME/.local/bin:\$PATH\"";;
esac

echo
"$AZRA_DIR/venv/bin/python" -c "import torch; print('PyTorch', torch.__version__, '| GPU:', torch.cuda.is_available())"
"$AZRA_DIR/kraken-venv/bin/kraken" --version
echo
echo -e "\e[1;32mKURULUM TAMAMLANDI.\e[0m"
echo "  Arabirim : azra-arayuz   (veya menüde 'Azra Osmanlıca OCR')"
echo "  Sayfa OCR: azra-sayfa belge.pdf"
echo "  Satır OCR: azra-ocr satir.png"
