#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 ortancasamuray
# Bu program GNU Genel Kamu Lisansı sürüm 3 (GPL-3.0) ile dağıtılır; ayrıntılar: LICENSE.
# Not: Azra 1-Mini modeli bu lisansa tabi değildir (Apache-2.0, OttomanNLP).
"""Azra 1-Mini 0.8b ile Osmanlıca satır OCR.
Kullanım: azra-ocr gorsel1.png [gorsel2.png ...]
Not: Model satır bazlı kırpılmış görseller için eğitildi; tam sayfa verimsizdir.
"""
import os
import sys
import warnings

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("USE_HUB_KERNELS", "NO")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
warnings.filterwarnings("ignore")

import torch
from PIL import Image
from transformers import AutoProcessor, Qwen3_5ForConditionalGeneration
from qwen_vl_utils import process_vision_info

MODEL_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "model")
PROMPT = "Görseldeki Osmanlıca metni transkribe et:"


def load():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32
    processor = AutoProcessor.from_pretrained(MODEL_DIR)
    model = Qwen3_5ForConditionalGeneration.from_pretrained(
        MODEL_DIR, dtype=dtype, device_map=device
    ).eval()
    return processor, model, device


def ocr(processor, model, device, path):
    image = Image.open(path).convert("RGB")
    w, h = image.size
    nw, nh = ((w + 63) // 64) * 64, ((h + 63) // 64) * 64
    if (nw, nh) != (w, h):
        image = image.resize((nw, nh), Image.Resampling.LANCZOS)
    messages = [{"role": "user", "content": [
        {"type": "image", "image": image},
        {"type": "text", "text": PROMPT},
    ]}]
    text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    images, _ = process_vision_info(messages)
    inputs = processor(text=[text], images=images, padding=True, return_tensors="pt").to(device)
    with torch.inference_mode():
        out = model.generate(
            **inputs, max_new_tokens=512, do_sample=False,
            repetition_penalty=1.2, no_repeat_ngram_size=3,
            pad_token_id=processor.tokenizer.pad_token_id,
            eos_token_id=processor.tokenizer.eos_token_id,
        )
    return processor.batch_decode(out[:, inputs.input_ids.shape[1]:], skip_special_tokens=True)[0].strip()


def main():
    paths = sys.argv[1:]
    if not paths:
        print(__doc__)
        sys.exit(1)
    processor, model, device = load()
    for p in paths:
        if not os.path.exists(p):
            print(f"{p}: dosya bulunamadı", file=sys.stderr)
            continue
        result = ocr(processor, model, device, p)
        print(f"{os.path.basename(p)}:\t{result}" if len(paths) > 1 else result)


if __name__ == "__main__":
    main()
