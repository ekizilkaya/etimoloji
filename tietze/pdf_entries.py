"""
Tietze sözlüğü PDF'lerinden madde (entry) çıkarma.

Sayfa düzeni gözlemi (tüm ciltlerde tutarlı):
  - Bir maddenin ilk satırı sol kenar boşluğunda başlar   (ör. x0 ~= 31)
  - Maddenin devam satırları ~14pt içeriden başlar        (ör. x0 ~= 46)
  - Sayfa başında tek kelimelik "running header" bulunur  (ör. "merim")
  - Sayfa sonunda ortalanmış sayfa numarası bulunur       (ör. "201")
Bu yüzden madde sınırlarını metinden değil, satırların x0 koordinatından
tespit ediyoruz. Bu, OCR metnindeki bozulmalardan etkilenmeyen tek sağlam
sinyal.

ÖNEMLİ: Tarama sırasında sayfalar kaymış; mutlak kenar boşluğu sayfadan
sayfaya 16pt'ye varan farklılık gösteriyor (ör. 5.pdf s.200'de madde
başları x0~30, s.220'de x0~46). Bu yüzden eşik BELGE genelinde değil,
HER SAYFA İÇİN ayrı hesaplanmalı; yoksa sayfaların yarısında hiç madde
bulunamıyor. Sabit olan şey mutlak konum değil, iki seviye arasındaki
göreli girinti farkı.
"""

from __future__ import annotations

import re
import statistics
import unicodedata
from collections import Counter
from dataclasses import dataclass, asdict
from pathlib import Path

import fitz  # PyMuPDF


# Devam satırı girintisi ile madde başı arasındaki tipik fark ~14pt.
# Eşiği devam-marjının 7pt solunda tutuyoruz.
INDENT_BACKOFF = 7.0


@dataclass
class Entry:
    """Sözlükten çıkarılmış tek bir madde."""

    doc: str
    page: int  # PDF sayfa numarası (1'den başlar)
    text: str


@dataclass
class Line:
    x0: float
    y0: float
    text: str


def _page_lines(page: fitz.Page) -> list[Line]:
    """Sayfadaki metin satırlarını okuma sırasına göre döndürür."""
    lines: list[Line] = []
    for block in page.get_text("dict")["blocks"]:
        if block["type"] != 0:  # 0 = metin bloğu, 1 = resim
            continue
        for line in block["lines"]:
            text = "".join(span["text"] for span in line["spans"])
            if text.strip():
                x0, y0 = line["bbox"][0], line["bbox"][1]
                lines.append(Line(x0, y0, text.rstrip()))
    lines.sort(key=lambda l: (round(l.y0, 1), l.x0))
    return lines


def _strip_running_header(lines: list[Line], page_height: float) -> list[Line]:
    """Sayfa üstündeki tekrarlayan başlığı (running head) atar.

    Başlık her zaman tek bir madde başıdır: kısa, tırnaksız, sayfanın en
    üstünde ve altındaki ilk metin satırıyla arasında normalden büyük bir
    boşluk var.
    """
    if len(lines) < 3:
        return lines

    first = lines[0]
    if first.y0 > 0.09 * page_height:
        return lines
    if len(first.text) > 50 or "'" in first.text or "<" in first.text:
        return lines

    gaps = [lines[i + 1].y0 - lines[i].y0 for i in range(1, min(len(lines) - 1, 12))]
    if not gaps:
        return lines
    normal_gap = statistics.median(gaps)
    if lines[1].y0 - first.y0 > 1.45 * normal_gap:
        return lines[1:]
    return lines


def _strip_page_number(lines: list[Line], page_height: float, left_margin: float) -> list[Line]:
    """Sayfa sonundaki ortalanmış sayfa numarasını atar.

    Numara ortalanmış olduğu için x0'ı metin marjının epey sağındadır;
    OCR onu bazen 'ııo' / 'l l l' gibi okuduğundan rakam kontrolü yapmıyoruz.
    """
    if not lines:
        return lines
    last = lines[-1]
    if (
        last.y0 > 0.90 * page_height
        and len(last.text.strip()) <= 14
        and last.x0 > left_margin + 60
    ):
        return lines[:-1]
    return lines


