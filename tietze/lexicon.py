"""
OCR bozulmalarını tespit etmek için madde başı doğrulama.

Harici bir Türkçe sözlük yerine kitabın **kendi dizin cildini** (10.pdf)
kullanıyoruz. Dizin, tüm madde başlarının ayrı bir dizgisi ve ayrı bir
taraması: gövde taramasında bozulan bir kelime dizin taramasında büyük
ihtimalle sağlam kalmış oluyor. İki bağımsız tanık.

Dizin biçimi:  "cimcuk c. 2, s. 99"  ->  madde başı "cimcuk"
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import fitz

from .rules import _HOMONYM, _LEADING_JUNK


_INDEX_LINE = re.compile(r"^(.+?)\s+c\s*\.?\s*(\d+)\s*,\s*s\s*\.?\s*(\S+)\s*$")

# Türkçe imlada bulunan karakterler + sözlüğün kullandığı işaretler.
_ALLOWED = set("abcçdefgğhıijklmnoöprsştuüvyz"
               "ABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZ"
               "qwxQWX"          # yabancı adlarda geçebiliyor
               "'’-/ ()")

# OCR'ın harf yerine koyduğu rakam ve işaretler.
_DAMAGE = re.compile(r"[0-9]|[^\w\s'’\-/()]", re.UNICODE)


def _strip_homonym(word: str) -> str:
    return _HOMONYM.sub("", _LEADING_JUNK.sub("", word)).strip().strip(",;:")


def normalize_key(word: str) -> str:
    """Karşılaştırma anahtarı: küçük harf, homonim ve noktalama atılmış."""
    w = _strip_homonym(word).lower()
    w = w.replace("’", "'")
    w = re.sub(r"\s+", " ", w)
    return w.strip()


def load_index_lexicon(index_pdf: Path) -> set[str]:
    """Dizin cildinden madde başı sözvarlığını çıkarır."""
    lex: set[str] = set()
    doc = fitz.open(index_pdf)
    for pno in range(doc.page_count):
        for raw in doc[pno].get_text("text").split("\n"):
            m = _INDEX_LINE.match(raw.strip())
            if not m:
                continue
            key = normalize_key(m.group(1))
            if key:
                lex.add(key)
                # Varyantlar eğik çizgiyle yazılmış olabilir.
                for part in key.split("/"):
                    part = part.strip()
                    if len(part) > 1:
                        lex.add(part)
    doc.close()
    return lex


def _deletions(word: str) -> set[str]:
    """Kelimeden bir karakter silinerek elde edilen tüm biçimler."""
    return {word[:i] + word[i + 1:] for i in range(len(word))}


class Validator:
    """Madde başlarını dizin sözvarlığına göre denetler.

    Yakın eşleşme için SymSpell benzeri 'silme komşuluğu' kullanıyoruz:
    hem sözvarlığının hem sorgunun bir-silik biçimleri eşleşirse iki
    kelime arasındaki düzenleme mesafesi en fazla 2'dir. 35.000 kelimelik
    sözvarlığında bu, difflib ile tek tek karşılaştırmadan kat kat hızlı.
    """

    def __init__(self, lexicon: set[str]):
        self.lexicon = lexicon
        self.by_deletion: dict[str, set[str]] = defaultdict(set)
        for word in lexicon:
            if len(word) < 3 or len(word) > 30:
                continue
            self.by_deletion[word].add(word)
            for d in _deletions(word):
                self.by_deletion[d].add(word)

    def suggest(self, key: str, limit: int = 3) -> list[str]:
        if len(key) < 3:
            return []
        cands: set[str] = set(self.by_deletion.get(key, ()))
        for d in _deletions(key):
            cands |= self.by_deletion.get(d, set())
        cands.discard(key)
        # Uzunluk farkı 2'yi geçenleri ele; en yakınları önce ver.
        scored = [
            (_distance(key, c), c)
            for c in cands
            if abs(len(c) - len(key)) <= 2
        ]
        scored = [(d, c) for d, c in scored if d <= 2]
        scored.sort()
        return [c for _, c in scored[:limit]]

    def check(self, word: str | None) -> dict:
        """Bir madde başını denetler.

        durum:
          'dogrulandi'  dizinde birebir var
          'supheli'     dizinde yok ama yakın bir karşılığı var (öneri verilir)
          'bozuk'       karakter düzeyinde OCR hasarı taşıyor
          'dizinde_yok' temiz görünüyor ama dizinde bulunamadı

        oncelik: 'supheli' kayıtlar için 1 (en olası düzeltme) .. 3 (zayıf).
        Elle gözden geçirirken listenin başından başlanabilsin diye.
        """
        if not word:
            return {"durum": "bos", "oneri": [], "oncelik": 0}

        key = normalize_key(word)
        if not key:
            return {"durum": "bos", "oneri": [], "oncelik": 0}

        if key in self.lexicon:
            return {"durum": "dogrulandi", "oneri": [], "oncelik": 0}

        # Eğik çizgili varyantlardan biri tutuyorsa kabul.
        parts = [p.strip() for p in key.split("/") if len(p.strip()) > 1]
        if any(p in self.lexicon for p in parts):
            return {"durum": "dogrulandi", "oneri": [], "oncelik": 0}

        damaged = bool(_DAMAGE.search(word)) or bool(set(word) - _ALLOWED)
        suggestions = self.suggest(key)
        if suggestions:
            return {
                "durum": "supheli",
                "oneri": suggestions,
                "oncelik": _priority(key, suggestions),
            }
        if damaged:
            return {"durum": "bozuk", "oneri": [], "oncelik": 1}
        return {"durum": "dizinde_yok", "oneri": [], "oncelik": 0}


# Tarayıcının en sık karıştırdığı harf çiftleri. Bir kelime dizindeki
# karşılığından yalnız bu harflerde ayrılıyorsa düzeltme neredeyse kesin.
_CONFUSABLE = [
    {"l", "i", "ı", "1", "I", "İ"},
    {"o", "0", "ö"},
    {"c", "e", "ç"},
    {"f", "t"},
    {"n", "r"},
    {"m", "rn"},
    {"s", "5", "ş"},
    {"g", "ğ", "9"},
    {"u", "ü", "v"},
    {"b", "h"},
]


def _confusable(a: str, b: str) -> bool:
    return any(a in grp and b in grp for grp in _CONFUSABLE)


def _priority(key: str, suggestions: list[str]) -> int:
    """1 = neredeyse kesin düzeltme, 3 = zayıf tahmin."""
    best = suggestions[0]
    dist = _distance(key, best)
    if dist == 1 and len(key) == len(best):
        # Tek harf farkı: fark tarayıcının karıştırdığı bir çiftse kesin.
        diff = [(x, y) for x, y in zip(key, best) if x != y]
        if diff and _confusable(*diff[0]):
            return 1
        return 2 if len(suggestions) == 1 else 3
    if dist == 1:
        return 2 if len(suggestions) == 1 else 3
    return 3


@lru_cache(maxsize=None)
def _distance(a: str, b: str) -> int:
    """Levenshtein mesafesi (kısa kelimeler için yeterince hızlı)."""
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]
