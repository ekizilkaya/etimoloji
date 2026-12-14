# Türkçenin Etimoloji Atlası

**Canlı harita:** https://ekizilkaya.github.io/etimoloji/

Beş etimoloji sözlüğünden derlenen **35.208 Türkçe sözcük**, anlam yakınlığına göre yerleştirilmiş üç boyutlu etkileşimli bir haritada bir araya geliyor. Renkler sözcüklerin geldiği dil ailelerini gösterir; sol panelden tek bir sözlük seçildiğinde harita o sözlüğün köken kayıtlarına göre yeniden boyanır. *Dönem* bölümü, Nişanyan'ın Yeni Osmanlıca ve Yeni Türkçe olarak etiketlediği sözcükleri ayrıca süzer. İsteğe bağlı *Genel sözlük katmanı* açıldığında ise genel Türkçe sözlükte (Kubbealtı Lugatı) yer alıp etimoloji sözlüklerinde bulunmayan **30.875** ek sözcük aynı semantik uzayda karşılaştırmalı olarak görüntülenebilir.

İndirilebilir veri paketi (telifli madde metinleri çıkarılmış yayın sürümü): [`etimoloji_paketi.zip`](etimoloji_paketi.zip). Paketin içindeki `OKUBENI.md` dosyası tüm dosya ve sütunları ayrıntılı biçimde açıklar.

> **Telif ve kapsam notu:** Sözlüklerin PDF kopyaları (`full_documents/`, `to_be_processed/`), OCR önbellekleri ve sözlüklerden kısa alıntı (`context`) içeren ara çıktılar (`output/`) telif nedeniyle bu depoda yer almaz. Bu depoda yalnızca kaynak kodlar, anonimleştirilmiş veri paketi ve etkileşimli harita sayfası (`index.html`) bulunur.

## Kaynak sözlükler

- **Andreas Tietze**, *Tarihi ve Etimolojik Türkiye Türkçesi Lugatı*, 10 cilt (TÜBA, 2020)
- **Sevan Nişanyan**, *Nişanyan Sözlük — Çağdaş Türkçenin Etimolojisi* (Liberus, 2021)
- **Hasan Eren**, *Türk Dilinin Etimolojik Sözlüğü* (Ankara, 1999)
- **Tuncer Gülensoy**, *Türkiye Türkçesindeki Türkçe Sözcüklerin Köken Bilgisi Sözlüğü*, 2 cilt (TDK, 2007)
- **İsmet Zeki Eyuboğlu**, *Türk Dilinin Etimoloji Sözlüğü* (Sosyal Yayınlar, 1988)
- *(Ek analiz katmanı)* **İlhan Ayverdi**, *Misalli Büyük Türkçe Sözlük (Kubbealtı Lugatı)* (2010)

## Depo yapısı

```text
index.html                 Yayındaki tek dosyalık 3B etkileşimli harita (aydınlık/karanlık tema)
etimoloji_paketi.zip       Yayın veri paketi (CSV/JSON tabloları, karşılaştırma, denetim, OKUBENI.md)
extract.py                 Tietze ciltlerinden kural + yerel dil modeliyle köken çıkarımı
extract_sozlukler.py       Eren, Gülensoy ve Eyuboğlu için OCR + köken çıkarımı ve doğruluk denetimi
extract_kubbealti.py       Genel Türkçe sözlük katmanı (Kubbealtı Lugatı) madde + tanım çıkarımı
nisanyan_tamamla.py        Nişanyan verisindeki aynı sayfalı eşsesli maddelerin tamamlanması
visualize.py               Anlam vektörleri (embedding) → PCA → UMAP 3B harita üretimi
paketle.py                 Yayın/arşiv veri paketinin derlenmesi ve kişisel veri taraması
paket/OKUBENI.md           Veri paketinin kullanım ve alan açıklamaları
tietze/                    Çıkarım, OCR, karşılaştırma, dönem etiketleri, palet ve HTML görselleştirme modülleri
```

## Kurulum

```bash
pip install -r requirements.txt
```

- **Yerel dil modeli ve embedding:** Çıkarım ve vektörleştirme adımları LM Studio'nun yerel sunucusuyla (`http://127.0.0.1:1234`) çalışır. Çıkarımda `Ministral 3 14B`, anlam vektörlerinde `Qwen3-Embedding-8B` kullanılmıştır.
- **OCR:** Basılı sözlüklerin taranmış sayfalarını okumak için Türkçe dil paketiyle [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) gerekir (`TESSERACT` ortam değişkeniyle yolu verilebilir).

