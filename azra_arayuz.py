#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 ortancasamuray
# Bu program GNU Genel Kamu Lisansı sürüm 3 (GPL-3.0) ile dağıtılır; ayrıntılar: LICENSE.
# Not: Azra 1-Mini modeli bu lisansa tabi değildir (Apache-2.0, OttomanNLP).
"""Azra arabirimi: Osmanlıca belge okuma (OCR) ve günümüz Türkçesine çeviri.
Tarayıcıda http://127.0.0.1:7860 adresinde açılır (sadece bu bilgisayardan erişilir).
"""
import json
import os
import re
import sys
import tempfile
import time
import urllib.request

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("USE_HUB_KERNELS", "NO")

import gradio as gr
import torch
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from azra_sayfa import (crop_line, draw_overlay, load, ocr_batch,  # noqa: E402
                        pdf_to_images, reading_order, segment)

BASE = os.path.dirname(os.path.realpath(__file__))
CIKTI = os.path.join(BASE, "ciktilar")
OLLAMA = "http://127.0.0.1:11434"
CEVIRI_MODELI = "qwen3:14b"
CLAUDE_MODELI = "claude-opus-5-5"
SISTEM = (
    "Sen Osmanlı Türkçesi uzmanı bir tarihçisin. Sana Arap harfli Osmanlıca bir belgenin "
    "OCR ile okunmuş metni verilecek. Görevin metnin ANLAMINI günümüz Türkçesiyle yazmak.\n"
    "Kurallar:\n"
    "- Harf çevirisi (transliterasyon) YAPMA. Arap harfli kelimeleri Latin harfleriyle "
    "tek tek yazma; anlamı bugünkü Türkçe kelimelerle, düzgün cümleler halinde anlat.\n"
    "- Satırlar bir cümlenin parçaları olabilir; satırları birleştirip paragraf halinde yaz.\n"
    "- OCR hataları olabilir; bağlamdan doğru kelimeyi çıkarmaya çalış.\n"
    "- Anlamı çıkarılamayan satırları atla ve yerine [okunamadı] yaz; asla uydurma bilgi ekleme.\n"
    "- Özel isimleri, yer adlarını ve tarihleri koru.\n"
    "- Metinde olmayan hiçbir bilgi ekleme. Metin hakkında yorum, özet, tahmin veya açıklama "
    "yazma (\"Bu metin ... içeriyor\" gibi cümleler YASAK).\n"
    "- Metnin çoğu anlamsızsa sadece anlaşılan kısa parçaları çevir, gerisi için [okunamadı] yaz.\n"
    "- Sadece çeviriyi yaz."
)

# Modele nasıl çeviri yapacağını gösteren örnek (harf çevirisi değil, anlam çevirisi)
ORNEK = [
    {"role": "user", "content": "دره طوقان سفهسى بلديه جهلن منيم سواس"},
    {"role": "assistant", "content": "[okunamadı]"},
]

# Türk alfabesi + şapkalı harfler; bunların dışında harf içeren satır harf çevirisidir
_TR_DISI = re.compile(r"[^\sA-Za-zÇĞİÖŞÜçğıöşüÂÎÛâîû0-9.,;:!?()\[\]\"'’“”«»\-–—/%&#*]")


def temizle(metin):
    """Türk alfabesi dışında karakter içeren (harf çevirisi kalmış) satırları [okunamadı] yapar."""
    cikti = []
    for s in metin.splitlines():
        if _TR_DISI.search(s):
            s = "[okunamadı]"
        if s == "[okunamadı]" and cikti and cikti[-1] == s:
            continue
        cikti.append(s)
    return "\n".join(cikti).strip()


_azra = {}


def ollama_unload():
    """Ekran kartı belleğini OCR'a bırakmak için çeviri modelini bellekten çıkar."""
    try:
        req = urllib.request.Request(f"{OLLAMA}/api/generate", method="POST",
                                     data=json.dumps({"model": CEVIRI_MODELI, "keep_alive": 0}).encode())
        urllib.request.urlopen(req, timeout=30).read()
    except Exception:
        pass


