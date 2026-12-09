# Türkçenin Etimoloji Atlası — veri paketi

Bu paket, beş etimoloji sözlüğünün sözcükler için verdiği kökenleri
programatik olarak çıkarıp karşılaştıran bir çalışmanın verilerini ve
etkileşimli haritasını içeriyor.

**Buradan başlayın:** `harita/etimoloji_3d.html` dosyasını bir tarayıcıda
açın (Chrome, Firefox, Edge ya da Safari; internet bağlantısı gerekmez).
Haritanın *Yöntem* düğmesi, her sözlüğün nasıl okunduğunu ayrıntılı anlatıyor.

## Kaynaklar

| Kısa ad | Eser | Kökenli kayıt |
|---|---|---:|
| Tietze | Andreas Tietze, *Tarihi ve Etimolojik Türkiye Türkçesi Lugatı*, 10 cilt (TÜBA, 2020) | 21.098 |
| Nişanyan | Sevan Nişanyan, *Nişanyan Sözlük — Çağdaş Türkçenin Etimolojisi* (Liberus, 2021), veri tabanı | 15.910 |
| Eren | Hasan Eren, *Türk Dilinin Etimolojik Sözlüğü* (Ankara, 1999) | 2.503 |
| Gülensoy | Tuncer Gülensoy, *Türkiye Türkçesindeki Türkçe Sözcüklerin Köken Bilgisi Sözlüğü*, 2 cilt (TDK, 2007) | 8.583 |
| Eyuboğlu | İsmet Zeki Eyuboğlu, *Türk Dilinin Etimoloji Sözlüğü* (Sosyal Yayınlar, 1988) | 3.454 |

## "Köken" ne demek?

Her kayıttaki köken, yazarın sözcüğün Türkçeye **doğrudan** geçtiği dil
olarak gösterdiği dildir: `Fr. < Lat.` zincirinde Fransızca. Kodlar
Tietze'nin kısaltma dizgesindedir (`Ar.`, `Fa.`, `ETk.` …); hepsinin açılımı
ve dil ailesi `kisaltmalar.csv` dosyasında.

- `??`: yazar kökenin bilinmediğini açıkça söylüyor.
- `Tk.`: yazar sözcüğü Türkçe bir kökten türetiyor. Yazar sözcüğü açıkça
  eski bir evreye bağlıyorsa o evre yazıldı (`ETk.` Eski Türkçe, `OTk.`
  Orta Türkçe, `EOsm.` Eski Osmanlıca). Nişanyan'ın kendi etiketleri
  `TTk.` (Türkiye Türkçesi) ve `YTk.` (Yeni Türkçe) karşılaştırmada `Tk.`
  sayıldı.
- Yazar köken önermiyorsa ya da madde yalnız başka bir maddeye gönderme
  yapıyorsa kayıt yok.
- **Türkçede yapılmış sözcükler `Tk.`** Tietze'nin Türkçe bir kökten
  türettiği, birleştirdiği ya da ses taklidi saydığı sözcükler, eki ya da
  bir öğesi yabancı olsa da Türkçe sayıldı: *çevirmen* < çevir- + İng.
  -man'dan alınan -men eki, *bayraktar* < bayrak + Fa. -dar, *karasevda*
  < kara ve sevda. Ekin ya da öğenin dili sözcüğün kökeni değildir.
  Tietze'nin yalnız başka bir maddeye gönderdiği maddeler (*ahır III* <
  ahır II) kökensiz kaldı.

## Nasıl çıkarıldı?

- **Tietze:** PDF metin katmanından madde sınırları sayfa düzenine göre
  bulundu; `<` işaretinden sonraki kısaltma kurallarla okundu (maddelerin
  yaklaşık dörtte üçü). Kalan, yargı gerektiren maddeler (araştırmacı adıyla başlayan
  köken, "belki" gibi ihtiyatlı ifadeler) yerel bir dil modeline
  (Ministral 3 14B) soruldu. Modelin verdiği her kod kısaltma listesine
  göre doğrulandı.
- **Nişanyan:** veri tabanındaki etimoloji cümlesinde ilk kalın yazılmış
  dil adı köken sayıldı. Sitede aynı sayfada duran eşsesli maddeler
  (*kav* 'ağaç kabuğu', *kav2* 'içki mahzeni'; *ak* ve *ak-*) ayrı ayrı
  alındı; eşsesli numarası eşlemede atılır (*kav2* → *kav*).
- **Eren, Gülensoy, Eyuboğlu:** taranmış sayfalar Tesseract ile metne
  çevrildi (yaklaşık 1.700 sayfa); her sözlüğün yazımına göre ayrı kurallar
  yazıldı, kuralın emin olmadığı maddeler aynı modele soruldu.

Kural payı ve doğruluk denetimi (kuralların emin olduğu 150'şer madde
modele de soruldu; uyuşma oranı köken ailesi düzeyinde):

