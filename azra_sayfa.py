#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 ortancasamuray
# Bu program GNU Genel Kamu Lisansı sürüm 3 (GPL-3.0) ile dağıtılır; ayrıntılar: LICENSE.
# Not: Azra 1-Mini modeli bu lisansa tabi değildir (Apache-2.0, OttomanNLP).
"""Azra sayfa okuyucu: tam sayfa Osmanlıca OCR (Kraken satır bulma + Azra 1-Mini).

Kullanım:
  azra-sayfa belge.pdf            -> belge_ocr/ klasörüne çıktı
  azra-sayfa sayfa1.jpg sayfa2.png
  azra-sayfa -o cikti_klasoru belge.pdf

Çıktı klasöründe her sayfa için:
  sayfa_NNN.txt          satır satır metin (satır numaralı)
  sayfa_NNN_kontrol.jpg  bulunan satırların numaralı işaretlendiği görsel
  sayfa_NNN_satirlar/    kırpılmış satır görselleri (isteğe bağlı, --satirlar)
ve tümünü birleştiren  tum_metin.txt
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import warnings

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("USE_HUB_KERNELS", "NO")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
warnings.filterwarnings("ignore")

import torch
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from azra_ocr import load, PROMPT  # noqa: E402

BASE = os.path.dirname(os.path.realpath(__file__))
KRAKEN = os.path.join(BASE, "kraken-venv", "bin", "kraken")
MIN_W, MIN_H = 40, 12      # bundan küçük "satırlar" (leke, nokta, damga parçası) atlanır
PAD = 6                    # satır kırpımına eklenen kenar payı (px)


def pdf_to_images(pdf, outdir):
    """PDF sayfalarını en uzun kenarı ~3000 px olacak şekilde PNG'ye çevirir."""
    prefix = os.path.join(outdir, "sayfa")
    subprocess.run(["pdftoppm", "-png", "-scale-to", "3000", pdf, prefix], check=True)
    return sorted(os.path.join(outdir, f) for f in os.listdir(outdir)
                  if f.startswith("sayfa") and f.endswith(".png"))


def segment(images, tmpdir, device):
    """Kraken ile satırları bulur (sağdan sola okuma sırası). Görsel başına JSON döner."""
    cmd = [KRAKEN, "-d", device]
    outs = []
    for i, img in enumerate(images):
        out = os.path.join(tmpdir, f"seg_{i:03d}.json")
        cmd += ["-i", img, out]
        outs.append(out)
    cmd += ["segment", "-bl", "-d", "horizontal-rl"]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    result = []
    for out in outs:
        with open(out, encoding="utf-8") as f:
            result.append(json.load(f).get("lines", []))
    return result


def crop_line(page, line):
    """Satırı çokgenine göre maskeleyip kırpar ve taban çizgisine göre düzeltir."""
    poly = [tuple(p) for p in line.get("boundary") or []]
    base = line.get("baseline") or []
    if len(poly) < 3:
        return None
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    x0, y0 = max(min(xs) - PAD, 0), max(min(ys) - PAD, 0)
    x1, y1 = min(max(xs) + PAD, page.width), min(max(ys) + PAD, page.height)
    if x1 - x0 < MIN_W or y1 - y0 < MIN_H:
        return None
    region = page.crop((x0, y0, x1, y1))
    mask = Image.new("L", region.size, 0)
    ImageDraw.Draw(mask).polygon([(x - x0, y - y0) for x, y in poly], fill=255)
    # maskenin dışını kâğıt rengine (sayfanın medyan rengi) boya
    bg = tuple(int(c) for c in page.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0)))
    out = Image.new("RGB", region.size, bg)
    out.paste(region, mask=mask)
    if len(base) >= 2:
        (bx0, by0), (bx1, by1) = base[0], base[-1]
        angle = math.degrees(math.atan2(by1 - by0, bx1 - bx0))
        if angle > 90:
            angle -= 180
        elif angle < -90:
            angle += 180
        if 0.5 < abs(angle) < 30:
            out = out.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=bg)
    return out, (x0, y0, x1, y1), poly


def reading_order(items):
    """Satırları okuma sırasına dizer: yukarıdan aşağı sıralar, dikeyde örtüşenleri
    aynı sıraya alır, aynı sıradakileri sağdan sola dizer."""
    items = sorted(items, key=lambda c: (c[1][1] + c[1][3]) / 2)
    rows = []
    for it in items:
        y0, y1 = it[1][1], it[1][3]
        for row in rows:
            ry0, ry1 = row["y0"], row["y1"]
            overlap = min(y1, ry1) - max(y0, ry0)
            if overlap > 0.5 * min(y1 - y0, ry1 - ry0):
                row["items"].append(it)  # sıra aralığı büyütülmez: uzun kutular alt satırları yutmasın
                break
        else:
            rows.append({"y0": y0, "y1": y1, "items": [it]})
    rows.sort(key=lambda r: (r["y0"] + r["y1"]) / 2)
    return [it for r in rows for it in sorted(r["items"], key=lambda c: -c[1][2])]


