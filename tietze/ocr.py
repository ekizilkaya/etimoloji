"""
Metin katmanı olmayan (ya da bozuk olan) taranmış sözlükleri OCR'lar.

Neden kendi sütun bölmemiz var
------------------------------
Sözlük sayfaları iki sütunlu; Eyuboğlu ve Eren'de ayrıca her görüntü
iki sayfalık bir açılım (4 sütun). Madde sınırlarını Tietze'de olduğu
gibi satırların GİRİNTİSİNDEN bulacağız, bu yüzden her satırın kendi
sütununa göre x konumunu bilmemiz gerekiyor. Tesseract'ın kendi düzen
çözümlemesi dar sütun oluklarını (Eyuboğlu'da ~10 piksel) kaçırıp iki
sütunu tek satırda birleştirebiliyor; bu da girinti sinyalini yok eder.

Bölme iki aşamalı:
  1. Açılımsa, sırt (iki sayfa arası) dikey mürekkep profilinin
     orta bölgedeki en derin vadisinden bulunur.
  2. Her sayfa, kendi metin genişliğinin ortasındaki en derin vadiden
     iki sütuna bölünür.
Eşit aralık varsaymak işe yaramıyor: açılımın sağ sayfası çoğu zaman
kaymış durumda.

Sonuç sayfa başına JSON olarak önbelleğe yazılır; OCR yeniden çalışmaz.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF
import numpy as np
from PIL import Image, ImageOps


TESSERACT = os.environ.get(
    "TESSERACT", r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

# Önbellek biçimi değişirse artırın.
OCR_VERSION = 2


@dataclass
class OcrProfile:
    """Bir sözlüğün tarama özellikleri."""

    spread: bool          # görüntü iki sayfalık açılım mı
    scale: float          # Tesseract'a vermeden önce ölçek (~300 dpi hedefi)
    first_page: int = 1   # sözlük gövdesinin başladığı PDF sayfası (1'den)
    last_page: int | None = None
    # Düşük çözünürlüklü, benekli taramalar için: medyan süzgeç + açık
    # gri bölgeleri beyazlatma. Eyuboğlu'nda (150 dpi) sırt gölgesinden
    # kalan benekler madde başının ilk harflerini yutuyordu ("KÂFUR" ->
    # "FUR"); 12 sayfalık denemede tanınan madde başı %4 arttı.
    denoise: bool = False


# ----------------------------------------------------------------- görüntü
def _smooth(v: np.ndarray, k: float) -> np.ndarray:
    k = max(1, int(k)) | 1
    return np.convolve(v, np.ones(k) / k, mode="same")


def _text_profile(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Dikey mürekkep profili; yoğun şeritler (kenar izi, sırt gölgesi) sıfır."""
    H, W = a.shape
    ink = a < 140
    band = ink[int(H * 0.08): int(H * 0.94)]
    prof = band.mean(axis=0)
    dense = _smooth((prof > 0.35).astype(float), W * 0.004) > 0
    return np.where(dense, 0.0, prof), dense


def _extent(p: np.ndarray, lo: int, hi: int, W: int) -> tuple[int, int] | None:
    s = _smooth(p[lo:hi], W * 0.004)
    xs = np.where(s > 0.006)[0]
    if len(xs) == 0:
        return None
    pad = int(W * 0.012)
    return max(lo, lo + int(xs[0]) - pad), min(hi, lo + int(xs[-1]) + pad)


def _valley(p: np.ndarray, lo: int, hi: int, k: float) -> int:
    """[lo, hi) aralığındaki en derin vadinin ORTASI.

    Oluk düz bir sıfır bölgesidir; argmin onun kenarına düşüp bir sonraki
    sütunun ilk harfini kesebiliyor. Bu yüzden düz bölgenin ortası alınır.
    """
    s = _smooth(p, k)[lo:hi]
    m = float(s.min())
    i = int(np.argmin(s))
    tol = m + max(0.002, m * 0.25)
    a = b = i
    while a > 0 and s[a - 1] <= tol:
        a -= 1
    while b < len(s) - 1 and s[b + 1] <= tol:
        b += 1
    return lo + (a + b) // 2


def split_columns(img: Image.Image, spread: bool) -> tuple[list[tuple[int, int, int]], np.ndarray]:
    """[(x0, x1, sayfa_no)] sütun aralıkları ve yoğun-şerit maskesi."""
    a = np.asarray(img, dtype=np.uint8)
    H, W = a.shape
    p, dense = _text_profile(a)
    if spread:
        spine = _valley(p, int(W * 0.40), int(W * 0.60), W * 0.02)
        halves = [(0, spine), (spine, W)]
    else:
        halves = [(0, W)]
    cols: list[tuple[int, int, int]] = []
    for side, (lo, hi) in enumerate(halves):
        e = _extent(p, lo, hi, W)
        if not e:
            continue
        L, R = e
        w = R - L
        g = _valley(p, int(L + w * 0.35), int(L + w * 0.65), max(3, w * 0.012))
        cols += [(L, g, side), (g, R, side)]
    return cols, dense