| Sözlük | Kuralla çözülen | Denetimde uyuşma |
|---|---:|---:|
| Eren | %83 | %91,5 |
| Gülensoy | %98 | %96,6 |
| Eyuboğlu | %82 | %92,4 |

Ayrışan maddeler elle incelendiğinde çoğunda kuralın haklı olduğu görüldü
(ayrıntı: `veri/<sözlük>/denetim.json`).

**Kısaltma tuzakları.** Aynı kısaltma sözlükten sözlüğe farklı dil:
Tietze'de `Rom.` Çingenece (Romani), `Rum.` Romence; Gülensoy'da `Rom.`
Romence, `Rum.` Rumca (= Yunanca); Eren'de `R` Rumca, `Gr` Eski Yunanca;
Eyuboğlu'nda `rum.` Rumca, `rom.` Romence. Hepsi tek tek eşlendi.

## Okurken dikkat

- **Gülensoy** yalnız Türkçe sözcükleri ele alıyor ve başkalarının alıntı
  saydığı bazı sözcükleri de Türkçe köke bağlıyor (ör. *ateş* < *ot*,
  *avanak* < ET.). Bu bir ayıklama hatası değil, yazarın görüşü; kökenlerinin
  %98,8'i Türk dilleri.
- **Eyuboğlu**'nun bazı önerileri (Sümerce, Hititçe, Sanskritçe bağlantılar)
  alanda genel kabul görmüyor; yazarın önerisi olarak aktarıldı.
- **Eren** kökeni bilinmeyen sözcükleri de madde olarak alıp bunu açıkça
  yazıyor; `??` payının yüksekliği (%11,8) bundan.
- **OCR hataları** madde başlarına yansımış olabilir (ör. `yitmrk` =
  *yitmek*). Köken yine de çoğunlukla doğru; şüphede `context` alanındaki
  madde metnine bakın.
- **Sayfa numaraları** taranmış PDF'teki sayfa sırasıdır; basılı sayfa
  numarasıyla aynı değildir (ön sayfalar kadar kayar).
- `context` alanları sözlüklerden kısa alıntılar içerir; doğrulama içindir,
  yeniden yayımlanmamalıdır.

## Paketin içeriği

```
harita/etimoloji_3d.html      Etkileşimli 3B harita (32.189 sözcük)
karsilastirma/
  KARSILASTIRMA.md            Karşılaştırma raporu (okunur tablo)
  kelimeler.csv               Her sözcük için beş sözlüğün kökeni yan yana
  karsilastirma.json          Raporun makine okunur hali
  donem_etiketleri.csv        Nişanyan'ın Yeni Osmanlıca / Yeni Türkçe etiketli sözcükleri
veri/<sözlük>/                tietze, eren, gulensoy, eyuboglu
  etimoloji.csv               sözcük, köken (Excel'de açılır)
  etimoloji.json              aynı veri, JSON
  etimoloji_yuksek_guven.json yoruma açık kayıtlar çıkarılmış hali*
  etimoloji_detayli.json      sayfa, anlam, yöntem ve madde metniyle tüm kayıtlar
  OZET.md, istatistik.json    dil ve aile dağılımları
  denetim.json                doğruluk denetimi (Eren, Gülensoy, Eyuboğlu)
kisaltmalar.csv               köken kodları, dil adları ve aileleri
```

\* Eren, Gülensoy ve Eyuboğlu'da yalnız kuralların kesin çözdüğü kayıtlar
(modelin karar verdikleri çıkarılmış). Tietze'de, `<` işaretinden sonra
küçük harfle yazılmış bir sözcük gelen ve kökeni modelin yorumuyla
belirlenen kayıtlar çıkarılmış (ör. *feribot* < ferryboat → İng.).

Nişanyan için ayrı bir dosya yok; kökenleri `kelimeler.csv` içinde ve
haritada.

### `kelimeler.csv` sütunları

- `anahtar`: eşleme anahtarı (küçük harf, düzeltme işareti yok; eğik
  çizgili değişkenler ayrı anahtar). Eyuboğlu'nun mastarları (*gelmek*),
  kök başka bir sözlükte varsa (*gel-*) ona bağlandı.
- `sozcuk`: sözcüğün bir sözlükteki yazımı.
- `Tietze` … `Eyuboğlu`: o sözlüğün verdiği köken; eşsesli maddelerde
  birden çok köken ` / ` ile ayrılır, sözlükte yoksa boş.
- `sozluk_sayisi`: sözcüğe köken veren sözlük sayısı.
- `aile_uyusmasi`: köken veren bütün sözlükler aynı dil ailesini mi
  gösteriyor (`evet` / `hayır`). Tartışmalı etimolojileri bulmak için
  `hayır` satırlarını süzün.

### `donem_etiketleri.csv` sütunları

