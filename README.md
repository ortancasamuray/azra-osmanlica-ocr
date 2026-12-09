# Azra — Osmanlıca Belge Okuyucu

Arap harfli Osmanlıca belgeleri (PDF veya görsel) okuyup metne çeviren ve bu metni günümüz
Türkçesine aktaran yerel bir araç. Üç parçadan oluşur:

| Parça | Görevi |
|---|---|
| **Kraken 7.3** | Sayfadaki satırları bulur (eğik satırlar dahil, çokgen olarak) |
| **Azra 1-Mini 0.8B** ([OttomanNLP](https://huggingface.co/OttomanNLP/Azra-1-Mini-0.8b)) | Her satırı okur (Nesih ve Rika için eğitilmiş OCR modeli) |
| **qwen3:14b** (Ollama) veya **Claude API** | Okunan metni günümüz Türkçesine çevirir |

> ⚠️ **Sınırlamalar.** Azra satır bazlı görsellerle eğitilmiştir. Temiz matbu (Nesih)
> belgelerde iyi, müsvedde el yazısında (üstü çizili, satır arası eklemeli) zayıf sonuç
> verir. Model çok küçük parçalarda sayfada olmayan metin üretebilir. Çeviri, OCR
> hatalarını taşır. Akademik kullanımda çıktı mutlaka uzman tarafından kontrol edilmelidir.

---

## Kullanım

### Arabirim (önerilen)

```bash
azra-arayuz
```

Tarayıcıda `http://127.0.0.1:7860`
açılır; yalnızca bu bilgisayardan erişilebilir.

1. **Okuma (OCR) sayfası.** PDF veya görsel yükleyin, **Oku**'ya basın.
   - Sağda satırların kırmızıyla çizilip numaralandığı kontrol görselleri çıkar.
   - Altta Osmanlıca metin çıkar. Metin **düzenlenebilir**; satır numaraları kontrol
     görselindekilerle aynıdır. Çeviriden önce hatalı satırları düzeltmek sonucu
     belirgin şekilde iyileştirir.
2. **Günümüz Türkçesi sayfası.** Çeviri motorunu seçip **Çevir**'e basın.
   - **Yerel (qwen3:14b):** ücretsiz, metin bilgisayardan çıkmaz, kalitesi orta.
   - **Claude API (claude-opus-5-5):** daha iyi, kullanım başına ücretli, metin
     Anthropic'e gönderilir. API anahtarı alana girilir (kaydedilmez) ya da
     `ANTHROPIC_API_KEY` ortam değişkeninden okunur. Anahtar: https://console.anthropic.com
   - Anlamı çıkarılamayan yerler `[okunamadı]` olarak işaretlenir.

### Komut satırı

```bash
# Tek satır görselleri
azra-ocr satir1.png satir2.png

# Tam sayfa: PDF veya görseller
azra-sayfa belge.pdf                 # çıktı: belge_ocr/
azra-sayfa -o cikti/ s1.jpg s2.jpg
azra-sayfa --satirlar belge.pdf      # kırpılmış satır görsellerini de kaydet
azra-sayfa -b 8 belge.pdf            # aynı anda okunan satır sayısı (varsayılan 16)
```

`azra-sayfa` çıktısı:

| Dosya | İçerik |
|---|---|
| `sayfa_NNN.txt` | Satır numaralı metin |
| `sayfa_NNN_kontrol.jpg` | Bulunan satırların numaralı işaretli görseli |
| `sayfa_NNN_satirlar/` | Kırpılmış satırlar (`--satirlar` ile) |
| `tum_metin.txt` | Tüm sayfalar birleşik |

---

## Nasıl çalışır

```
PDF/görsel → sayfa görselleri (pdftoppm, en uzun kenar 3000 px)
           → Kraken: satır çokgenleri (sağdan sola)
           → her satır: çokgene göre maskele, kırp, taban çizgisine göre düzelt
           → okuma sırası: yukarıdan aşağı sıralar, aynı hizadakiler sağdan sola
           → Azra: satırlar 16'şarlı gruplar halinde GPU'da okunur
           → [isteğe bağlı] çeviri: sayfa başına tek paragraf → LLM → Türk alfabesi denetimi
```

**Ekran kartı belleği:** Azra (~2 GB) ve qwen3:14b (~9 GB) 12 GB'a birlikte sığmadığı
için arabirim okumadan önce çeviri modelini bellekten çıkarır, çeviriden önce Azra'yı
işlemciye taşır.

**Çeviri denetimi:** Türk alfabesi dışında karakter içeren çıktı satırları (harf
çevirisi işaretleri gibi) otomatik olarak `[okunamadı]` ile değiştirilir.

---

## Dosya düzeni

```
~/ai/azra/
├── azra_ocr.py        satır OCR'ı (azra-ocr)
├── azra_sayfa.py      tam sayfa okuyucu (azra-sayfa)
├── azra_arayuz.py     Gradio arabirimi (azra-arayuz)
├── model/             Azra 1-Mini ağırlıkları (1,7 GB)
├── venv/              Azra ortamı: PyTorch 2.11 (CUDA 12.8), transformers 5.27, Gradio, anthropic
├── kraken-venv/       Kraken 7.3 ortamı (kendi PyTorch sürümüyle)
├── ciktilar/          arabirim çıktıları (tarih-saat klasörleri)
└── README.md
~/.local/bin/          azra-ocr, azra-sayfa, azra-arayuz komutları
```

Toplam ~15 GB (çoğu PyTorch). Çeviri modeli Ollama'nın kendi klasöründedir (9,3 GB).

### Ortam değişkenleri

| Değişken | Varsayılan | Anlamı |
|---|---|---|
| `AZRA_HOST` | `127.0.0.1` | Arabirimin dinlediği adres |
| `AZRA_TARAYICI` | `1` | `0` ise tarayıcı otomatik açılmaz |
| `ANTHROPIC_API_KEY` | — | Claude motoru için API anahtarı |

Betikler çevrimdışı çalışır (`HF_HUB_OFFLINE=1`). `USE_HUB_KERNELS=NO` zorunludur;
aksi halde transformers internetten ek çekirdek indirmeye çalışıp hata verir.

---

## Kurulum

### Debian / Ubuntu (önerilen)

```bash
git clone https://github.com/ortancasamuray/azra-osmanlica-ocr.git
cd azra-osmanlica-ocr
./kur-debian.sh
```

Betik sistem paketlerini (sudo ile), PyTorch'u (NVIDIA kart varsa CUDA'lı), Kraken'i,
Azra modelini ve isteğe bağlı olarak Ollama + qwen3:14b'yi kurar; `azra-ocr`,
`azra-sayfa`, `azra-arayuz` komutlarını ve menü/masaüstü kısayolunu oluşturur.

| Seçenek | Anlamı |
|---|---|
| `-y` | Tüm sorulara evet |
| `--ceviri-yok` | Ollama ve qwen3:14b kurulmaz (yalnızca Claude API ile çeviri) |
| `AZRA_DIR=/yol ./kur-debian.sh` | Kurulum klasörü (varsayılan `~/ai/azra`) |

Debian 12/13 ve Ubuntu 22.04+ için yazılmıştır (Python 3.10+).

### Windows

Depoyu indirin (Code → Download ZIP), çıkartın ve `windows\KUR.bat` → `windows\BASLAT.bat`. Kraken Windows'u
desteklemediği için her şey WSL2 Ubuntu içine (`/opt/azra`) kurulur; ayrıntılar paketteki
`windows/BENIOKU.txt` dosyasında. (Henüz gerçek bir Windows makinede test edilmedi.)

### Kaldırma

```bash
rm -r ~/ai/azra ~/.local/bin/azra-ocr ~/.local/bin/azra-sayfa ~/.local/bin/azra-arayuz
ollama rm qwen3:14b
```

---

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| `kernels-community/activation ... offline mode` hatası | `USE_HUB_KERNELS=NO` ayarlı olmalı (betiklerde zaten var) |
| Çeviri "Ollama'ya ulaşılamadı" | `systemctl status ollama`; gerekirse `ollama serve` |
| Çeviri harf çevirisi gibi (`ʻ â ș` işaretli) | Arabirimi yeniden başlatın; güncel sürüm bunu engeller |
| Satır sırası karışık | Kontrol görseline bakın; çok sütunlu/kenar notlu sayfalarda beklenen bir durum |
| Ekran kartı belleği yetersiz | `azra-sayfa -b 4` ile grup boyutunu düşürün |

---

## Lisans

**Bu depodaki kod (arabirim, betikler, kurulum dosyaları) [GNU GPL v3.0](LICENSE)
lisanslıdır.** Değiştirip dağıtabilirsiniz; dağıttığınız değiştirilmiş sürümler de
GPL-3.0 ile, kaynak koduyla birlikte sunulmalıdır.

Depo, aşağıdaki bileşenleri **içermez**; kurulum sırasında kendi kaynaklarından indirilir
ve her biri kendi lisansına tabidir:

| Bileşen | Lisans |
|---|---|
| Azra 1-Mini 0.8B modeli (OttomanNLP) | Apache-2.0 — bu projede değiştirilmeden kullanılır |
| Kraken | Apache-2.0 |
| qwen3:14b (Alibaba Qwen) | Apache-2.0 |
| PyTorch | BSD-3-Clause |
| transformers, Gradio | Apache-2.0 |
| anthropic (Python SDK) | MIT |

Apache-2.0 lisanslı bileşenler GPL-3.0 ile uyumludur.

## Atıf

Azra modelini kullanırsanız modelin yazarlarına atıf yapın:

> Usta, G., Alpoğlu, O., & Günaydın, F. (2026). *Cross-Lingual Transfer Learning and
> Autonomous Data Bootstrapping for VLM-Based Ottoman Turkish Handwritten Text Recognition*.
> Research Square Preprint. https://doi.org/10.21203/rs.3.rs-10418926/v1
