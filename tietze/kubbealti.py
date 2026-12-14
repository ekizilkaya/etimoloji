"""
Kubbealtı Lugatı (Misalli Büyük Türkçe Sözlük, 2010) maddelerini çıkarır.

Etimoloji sözlüğü değil, genel bir Türkçe sözlük: haritada ek bir katman
olarak, etimoloji sözlüklerinin kapsamadığı sözvarlığını göstermek için
kullanılıyor. Her madde için madde başı, sözcük türü, ilk anlam ve (varsa)
sözlüğün parantez içinde verdiği köken bilgisi alınır.

PDF, Adobe ClearScan ile metin katmanı eklenmiş bir tarama:

- Sayfa üç sütun. Gövde metni metin katmanında büyük ölçüde doğru.
- Madde başları gri (renkli baskı) dizilmiş; ClearScan bunların önemli bir
  kısmını tanıyamamış ve görüntü artığı olarak bırakmış (bazı sütunlarda
  madde başlarının yarısı metin katmanında yok ya da bozuk:
  ``I"'.,,..Pı,ıru.L`` = PAÇARIZ). Bu yüzden madde başları sayfa
  görüntüsünden Tesseract ile ayrıca okunur; metin katmanındaki okuma
  yedek olarak kullanılır.
- Madde sınırı metinden bulunur: sütun sol kenarında başlayan büyük harfli
  bir madde başı ve ardından sözcük türü (``i.``, ``sıf``, ``zf``,
  ``geçişli f`` ...) ya da Arap harfli yazılış parantezi. Madde başı
  görüntüde kaldıysa satır sözcük türüyle, içeriden başlar.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path

PDF_DEFAULT = Path("output/sozlukler/kubbetalti/Kubbealti.pdf")
FIRST_PAGE, LAST_PAGE = 29, 1423  # 0 tabanlı; sözlük gövdesi (A ... ZÜLCELAL)
PARSER_VERSION = 4

TESSERACT = os.environ.get(
    "TESSERACT", r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

# --------------------------------------------------------------------------
# Kısaltmalar (sözlüğün "Genel Kısaltmalar" sayfası, PDF s. 28)
# --------------------------------------------------------------------------

# Kubbealtı'nın köken kısaltması -> projedeki kanonik kısaltma
# (tietze/languages.py). Listede karşılığı olmayanlar kendi adıyla kalır.
LANG_MAP: dict[str, str] = {
    "ar": "Ar.", "fars": "Fa.", "fr": "Fr.", "ital": "İt.", "it": "İt.",
    "yun": "Yun.", "grek": "EYun.", "ing": "İng.", "alm": "Alm.",
    "lat": "Lat.", "rus": "Rus.", "erm": "Erm.", "bulg": "Bulg.",
    "sırp": "Sırp-Hırv.", "hırvat": "Sırp-Hırv.", "slav": "Sl.",
    "macar": "Mac.", "mac": "Mac.", "arn": "Arn.", "rume": "Rum.",
    "çingene": "Rom.", "kıpti": "Kıpt.", "port": "Port.", "isp": "İsp.",
    "isv": "İsv.", "ibr": "İbr.", "süry": "Süry.", "felemenk": "Flem.",
    "flaman": "Flem.", "moğ": "Mo.", "çin": "Çin.", "japon": "Jap.",
    "hint": "Hind.", "sans": "Sansk.", "malay": "Malay.", "kürt": "Kürt.",
    "leh": "Leh.", "çek": "Çek.", "fin": "Fin.", "soğd": "Sogd.",
    "türk": "Tk.", "eski türk": "ETk.", "orta türk": "OTk.",
    "e t türk": "EOsm.", "çağatay": "Çağ.", "kıpçak": "Kıp.",
    "tatar": "Tat.", "oğuzca": "Tk.",
    # Listede olup projede karşılığı olmayanlar
    "akat": "Akad.", "got": "Got.", "kelt": "Kelt.", "lapon": "Lapon.",
    "nor": "Norv.", "süm": "Süm.", "tam": "Tamil", "tibet": "Tibet.",
    "tohar": "Tohar.",
}
EXTRA_LANG_NAMES = {
    "Akad.": "Akatça", "Got.": "Gotça", "Kelt.": "Keltçe", "Lapon.": "Laponca",
    "Norv.": "Norveççe", "Süm.": "Sümerce", "Tamil": "Tamil dili",
    "Tibet.": "Tibetçe", "Tohar.": "Toharca",
}

# Sözcük türü ve dilbilgisi işaretleri (madde başından hemen sonra gelir).
# OCR biçimleri: sıf -> stf/szf/sif, birl. -> bir!., bağl. -> bağ!.
_POS_WORDS = (
    r"[iıl1]\.|s[ıiztf1][fr]\.?|zf\.?|zarf|f\.?|edat\.?|ba[ğg][lI!1]\.?|"
    r"ünl\.?|zamir\.?|zam\.?|bir[lI!1i]\.?|ön|son|ek\.?|özel|geçişli|"
    r"geçişsiz|dönüşlü|dönüştü|edilgen|ettirgen|işteş|karşılıklı|"
    r"oldurgan|olumsuz|ortaklaşa|yard\.?|çekimli|takı\.?|Bk\.|bk\."
)
POS_RE = re.compile(rf"^(?:{_POS_WORDS})$")
# Madde başını tanımak için yalnız belirsiz olmayan işaretler ("son",
# "ön", "özel", "f" gövde metninde de sık geçiyor).
START_POS_RE = re.compile(
    r"^(?:[iıl1]\.|s[ıiztf1][fr]\.?|zf\.?|edat\.?|ba[ğg][lI!1]\.|ünl\.|zamir|"
    r"bir[lI!1i]\.|geçişli|geçişsiz|dönüşlü|dönüştü|edilgen|ettirgen|işteş|"
    r"karşılıklı|oldurgan|olumsuz|ortaklaşa|yard\.|çekimli|Bk\.)$"
)
_VARIANT_PAREN = re.compile(r"^\([A-Za-zçğıöşüâîûÇĞİÖŞÜÂÎÛ]{1,4}\)$")
_VARIANT_PAREN_GLUED = re.compile(r"^\([A-Za-zçğıöşüâîûÇĞİÖŞÜÂÎÛ]{1,4}\)-(?=\w)")
_BULLETS = "•·▪"
POS_LEAD_RE = re.compile(
    rf"^(?:(?:{_POS_WORDS})(?:\s+ve\s+|\s+|$))+", re.UNICODE
)
# Madde içi kullanım etiketleri (halk ağzı., mec., eski. ...): küçük harfli,
# noktayla biten kısa sözcükler.
LABEL_RE = re.compile(
    r"^(?:[+♦•]\s*)?(?:halk ağzı|[a-zçğıöşü]{2,11})\.(?=\s|$)"
)
SENSE_RE = re.compile(r"^(?:\d{1,2}|[ıIl])\s?\.(?=\s|$)")

UPPER = "ABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZÂÎÛQWX"
LOWER = "abcçdefgğhıijklmnoöprsştuüvyzâîûqwx"
LETTERS = set(UPPER + LOWER)


def tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def tr_upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


def fold(s: str) -> str:
    """Eşleştirme anahtarı: küçük harf, düzeltme işaretsiz."""
    s = tr_lower(s.strip())
    s = s.translate(str.maketrans("âîûÂÎÛ", "aiuaiu"))
    return re.sub(r"[^a-zçğıöşü\- ]", "", s).strip(" -")


# --------------------------------------------------------------------------
# Sayfa: sütunlar ve satırlar
# --------------------------------------------------------------------------

def page_rows(page) -> list[dict]:
    """Metin katmanından sütun sıralı satırlar.

    Her satır: col, x0 (sütun sol kenarına göre dx), y0, y1, words
    [(x0, x1, text)]. Arap harfli yazılışlar satırı parçalara böldüğü için
    aynı yükseklikteki parçalar birleştirilir.
    """
    W = page.rect.width
    words = [w for w in page.get_text("words") if w[4].strip()]
    b1, b2 = _column_bounds(words, W)
    cols: list[list] = [[], [], []]
    for x0, y0, x1, y1, text, *_ in words:
        c = 0 if x0 < b1 else (1 if x0 < b2 else 2)
        cols[c].append((x0, y0, x1, y1, text))
    rows_out = []
    for ci, col in enumerate(cols):
        col.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
        rows: list[dict] = []
        for w in col:
            yc = (w[1] + w[3]) / 2
            if rows and abs(rows[-1]["yc"] - yc) < 3.6:
                r = rows[-1]
                r["w"].append(w)
                r["yc"] = (r["yc"] * (len(r["w"]) - 1) + yc) / len(r["w"])
            else:
                rows.append({"yc": yc, "w": [w]})
        if not rows:
            continue
        starts = sorted(min(w[0] for w in r["w"]) for r in rows)
        left = starts[len(starts) // 5]
        for r in rows:
            ws = sorted(r["w"], key=lambda w: w[0])
            rows_out.append({
                "col": ci,
                "left": left,
                "dx": ws[0][0] - left,
                "y0": min(w[1] for w in ws),
                "y1": max(w[3] for w in ws),
                "words": [(w[0], w[2], w[4]) for w in ws],
            })
    return rows_out


def _column_bounds(words, W: float) -> tuple[float, float]:
    """Sütun sınırları: 2. ve 3. sütunun sol kenarının hemen solu.

    Sütunlar arası boşluk yalnız ~3 pt (1. sütunun satırları ~216'da
    biter, 2. sütun ~219'da başlar); sayfadan sayfaya kayma da birkaç pt.
    Bu yüzden sınır her sayfada sol kenarlardan hesaplanır.
    """
    xs = sorted(w[0] for w in words)
    out = []
    for frac, default in ((0.348, 0.342), (0.662, 0.655)):
        E = frac * W
        cand = [x for x in xs if E - 25 <= x <= E + 25]
        # Sütun sol kenarı en yoğun 4 pt'lik pencere (~80 satır başı);
        # önceki sütunun satır sonu parçaları ("ha­") dağınık kalır.
        best_n, start = 0, None
        j = 0
        for i, v in enumerate(cand):
            while cand[j] < v - 4:
                j += 1
            if i - j + 1 > best_n:
                best_n, start = i - j + 1, cand[j]
        out.append((start - 2.5) if (start is not None and best_n >= 10)
                   else default * W)
    return out[0], out[1]


def _is_running_head(row: dict, first_in_col: bool) -> bool:
    text = " ".join(w[2] for w in row["words"])
    if re.fullmatch(r"[-–\s\d]+", text) or re.fullmatch(r"[-–]\s*[\d\s]+\s*[-–]?", text):
        return True  # sayfa numarası "- 972 -"
    if first_in_col and row["y1"] < 32:
        return True  # üst başlık (PAÇALIK)
    return False


def _upper_ratio(s: str) -> float:
    letters = [ch for ch in s if ch in LETTERS]
    if not letters:
        return 0.0
    up = sum(1 for ch in letters if ch in UPPER or ch in "il")
    return up / len(letters)


def _garbage_ratio(s: str) -> float:
    s = s.replace(" ", "")
    if not s:
        return 0.0
    return sum(1 for ch in s if ch not in LETTERS and ch not in "-'’") / len(s)


def classify_row(row: dict) -> dict | None:
    """Satır bir madde başlatıyorsa madde başı bölgesini döndürür.

    {kind, k (sözcük türü/parantez indeksi), head_text, x_end}
    kind: "main" (büyük harfli madde başı), "derived" (• ile türemiş madde),
    "lost" (madde başı metin katmanında yok, görüntüde).
    """
    words = row["words"]
    toks = [w[2] for w in words]
    if not toks or toks[0] in {"*", "★", "✩", "☆"}:
        return None
    k = None
    for i, t in enumerate(toks[:14]):
        # "Pa (Pay) -ber-ca": parantezli biçim madde başının parçası
        if (_VARIANT_PAREN.match(t) and i + 1 < len(toks)
                and toks[i + 1].startswith("-")):
            continue
        if _VARIANT_PAREN_GLUED.match(t):
            continue
        # Arap harfli yazılış parantezinin açılışı ClearScan'de 'C' olabiliyor
        # (BEYN C:ı-!-!), ATŞAN C:;l.::.1.c), BUHRAN C);.:>•-D)):
        arabic_c = (i > 0 and t.startswith("C") and len(t) >= 2
                    and t[1] not in LETTERS and _garbage_ratio(t[1:]) >= 0.4)
        if START_POS_RE.match(t) or t.startswith("(") or t.startswith("[") or arabic_c:
            k = i
            break
    if k is None:
        return None
    head = [_VARIANT_PAREN_GLUED.sub("-", h) for h in toks[:k] if not _VARIANT_PAREN.match(h)]
    head_s = " ".join(head)
    # Deyimler ("Paçavra gibi: ...") küçük harfli sözcükten sonra ':' ile biter;
    # bozuk ClearScan madde başındaki ':' (PÂDİŞAH, BARBAR) deyim değildir.
    is_idiom = (":" in head_s and _garbage_ratio(head_s) < 0.25
                and bool(re.search(r"[a-zçğıöşüâîû]:", head_s)))
    if is_idiom or re.match(r"^\d", head_s):
        return None  # deyim ("Paçavra gibi: ...") ya da anlam numarası
    dx = row["dx"]
    x_end = words[k][0]
    nxt = toks[k]
    rest = toks[k:k + 8]
    has_pos = any(START_POS_RE.match(t) for t in rest)

    if dx <= 9:
        if not head:
            return None  # "(Sait Faik)." gibi devam satırı
        bullet = head[0][:1] in _BULLETS
        core = " ".join(h.strip(_BULLETS) for h in head
                        if h.strip(_BULLETS) and h not in {"-", "–"})
        # "Pa -ber-ca" -> "Pa-ber-ca"
        core = re.sub(r"\s+(?=-[a-zçğıöşüâîû])", "", core)
        if bullet and core and core[:1] in UPPER:
            return {"kind": "derived", "k": k, "head_text": core, "x_end": x_end}
        if not core:
            return None
        if not (has_pos or nxt.startswith("(")):
            return None
        if _upper_ratio(core) >= 0.75 or _garbage_ratio(core) >= 0.3:
            return {"kind": "main", "k": k, "head_text": core, "x_end": x_end}
        # Büyük harfli olmayan, tek sözcüklük türemiş madde (• OCR'da düşmüş)
        if (len(head) == 1 and core[:1] in UPPER and has_pos
                and words[0][0] - row["left"] > 4):
            return {"kind": "derived", "k": k, "head_text": core, "x_end": x_end}
        return None

    if dx <= 140:
        if (head and dx <= 24 and has_pos and len(head[0]) >= 3
                and head[0][:1] in UPPER and _upper_ratio(head[0]) < 0.6):
            # İçeriden başlayan küçük harfli türemiş madde (• düşmüş):
            # "Padişahô C.?W4) sıf." (ikinci parça Arap harfli yazılış artığı)
            return {"kind": "derived", "k": k, "head_text": " ".join(head),
                    "x_end": x_end}
        core = " ".join(h.strip(_BULLETS) for h in head if h.strip(_BULLETS))
        core = re.sub(r"\s+(?=-[a-zçğıöşüâîû])", "", core)
        if head and not (_upper_ratio(core) >= 0.75 or _garbage_ratio(core) >= 0.3
                         or core.startswith(("-", "–"))):
            # İçeriden başlayan küçük harfli türemiş madde (• düşmüş):
            # "Padişahô (...) sıf."
            if len(head) <= 2 and core[:1] in UPPER and has_pos and dx <= 24:
                return {"kind": "derived", "k": k, "head_text": core,
                        "x_end": x_end}
            return None
        if not has_pos:
            return None
        return {"kind": "lost", "k": k, "head_text": core, "x_end": x_end}
    return None


# --------------------------------------------------------------------------
# Madde başlarının görüntüden okunması (Tesseract, sayfa başına tek çağrı)
# --------------------------------------------------------------------------

def _tesseract_lines(img, psm: int = 6) -> list[dict]:
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        img.save(path)
        env = dict(os.environ, OMP_THREAD_LIMIT="1")
        r = subprocess.run(
            [TESSERACT, path, "-", "-l", "tur", "--psm", str(psm),
             "-c", "preserve_interword_spaces=1", "tsv"],
            capture_output=True, env=env,
        )
    finally:
        os.unlink(path)
    words = []
    for line in r.stdout.decode("utf-8", "replace").splitlines()[1:]:
        f = line.split("\t")
        if len(f) < 12 or f[0] != "5" or not f[11].strip():
            continue
        words.append({"x": int(f[6]), "y": int(f[7]), "w": int(f[8]),
                      "h": int(f[9]), "conf": float(f[10]), "text": f[11],
                      "line": (int(f[2]), int(f[3]), int(f[4]))})
    return words


def ocr_heads(page, boxes: list[tuple[float, float, float, float]],
              dpi: int = 360) -> list[tuple[str, float]]:
    """Kutuları alt alta dizip tek görüntüde okur; kutu başına (metin, güven)."""
    import fitz  # noqa: F401
    from PIL import Image

    if not boxes:
        return []
    crops = []
    for (x0, y0, x1, y1) in boxes:
        pix = page.get_pixmap(clip=(x0, y0, x1, y1), dpi=dpi, colorspace="gray")
        im = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        # Gri madde başı mürekkebini koyulaştır (Tesseract ince griyi kaçırıyor)
        im = im.point(lambda v: 0 if v < 185 else 255)
        crops.append(im)
    gap = 40
    pad = 30
    W = max(c.width for c in crops) + 2 * pad
    H = sum(c.height for c in crops) + gap * (len(crops) + 1)
    canvas = Image.new("L", (W, H), 255)
    spans = []
    y = gap
    for c in crops:
        canvas.paste(c, (pad, y))
        spans.append((y, y + c.height))
        y += c.height + gap
    words = _tesseract_lines(canvas)
    out: list[list[dict]] = [[] for _ in boxes]
    for w in words:
        cy = w["y"] + w["h"] / 2
        for i, (a, b) in enumerate(spans):
            if a - gap / 2 <= cy <= b + gap / 2:
                out[i].append(w)
                break
    res = []
    for ws, (a, b) in zip(out, spans):
        # Kutuya üst/alt satırın parçası da girebiliyor ("mak PAÇAL"):
        # merkeze en yakın Tesseract satırı alınır.
        lines: dict[tuple, list[dict]] = {}
        for w in ws:
            lines.setdefault(w["line"], []).append(w)
        mid = (a + b) / 2
        best = min(lines.values(), default=[],
                   key=lambda L: abs(sum(w["y"] + w["h"] / 2 for w in L) / len(L) - mid)
                   - 0.02 * sum(w["w"] for w in L))
        best.sort(key=lambda w: w["x"])
        text = " ".join(w["text"] for w in best)
        conf = min((w["conf"] for w in best), default=-1.0)
        res.append((text, conf))

    # Toplu blokta Tesseract'ın atladığı tek tük kutular (ÂBRÎZ, ÂCİL vb.)
    # tek satır kipinde (psm=7) ayrıca okunur.
    for i, (text, _) in enumerate(res):
        if text:
            continue
        c = crops[i]
        solo = Image.new("L", (c.width + 2 * pad, c.height + 2 * pad), 255)
        solo.paste(c, (pad, pad))
        sw = _tesseract_lines(solo, psm=7)
        sw.sort(key=lambda w: w["x"])
        if sw:
            res[i] = (" ".join(w["text"] for w in sw), min(w["conf"] for w in sw))
    return res


# --------------------------------------------------------------------------
# Madde başı temizliği
# --------------------------------------------------------------------------

_HEAD_OK = re.compile(r"^[A-ZÇĞİÖŞÜÂÎÛa-zçğıöşüâîû'’]+(?:[ -][A-ZÇĞİÖŞÜÂÎÛa-zçğıöşüâîû'’]+)*$")


_WORD_OK = re.compile(r"^[A-ZÇĞİÖŞÜÂÎÛa-zçğıöşüâîû'][A-ZÇĞİÖŞÜÂÎÛa-zçğıöşüâîû'\-]*$")


def _strict_upper(tok: str) -> bool:
    tok = tok.rstrip(".,;:")
    letters = [ch for ch in tok if ch in LETTERS]
    if not letters or re.search(r"[\d.,;:()]", tok):
        return False
    return sum(ch in UPPER for ch in letters) / len(letters) >= 0.75


def _normalize_chars(s: str) -> str:
    s = unicodedata.normalize("NFC", s)
    s = s.replace("’", "'").replace("‘", "'").replace("—", "-").replace("–", "-")
    s = re.sub(r"[|•·▪*★©®]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _clean_head(s: str, kind: str, source: str) -> str:
    """Madde başı okumasını temizler; değişkenler " - " ile ayrılır.

    Büyük harfli maddelerde (main/lost) kutuya komşu satırdan sızan küçük
    harfli parçalar ("mak PAÇAL", "Kü. PÂBEND") atılır ve tire değişken
    ayıracıdır (PAÇOZ-PAÇUZ). Türemiş maddelerde tire sözcüğün parçasıdır
    (Pâ-bürehne); değişken ayıracı yalnız boşluklu tiredir.
    """
    s = _normalize_chars(s)
    if not s:
        return ""
    if kind in ("main", "lost"):
        s = re.sub(r"\s*-\s*", " - ", s)
        toks = s.split(" ")
        if source == "metin":
            # ClearScan: küçük i/l büyük harf yerine (PAGANİZM -> PAGANiZM)
            ok = lambda t: _upper_ratio(t) >= 0.75 and not re.search(r"[\d.,;:()]", t)
        else:
            ok = _strict_upper
        while toks and not (ok(toks[0])):
            toks.pop(0)
        while toks and not (ok(toks[-1])):
            toks.pop()
        toks = [t.rstrip(".,;:") for t in toks]
        s_up = " ".join(toks)
        parts = []
        for part in s_up.split(" - "):
            p = part.strip(" .,;:")
            # Harf arası boşluk ("PA ÇALI K", "AS ELI", OCR "PAHI L"): tek
            # harfli parça varsa birleştir
            bits = p.split(" ")
            if len(bits) > 1 and min(len(b) for b in bits) <= 1:
                p = "".join(bits)
            if source == "metin":
                # ClearScan büyük harf içinde küçük i/l: HAliF = HALİF,
                # AllNllK = ALINLIK, KlSlM = KISIM, PAGANiZM = PAGANİZM
                p = p.replace("li", "Lİ").replace("ll", "LI").replace("l", "I")
                p = p.replace("i", "İ").replace("ô", "Â")
            if p:
                parts.append(tr_upper(p))
        res_up = " - ".join(parts)
        if res_up:
            return res_up
        # 'lost' maddelerde Tesseract küçük/karışık harfli türemiş ya da ana
        # madde başı döndürebiliyor ("© Âcilen", "* Âcizâne", "açıcı", "ÂciL").
        if kind == "lost" and source == "ocr":
            cand = re.sub(r"^[oO0•]\s*(?=[A-ZÇĞİÖŞÜÂÎÛ])", "", s.strip(" .,;:-"))
            if len(cand) >= 3 and _HEAD_OK.match(cand) and not re.search(r"\d", cand):
                return cand
        return ""
    # Türemiş madde: baştaki temiz sözcükler; ilk bozuk parçada dur
    if source == "metin":
        s = s.replace("ô", "â")  # ClearScan â/î'yi ô okuyor (bahô, Padişahô)
    s = re.sub(r"\s+-\s+", " \u2016 ", s)
    out = []
    for t in s.split(" "):
        if t == "\u2016":
            out.append(t)
            continue
        t = t.strip(".,;:")
        if not _WORD_OK.match(t):
            break
        out.append(t)
    while out and out[-1] == "\u2016":
        out.pop()
    return " ".join(out).replace(" \u2016 ", " - ")


def _head_score(s: str, kind: str) -> int:
    if not s:
        return -10
    score = 0
    for f in s.split(" - "):
        if _HEAD_OK.match(f) and not re.search(r"--|^-|-$", f):
            score += 2
        else:
            score -= 3
        letters = [ch for ch in f if ch in LETTERS]
        if len(letters) < 2 and f not in {"A", "E", "O", "Ö", "U", "Ü", "I", "İ"}:
            score -= 1
    return score


def choose_head(ocr: str, conf: float, text: str, kind: str) -> tuple[str, str]:
    """OCR ve metin katmanı okumalarından madde başını seçer.

    Döner: (madde başı, kaynak) — kaynak "ocr", "metin", "uyusan" ya da
    "supheli".
    """
    o = _clean_head(ocr, kind, "ocr")
    t = _clean_head(text, kind, "metin") if text else ""
    if kind == "derived":
        # Türemiş maddeler gövde fontuyla dizilmiş; metin katmanı güvenilir
        if t and o and fold(o) == fold(t):
            return t, "uyusan"
        if _head_score(t, kind) >= 2:
            return t, "metin"
        if _head_score(o, kind) >= 2:
            return o, "ocr"
        return t or o, "supheli"
    if o and t and fold(o) == fold(t):
        return o, "uyusan"
    if o and t and len(o) == len(t) and fold(o).replace("ü", "u") == fold(t).replace("ü", "u"):
        # Tesseract Û'yu Ü okuyor (MATBÜ), ClearScan düzeltme işaretini atıyor
        # (MATBU): ikisi birlikte MATBÛ
        merged = "".join("Û" if (a == "Ü" and b == "U") else a for a, b in zip(o, t))
        return merged, "uyusan"
    so, st = _head_score(o, kind), _head_score(t, kind)
    if kind == "lost" and t.startswith("-"):
        # İlk biçim görüntüde kalmış: "- PAÇUZ" -> OCR "PAÇOZ - PAÇUZ"
        st -= 2
    if so >= 2 and (so >= st or conf >= 60):
        return o, "ocr"
    if st >= 2:
        return t, "metin"
    if so > st:
        return o, "supheli"
    return t or o, "supheli"


# --------------------------------------------------------------------------
# Madde gövdesi: köken parantezi ve ilk anlam
# --------------------------------------------------------------------------

def _match_paren(s: str, i: int, open_ch: str = "(", close_ch: str = ")") -> int:
    depth = 0
    end = min(len(s), i + 600)
    for j in range(i, end):
        ch = s[j]
        if ch == open_ch:
            # ClearScan Arapça transkripsiyon harfi ḳ'yı '(' okuyor ('a(ib, a(ab):
            # sözcük ortasındaki '(' iç parantez değildir.
            if (open_ch == "(" and j > i and j + 1 < end
                    and s[j - 1] in (LETTERS | {"'"}) and s[j + 1] in LETTERS):
                continue
            depth += 1
        elif ch == close_ch or (close_ch == ")" and ch == "}" and depth == 1):
            depth -= 1
            if depth == 0:
                return j
    # Fiil geçişlilik etiketi: "(-i/", "(-e " gibi kapanmayan kısa parantezler
    if open_ch == "(":
        m = re.match(r"\(-(?:i|e|de|den|le)\b[^\s)]{0,2}", s[i:i + 12])
        if m:
            return i + m.end() - 1
    return -1


_LATIN_WORD = re.compile(r"[a-zçğıöşüâîûA-ZÇĞİÖŞÜÂÎÛ]{2,}")


def _is_arabic_spelling(content: str) -> bool:
    """Arap harfli yazılışın OCR artığı mı? (Latin sözcük yok denecek kadar az)"""
    c = content.strip()
    if not c:
        return True
    if any(ord(ch) > 0x2000 and ch not in "’‘“”–—…" for ch in c):
        return True
    words = _LATIN_WORD.findall(c)
    letters = sum(len(w) for w in words)
    return letters < 0.55 * len(c.replace(" ", "")) or (len(words) <= 1 and len(c) < 12
                                                       and not re.match(r"^\s*<", c))


_LANG_TOKEN = re.compile(
    r"^\s*(?:<\s*)?((?:Eski|Orta)\s+Türk|E\.\s*T\.\s*Türk|[A-ZÇİÖŞÜ][a-zçğıöşü]{0,10})\s*\.",
)


def parse_origin(content: str) -> tuple[str | None, str]:
    """Köken parantezinden kanonik dil kodu.

    "Ar. eşer'in çoğul şekli" -> Ar.; "Fr. patchouli < İng." -> Fr.
    (Türkçeye doğrudan geçtiği dil, zincirin ilk halkası);
    "< paha+lan-mak", "nispet eki -i ile" -> Tk. (Türkçede yapılmış);
    "Kökü belli değildir" -> ??.
    """
    c = re.sub(r"\s+", " ", content).strip()
    if re.search(r"kökü belli değil|aslı (?:belli|bilinmi)|kökeni belli değil", c, re.I):
        return "??", c
    m = _LANG_TOKEN.match(c)
    if m:
        key = fold(m.group(1).replace(".", " ")).replace("  ", " ")
        key = re.sub(r"\s+", " ", key)
        if key in LANG_MAP:
            return LANG_MAP[key], c
    if c.startswith("<") or re.search(r"\+\s*[a-zçğıöşü-]|eki|ekiyle|birleş|kalıplaş"
                                      r"|-mak|-mek|türe|kısaltma", c):
        return "Tk.", c
    return None, c


_LABEL_WORDS = {
    "halk ağzı", "ağzı", "mec", "eski", "argo", "edeb", "teşmil", "alay", "kaba",
    "şaka", "teklifsiz", "yeni", "yeniden", "yanlış tür", "tür", "kısa",
    "dilb", "ahlak", "anat", "arkeo", "asker", "astro", "biyo", "bota", "coğ",
    "deniz", "din", "elektr", "fels", "fıkıh", "fizik", "fizyo", "geo",
    "hadis", "harita", "hat", "hava", "hukuk", "iktisat", "inşaat", "işletme",
    "jeo", "kimya", "kuyum", "maliye", "mantık", "marangoz", "mat", "matbaa",
    "mekanik", "metal", "meteo", "mimar", "miner", "mus", "musiki", "okçuluk",
    "psiko", "sanat", "sinema", "sosyo", "spor", "süsleme", "tarih",
    "tarikat", "tasavvuf", "tecvid", "teknik", "tekno", "tekstil", "tezhip",
    "tıp", "ticaret", "tiyatro", "tv", "zoo", "çocuk dili", "hayvan",
    "bitki", "ünl", "zf", "sıf", "edat", "bağl",
}


_BAD_GLOSS_CHARS = re.compile(
    r"[^\x20-\x7eçğıöşüÇĞİÖŞÜâîûÂÎÛêôÊÔéèáàúùíì’‘“”–—…°·×÷±²³§]"
)


def _norm_pos(pos: str) -> str:
    s = re.sub(r"\s+", " ", pos).strip()
    # Sondaki anlam numarası ("i. 1.", "sıf ı.", "i. l.")
    s = re.sub(r"(?:^|\s)(?:\d{1,2}|[ıIl])\.$", "", s).strip()
    s = re.sub(r"\bbir[lI!1i]\.?", "birl.", s)
    s = re.sub(r"\bs[ıiztf1][fr]\.?", "sıf.", s)
    s = re.sub(r"\bzf\.?", "zf.", s)
    s = re.sub(r"\bdönüştü\b", "dönüşlü", s)
    s = re.sub(r"\bba[ğg][lI!1]\.?", "bağl.", s)
    s = re.sub(r"\bf(?=$|\s)", "f.", s)
    return re.sub(r"\s+", " ", s).strip()


def _clean_gloss(gloss: str) -> str:
    g = _BAD_GLOSS_CHARS.sub("", gloss)
    g = re.sub(r"\s+", " ", g).strip(" .,;")
    # Baştaki tek başına kalmış anlam numarası ("I. Topuk" -> "Topuk")
    g = re.sub(r"^(?:[Iı1-9]\s*\.)\s+", "", g)
    return g


def parse_body(body: str) -> dict:
    """Madde başından sonraki metinden sözcük türü, köken ve ilk anlam."""
    s = body.strip()
    # Arap harfli yazılışın OCR artığı parantezleri bozabiliyor ("().JT) i.");
    # baştaki ilk sözcük türü işaretine, arada köken parantezi yoksa atla.
    m = re.search(r"(?:^|\s)(?:[iıl1]\.|s[ıiztf1][fr]\.?|zf\.?|bir[lI!1i]\.|geçişli|"
                  r"geçişsiz|dönüşlü|edilgen|ettirgen|işteş|edat|zamir|ünl\.|Bk\.)(?=\s)",
                  s[:90])
    if m and m.start() > 0:
        prefix = s[:m.start()]
        if not re.search(r"\(\s*(?:<|[A-ZÇİÖŞÜ][a-zçğıöşü]{0,9}\.)", prefix):
            s = s[m.start():]
    pos: list[str] = []
    origin, origin_raw, labels = None, "", []
    for _ in range(14):
        s = s.lstrip(" ,;")
        if not s:
            break
        if s[0] == "(":
            j = _match_paren(s, 0)
            if j < 0:
                break
            content = s[1:j]
            if not _is_arabic_spelling(content) and origin is None and not origin_raw:
                origin, origin_raw = parse_origin(content)
            s = s[j + 1:]
            continue
        if s[0] == "[":
            j = _match_paren(s, 0, "[", "]")
            if j < 0:
                break
            s = s[j + 1:]
            continue
        m = POS_LEAD_RE.match(s)
        if m and m.group(0).strip():
            pos.append(m.group(0).strip())
            s = s[m.end():]
            continue
        m = SENSE_RE.match(s)
        if m:
            s = s[m.end():]
            continue
        m = LABEL_RE.match(s)
        if m:
            lab = m.group(0).strip(" +♦•.")
            if lab in _LABEL_WORDS:
                labels.append(lab)
                s = s[m.end():]
                continue
        if s[0] in "+♦•":
            s = s[1:]
            continue
        break

    xref = None
    m = re.match(r"^(?:Bk|bk)\.\s*([^.;:]+)", s)
    if pos and pos[-1].lower().startswith("bk"):
        m2 = re.match(r"^\s*([^.;:(]+)", s)
        if m2:
            xref = m2.group(1).strip()
    elif m:
        xref = m.group(1).strip()

    gloss = s
    cut = len(gloss)
    for pat in (r":", r"\s\d{1,2}\.\s", r"\s[+♦]\s", r"\s\*\s", r"\s★", r"\s•\s",
                r"\s(?:ll|lll|IIII|llll)\s"):
        mm = re.search(pat, gloss)
        if mm:
            cut = min(cut, mm.start())
    gloss = gloss[:cut]
    gloss = _clean_gloss(gloss)
    if xref:
        gloss = ""
    return {
        "pos": _norm_pos(" ".join(pos)),
        "origin": origin,
        "origin_raw": origin_raw[:160],
        "labels": labels,
        "gloss": gloss[:300],
        "xref": xref,
    }


# --------------------------------------------------------------------------
# Sayfa işleme
# --------------------------------------------------------------------------

def _join_tokens(tokens: list[str]) -> str:
    out = ""
    for t in tokens:
        if not out:
            out = t
        elif out.endswith("\xad"):
            out = out[:-1] + t
        else:
            out += " " + t
    return out.replace("\xad", "")


def process_page(doc, pno: int, ocr: bool = True) -> dict:
    """Bir sayfanın satırlarını madde parçalarına ayırır.

    Sayfa sınırını aşan maddeler sonradan birleştirilir: sayfanın ilk
    parçası `cont` (önceki sayfadaki maddenin devamı).
    """
    page = doc[pno]
    rows = page_rows(page)
    seen_cols = set()
    items = []  # (kind, head info | None, tokens)
    boxes, box_idx = [], []
    cur = {"start": None, "tokens": []}
    pieces = [cur]
    for r in rows:
        first = r["col"] not in seen_cols
        seen_cols.add(r["col"])
        if _is_running_head(r, first):
            continue
        info = classify_row(r)
        toks = [w[2] for w in r["words"]]
        if info:
            k = info["k"]
            cur = {"start": {
                "kind": info["kind"], "head_text": info["head_text"],
                "col": r["col"], "y": round(r["y0"], 1),
            }, "tokens": toks[k:]}
            pieces.append(cur)
            x0 = r["left"] - 3 + (5 if info["kind"] == "derived" else 0)
            boxes.append((x0, r["y0"] - 1.5, info["x_end"] - 0.3, r["y1"] + 1.5))
            box_idx.append(len(pieces) - 1)
        else:
            cur["tokens"].extend(toks)
    heads = ocr_heads(page, boxes) if (ocr and boxes) else [("", -1.0)] * len(boxes)
    for (text, conf), i in zip(heads, box_idx):
        pieces[i]["start"]["ocr"] = text
        pieces[i]["start"]["conf"] = conf
    out = []
    for p in pieces:
        body = _join_tokens(p["tokens"])
        if p["start"] is None:
            out.append({"cont": True, "body": body})
        else:
            out.append({**p["start"], "body": body})
    return {"page": pno, "v": PARSER_VERSION, "pieces": out}


# --------------------------------------------------------------------------
# Tüm belge
# --------------------------------------------------------------------------

def _worker(args):
    pdf, pages, ocr = args
    import fitz

    doc = fitz.open(pdf)
    return [process_page(doc, p, ocr) for p in pages]


def extract_pages(pdf: Path, cache: Path, pages: list[int], workers: int = 6,
                  ocr: bool = True, log=print) -> dict[int, dict]:
    done: dict[int, dict] = {}
    if cache.exists():
        with cache.open(encoding="utf-8") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if d.get("v") == PARSER_VERSION:
                    done[d["page"]] = d
    todo = [p for p in pages if p not in done]
    if todo:
        log(f"Kubbealtı: {len(todo)} sayfa işlenecek ({len(done)} önbellekte)")
        from concurrent.futures import ProcessPoolExecutor

        chunks = [todo[i:i + 8] for i in range(0, len(todo), 8)]
        n = 0
        with cache.open("a", encoding="utf-8") as fh, \
                ProcessPoolExecutor(max_workers=workers) as ex:
            for res in ex.map(_worker, [(str(pdf), c, ocr) for c in chunks]):
                for d in res:
                    done[d["page"]] = d
                    fh.write(json.dumps(d, ensure_ascii=False) + "\n")
                n += len(res)
                fh.flush()
                if n % 80 < 8:
                    log(f"  {n}/{len(todo)} sayfa")
    return done


def _fix_body_ocr(entries: list[dict]) -> None:
    """ClearScan'in gövde metnindeki sık hatası: m -> rn (yükselrnek).

    Sözlüğün kendi sözvarlığına bakılır: 'rn'li biçimin 'm'li karşılığı
    metinde daha sık geçiyorsa düzeltilir ('örnek', 'modern' korunur).
    """
    freq: Counter[str] = Counter()
    for e in entries:
        freq.update(re.findall(r"[a-zçğıöşüâîû]+", tr_lower(e["gloss"])))

    def fix(word: str) -> str:
        if "rn" not in word:
            return word
        low = tr_lower(word)
        cand = low.replace("rn", "m")
        if freq[cand] > max(2, 2 * freq[low]):
            return word.replace("rn", "m")
        return word

    for e in entries:
        if "rn" in e["gloss"]:
            e["gloss"] = re.sub(r"[A-Za-zÇĞİÖŞÜçğıöşüâîû]+", lambda m: fix(m.group(0)), e["gloss"])


def build_entries(pages: dict[int, dict]) -> list[dict]:
    entries: list[dict] = []
    last = None
    for pno in sorted(pages):
        for piece in pages[pno]["pieces"]:
            if piece.get("cont"):
                if last is not None:
                    last["body"] = _join_tokens([last["body"], piece["body"]]) \
                        if last["body"].endswith("\xad") else (last["body"] + " " + piece["body"])
                continue
            last = {**piece, "page": pno + 1}
            entries.append(last)

    # Madde başı okunamayan "başlangıçlar" çoğunlukla yanlış alarm (anlam
    # numarası, kaynak kısaltması "Ö.T.S.)" ile başlayan devam satırı):
    # önceki maddenin gövdesine geri eklenir.
    kept: list[dict] = []
    rejected = 0
    for e in entries:
        head, how = choose_head(e.get("ocr", ""), e.get("conf", -1), e["head_text"], e["kind"])
        forms = [f for f in (x.strip() for x in head.split(" - ")) if f]
        if forms and _head_score(head, e["kind"]) >= 2 * len(forms):
            e["_head"], e["_how"], e["_forms"] = head, how, forms
            alts = []
            for src, raw in (("ocr", e.get("ocr", "")), ("metin", e["head_text"])):
                c = _clean_head(raw, e["kind"], src)
                n = len([f for f in c.split(" - ") if f])
                if c and _head_score(c, e["kind"]) >= 2 * n:
                    alts.append((c, src))
            e["_alts"] = alts
            kept.append(e)
        else:
            rejected += 1
            if kept and _garbage_ratio(e["head_text"]) < 0.3:
                kept[-1]["body"] += " " + e["head_text"] + " " + e["body"]
    build_entries.rejected = rejected

    # İki okuma ayrışıyorsa sözlüğün alfabetik sırası karar verir: komşu
    # madde başlarıyla daha uzun ortak önek paylaşan okuma seçilir
    # (A'SER: OCR "HER", metin "A'SER"; komşular ASEPSİ, ASES).
    def cpl(a: str, b: str) -> int:
        n = 0
        for x, y in zip(a, b):
            if x != y:
                break
            n += 1
        return n

    def letters(x: str) -> str:
        return re.sub(r"[^a-zçğıöşü]", "", fold(x).replace("ü", "u"))

    for i, e in enumerate(kept):
        if e["kind"] == "derived" or len({letters(a) for a, _ in e["_alts"]}) < 2:
            continue
        nb = [fold(kept[j]["_forms"][0]) for j in (i - 1, i + 1) if 0 <= j < len(kept)]
        scored = [(max((cpl(fold(a.split(" - ")[0]), b) for b in nb), default=0), a, s)
                  for a, s in e["_alts"]]
        scored.sort(key=lambda x: -x[0])
        if scored[0][0] > scored[1][0] and fold(scored[0][1]) != fold(e["_head"]):
            e["_head"], e["_how"] = scored[0][1], scored[0][2] + "+sira"
            e["_forms"] = [f for f in (x.strip() for x in e["_head"].split(" - ")) if f]

    out = []
    for e in kept:
        how, forms = e["_how"], e["_forms"]
        parsed = parse_body(e["body"])
        if e["kind"] != "derived" and not parsed["pos"].lower().startswith("bir"):
            # Birleşik (birl.) olmayan madde başı tek sözcüktür; aradaki
            # boşluk geniş harf aralığının OCR izi ("Bİ LAR", "YARA RLIK")
            forms = [f.replace(" ", "") for f in forms]
        word = tr_lower(forms[0])
        out.append({
            "word": word,
            "forms": [tr_lower(f) for f in forms],
            "kind": e["kind"],
            "pos": parsed["pos"],
            "origin": parsed["origin"],
            "origin_raw": parsed["origin_raw"],
            "gloss": parsed["gloss"],
            "xref": tr_lower(parsed["xref"]) if parsed["xref"] else None,
            "labels": parsed["labels"],
            "page": e["page"],
            "col": e["col"],
            "head_src": how,
            "head_ocr": e.get("ocr", ""),
            "head_text": e["head_text"],
            "body": e["body"][:600],
        })
    _fix_body_ocr(out)
    return out


# --------------------------------------------------------------------------
# Harita katmanı: 5 etimoloji sözlüğünde bulunmayan Kubbealtı maddeleri
# --------------------------------------------------------------------------

_CLEAN_WORD = re.compile(r"^[a-zçğıöşüâîû' -]{2,28}$")


def build_layer_points(
    entries: list[dict],
    ref_points: list[dict],
) -> tuple[list[dict], list[bool], dict]:
    """Etimoloji haritasının dışındaki Kubbealtı maddelerini seçer.

    Döner:
      - extra_points : etimoloji sözlüklerinde olmayan, tanımlı Kubbealtı
        noktaları (`word`, `gloss`, `pos`, `origin`, `page`, `text`)
      - ref_in_kub   : her etimoloji noktası için Kubbealtı'nda da bulunup
        bulunmadığı (boolean dizi)
      - stats        : özet sayılar
    """
    from .karsilastirma import _norm, keys_of

    etym_keys: set[str] = set()
    verbs: set[str] = set()
    for p in ref_points:
        for k in keys_of(p["word"]):
            etym_keys.add(k)
            if k.endswith("-"):
                verbs.add(k)

    def kub_keys(e: dict) -> list[str]:
        ks: list[str] = []
        for f in (e.get("forms") or [e["word"]]):
            k = _norm(f)
            if not k:
                continue
            ks.append(k)
            if re.search(r"m[ae]k$", k) and len(k) > 4:
                stem = k[:-3] + "-"
                if stem in verbs:
                    ks.append(stem)
        return ks

    kub_all_keys: set[str] = set()
    for e in entries:
        kub_all_keys.update(kub_keys(e))
    ref_in_kub = [
        any(k in kub_all_keys for k in keys_of(p["word"])) for p in ref_points
    ]

    extra: list[dict] = []
    seen_keys: set[tuple[str, str]] = set()
    n_defined = 0
    n_overlap = 0
    n_dropped = 0

    for e in entries:
        gloss = (e.get("gloss") or "").strip()
        if len(gloss) < 2 or gloss.startswith("("):
            continue
        n_defined += 1
        ks = kub_keys(e)
        if any(k in etym_keys for k in ks):
            n_overlap += 1
            continue
        word = (e.get("word") or "").strip()
        if not _CLEAN_WORD.match(word):
            n_dropped += 1
            continue
        nk = _norm(word)
        if len(nk) < 2:
            n_dropped += 1
            continue
        sig = (nk, fold(gloss)[:18])
        if sig in seen_keys:
            continue
        seen_keys.add(sig)
        extra.append({
            "word": word,
            "gloss": gloss,
            "pos": e.get("pos") or "",
            "origin": e.get("origin") or "",
            "page": e.get("page") or 0,
            "text": f"{word}: {gloss}",
        })

    stats = {
        "toplam_madde": len(entries),
        "tanimli": n_defined,
        "etimolojiyle_ortusen_madde": n_overlap,
        "etimoloji_noktasindan_kubbealtinda": sum(ref_in_kub),
        "eklenen": len(extra),
        "elenen_bozuk": n_dropped,
    }
    return extra, ref_in_kub, stats


def prepare_layer(
    maddeler_json: Path,
    ref_points: list[dict],
    ref_vectors,
    ref_coords,
    layer_dir: Path,
    base_url: str = "http://127.0.0.1:1234",
    model: str | None = None,
    batch_size: int = 64,
    only_cached: bool = False,
    log=print,
) -> dict | None:
    """Kubbealtı katmanı için noktaları, vektörleri ve 3B koordinatları hazırlar.

    Önbellek (`layer_dir`): `noktalar.json`, `vektorler.npy`,
    `koordinat3d.npy`, `meta.json`. Ana etimoloji koordinatları değişmez;
    Kubbealtı noktaları `project.project_into_3d` ile mevcut uzaya gömülür.
    """
    import numpy as np
    from . import embed, project

    layer_dir.mkdir(parents=True, exist_ok=True)
    pts_path = layer_dir / "noktalar.json"
    vec_path = layer_dir / "vektorler.npy"
    crd_path = layer_dir / "koordinat3d.npy"
    meta_path = layer_dir / "meta.json"

    if only_cached:
        if not (pts_path.exists() and crd_path.exists() and meta_path.exists()):
            return None
        extra = json.loads(pts_path.read_text(encoding="utf-8"))
        k_coords = np.load(crd_path)
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        log(f"Kubbealtı katmanı önbellekten: {len(extra):,} nokta")
        return {"points": extra, "coords": k_coords, **meta}

    entries = json.loads(Path(maddeler_json).read_text(encoding="utf-8"))
    extra, ref_in_kub, stats = build_layer_points(entries, ref_points)
    log(f"\nKubbealtı Lugatı katmanı:")
    log(f"  Toplam madde          : {stats['toplam_madde']:,}")
    log(f"  Tanımlı               : {stats['tanimli']:,}")
    log(f"  Etimolojiyle örtüşen  : {stats['etimolojiyle_ortusen_madde']:,} "
        f"({stats['etimoloji_noktasindan_kubbealtinda']:,} etimoloji noktası)")
    log(f"  Katmana eklenen yeni  : {stats['eklenen']:,}")

    k_vecs = embed.embed_points(
        extra, layer_dir, base_url=base_url,
        model=model or embed.DEFAULT_MODEL,
        batch_size=batch_size, reuse_dirs=[layer_dir.parent], log=log,
    )
    k_coords = project.project_into_3d(ref_vectors, ref_coords, k_vecs, log=log)
    np.save(crd_path, k_coords)
    meta = {"stats": stats, "ref_in_kub": ref_in_kub}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return {"points": extra, "coords": k_coords, **meta}