Nişanyan her tarihî tanığa bir dönem etiketi koyar. İkisi sözcüğün ne
zaman üretildiğini gösterir: *Yeni Osmanlıca* (19.-20. yüzyılda Arapça ve
Farsça köklerden üretilen Osmanlı terimleri) ve *Yeni Türkçe* (Dil Devrimi
döneminde, 1934-1983, üretilen ya da yeni anlam yüklenen Türkçe sözcükler).
Dosyada bu etiketleri taşıyan bütün maddeler ve madde içindeki türevler
var; öbür sözlüklerde böyle bir işaret yok.

- `sozcuk`, `donem` (`Yeni Osmanlıca` / `Yeni Türkçe`)
- `duzey`: `sözcük` (en eski tanık o dönemden: *belediye*, *kurul*) ya da
  `anlam` (daha eski tanıkları olan sözcüğe o dönemde yüklenen anlam:
  *asır* "yüzyıl", *ekin* "kültür")
- `donem_tanigi`: o dönemin ilk tanığının tarihi; `ilk_tanik`: sözcüğün
  bilinen ilk tanığı
- `donem_anlami`: Nişanyan'ın o tanığa verdiği anlam (boş olabilir)
- `nisanyan_kokeni`, `nisanyan_maddesi` (türevlerde türevin geçtiği madde:
  *ekseriyet* → *ekser*)
- `haritadaki_nokta`: etiketin haritada bağlandığı nokta(lar); boşsa
  sözcük haritada yok ya da haritadaki aynı yazılışlı madde başka bir
  sözcük (Tietze *giz* 'yelken ipi' İt. ↔ Yeni Türkçe *giz* 'sır').

### `etimoloji_detayli.json` alanları

- `word`, `origin`, `doc` (kaynak dosya; Tietze'de cilt PDF'i), `page`
- `gloss`: sözlükteki ilk anlam (Eren, Gülensoy, Eyuboğlu)
- `source`: `rule` (kural), `llm` (model), `rule-unsure` (kural emin
  değildi, modele sorulmadı), `llm-invalid` / `llm-failed` (model geçerli
  bir kod vermedi, kuralınki kaldı), `manual` (Tietze'de elle düzeltilmiş
  birkaç madde; gerekçesi `reason` alanında)
- Dosya köken bulunamayan maddeleri de içerir (`origin: null`); Tietze'de
  madde sanılan sayfa başlığı gibi parçalar da dahil.
- `reason`: hangi kuralın çalıştığı (ör. `arrow:Ar`, `derivation<`,
  `first:Mo.`). Tietze'de `lowercase-token+formation` (Türkçede yapılmış
  sözcük, `Tk.`), `internal:ses+imitative` (ses taklidi, ekspresif ya da
  kafiyeli söz, `Tk.`), `+homonym-ref` (başka maddeye gönderme, köken yok)
  ve `+stage` (zincirdeki Eski/Orta Türkçe ya da Eski Osmanlıca biçim)
  yazım kalıbına göre verilen kararlardır.
- `context`: maddenin ilk ~300 karakteri
- Yalnız Tietze'de `dogrulama`: madde başının, sözlüğün dizin cildine
  göre denetimi (`dogrulandi`, `supheli`, `bozuk`, `dizinde_yok`)

## Haritayı kullanmak

- Sürükleyin: döner; tekerlek: yakınlaşır; imleç: sözcüğün anlamı ve her
  sözlükteki kökeni.
- *Kaynak* düğmeleri haritayı seçilen sözlüğün kökenleriyle yeniden boyar.
- *Yalnız sözlüklerin ayrıştığı sözcükler*: en az iki sözlüğün farklı dil
  ailesi verdiği ~2.350 sözcük.
- *Dönem*: Nişanyan'ın Yeni Osmanlıca (296) ya da Yeni Türkçe (532)
  etiketlediği sözcükler; ikisi birlikte açılabilir. *Yeni sözcük* / *Yeni
  anlam* düğmeleri yukarıdaki `duzey` ayrımıdır.
- *Ara*: varsayılan olarak madde başında ve anlamda, sözcüğün içinde geçen
  her yeri bulur (*şose* → *redöşose*, *şose/şosa* ve anlamında "şose"
  geçen *balast*). *Yalnız madde başında* anlamı dışarıda bırakır; *Tam
  sözcük* yalnız sözcüğün kendisini bulur (*şose* → *şose/şosa*).
  Düzeltme işareti ve eşsesli numarası yok sayılır; *acı* hem adı hem
  fiili (*acı-*) bulur, *acı-* yalnız fiili.
- *Dil tablosu*: köken dillerinin tam listesi ve sözlük çiftlerinin uyuşma
  tablosu (ör. Tietze ile Nişanyan ortak 6.714 sözcüğün %87,8'inde aynı
  aileyi veriyor).
- Konum anlam yakınlığını gösterir: her sözcük, madde başı ve Türkçe
  tanımıyla birlikte vektörleştirildi (Qwen3-Embedding-8B) ve UMAP ile üç
  boyuta indirildi. Eksenlerin kendi başına anlamı yok.

Bu veriler sözlüklerin kısmi bir yorumudur, yerlerini tutmaz; bir maddeyi
kullanmadan önce özgün girdisine bakmanız önerilir.