def prep(img):
    w, h = img.size
    nw, nh = ((w + 63) // 64) * 64, ((h + 63) // 64) * 64
    return img.resize((nw, nh), Image.Resampling.LANCZOS) if (nw, nh) != (w, h) else img


def ocr_batch(processor, model, device, crops, batch_size):
    from qwen_vl_utils import process_vision_info
    processor.tokenizer.padding_side = "left"
    results = []
    for i in range(0, len(crops), batch_size):
        chunk = crops[i:i + batch_size]
        msgs = [[{"role": "user", "content": [
            {"type": "image", "image": prep(c)}, {"type": "text", "text": PROMPT}]}] for c in chunk]
        texts = [processor.apply_chat_template(m, tokenize=False, add_generation_prompt=True) for m in msgs]
        images = [process_vision_info(m)[0][0] for m in msgs]
        inputs = processor(text=texts, images=images, padding=True, return_tensors="pt").to(device)
        with torch.inference_mode():
            out = model.generate(
                **inputs, max_new_tokens=256, do_sample=False,
                repetition_penalty=1.2, no_repeat_ngram_size=3,
                pad_token_id=processor.tokenizer.pad_token_id,
                eos_token_id=processor.tokenizer.eos_token_id,
            )
        decoded = processor.batch_decode(out[:, inputs.input_ids.shape[1]:], skip_special_tokens=True)
        results += [d.strip() for d in decoded]
        print(f"  {min(i + batch_size, len(crops))}/{len(crops)} satır", file=sys.stderr)
    return results


def draw_overlay(page, items, path):
    img = page.copy()
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", max(18, page.width // 70))
    except OSError:
        font = ImageFont.load_default()
    for n, (_, box, poly) in enumerate(items, 1):
        d.line(poly + [poly[0]], fill=(220, 30, 30), width=3)
        d.text((box[2] + 4, box[1]), str(n), fill=(0, 0, 200), font=font)
    img.convert("RGB").save(path, quality=85)


def main():
    ap = argparse.ArgumentParser(description="Tam sayfa Osmanlıca OCR (Kraken + Azra 1-Mini)")
    ap.add_argument("girdiler", nargs="+", help="PDF veya görsel dosyaları")
    ap.add_argument("-o", "--cikti", help="çıktı klasörü (varsayılan: <ilk_dosya>_ocr)")
    ap.add_argument("-b", "--batch", type=int, default=16, help="aynı anda okunan satır sayısı")
    ap.add_argument("--satirlar", action="store_true", help="kırpılmış satır görsellerini de kaydet")
    args = ap.parse_args()

    for g in args.girdiler:
        if not os.path.exists(g):
            sys.exit(f"Dosya bulunamadı: {g}")
    outdir = args.cikti or os.path.splitext(args.girdiler[0])[0] + "_ocr"
    os.makedirs(outdir, exist_ok=True)
    device = "cuda:0" if torch.cuda.is_available() else "cpu"

    with tempfile.TemporaryDirectory() as tmp:
        pages = []
        for g in args.girdiler:
            if g.lower().endswith(".pdf"):
                sub = tempfile.mkdtemp(dir=tmp)
                pages += pdf_to_images(g, sub)
            else:
                pages.append(g)
        print(f"[1/3] {len(pages)} sayfada satırlar bulunuyor (Kraken)...", file=sys.stderr)
        segs = segment(pages, tmp, device)

        print("[2/3] Azra modeli yükleniyor...", file=sys.stderr)
        processor, model, dev = load()

        all_text = []
        for n, (p, lines) in enumerate(zip(pages, segs), 1):
            page = Image.open(p).convert("RGB")
            items = reading_order([c for c in (crop_line(page, l) for l in lines) if c])
            print(f"[3/3] Sayfa {n}: {len(items)} satır okunuyor...", file=sys.stderr)
            texts = ocr_batch(processor, model, dev, [c[0] for c in items], args.batch) if items else []
            stem = os.path.join(outdir, f"sayfa_{n:03d}")
            with open(stem + ".txt", "w", encoding="utf-8") as f:
                for i, t in enumerate(texts, 1):
                    f.write(f"{i}\t{t}\n")
            draw_overlay(page, items, stem + "_kontrol.jpg")
            if args.satirlar:
                ld = stem + "_satirlar"
                os.makedirs(ld, exist_ok=True)
                for i, c in enumerate(items, 1):
                    c[0].save(os.path.join(ld, f"{i:03d}.png"))
            all_text.append(f"=== Sayfa {n} ===\n" + "\n".join(texts))

        with open(os.path.join(outdir, "tum_metin.txt"), "w", encoding="utf-8") as f:
            f.write("\n\n".join(all_text) + "\n")
    print(f"Bitti. Çıktı: {outdir}", file=sys.stderr)


if __name__ == "__main__":
    main()