def spine_split(img: Image.Image) -> int:
    a = np.asarray(img, dtype=np.uint8)
    p, _ = _text_profile(a)
    W = a.shape[1]
    return _valley(p, int(W * 0.40), int(W * 0.60), W * 0.02)


def estimate_skew(img: Image.Image) -> float:
    """Sayfa eğimini (derece) yatay izdüşüm keskinliğinden bulur.

    Satırlar yatay olduğunda satır toplamları "dişli tarak" gibi keskin
    tepeler verir; eğiklikte tepeler yayvanlaşır. Komşu satır farklarının
    karesi bu keskinliği ölçüyor.
    """
    small = img.copy()
    small.thumbnail((900, 900))
    ink = Image.fromarray(((np.asarray(small) < 140) * 255).astype(np.uint8))

    def score(angle: float) -> float:
        r = np.asarray(ink.rotate(angle, resample=Image.NEAREST, fillcolor=0))
        rows = r.sum(axis=1, dtype=np.float64)
        return float(np.square(np.diff(rows)).sum())

    coarse = np.arange(-2.0, 2.01, 0.2)
    best = max(coarse, key=score)
    fine = np.arange(best - 0.2, best + 0.201, 0.04)
    return float(max(fine, key=score))


def _deskew(img: Image.Image) -> tuple[Image.Image, float]:
    angle = estimate_skew(img)
    if abs(angle) < 0.05:
        return img, 0.0
    return img.rotate(angle, resample=Image.BICUBIC, fillcolor=255), angle


def page_image(doc: fitz.Document, pno: int) -> Image.Image:
    """Sayfanın gömülü tarama görüntüsü (yeniden örneklenmeden)."""
    page = doc[pno]
    imgs = page.get_images()
    if not imgs:
        pix = page.get_pixmap(dpi=300)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L")
    raw = doc.extract_image(imgs[0][0])["image"]
    return Image.open(io.BytesIO(raw)).convert("L")


# ------------------------------------------------------------------- OCR
def _tesseract_tsv(img: Image.Image, psm: int = 4) -> list[dict]:
    """Tesseract TSV çıktısını kelime listesine çevirir."""
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        img.save(path)
        env = dict(os.environ, OMP_THREAD_LIMIT="1")
        r = subprocess.run(
            [TESSERACT, path, "-", "-l", "tur", "--psm", str(psm), "tsv"],
            capture_output=True, env=env,
        )
    finally:
        os.unlink(path)
    words = []
    for line in r.stdout.decode("utf-8", "replace").splitlines()[1:]:
        f = line.split("\t")
        if len(f) < 12 or f[0] != "5":
            continue
        text = f[11]
        if not text.strip():
            continue
        words.append({
            "block": int(f[2]), "par": int(f[3]), "line": int(f[4]),
            "x": int(f[6]), "y": int(f[7]), "w": int(f[8]), "h": int(f[9]),
            "conf": float(f[10]), "text": text,
        })
    return words


def _group_lines(words: list[dict], scale: float, x_off: int) -> list[dict]:
    """Kelimeleri satırlara toplar; koordinatlar özgün görüntü pikselinde."""
    groups: dict[tuple, list[dict]] = {}
    for w in words:
        groups.setdefault((w["block"], w["par"], w["line"]), []).append(w)
    lines = []
    for ws in groups.values():
        ws.sort(key=lambda w: w["x"])
        # Satır başındaki kopuk artık ("|", "İ", "▪"): kısa, ve bir sonraki
        # kelimeden satır yüksekliğinin epey üstünde bir boşlukla ayrı.
        while len(ws) > 1:
            first, nxt = ws[0], ws[1]
            gap = nxt["x"] - (first["x"] + first["w"])
            hh = max(w["h"] for w in ws)
            if len(first["text"]) <= 2 and gap > 0.9 * hh:
                ws = ws[1:]
            else:
                break
        x0 = min(w["x"] for w in ws)
        y0 = min(w["y"] for w in ws)
        x1 = max(w["x"] + w["w"] for w in ws)
        y1 = max(w["y"] + w["h"] for w in ws)
        lines.append({
            "x0": round(x0 / scale) + x_off,
            "y0": round(y0 / scale),
            "x1": round(x1 / scale) + x_off,
            "y1": round(y1 / scale),
            "h": round((y1 - y0) / scale),
            "conf": round(sum(w["conf"] for w in ws) / len(ws), 1),
            "text": " ".join(w["text"] for w in ws),
            # İlk kelimenin sonu: madde başı kalınlığı/girinti için
            "w0": round(ws[0]["w"] / scale),
        })
    lines.sort(key=lambda l: l["y0"])
    return lines