## Çalışma akışı

Kendi yerel kopyalarınızı `full_documents/` (Tietze PDF'leri ve `nisanyan.json`) ile `to_be_processed/` (Eren, Gülensoy, Eyuboğlu PDF'leri) klasörlerine yerleştirdikten sonra boru hattı aşağıdaki sırayla çalıştırılır:

```bash
# 1. Tietze sözlüğünden köken çıkarımı
python extract.py

# 2. Eren, Gülensoy ve Eyuboğlu sözlüklerinden OCR + köken çıkarımı ve 150 maddelik denetim
python extract_sozlukler.py --audit 150

# 3. Beş sözlüğün karşılaştırılması
python -m tietze.karsilastirma

# 4. 3B anlam uzayı ve etkileşimli harita üretimi
python visualize.py --coklu

# (İsteğe bağlı) Genel Türkçe sözlük katmanını çıkarıp mevcut 3B uzaya ekleme
python extract_kubbealti.py
python visualize.py --coklu --kubbealti

# Yalnızca şablon veya stil değiştiyse önbellekteki koordinatlarla HTML'i yenileme
python visualize.py --coklu --only-html

# 5. Yayın veri paketi (madde metinleri/context olmadan) ve indirme bağlantılı sayfa
python paketle.py --yayin --zip etimoloji_paketi.zip
python visualize.py --coklu --only-html --html index.html \
    --indirme etimoloji_paketi.zip --indirme-boyut "4,1 MB"
```

## Yöntem özeti

- **Köken tanımı:** Her kayıttaki köken, sözcüğün Türkçeye *doğrudan* geçtiği dildir (`Fr. < Lat.` zincirinde Fransızca). Eki veya bir öğesi yabancı olsa da Türkçede üretilmiş sözcükler (`çevirmen`, `bayraktar`, `karasevda`) Türkçe (`Tk.`) sayılır.
- **Kural + yerel model hibriti:** Her sözlüğün yazım biçimine göre yazılmış kurallar maddelerin büyük çoğunluğunu doğrudan çözer (Tietze'de yaklaşık %75, Gülensoy'da %98, Eren'de %83, Eyuboğlu'nda %82). Yoruma açık maddeler yerel dil modeline sorulur ve dönen her kod tanımlı kısaltma tablosuyla denetlenir.
- **Dönem etiketleri:** Nişanyan'ın tarihî tanıklara koyduğu *Yeni Osmanlıca* (19.-20. yüzyılda Arapça ve Farsça köklerden üretilen Osmanlı terimleri) ve *Yeni Türkçe* (Dil Devrimi dönemi, 1934-1983) etiketleri haritaya taşınır. En eski tanığı o dönemden olan sözcük *yeni sözcük* (*belediye*, *kurul*), daha eski tanıkları olan sözcük *yeni anlam* (*asır* "yüzyıl") sayılır. Kuralların ayırt edemediği eşsesliler (`giz` "yelken ipi" ↔ Yeni Türkçe `giz` "sır") `tietze/donem_istisnalar.json` dosyasında gerekçeleriyle elle çıkarılmıştır.
- **Anlam uzayı:** Her sözcük, madde başı ve Türkçe tanımıyla birlikte 4.096 boyutlu vektöre çevrilir; PCA ile 50 boyuta, UMAP ile 3 boyuta indirgenir. Genel sözlük katmanındaki ek sözcükler ise ana etimoloji noktalarının konumları hiç değiştirilmeden 4.096 boyutlu kosinüs komşuluğunda yerel öbek tutarlılığıyla mevcut 3B uzaya yerleştirilir.
- **Görselleştirme:** Harita harici kütüphane veya internet bağlantısı gerektirmeyen tek bir ham WebGL HTML dosyasıdır; aydınlık ve karanlık tema için ayrı kalibre edilmiş renk paletleri içerir.

Ayrıntılı açıklamalar canlı sayfadaki **Yöntem** bölümünde yer alır.

---

Bu çalışma, kaynak sözlüklerdeki köken bilgilerinin otomatik yöntemlerle derlenmiş bir görselleştirmesidir ve eserlerin yerini tutmaz. Bir maddeyi kaynak olarak kullanmadan önce ilgili sözlüğün özgün kaydına bakmanız önerilir.
