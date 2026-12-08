"""
Eren, Gülensoy ve Eyuboğlu sözlüklerinden kelime/köken veri seti.

Akış (sözlük başına):

    PDF ──OCR (önbellekli)──> satırlar ──bölütleme──> maddeler
        ──kurallar──> kesin kararlar
        ──dil modeli──> kuralların karar veremedikleri
        ──> output/sozlukler/<tag>/

Kurallar her çalıştırmada yeniden uygulanır (ucuz ve belirlenimci); yalnız
dil modeli cevapları `llm_cache.jsonl` içinde saklanır. Böylece kurallar
değiştiğinde model yeniden sorgulanmaz, yalnız yeni kararsız maddeler
sorulur.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import re
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import ek_kurallar as K
from . import report
from .ek_llm import EkClient
from .ocr import ocr_document
from .segment import Entry, segment
from .sozlukler import SOZLUKLER, Sozluk

# Kurallar ya da bölütleme değişince artır: kayıtlar zaten her seferinde
# yeniden üretiliyor, sürüm detaylı çıktıda iz bırakmak için.
PARSER_VERSION = 1
# İstem (prompt) değişince o sözlüğün sürümünü artır: eski model
# cevapları geçersiz olur, yalnız o sözlük yeniden sorulur.
PROMPT_VERSION = {"eren": 2, "gulensoy": 1, "eyuboglu": 1}

CONTEXT_CHARS = 700


# ------------------------------------------------------------------ maddeler
def load_entries(s: Sozluk, pdf_dir: Path, ocr_root: Path, workers: int = 16,
                 log=print) -> list[Entry]:
    """OCR + bölütleme + madde süzgeci."""
    pdf = s.pdf(pdf_dir)
    log(f"  PDF: {pdf.name}")
    pages = ocr_document(pdf, ocr_root / s.tag, s.ocr, workers=workers, log=log)
    if not pages:
        return []
    dpi = pages[0]["dpi"]
    lo, hi = s.body
    ents = segment(s.tag, pages, dpi, lo, hi)

    def skipped(p: int) -> bool:
        return any(a <= p <= b for a, b in s.skip)

    out = [e for e in ents
           if e.page and not skipped(e.page) and K.looks_like_entry(s.tag, e.text)]
    log(f"  {len(ents):,} parça, {len(out):,} madde")
    return out


def entry_id(e: Entry) -> str:
    h = hashlib.sha1(e.text[:160].encode("utf-8")).hexdigest()[:10]
    return f"{e.doc}:{e.page}:{h}"


# ------------------------------------------------------------- madde başı
_TRAIL = re.compile(r"[\s!|?'’”“\"`\])}.,;:¹²³\d>*]+$")
_LEAD = re.compile(r"^[^0-9A-Za-zÇĞİÖŞÜçğıöşüâîûÂÎÛ*+\-(]+")
_CLEAN = re.compile(r"^[a-zçğıöşüâîûêô][a-zçğıöşüâîûêô' \-]*$")


def clean_word(w: str | None) -> str | None:
    """OCR kırıntılarını atıp küçük harfe çevirir; fiil tiresi kalır."""
    if not w:
        return None
    w = _LEAD.sub("", w.strip())
    # "(2) orta" "(5.227) tuzak" -> sayfa/sıra numarası
    w = re.sub(r"^\(\d[^)]*\)\s*", "", w)
    w = _TRAIL.sub("", w)
    # "çim-)" "yığ-|" "ağ->" "koy-|*" "gere-| hik" "yakıl-4f" -> fiil tiresi kalır
    # ("görsed-/t-" gibi eğik çizgili değişkenler korunur, "kat-/" kırpılır)
    w = re.sub(r"(?<=[^\W\d_])-(?:[^\w\s/]|\d).*$|(?<=[^\W\d_])-/$", "-", w)
    w = re.sub(r"\|(?=-$)", "", w)   # "ınakla|-" -> "ınakla-"
    w = re.sub(r"\s+", " ", w).strip()
    w = K.tr_lower(w)
    if not w or not re.search(r"[a-zçğıöşüâîû]", w) or len(w) > 40:
        return None
    # Türkçe madde başı olamayanlar: Gülensoy'un Zazaca alt kayıtları
    # (wertak < ortak), OCR'ın rakam/simge karıştırdığı biçimler (s0y-, a7-),
    # tırnaklı düzyazı kırıntıları ve yüzyıl numaraları (XIX. yy. -> xıx).
    if re.search(r"[wqx\d&@#%=_~<>|()\[\]{}”“\"]", w) or re.fullmatch(r"[ıivx]+", w):
        return None
    return w


def pick_word(rule_word: str | None, llm_word: str | None) -> str | None:
    """Kuralın madde başı esas; bozuksa ve model temiz bir biçim verdiyse onu al."""
    r = clean_word(rule_word)
    m = clean_word(llm_word)
    if r and _CLEAN.match(r):
        return r
    if m and _CLEAN.match(m) and (not r or r[:2] == m[:2]):
        return m
    return r or m


# ------------------------------------------------------------ model önbelleği
class LlmCache:
    """id -> model cevabı. Satır satır eklenir, kesintiye dayanıklı."""

    def __init__(self, path: Path, version: int = 1):
        self.path = path
        self.version = version
        self.data: dict[str, dict] = {}
        self.lock = threading.Lock()
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if d.get("pv") == version:
                    self.data[d["id"]] = d

    def get(self, key: str) -> dict | None:
        return self.data.get(key)

    def put(self, key: str, value: dict) -> None:
        value = {"id": key, "pv": self.version, **value}
        with self.lock:
            self.data[key] = value
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(value, ensure_ascii=False) + "\n")


def ask_model(client: EkClient, cache: LlmCache, todo: list[tuple[str, Entry, K.Parsed]],
              batch_size: int, parallel: int, log=print) -> None:
    """Önbellekte olmayan maddeleri modele sorar, cevapları önbelleğe yazar."""
    todo = [t for t in todo if cache.get(t[0]) is None]
    if not todo:
        return
    batches = [todo[i:i + batch_size] for i in range(0, len(todo), batch_size)]
    log(f"  Dil modeli: {len(todo):,} madde, {len(batches)} istek "
        f"({parallel} paralel)")

    def job(batch):
        items = [(k, e.text[:CONTEXT_CHARS], p.word) for k, (_, e, p) in enumerate(batch)]
        try:
            res = client.extract_batch(items)
        except Exception as exc:  # ağ/şema hatası: tek tek dene
            res = {}
            for it in items:
                try:
                    res.update(client.extract_batch([it]))
                except Exception:
                    pass
            if not res:
                log(f"    istek başarısız: {exc}")
        for k, (key, _, _) in enumerate(batch):
            if k in res:
                cache.put(key, res[k])
        return len(res)

    done = 0
    with ThreadPoolExecutor(parallel) as ex:
        futs = [ex.submit(job, b) for b in batches]
        for i, f in enumerate(as_completed(futs), 1):
            done += f.result()
            if i % 25 == 0 or i == len(futs):
                log(f"    {i}/{len(futs)} istek, {done:,} cevap")


# ----------------------------------------------------------------- kayıtlar
def build_records(s: Sozluk, entries: list[Entry], cache: LlmCache | None) -> list[dict]:
    rows = []
    for e in entries:
        key = entry_id(e)
        p = K.parse(s.tag, e.text, e.lines)
        rec = {
            "id": key, "doc": s.tag, "page": e.page,
            "word": None, "origin": p.origin, "gloss": p.gloss,
            "source": "rule", "reason": p.reason, "confident": p.confident,
            "context": e.text[:300], "v": PARSER_VERSION,
        }
        llm_word = None
        if not p.confident:
            got = cache.get(key) if cache else None
            if got is None:
                rec["source"] = "rule-unsure"
            elif got.get("valid", True):
                rec["source"] = "llm"
                rec["origin"] = got.get("origin")
                rec["llm_origin_raw"] = got.get("origin_raw")
                llm_word = got.get("word")
                if not rec["gloss"] and got.get("gloss"):
                    rec["gloss"] = got["gloss"]
            else:
                # Model listede olmayan bir kod uydurdu: kuralın tahmini kalır
                rec["source"] = "llm-invalid"
                rec["llm_origin_raw"] = got.get("origin_raw")
        rec["word"] = pick_word(p.word, llm_word)
        rec["gloss"] = re.sub(r"\s+", " ", rec["gloss"] or "").strip(" ;:,.")[:160]
        rows.append(rec)
    return rows


def is_high_confidence(r: dict) -> bool:
    return r.get("source") == "rule" and r.get("confident", False)


# ------------------------------------------------------------------- denetim
def audit(s: Sozluk, entries: list[Entry], client: EkClient, out_dir: Path,
          n: int, batch_size: int, parallel: int, log=print) -> dict:
    """Kuralların KESİN dediği maddelerden rastgele n tanesini modele sorup
    uyuşma oranını ölçer. Sonuç denetim önbelleğinde saklanır."""
    cache = LlmCache(out_dir / "audit_cache.jsonl", PROMPT_VERSION[s.tag])
    sure = []
    for e in entries:
        p = K.parse(s.tag, e.text, e.lines)
        if p.confident and p.origin is not None:
            sure.append((entry_id(e), e, p))
    rng = random.Random(1234)
    sample = rng.sample(sure, min(n, len(sure)))
    ask_model(client, cache, sample, batch_size, parallel, log)
    fam = report.FAMILY_OF
    same = same_fam = total = 0
    diffs = []
    for key, e, p in sample:
        got = cache.get(key)
        if not got or not got.get("valid", True) or got.get("origin") is None:
            continue
        total += 1
        if got["origin"] == p.origin:
            same += 1
        if fam.get(got["origin"]) == fam.get(p.origin):
            same_fam += 1
        else:
            diffs.append({"word": p.word, "kural": p.origin, "model": got["origin"],
                          "context": e.text[:220]})
    res = {
        "orneklem": len(sample), "karsilastirilan": total,
        "ayni_dil": same, "ayni_aile": same_fam,
        "ayni_dil_yuzde": round(same / total * 100, 1) if total else None,
        "ayni_aile_yuzde": round(same_fam / total * 100, 1) if total else None,
        "aile_farki_ornekleri": diffs[:40],
    }
    (out_dir / "denetim.json").write_text(
        json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"  Denetim: {total} maddede kural ile model aynı dil %{res['ayni_dil_yuzde']}, "
        f"aynı aile %{res['ayni_aile_yuzde']}")
    return res


# -------------------------------------------------------------------- dışa
def export(s: Sozluk, rows: list[dict], out_dir: Path, log=print) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    dataset, strict = [], []
    seen, seen_strict = set(), set()
    for r in rows:
        w, o = r.get("word"), r.get("origin")
        if not w or not o:
            continue
        if (w, o) not in seen:
            seen.add((w, o))
            dataset.append({"word": w, "origin": o})
        if is_high_confidence(r) and (w, o) not in seen_strict:
            seen_strict.add((w, o))
            strict.append({"word": w, "origin": o})
    key = lambda d: (d["word"], d["origin"])
    dataset.sort(key=key)
    strict.sort(key=key)

    def dump(name, obj):
        (out_dir / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2),
                                    encoding="utf-8")

    dump("etimoloji.json", dataset)
    dump("etimoloji_yuksek_guven.json", strict)
    dump("etimoloji_detayli.json", rows)
    with (out_dir / "etimoloji.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["word", "origin"])
        w.writerows([d["word"], d["origin"]] for d in dataset)

    stats = report.build(rows, dataset, strict)
    stats["sozluk"] = s.citation
    stats["yoruma_acik"] = len(dataset) - len(strict)
    stats["gerekce_dagilimi"] = dict(Counter(r["reason"].split(":")[0] for r in rows)
                                     .most_common())
    aud = out_dir / "denetim.json"
    if aud.exists():
        d = json.loads(aud.read_text(encoding="utf-8"))
        stats["denetim"] = {k: d[k] for k in d if k != "aile_farki_ornekleri"}
    report.write(out_dir, stats, None, title=s.name)
    log(f"  Yazıldı: {out_dir}  ({len(dataset):,} kayıt, {len(strict):,} yüksek güven)")
    log(report.to_console(stats, None, title=s.name))
    return stats


# --------------------------------------------------------------------- akış
def run(tag: str, pdf_dir: Path, out_root: Path, ocr_root: Path,
        mode: str = "hybrid", client: EkClient | None = None,
        batch_size: int = 4, parallel: int = 4, limit: int | None = None,
        audit_n: int = 0, workers: int = 16, log=print) -> dict:
    s = SOZLUKLER[tag]
    log(f"\n== {s.citation}")
    out_dir = out_root / tag
    out_dir.mkdir(parents=True, exist_ok=True)
    entries = load_entries(s, pdf_dir, ocr_root, workers=workers, log=log)
    if limit:
        entries = entries[:limit]

    cache = LlmCache(out_dir / "llm_cache.jsonl", PROMPT_VERSION[tag])
    if mode == "hybrid" and client is not None:
        todo = []
        for e in entries:
            p = K.parse(tag, e.text, e.lines)
            if not p.confident:
                todo.append((entry_id(e), e, p))
        ask_model(client, cache, todo, batch_size, parallel, log)
    if audit_n and client is not None:
        audit(s, entries, client, out_dir, audit_n, batch_size, parallel, log)

    rows = build_records(s, entries, cache)
    with (out_dir / "records.jsonl").open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return export(s, rows, out_dir, log)
