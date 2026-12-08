"""
OCR satırlarından sözlük maddelerini ayırır.

Tietze'de olduğu gibi asıl sinyal GİRİNTİ: madde başı sütunun sol
marjındadır, devam satırları içeriden başlar. Ancak:

  * Taramalar eğik. Eren'de devam satırlarının x konumu bir sütun
    boyunca ~15 piksel kayıyor; asılı girinti ise ~35 piksel. Sabit bir
    eşik sütunun bir ucunda maddeleri kaçırıp öbür ucunda uyduruyor.
    Bu yüzden her sütunda satır başlarına sağlam bir doğru (Theil–Sen)
    uyduruyoruz; çoğunluk devam satırı olduğu için doğru onları izliyor
    ve madde başları belirgin bir negatif artık veriyor.
  * Girinti tek başına yetmiyor. Her sözlükte madde başının bir de
    METİN işareti var; ikisi birlikte aranıyor:
      Eren      küçük harfli madde başı + anlam tırnağı / kayıt etiketi
      Gülensoy  madde başı + anlam tırnağı ya da "bk." göndermesi
                (gövde birkaç girinti seviyeli: varyant listeleri,
                "<" satırları, çerçeveli ses formülleri)
      Eyuboğlu  BÜYÜK HARFLİ madde başı + virgül

Satır geometrisi inç cinsinden düşünülüyor; böylece 150, 300 ve 400 dpi
taramalar aynı eşiklerle çalışıyor.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Entry:
    doc: str           # sözlük etiketi (eren, gulensoy, eyuboglu)
    page: int          # PDF sayfası (1'den)
    text: str          # satırlar birleştirilmiş, tireleme geri alınmış
    lines: list[str] = field(default_factory=list)  # ham satırlar


# ------------------------------------------------------------- yardımcılar
def theil_sen(xs: list[float], ys: list[float]) -> tuple[float, float]:
    """x = a + b*y doğrusunu aykırı değerlere dayanıklı biçimde uydurur."""
    n = len(xs)
    if n < 3:
        return (statistics.median(xs) if xs else 0.0), 0.0
    ys_a, xs_a = np.asarray(ys, float), np.asarray(xs, float)
    # n ~ 60 satır: tüm çiftler ucuz
    i, j = np.triu_indices(n, k=1)
    dy = ys_a[j] - ys_a[i]
    ok = np.abs(dy) > 1e-6
    if not ok.any():
        return float(np.median(xs_a)), 0.0
    b = float(np.median((xs_a[j] - xs_a[i])[ok] / dy[ok]))
    # Eğim fiziksel olarak küçük olmalı (birkaç derece); taşarsa sıfırla.
    if abs(b) > 0.05:
        b = 0.0
    a = float(np.median(xs_a - b * ys_a))
    return a, b


def join_lines(parts: list[str]) -> str:
    """Satırları birleştirir; satır sonu tirelemesini geri alır."""
    out = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if not out:
            out = part
        elif out.endswith("­"):
            out = out[:-1] + part
        elif out.endswith("-") and len(out) > 1 and out[-2].isalpha() \
                and part[:1].islower():
            # "kanariya-kanarya" gibi gerçek tireler satır sonuna düşerse
            # kaybolur; sözlükte bu nadir, satır sonu bölmesi ise sık.
            out = out[:-1] + part
        else:
            out = out + " " + part
    return re.sub(r"[ \t]{2,}", " ", out).strip()


_PAGE_NUMBER = re.compile(r"^[\s\-—–.·]*[0-9IVXLivxl]{1,4}[\s\-—–.·]*$")


def _is_junk(line: dict, dpi: float) -> bool:
    t = line["text"].strip()
    if not t:
        return True
    letters = sum(c.isalpha() for c in t)
    if letters == 0:
        return True
    if _PAGE_NUMBER.match(t):
        return True
    # Çok düşük güvenli, kısa parçalar (leke, kenar gölgesi)
    if line["conf"] < 25 and len(t) < 12:
        return True
    # Tek harfli bölüm başlıkları ("A", "Bb")
    if len(t) <= 3 and t[:1].isupper() and letters <= 2:
        return True
    return False


# ---------------------------------------------------- madde başı işaretleri
_OPEN_QUOTE = "'‘“\"„«"
_ANY_QUOTE = "'‘’“”\"„«»"

# Eren: madde başından sonra gelebilecek kayıt etiketleri
_EREN_LABELS = (
    r"(?:yer|argo|esk|hlk|ağz|bot|zool|den|tıp|müz|kim|fiz|mat|mim|tar|"
    r"din|coğ|hay|bitk|ask|huk|tic|teknik|sp|mec|kaba|şaka)\."
)

_EREN_HEAD = re.compile(
    rf"""^[*]?[a-zçğıöşüâîûA-ZÇĞİÖŞÜ][^\s]{{0,25}}      # madde başı
        (?:\s*[—–~-]\s*[^\s]{{1,25}}){{0,3}}             # varyantlar
        (?:\s+(?:I{{1,3}}|[1l]{{1,3}}))?                   # homonim no
        (?:\s+{_EREN_LABELS})*
        \s*(?:\d\s*[.)]\s*)?
        [{_OPEN_QUOTE}<(=]""",
    re.VERBOSE,
)

_GUL_HEAD = re.compile(
    rf"""^[*+\-]?[a-zçğıöşüâîûA-ZÇĞİÖŞÜ(][^\s]{{0,30}}
        (?:\s+[^\s'‘“"<(]{{1,25}}){{0,2}}                  # çok sözcüklü
        (?:\s*\([^)]{{1,25}}\))?                           # (hlk.) (esk.)
        \s*(?:(?:I{{1,3}}|[1l]{{1,3}})\s+)?
        (?:\d\s*[.)]\s*)?
        (?:[{_OPEN_QUOTE}<=]|,?\s*bk\.?\s)""",
    re.VERBOSE,
)

_UPPER = "A-ZÇĞİÖŞÜÂÎÛ"
_EYU_HEAD = re.compile(
    rf"^[*]?[{_UPPER}][{_UPPER}'’\-]{{1,}}(?:\s[{_UPPER}][{_UPPER}'’\-]+){{0,2}}\s*[,.;:]"
)


def _caps_ratio(word: str) -> float:
    letters = [c for c in word if c.isalpha()]
    if not letters:
        return 0.0
    return sum(c.isupper() for c in letters) / len(letters)


# ------------------------------------------------------- sözlüğe özgü kurallar
class Rules:
    """Bir sözlüğün sayfa düzeni kuralları (inç cinsinden)."""

    indent = 0.06        # madde başı en az bu kadar dışarıda
    drop_right = 0.22    # bu kadar içeride ortalanmış satır: şiir/imza, at

    def __init__(self, dpi: float):
        self.dpi = dpi

    def px(self, inch: float) -> float:
        return inch * self.dpi

    def running_head(self, line: dict, top: bool) -> bool:
        return False

    def is_start(self, line: dict, resid: float, col: dict) -> bool:
        raise NotImplementedError


class ErenRules(Rules):
    indent = 0.045   # ~35 px @400 dpi'lik asılı girintinin yarısı

    def is_start(self, line, resid, col):
        t = line["text"].lstrip("*•·. ")
        if resid > -self.px(self.indent):
            return False
        if t[:1] in "<~-—–(0123456789>»«|":
            return False
        # Eren'in düzeni iki seviyeli ve temiz: dışarıda duran, küçük harfle
        # başlayan satır madde başıdır. Anlam tırnağını şart koşmuyoruz,
        # çünkü OCR açılış tırnağını sık sık '*' ya da '?' okuyor
        # ("dadı *çocuk bakımı...").
        first = t.split()[0] if t.split() else ""
        if first[:1].islower() and len(first) >= 2:
            return True
        return bool(_EREN_HEAD.match(t))


class GulensoyRules(Rules):
    indent = 0.12

    def running_head(self, line, top):
        t = line["text"]
        return top and bool(re.search(r"Köken Bilgisi|Gülensoy|Sözlüğü", t))

    def is_start(self, line, resid, col):
        t = line["text"].lstrip("•·. ")
        # Sütunun en sol seviyesinde olmalı...
        if line["x0"] - col["min_x0"] > self.px(0.07):
            return False
        # ...ve gövdenin belirgin biçimde solunda (sütunda hiç madde başı
        # yoksa en sol seviye gövdenin kendisidir; o zaman bu koşul tutmaz).
        if col["median_x0"] - line["x0"] < self.px(self.indent):
            return False
        if t[:1] in "<~—–=[|":
            return False
        return bool(_GUL_HEAD.match(t))


class EyubogluRules(Rules):
    indent = 0.05

    def running_head(self, line, top):
        if not top:
            return False
        t = line["text"].strip()
        # "KANARYA — 188 — KAP", "— PESTİL": virgülsüz, tire ya da rakamlı
        head = t[:30]
        return "," not in head and (
            bool(re.search(r"[—–]|\d{2,}", head)) or len(t.split()) <= 2
        )

    def is_start(self, line, resid, col):
        t = line["text"].lstrip("*•·.|!' ")
        m = _EYU_HEAD.match(t)
        first = t.split()[0] if t.split() else ""
        caps = _caps_ratio(first.rstrip(",.;:")) >= 0.75 and len(first) >= 3
        if not (m or (caps and "," in t[:32])):
            return False
        # Gövdede de büyük harfli kısaltma geçebiliyor ("TDK.", "TS.");
        # madde başı ya dışarıda ya da uzun ve virgüllü olmalı.
        return resid < -self.px(self.indent) or (m is not None and len(first) >= 4)


RULES = {"eren": ErenRules, "gulensoy": GulensoyRules, "eyuboglu": EyubogluRules}


# -------------------------------------------------------------- ana döngü
def segment(tag: str, pages: list[dict], dpi: float,
            first_page: int = 1, last_page: int = 10**6) -> list[Entry]:
    """OCR sayfalarını okuma sırasıyla dolaşıp maddeleri üretir."""
    rules = RULES[tag](dpi)
    entries: list[Entry] = []
    buf: list[str] = []
    buf_page = 0

    def flush():
        nonlocal buf
        if buf:
            entries.append(Entry(tag, buf_page, join_lines(buf), list(buf)))
        buf = []

    for page in pages:
        pno = page["page"]
        if pno < first_page or pno > last_page:
            continue
        H = page["height"]
        for col in page["columns"]:
            lines = [l for l in col["lines"] if not _is_junk(l, dpi)]
            if not lines:
                continue
            # Sütun başındaki sayfa başlığı
            top_y = min(l["y0"] for l in lines)
            lines = [
                l for l in lines
                if not rules.running_head(l, l["y0"] - top_y < rules.px(0.12)
                                          and l["y0"] < 0.12 * H)
            ]
            good = [l for l in lines if l["conf"] >= 55 and len(l["text"]) >= 12]
            if len(good) < 3:
                good = lines
            a, b = theil_sen([l["x0"] for l in good], [l["y0"] for l in good])
            xs = sorted(l["x0"] for l in good)
            info = {
                "min_x0": xs[min(1, len(xs) - 1)] if len(xs) > 4 else xs[0],
                "median_x0": statistics.median(xs),
            }
            for line in lines:
                resid = line["x0"] - (a + b * line["y0"])
                # Ortalanmış kısa satırlar: Eyuboğlu'nun aktardığı türküler,
                # "— Kar. —" imzaları. Kökenle ilgisiz, metni kirletiyor.
                if resid > rules.px(rules.drop_right) and \
                        line["x1"] - line["x0"] < 0.75 * (col["x1"] - col["x0"]):
                    continue
                if rules.is_start(line, resid, info):
                    flush()
                    buf_page = pno
                buf.append(line["text"])
    flush()
    return entries