def _remove_blobs(a: np.ndarray, dpi: float) -> np.ndarray:
    """Dolu siyah lekeleri (tarayıcı kenar izleri, delgi gölgeleri) siler.

    Bu izler kesikli olduğu için yoğunluk profilinde eşiğin altında
    kalabiliyor; ama her biri metin çizgisinden çok daha kalın, dolu bir
    dikdörtgen. Kalın bir yapı elemanıyla morfolojik açma yalnız bunları
    bırakıyor (kalın harf gövdesi ~0.02 inç, iz ~0.07 inç).
    """
    import cv2

    ink = (a < 110).astype(np.uint8)
    kw = max(3, int(round(0.035 * dpi)))
    kh = max(5, int(round(0.09 * dpi)))
    blobs = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((kh, kw), np.uint8))
    if not blobs.any():
        return a
    blobs = cv2.dilate(blobs, np.ones((5, 5), np.uint8))
    out = a.copy()
    out[blobs > 0] = 255
    return out


def ocr_page(pdf: Path, pno: int, profile: OcrProfile) -> dict:
    """Tek sayfayı (açılımı) sütun sütun OCR'lar."""
    with fitz.open(pdf) as doc:
        img = page_image(doc, pno)
        page_w_in = doc[pno].rect.width / 72.0
    dpi = img.width / max(page_w_in, 1e-6)
    a = np.array(img, dtype=np.uint8)
    # Kenar izleri ve sırt gölgesi satır başına sahte karakter ekliyor.
    _, dense = _text_profile(a)
    a[:, dense] = 255
    a = _remove_blobs(a, dpi)
    clean = Image.fromarray(a)

    # Açılımı sırttan ikiye ayır; her yarıyı AYRI eğimden arındır. Kitap
    # sırtındaki kıvrım yüzünden iki sayfanın eğimi aynı olmayabiliyor.
    # Eğimden arındırmadan dik bir kesim, dar sütun oluğunda (Eyuboğlu)
    # sayfanın bir ucunda madde başının ilk harfini kesiyordu.
    if profile.spread:
        spine = spine_split(img)
        halves = [(0, clean.crop((0, 0, spine, clean.height))),
                  (spine, clean.crop((spine, 0, clean.width, clean.height)))]
    else:
        halves = [(0, clean)]

    out_cols = []
    angles = []
    for side, (off, half) in enumerate(halves):
        half, angle = _deskew(half)
        angles.append(round(angle, 2))
        cols, _ = split_columns(half, spread=False)
        for x0, x1, _s in cols:
            crop = half.crop((x0, 0, x1, half.height))
            if profile.scale != 1.0:
                crop = crop.resize(
                    (max(1, int(crop.width * profile.scale)),
                     max(1, int(crop.height * profile.scale))),
                    Image.LANCZOS,
                )
            if profile.denoise:
                import cv2

                arr = cv2.medianBlur(np.asarray(crop, dtype=np.uint8), 3)
                arr = arr.copy()
                arr[arr > 165] = 255
                crop = Image.fromarray(arr)
            # Kenara yapışık harfleri Tesseract okuyamıyor ("KÂFUR" -> "FUR");
            # kırpıma beyaz bir çerçeve ekleyip koordinatlardan düşüyoruz.
            border = max(8, int(0.08 * dpi * profile.scale))
            crop = ImageOps.expand(crop, border=border, fill=255)
            words = _tesseract_tsv(crop)
            for w in words:
                w["x"] -= border
                w["y"] -= border
            out_cols.append({
                "x0": x0 + off, "x1": x1 + off, "side": side,
                "lines": _group_lines(words, profile.scale, x0 + off),
            })
    return {
        "v": OCR_VERSION, "page": pno + 1,
        "width": img.width, "height": img.height, "dpi": round(dpi),
        "skew": angles,
        "columns": out_cols,
    }


def ocr_document(
    pdf: Path,
    cache_dir: Path,
    profile: OcrProfile,
    workers: int = 16,
    log=print,
) -> list[dict]:
    """Belgenin tüm sayfalarını OCR'lar (önbellekli, paralel)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    with fitz.open(pdf) as doc:
        n = doc.page_count
    last = min(profile.last_page or n, n)
    pages = list(range(profile.first_page - 1, last))

    def cached(pno: int) -> dict | None:
        f = cache_dir / f"p{pno + 1:04d}.json"
        if not f.exists():
            return None
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            return None
        return d if d.get("v") == OCR_VERSION else None

    results: dict[int, dict] = {}
    todo = []
    for pno in pages:
        d = cached(pno)
        if d is None:
            todo.append(pno)
        else:
            results[pno] = d
    if todo:
        log(f"  OCR: {len(todo)} sayfa ({len(pages) - len(todo)} önbellekte)")

        def job(pno: int) -> tuple[int, dict]:
            d = ocr_page(pdf, pno, profile)
            (cache_dir / f"p{pno + 1:04d}.json").write_text(
                json.dumps(d, ensure_ascii=False), encoding="utf-8"
            )
            return pno, d

        done = 0
        with ThreadPoolExecutor(workers) as ex:
            for pno, d in ex.map(job, todo):
                results[pno] = d
                done += 1
                if done % 25 == 0 or done == len(todo):
                    log(f"    {done}/{len(todo)}")
    return [results[p] for p in pages]