# Bir satırın "madde başı" sayılması için sol marja bu kadar yakın olması yeterli.
_ENTRY_TEXT = re.compile(
    r"""^\s*
        (?:\((?:Argo|AD|Halk[^)]*|Konuşma[^)]*|Neolojizm)\)\s*)?
        (?:(?:AD|Osm|EOsm|EO|RD|EAT)\.\s*)?
        [*]?\s*
        [A-Za-zÇĞİÖŞÜçğıöşü][^\s]{0,30}
        (?:[/\s][^\s]{1,30}){0,4}
        \s*['’<]
    """,
    re.VERBOSE,
)


def _page_threshold(lines: list[Line]) -> float | None:
    """Bu sayfa için madde-başı eşiğini hesaplar.

    İki seviye vardır: sol marj (madde başı) ve girintili marj (devam).
    Mutlak konum sayfadan sayfaya kaydığı için her ikisini de sayfanın
    kendi x0 dağılımından buluyoruz.

    None dönerse sayfa tek seviyelidir (baştan sona bir maddenin devamı).
    """
    if not lines:
        return None
    xs = [round(l.x0) for l in lines]
    lo = min(xs)
    # Devam marjı: sol marjdan en az 8pt içeride olan seviyelerin en sıkı olanı.
    indented = Counter(x for x in xs if x >= lo + 8)
    if not indented:
        return None
    cont = indented.most_common(1)[0][0]
    return lo + min(INDENT_BACKOFF, (cont - lo) / 2.0)


def _join(parts: list[str]) -> str:
    """Satırları birleştirir; satır sonu tirelemesini geri alır.

    OCR katmanı bölünmüş kelimeleri yumuşak tire (U+00AD) ile işaretlemiş,
    yer yer normal tire de kullanılmış.
    """
    out = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if not out:
            out = part
        elif out.endswith("­"):
            out = out[:-1] + part
        elif out.endswith("-") and len(out) > 1 and out[-2].isalpha():
            # Satır sonu tiresi mi, gerçek tire mi? Sözlükte "anlaşıl-" gibi
            # fiil köklerinde tire anlamlıdır; bunlar satır sonunda değilse
            # zaten buraya düşmez. Kelime devamı küçük harfle geliyorsa
            # tireyi kaldırıyoruz.
            out = (out[:-1] + part) if part[:1].islower() else (out + " " + part)
        else:
            out = out + " " + part
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def iter_entries(pdf_path: Path, first_page: int = 1, last_page: int | None = None):
    """PDF'i tarayıp maddeleri sırayla üretir.

    Madde sayfa sınırını aşabildiği için birleştirme belge boyunca yapılır.
    """
    doc = fitz.open(pdf_path)
    name = pdf_path.name

    buf: list[str] = []
    buf_page = first_page

    last_page = doc.page_count if last_page is None else min(last_page, doc.page_count)

    for pno in range(first_page - 1, last_page):
        page = doc[pno]
        height = page.rect.height
        lines = _page_lines(page)
        if not lines:
            continue
        lines = _strip_running_header(lines, height)
        left = min((l.x0 for l in lines), default=0.0)
        lines = _strip_page_number(lines, height, left)
        if not lines:
            continue

        threshold = _page_threshold(lines)
        if threshold is None:
            # Tek seviyeli sayfa. Normalde uzun bir maddenin ortasıdır; ama
            # baştan sona kısa gönderme maddelerinden ibaret de olabilir.
            uniform_entries = (
                sum(1 for l in lines if _ENTRY_TEXT.match(l.text)) >= 0.6 * len(lines)
            )
            threshold = float("inf") if uniform_entries else float("-inf")

        for line in lines:
            is_entry_start = line.x0 < threshold
            if is_entry_start and buf:
                yield Entry(name, buf_page, _join(buf))
                buf = []
            if is_entry_start:
                buf_page = pno + 1
            buf.append(line.text)

    if buf:
        yield Entry(name, buf_page, _join(buf))

    doc.close()