def azra_to(device):
    if "model" in _azra:
        _azra["model"].to(device)
        if device == "cpu":
            torch.cuda.empty_cache()


def get_azra():
    if "model" not in _azra:
        processor, model, dev = load()
        _azra.update(processor=processor, model=model, dev=dev)
    else:
        azra_to(_azra["dev"])
    return _azra["processor"], _azra["model"], _azra["dev"]


def oku(dosyalar, progress=gr.Progress()):
    if not dosyalar:
        raise gr.Error("Önce bir PDF veya görsel seçin.")
    ollama_unload()
    os.makedirs(CIKTI, exist_ok=True)
    outdir = os.path.join(CIKTI, time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(outdir)
    device = "cuda:0" if torch.cuda.is_available() else "cpu"

    progress(0, desc="Sayfalar hazırlanıyor...")
    with tempfile.TemporaryDirectory() as tmp:
        pages = []
        for f in dosyalar:
            if f.lower().endswith(".pdf"):
                pages += pdf_to_images(f, tempfile.mkdtemp(dir=tmp))
            else:
                pages.append(f)
        progress(0.05, desc=f"{len(pages)} sayfada satırlar bulunuyor (Kraken)...")
        segs = segment(pages, tmp, device)
        progress(0.25, desc="Azra modeli yükleniyor...")
        processor, model, dev = get_azra()

        galeri, bolumler = [], []
        for n, (p, lines) in enumerate(zip(pages, segs), 1):
            progress(0.25 + 0.75 * (n - 1) / len(pages), desc=f"Sayfa {n}/{len(pages)} okunuyor...")
            page = Image.open(p).convert("RGB")
            items = reading_order([c for c in (crop_line(page, l) for l in lines) if c])
            texts = ocr_batch(processor, model, dev, [c[0] for c in items], 16) if items else []
            kontrol = os.path.join(outdir, f"sayfa_{n:03d}_kontrol.jpg")
            draw_overlay(page, items, kontrol)
            galeri.append((kontrol, f"Sayfa {n} ({len(items)} satır)"))
            bolumler.append(f"=== Sayfa {n} ===\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(texts, 1)))

    metin = "\n\n".join(bolumler)
    yol = os.path.join(outdir, "osmanlica_metin.txt")
    with open(yol, "w", encoding="utf-8") as f:
        f.write(metin + "\n")
    azra_to("cpu")  # çeviri modeline yer aç
    return galeri, metin, yol, outdir


MOTOR_YEREL = f"Yerel: {CEVIRI_MODELI} (ücretsiz, metin dışarı çıkmaz)"
MOTOR_CLAUDE = f"Claude API: {CLAUDE_MODELI} (daha iyi, ücretli, metin Anthropic'e gider)"

SISTEM_CLAUDE = (
    "Sen Osmanlı Türkçesi ve Osmanlı diplomatikası (belge bilimi) konusunda uzman bir "
    "tarihçisin. Sana Arap harfli Osmanlıca bir arşiv belgesinin otomatik OCR ile okunmuş "
    "metni verilecek. Satırlar bir sayfadaki okuma sırasıyla birleştirildi; OCR hataları, "
    "eksik harfler, karışmış satırlar ve bazen modelin uydurduğu anlamsız parçalar içerebilir. "
    "Belge müsvedde ise üstü çizili kelimeler ve satır arası eklemeler de karışmış olabilir.\n\n"
    "Görevin, metnin anlamını günümüz Türkçesiyle, düzgün cümleler halinde yazmak. "
    "Harf çevirisi (transliterasyon) yapma ve Türk alfabesi dışında işaret kullanma. "
    "Bağlamdan güvenle çıkarabildiğin kelimeleri düzelterek çevir; özel isim, yer adı, tarih "
    "ve sayıları koru. Anlamı güvenle çıkaramadığın kısımlar için tahmin üretme, yerine "
    "[okunamadı] yaz: bu metni bir araştırmacı kaynak olarak kullanacak, uydurma bir cümle "
    "boş bırakılmış bir yerden çok daha zararlı. Sadece çeviriyi yaz; giriş, açıklama veya "
    "metin hakkında yorum ekleme."
)


def _ollama_akis(govde):
    body = {"model": CEVIRI_MODELI, "stream": True, "think": False, "keep_alive": "10m",
            "options": {"temperature": 0.2, "num_ctx": 8192},
            "messages": [{"role": "system", "content": SISTEM}] + ORNEK +
                        [{"role": "user", "content": govde}]}
    req = urllib.request.Request(f"{OLLAMA}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            for satir in r:
                if satir.strip():
                    yield json.loads(satir).get("message", {}).get("content", "")
    except Exception as e:
        raise gr.Error(f"Çeviri modeline ulaşılamadı (Ollama çalışıyor mu?): {e}")


def _claude_akis(govde, anahtar):
    import anthropic
    # Anahtar girilmediyse ANTHROPIC_API_KEY ortam değişkeni veya `ant auth login` profili kullanılır.
    client = anthropic.Anthropic(api_key=anahtar.strip()) if anahtar and anahtar.strip() \
        else anthropic.Anthropic()
    try:
        with client.beta.messages.stream(
            model=CLAUDE_MODELI,
            max_tokens=64000,
            output_config={"effort": "high"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SISTEM_CLAUDE,
            messages=[{"role": "user", "content": govde}],
        ) as stream:
            for parca in stream.text_stream:
                yield parca
            son = stream.get_final_message()
        if son.stop_reason == "refusal":
            yield "\n[Claude bu bölümü çevirmeyi reddetti.]"
        elif son.stop_reason == "max_tokens":
            yield "\n[Çeviri uzunluk sınırında kesildi.]"
    except anthropic.AuthenticationError:
        raise gr.Error("Claude API anahtarı geçersiz veya tanımlı değil. Anahtar alanını doldurun "
                       "ya da ANTHROPIC_API_KEY ortam değişkenini ayarlayın.")
    except anthropic.PermissionDeniedError:
        raise gr.Error("Bu API anahtarının bu modele erişim izni yok.")
    except anthropic.RateLimitError:
        raise gr.Error("Claude API hız sınırına takıldı, biraz sonra tekrar deneyin.")
    except anthropic.APIStatusError as e:
        raise gr.Error(f"Claude API hatası ({e.status_code}): {e.message}")
    except anthropic.APIConnectionError:
        raise gr.Error("Claude API'ye bağlanılamadı. İnternet bağlantısını kontrol edin.")
    except TypeError:  # kimlik bilgisi hiç yoksa SDK istemciyi kuramaz
        raise gr.Error("Claude API anahtarı bulunamadı. Anahtar alanına girin ya da "
                       "ANTHROPIC_API_KEY ortam değişkenini ayarlayın.")


def cevir(metin, outdir, motor=MOTOR_YEREL, anahtar=""):
    if not metin or not metin.strip():
        raise gr.Error("Önce 'Okuma' sayfasında bir belge okutun (veya metni yapıştırın).")
    claude = motor == MOTOR_CLAUDE
    if not claude:
        azra_to("cpu")
    parcalar = [p for p in re.split(r"(?m)^(?==== Sayfa \d+ ===)", metin) if p.strip()]
    sonuc = ""
    for parca in parcalar:
        baslik = re.match(r"=== Sayfa \d+ ===", parca)
        govde = parca[baslik.end():] if baslik else parca
        govde = re.sub(r"(?m)^\d+\.\s*", "", govde)  # satır numaralarını at
        # tek başına sayı/işaret olan ve 2 harften kısa satırları at, kalanları tek paragraf yap
        satirlar = [s.strip() for s in govde.splitlines()
                    if len(re.sub(r"[\W\d_]", "", s)) >= 2]
        govde = " ".join(satirlar)
        if baslik:
            sonuc += f"\n### {baslik.group(0).strip('= ')}\n\n"
        if not govde:
            continue
        onceki, sayfa = sonuc, ""
        akis = _claude_akis(govde, anahtar) if claude else _ollama_akis(govde)
        for p in akis:
            sayfa += p
            yield (onceki + sayfa).strip(), None
        sonuc = onceki + temizle(sayfa) + "\n"
        yield sonuc.strip(), None
    yol = os.path.join(outdir or tempfile.mkdtemp(), "ceviri.txt")
    with open(yol, "w", encoding="utf-8") as f:
        f.write(sonuc.strip() + "\n")
    yield sonuc.strip(), yol


with gr.Blocks(title="Azra — Osmanlıca OCR") as app:
    gr.Markdown("# Azra — Osmanlıca belge okuyucu\nPDF veya sayfa görseli yükleyin, okutun; "
                "ardından **Günümüz Türkçesi** sayfasından çevirin.")
    outdir = gr.State("")
    with gr.Tabs() as sekmeler:
        with gr.Tab("1. Okuma (OCR)", id="ocr"):
            with gr.Row():
                with gr.Column(scale=1):
                    dosya = gr.File(label="PDF veya görsel", file_count="multiple", type="filepath",
                                    file_types=[".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"])
                    oku_btn = gr.Button("Oku", variant="primary")
                    indir1 = gr.File(label="Osmanlıca metni indir")
                    gr.Markdown("**Not:** Satırlar kontrol görselinde numaralıdır; metindeki numaralar "
                                "aynıdır. Model küçük parçalarda uydurma metin üretebilir, kontrol edin. "
                                "Metni çeviriden önce elle düzeltebilirsiniz.")
                with gr.Column(scale=2):
                    galeri = gr.Gallery(label="Bulunan satırlar", columns=1, height=700,
                                        object_fit="contain", preview=True)
            metin = gr.Textbox(label="Osmanlıca metin (düzenlenebilir)", lines=20, rtl=True,
                               buttons=["copy"])
            gec_btn = gr.Button("Çeviriye geç →")
        with gr.Tab("2. Günümüz Türkçesi", id="ceviri"):
            with gr.Row():
                motor = gr.Radio([MOTOR_YEREL, MOTOR_CLAUDE], value=MOTOR_YEREL,
                                 label="Çeviri motoru")
                anahtar = gr.Textbox(label="Claude API anahtarı (isteğe bağlı)", type="password",
                                     placeholder="sk-ant-... (boşsa ANTHROPIC_API_KEY kullanılır)",
                                     visible=False)
            cevir_btn = gr.Button("Çevir", variant="primary")
            ceviri = gr.Markdown(label="Çeviri")
            indir2 = gr.File(label="Çeviriyi indir")
            gr.Markdown("*Çeviri OCR hatalarını taşır; [okunamadı] işaretli yerler anlamı "
                        "çıkarılamayan kısımlardır. Akademik kullanım için uzman kontrolü gerekir. "
                        "API anahtarı hiçbir yere kaydedilmez, sadece bu oturumda kullanılır.*")

    gr.Markdown("<small>Azra arabirimi © 2026 ortancasamuray — "
                "[GNU GPL v3.0](https://www.gnu.org/licenses/gpl-3.0.html) lisanslı özgür yazılım. "
                "Azra 1-Mini modeli: Apache-2.0 ([OttomanNLP](https://huggingface.co/OttomanNLP/Azra-1-Mini-0.8b)); "
                "Kraken: Apache-2.0; qwen3: Apache-2.0.</small>")

    oku_btn.click(oku, inputs=dosya, outputs=[galeri, metin, indir1, outdir])
    gec_btn.click(lambda: gr.Tabs(selected="ceviri"), outputs=sekmeler)
    motor.change(lambda m: gr.Textbox(visible=(m == MOTOR_CLAUDE)), inputs=motor, outputs=anahtar)
    cevir_btn.click(cevir, inputs=[metin, outdir, motor, anahtar], outputs=[ceviri, indir2])

if __name__ == "__main__":
    app.queue().launch(server_name=os.environ.get("AZRA_HOST", "127.0.0.1"), server_port=7860,
                       inbrowser=os.environ.get("AZRA_TARAYICI", "1") == "1",
                       share=False, allowed_paths=[CIKTI])
