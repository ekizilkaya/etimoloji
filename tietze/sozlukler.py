"""
to_be_processed/ klasöründeki ek sözlüklerin kaydı.

Her sözlüğün kendi tarama özellikleri (açılım mı, çözünürlük), sözlük
gövdesinin sayfa aralığı ve künyesi burada. Sayfa aralıkları OCR
çıktısından elle belirlendi: önsöz, kısaltma listesi ve kaynakça
sayfaları madde gibi görünen satırlar içeriyor ve veri setine
sızmamalı.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .ocr import OcrProfile


@dataclass
class Sozluk:
    tag: str                 # kısa anahtar: dosya/klasör adlarında
    key: str                 # PDF dosya adında aranacak parça
    name: str                # görünen ad (gösterge, araç ipucu)
    author: str
    title: str
    year: str
    publisher: str
    ocr: OcrProfile
    # Sözlük gövdesi (PDF sayfası, 1'den): [first, last]
    body: tuple[int, int] = (1, 10**6)
    # Gövde içinde atlanacak aralıklar (ör. ikinci cildin ön sayfaları)
    skip: tuple[tuple[int, int], ...] = ()
    notes: list[str] = field(default_factory=list)

    def pdf(self, folder: Path) -> Path:
        hits = sorted(p for p in folder.glob("*.pdf") if self.key in p.name)
        if not hits:
            raise FileNotFoundError(f"{folder} içinde '{self.key}' geçen PDF yok")
        return hits[0]

    @property
    def citation(self) -> str:
        return f"{self.author}, {self.title} ({self.publisher}, {self.year})"


SOZLUKLER: dict[str, Sozluk] = {
    "eren": Sozluk(
        tag="eren", key="Hasan Eren", name="Eren",
        author="Hasan Eren", title="Türk Dilinin Etimolojik Sözlüğü",
        year="1999", publisher="Bizim Büro",
        # 400 dpi açılım; Tesseract ~300 dpi'de en iyi okuyor.
        ocr=OcrProfile(spread=True, scale=0.75),
        # s.1–15 önsöz; s.256 sonrası kaynakça
        body=(16, 255),
    ),
    "gulensoy": Sozluk(
        tag="gulensoy", key="Gülensoy", name="Gülensoy",
        author="Tuncer Gülensoy",
        title="Türkiye Türkçesindeki Türkçe Sözcüklerin Köken Bilgisi Sözlüğü",
        year="2007", publisher="TDK",
        ocr=OcrProfile(spread=False, scale=1.0),
        # PDF'in yer imleri: Sözlük s.40'ta başlıyor; 605–609 II. cildin
        # künye ve giriş sayfaları.
        body=(40, 1205), skip=((605, 609),),
    ),
    "eyuboglu": Sozluk(
        tag="eyuboglu", key="Eyuboğlu", name="Eyuboğlu",
        author="İsmet Zeki Eyuboğlu", title="Türk Dilinin Etimoloji Sözlüğü",
        year="1988", publisher="Sosyal Yayınlar",
        # ~150 dpi açılım: 2 kat büyütmek Tesseract'ın hata oranını
        # belirgin biçimde düşürüyor. Özgün metin katmanı kullanılamaz
        # durumda (Canon tarayıcının kendi OCR'ı).
        ocr=OcrProfile(spread=True, scale=2.0, denoise=True),
        # s.13–17 kısaltma ve kaynakça, s.222 arka kapak yazısı
        body=(18, 221),
    ),
}


def get(tag: str) -> Sozluk:
    return SOZLUKLER[tag]
