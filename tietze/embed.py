"""
Sözcükleri LM Studio'daki embedding modeliyle vektörleştirir.

Anlamlı bir "semantik uzay" için yalnız madde başı değil, maddenin
Türkçe tanımı da gömülüyor. Tietze'deki sözcüklerin çoğu (ağız
sözcükleri, Osmanlıca terimler) modelin tanımadığı biçimlerdir;
tanım olmadan uzay anlamı değil, harf benzerliğini yansıtır.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import numpy as np
import requests


DEFAULT_MODEL = "text-embedding-qwen3-embedding-8b"

# Anlam tırnağı boşlukla açılır (Arapça 'ayn kesmesiyle karışmasın diye).
_GLOSS = re.compile(r"(?:(?<=\s)|^)['’‘]([^'’‘]{2,200})['’‘]")


def extract_gloss(context: str) -> str:
    """Maddenin ilk anlam tanımını çıkarır."""
    m = _GLOSS.search(context or "")
    if not m:
        return ""
    gloss = re.sub(r"\s+", " ", m.group(1)).strip(" ;:,")
    return gloss


def build_texts(records: list[dict]) -> list[dict]:
    """Gömülecek benzersiz (word, origin) noktalarını hazırlar."""
    seen: dict[tuple[str, str], dict] = {}
    for r in records:
        word, origin = r.get("word"), r.get("origin")
        if not word or not origin:
            continue
        key = (word, origin)
        gloss = extract_gloss(r.get("context", ""))
        prev = seen.get(key)
        # Aynı madde birden fazla geçiyorsa tanımı dolu olanı tut.
        if prev is None or (not prev["gloss"] and gloss):
            seen[key] = {
                "word": word,
                "origin": origin,
                "gloss": gloss,
                "doc": r.get("doc", ""),
                "page": r.get("page", 0),
                "dogrulama": r.get("dogrulama", ""),
            }
    # Tanımı olmayan maddeler semantik uzayda konumlandırılamaz: yalnız
    # madde başı gömülünce komşuluk anlamı değil, yazım benzerliğini
    # yansıtıyor ("deve" -> "dar, dans, derin"). Bunları dışarıda tutuyoruz.
    points = [p for p in seen.values() if p["gloss"]]
    for p in points:
        p["text"] = f"{p['word']}: {p['gloss']}"
        p["src"] = "T"
    return points


def all_headwords(records: list[dict]) -> set[str]:
    """Tietze'nin TÜM madde başları (kökensizler dahil), normalize.

    "Nişanyan'da var, Tietze'de yok" kararı için tam kapsam gerekiyor;
    yalnız görselleştirilen alt küme yanıltıcı olurdu.
    """
    from .nisanyan import fold

    out: set[str] = set()
    for r in records:
        word = r.get("word")
        if not word:
            continue
        for part in word.split("/"):
            key = fold(part)
            if key:
                out.add(key)
    return out


def embed_texts(
    texts: list[str],
    base_url: str = "http://127.0.0.1:1234",
    model: str = DEFAULT_MODEL,
    batch_size: int = 32,
    log=print,
) -> np.ndarray:
    """Metinleri toplu halde vektörleştirir."""
    session = requests.Session()
    url = f"{base_url.rstrip('/')}/v1/embeddings"
    out: list[list[float]] = []
    started = time.time()

    for start in range(0, len(texts), batch_size):
        chunk = texts[start : start + batch_size]
        for attempt in range(3):
            try:
                r = session.post(
                    url, json={"model": model, "input": chunk}, timeout=300
                )
                r.raise_for_status()
                rows = sorted(r.json()["data"], key=lambda d: d["index"])
                if len(rows) != len(chunk):
                    raise RuntimeError(
                        f"{len(chunk)} metin gönderildi, {len(rows)} vektör geldi"
                    )
                out.extend(row["embedding"] for row in rows)
                break
            except Exception as exc:
                if attempt == 2:
                    raise RuntimeError(
                        f"Embedding isteği başarısız (öğe {start}): {exc}"
                    ) from exc
                time.sleep(2 * (attempt + 1))

        done = min(start + batch_size, len(texts))
        if done % (batch_size * 20) == 0 or done == len(texts):
            hz = done / max(1e-9, time.time() - started)
            kalan = (len(texts) - done) / max(1e-9, hz)
            log(f"  {done}/{len(texts)}  ({hz:.0f}/sn, ~{kalan/60:.1f} dk kaldı)")

    return np.asarray(out, dtype=np.float32)


def _load_cache(cache_dir: Path) -> dict[str, np.ndarray]:
    """Önceki çalıştırmanın vektörlerini metne göre indeksler."""
    pts, vec = cache_dir / "noktalar.json", cache_dir / "vektorler.npy"
    if not (pts.exists() and vec.exists()):
        return {}
    try:
        cached = json.loads(pts.read_text(encoding="utf-8"))
        V = np.load(vec)
    except Exception:
        return {}
    if len(cached) != V.shape[0]:
        return {}
    return {p["text"]: V[i] for i, p in enumerate(cached)}


def run(
    detay_json: Path,
    out_dir: Path,
    base_url: str = "http://127.0.0.1:1234",
    model: str = DEFAULT_MODEL,
    batch_size: int = 32,
    nisanyan_json: Path | None = None,
    reuse_dirs: list[Path] | None = None,
    log=print,
) -> tuple[list[dict], np.ndarray]:
    """Noktaları hazırlar, vektörleri üretir.

    `nisanyan_json` verilirse Tietze'de bulunmayan Nişanyan sözcükleri
    de eklenir. `reuse_dirs` içindeki önceki çalıştırmaların vektörleri
    metin eşleşmesiyle yeniden kullanılır — yalnız yeni metinler modele
    gider.
    """
    out_dir.mkdir(parents=True, exist_ok=True)

    records = json.loads(detay_json.read_text(encoding="utf-8"))
    points = build_texts(records)
    log(f"Tietze: {len(points)} sözcük noktası.")

    if nisanyan_json is not None:
        from .nisanyan import load_new_words

        extra, stats = load_new_words(
            nisanyan_json, all_headwords(records), log=log
        )
        for p in extra:
            p["text"] = f"{p['word']}: {p['gloss']}"
        log(f"Nişanyan: {stats['toplam']} maddeden {stats['eklenen']} yeni sözcük")
        log(f"  Tietze'de zaten var        : {stats['tietzede_var']}")
        log(f"  kökeni dil değil (yansıma…): {stats['kokeni_dil_degil']}")
        log(f"  kökeni okunamadı           : {stats['kokeni_taninmadi']}")
        log(f"  tanımı yok                 : {stats['tanimi_yok']}")
        points += extra

    log(f"Toplam {len(points)} nokta.")
    vectors = embed_points(points, out_dir, base_url, model, batch_size,
                           reuse_dirs=reuse_dirs, log=log)
    return points, vectors


def embed_points(
    points: list[dict],
    out_dir: Path,
    base_url: str = "http://127.0.0.1:1234",
    model: str = DEFAULT_MODEL,
    batch_size: int = 32,
    reuse_dirs: list[Path] | None = None,
    log=print,
) -> np.ndarray:
    """Noktaların `text` alanını vektörleştirir; önceki çalıştırmaların
    vektörleri metin eşleşmesiyle yeniden kullanılır. Noktalar ve vektörler
    `out_dir` içine yazılır."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cache: dict[str, np.ndarray] = {}
    for d in [out_dir] + list(reuse_dirs or []):
        for k, v in _load_cache(d).items():
            cache.setdefault(k, v)

    ckpt_t = out_dir / "_ckpt_texts.json"
    ckpt_v = out_dir / "_ckpt_vecs.npy"
    if ckpt_t.exists() and ckpt_v.exists():
        try:
            ct = json.loads(ckpt_t.read_text(encoding="utf-8"))
            cv = np.load(ckpt_v)
            if len(ct) == cv.shape[0]:
                for k, v in zip(ct, cv):
                    cache.setdefault(k, v)
        except Exception:
            pass

    todo = list(dict.fromkeys(p["text"] for p in points if p["text"] not in cache))
    if cache:
        log(f"Önbellekten {len(points) - len(todo)} vektör kullanılıyor.")
    if todo:
        log(f"Model: {model} — {len(todo)} yeni metin vektörleştiriliyor...")
        ckpt_step = 4096
        done_texts: list[str] = []
        done_vecs: list[np.ndarray] = []
        for start in range(0, len(todo), ckpt_step):
            part = todo[start : start + ckpt_step]
            fresh = embed_texts(part, base_url, model, batch_size, log=log)
            for text, vec in zip(part, fresh):
                cache[text] = vec
            done_texts.extend(part)
            done_vecs.append(fresh)
            if start + ckpt_step < len(todo):
                ckpt_t.write_text(json.dumps(done_texts, ensure_ascii=False), encoding="utf-8")
                np.save(ckpt_v, np.concatenate(done_vecs, axis=0))
                log(f"  [ara kayıt] {len(done_texts)}/{len(todo)} vektör kaydedildi")

    vectors = np.stack([cache[p["text"]] for p in points]).astype(np.float32)
    (out_dir / "noktalar.json").write_text(
        json.dumps(points, ensure_ascii=False), encoding="utf-8"
    )
    np.save(out_dir / "vektorler.npy", vectors)
    for f in (ckpt_t, ckpt_v):
        if f.exists():
            f.unlink()
    log(f"Vektörler: {vectors.shape}")
    return vectors
