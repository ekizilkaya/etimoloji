"""
Nişanyan Sözlük verisindeki eksik maddeleri tamamlar.

`full_documents/nisanyan.json` hazırlanırken her `/kelime/<ad>` sayfasından
yalnız BİR madde kaydedilmiş. Oysa bir sayfa aynı yazılışlı bütün maddeleri
taşıyor: `/kelime/kav` sayfasında hem "kav" (Eski Türkçe ḳāv 'ağaç kabuğu')
hem "kav2" (Fr. cave) var ve dosyada yalnız "kav2" kalmış. Böylece "acı",
"ak", "ara", "+loji" gibi yüzlerce madde eksik.

Eksikler maddelerin "önceki/sonraki 5 sözcük" listelerinden bulunur: bu
listelerin birleşimi sitedeki madde adlarının neredeyse tam dökümüdür.
Eksik adların sayfaları yeniden okunur ve sayfadaki bütün maddeler alınır.

Yalnız robots.txt'nin izin verdiği `/kelime/` sayfaları okunur (`/api/`
yasak). İstekler sırayla ve aralarında beklemeyle gönderilir; site hata ya
da engel döndürürse betik durur. Okunan sayfalar önbelleğe yazılır, yeniden
çalıştırınca baştan istenmez.

Sayfa verisi SvelteKit'in gömülü JavaScript nesnesidir; çalıştırılmaz,
aşağıdaki küçük ayrıştırıcıyla metin olarak okunur.

Kullanım
--------
  python nisanyan_tamamla.py --dry-run     # yalnız eksikleri say
  python nisanyan_tamamla.py               # sayfaları oku, dosyayı güncelle
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
NIS = ROOT / "full_documents" / "nisanyan.json"
BACKUP = ROOT / "full_documents" / "nisanyan_ilk.json"
CACHE = ROOT / "output" / "nisanyan_tamamlama" / "sayfalar.jsonl"
BASE = "https://www.nisanyansozluk.com/kelime/"
UA = "Mozilla/5.0 (compatible; etimoloji-arastirma)"


# ------------------------------------------------------- JS nesne ayrıştırıcı
class JSLiteral:
    """SvelteKit'in `devalue.uneval` çıktısının alt kümesi: nesne, dizi,
    dizge, sayı, true/false/null, void 0, new Date(n) ve sarmalayıcı
    `(function(a,b){return X}(v1,v2))` içindeki parametre gönderimleri."""

    _NUM = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
    _IDENT = re.compile(r"[A-Za-z_$][\w$]*")

    def __init__(self, text: str):
        self.s = text
        self.i = 0
        self.env: dict[str, object] = {}

    def parse(self):
        self._ws()
        if self.s.startswith("(function(", self.i):
            self.i += len("(function(")
            params = []
            while True:
                self._ws()
                if self._peek() == ")":
                    self.i += 1
                    break
                params.append(self._ident())
                self._ws()
                if self._peek() == ",":
                    self.i += 1
            self._expect("{")
            body_start = self.i
            # Gövdeyi atla, önce argümanları oku (gövde onlara gönderme yapar)
            self._skip_value()
            self._expect("}")
            self._expect("(")
            args = []
            while True:
                self._ws()
                if self._peek() == ")":
                    self.i += 1
                    break
                args.append(self._value())
                self._ws()
                if self._peek() == ",":
                    self.i += 1
            self.env = dict(zip(params, args))
            self.i = body_start
            # Gövde: paylaşılan değerlere atamalar ("a[0]=...; b.x=...;"),
            # ardından "return <değer>"
            while True:
                self._ws()
                if self.s.startswith("return", self.i):
                    self.i += len("return")
                    return self._value()
                self._assignment()
        return self._value()

    def _assignment(self):
        target = self.env[self._ident()]
        keys = []
        while True:
            self._ws()
            c = self._peek()
            if c == "[":
                self.i += 1
                keys.append(self._value())
                self._expect("]")
            elif c == ".":
                self.i += 1
                keys.append(self._ident())
            else:
                break
        self._expect("=")
        value = self._value()
        self._ws()
        if self._peek() == ";":
            self.i += 1
        for k in keys[:-1]:
            target = target[k]
        last = keys[-1]
        if isinstance(target, list):
            while len(target) <= last:
                target.append(None)
        target[last] = value

    # -- yardımcılar
    def _peek(self) -> str:
        return self.s[self.i] if self.i < len(self.s) else ""

    def _ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t\r\n":
            self.i += 1

    def _expect(self, ch: str):
        self._ws()
        if self.s[self.i] != ch:
            raise ValueError(f"{ch!r} bekleniyordu, {self.s[self.i:self.i + 30]!r} geldi")
        self.i += 1

    def _expect_word(self, w: str):
        if not self.s.startswith(w, self.i):
            raise ValueError(f"{w!r} bekleniyordu")
        self.i += len(w)

    def _ident(self) -> str:
        m = self._IDENT.match(self.s, self.i)
        if not m:
            raise ValueError(f"ad bekleniyordu: {self.s[self.i:self.i + 30]!r}")
        self.i = m.end()
        return m.group(0)

    def _string(self) -> str:
        q = self.s[self.i]
        j = self.i + 1
        while True:
            c = self.s[j]
            if c == "\\":
                j += 2
                continue
            if c == q:
                break
            j += 1
        raw = self.s[self.i:j + 1]
        self.i = j + 1
        if q == "'":
            raw = '"' + raw[1:-1].replace('\\\'', "'").replace('"', '\\"') + '"'
        return json.loads(raw)

    def _skip_value(self) -> int:
        """Bir değerin sonuna kadar ilerler (dizgeleri ve iç içe parantezleri
        sayarak); değerin son karakterinin konumunu döndürür."""
        depth = 0
        while self.i < len(self.s):
            c = self.s[self.i]
            if c in "\"'":
                self._string()
                continue
            if c in "{[(":
                depth += 1
            elif c in "}])":
                if depth == 0:
                    return self.i - 1
                depth -= 1
            self.i += 1
        raise ValueError("değer bitmeden metin bitti")

    def _value(self):
        self._ws()
        c = self._peek()
        if c == "{":
            self.i += 1
            obj = {}
            while True:
                self._ws()
                if self._peek() == "}":
                    self.i += 1
                    return obj
                key = self._string() if self._peek() in "\"'" else self._ident()
                self._expect(":")
                obj[key] = self._value()
                self._ws()
                if self._peek() == ",":
                    self.i += 1
        if c == "[":
            self.i += 1
            arr = []
            while True:
                self._ws()
                if self._peek() == "]":
                    self.i += 1
                    return arr
                arr.append(self._value())
                self._ws()
                if self._peek() == ",":
                    self.i += 1
        if c in "\"'":
            return self._string()
        m = self._NUM.match(self.s, self.i)
        if m and (c.isdigit() or c in "-."):
            self.i = m.end()
            t = m.group(0)
            return float(t) if any(x in t for x in ".eE") else int(t)
        if self.s.startswith("new Date(", self.i):
            self.i += len("new Date(")
            ms = self._value()
            self._expect(")")
            return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat().replace("+00:00", "Z")
        if self.s.startswith("void 0", self.i):
            self.i += len("void 0")
            return None
        if self.s.startswith("Array(", self.i):     # boş dizi: Array(3)
            self.i += len("Array(")
            n = self._value()
            self._expect(")")
            return [None] * int(n)
        word = self._ident()
        if word == "true":
            return True
        if word == "false":
            return False
        if word in ("null", "undefined"):
            return None
        if word in self.env:
            return self.env[word]
        raise ValueError(f"tanınmayan ad: {word!r}")


_RESOLVE = re.compile(r"\.resolve\((\d+), \(\) => (.*?)\)</script>", re.S)


def page_entries(html: str) -> list[dict]:
    """Sayfadaki bütün maddeler (sitenin camelCase alanlarıyla)."""
    for m in _RESOLVE.finditer(html):
        body = m.group(2)
        if "surroundingWords" not in body:
            continue
        value = JSLiteral(body).parse()
        for block in value:
            if isinstance(block, dict) and isinstance(block.get("data"), list):
                return block["data"]
    return []


# ------------------------------------------------- dosya biçimine dönüştürme
# Dosya (ilk tarama) ile sayfa aynı veriyi farklı biçimde taşıyor: dosyada
# tarihçe tanımı ve alıntı düz metin, sayfada düğüm listesi. Düğümlerin
# (etymologyNodes) kendisi iki tarafta da aynı yapıda, olduğu gibi alınır.
def _node_text(node) -> str:
    if isinstance(node, list):
        return "".join(_node_text(n) for n in node)
    if isinstance(node, dict):
        if "text" in node and isinstance(node["text"], str):
            return node["text"]
        return _node_text(node.get("children") or [])
    return ""


def _paragraphs_text(paras) -> str | None:
    if not paras:
        return None
    text = " ".join(_node_text(p).strip() for p in paras)
    return re.sub(r"\s+", " ", text).strip() or None


def _clean(text: str) -> str | None:
    text = re.sub(r"\s+", " ", text.replace("⁠", "")).strip()
    return text or None


def _history(h: dict) -> dict:
    """Sayfadaki tarihçe kaydı -> dosyadaki düz biçim."""
    lang = h.get("languageNode") or None
    definition = h.get("definition") or {}
    if isinstance(definition, dict):
        text = _clean(_node_text(definition.get("quotedNodes") or [])) or ""
        par = _clean(_node_text(definition.get("parentheticalNodes") or []))
        definition = f"{text} ({par})" if par else text
    src = h.get("source") or {}
    phrase = h.get("phrase") or {}
    return {
        "language": _clean(_node_text(lang)) if lang else None,
        "language_tooltip": lang.get("tooltip") if isinstance(lang, dict) else None,
        "form": h.get("form") or None,
        "definition": definition or None,
        "date": h.get("date"),
        "source_abbr": src.get("abbreviation") or None,
        "source_author": src.get("name") or None,
        "source_book": src.get("book") or None,
        "quote": _clean(_node_text(h.get("quoteNodes") or [])),
        "phrase_name": phrase.get("name") if isinstance(phrase, dict) else None,
        "phrase_affixes": phrase.get("affixes") if isinstance(phrase, dict) else None,
    }


def to_file_entry(raw: dict, slug: str, scraped_at: str) -> dict:
    nodes = raw.get("etymologyNodes") or []
    paras = [_clean(_node_text(p)) for p in nodes]
    return {
        "slug": slug,
        "url": BASE + urllib.parse.quote(slug),
        "name": raw.get("name"),
        "time_updated": raw.get("timeUpdated"),
        "frequency_rank": raw.get("frequency"),
        "etymology_text": _clean(" ".join(p for p in paras if p)),
        "etymology_segments": [{"text": p, "is_parenthetical": False} for p in paras if p],
        "note_text": _clean(" ".join(_node_text(p) for p in raw.get("noteNodes") or [])),
        "main_histories": [_history(h) for h in raw.get("mainHistories") or []],
        "phrase_histories": [_history(h) for h in raw.get("phraseHistories") or []],
        "no_history_phrases": raw.get("noHistoryPhrases") or [],
        "references": raw.get("references") or [],
        "reference_of": raw.get("referenceOf") or [],
        "cross_links": [],
        "surrounding_words": raw.get("surroundingWords") or {},
        "etymology_nodes": nodes,
        "note_nodes": raw.get("noteNodes") or [],
        "scraped_at": scraped_at,
    }


# ------------------------------------------------------------ eksikleri bul
def _base_slug(name: str) -> str:
    s = name.strip().strip("+").rstrip("-").strip()
    return re.sub(r"(?<=[^\W\d_])\d+$", "", s) or s


def find_missing(entries: list[dict]) -> tuple[set[str], set[str]]:
    have = {e["name"] for e in entries}
    seen: set[str] = set()
    for e in entries:
        sw = e.get("surrounding_words") or {}
        seen.update(sw.get("before") or [])
        seen.update(sw.get("after") or [])
    missing = seen - have
    # Bir sayfanın birden çok madde taşıdığı bilinen sayfalar da okunur
    pages = {_base_slug(m) for m in missing}
    pages |= {e["slug"] for e in entries if e.get("name") != e.get("slug")}
    return missing, pages


# -------------------------------------------------------------- sayfa okuma
def load_cache() -> dict[str, dict]:
    out: dict[str, dict] = {}
    if CACHE.exists():
        for line in CACHE.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                out[row["slug"]] = row
    return out


class Blocked(RuntimeError):
    pass


def fetch(session: requests.Session, slug: str) -> dict:
    url = BASE + urllib.parse.quote(slug)
    r = session.get(url, timeout=30)
    if r.status_code == 404:
        return {"slug": slug, "status": 404, "entries": []}
    if r.status_code in (403, 429) or r.status_code >= 500:
        raise Blocked(f"{url}: HTTP {r.status_code}")
    r.raise_for_status()
    r.encoding = "utf-8"  # site karakter kümesini başlıkta bildirmiyor
    if "surroundingWords" not in r.text:
        if "captcha" in r.text.lower() or "challenge" in r.text.lower():
            raise Blocked(f"{url}: bot denetimi sayfası döndü")
        return {"slug": slug, "status": r.status_code, "entries": []}
    return {"slug": slug, "status": r.status_code, "entries": page_entries(r.text)}


def crawl(pages: set[str], delay: float, log=print) -> dict[str, dict]:
    cache = load_cache()
    todo = sorted(p for p in pages if p not in cache)
    log(f"Okunacak sayfa: {len(todo)} (önbellekte {len(pages) - len(todo)})")
    if not todo:
        return cache
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers["User-Agent"] = UA
    fails = 0
    with CACHE.open("a", encoding="utf-8") as fh:
        for n, slug in enumerate(todo, 1):
            try:
                row = fetch(session, slug)
            except Blocked as exc:
                log(f"\nDURDU: {exc}. O ana kadar okunanlar önbellekte.")
                raise
            except (requests.RequestException, ValueError) as exc:
                fails += 1
                log(f"\n  [uyarı] {slug}: {exc}")
                if fails >= 10:
                    raise Blocked("10 hata; durduruldu") from exc
                time.sleep(delay * 3)
                continue
            row["scraped_at"] = datetime.now(timezone.utc).isoformat()
            cache[slug] = row
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            fh.flush()
            if n % 25 == 0 or n == len(todo):
                log(f"  {n}/{len(todo)}  son: {slug} ({len(row['entries'])} madde)")
            time.sleep(delay)
    return cache


# --------------------------------------------------------------------- ana
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="yalnız eksikleri say")
    ap.add_argument("--delay", type=float, default=1.5, help="istekler arası saniye")
    ap.add_argument("--max-rounds", type=int, default=3,
                    help="yeni sayfalarda yeni eksik çıkarsa kaç tur daha")
    args = ap.parse_args(argv)

    src = BACKUP if BACKUP.exists() else NIS
    data = json.loads(src.read_text(encoding="utf-8"))
    entries: list[dict] = data["entries"]
    missing, pages = find_missing(entries)
    print(f"Dosyada {len(entries):,} madde; komşu listelerine göre eksik ad: "
          f"{len(missing):,}, okunacak sayfa: {len(pages):,}")
    if args.dry_run:
        return 0

    # Asıl dosyayı ilk çalıştırmada yedekle (sonrakiler yedekten başlar)
    if not BACKUP.exists():
        shutil.copy2(NIS, BACKUP)
        print(f"Yedek: {BACKUP}")

    added: dict[str, dict] = {}
    have = {e["name"] for e in entries}
    for rnd in range(args.max_rounds):
        cache = crawl(pages, args.delay)
        new_seen: set[str] = set()
        for slug in pages:
            row = cache.get(slug) or {}
            for raw in row.get("entries", []):
                fe = to_file_entry(raw, slug, row.get("scraped_at", ""))
                name = fe.get("name")
                if name and name not in have and name not in added:
                    added[name] = fe
                sw = fe.get("surrounding_words") or {}
                new_seen.update((sw.get("before") or []) + (sw.get("after") or []))
        known = have | set(added)
        still = (missing | new_seen) - known
        missing |= new_seen
        # Taban adın sayfası, o da yoksa adın kendi sayfası denenir. Daha
        # önceki bir çalıştırmada okunmuş sayfalar önbellekten gelir.
        more = ({_base_slug(m) for m in still} | still) - pages
        if not more:
            break
        print(f"Tur {rnd + 2}: {len(still)} ad hâlâ eksik, {len(more)} yeni sayfa denenecek")
        pages |= more

    known = have | set(added)
    still = sorted(missing - known)
    # İlk taramada aynı madde iki adres altında kaydedilmiş olabilir
    # ("kav2" hem /kelime/kav hem /kelime/kav2). Her ad bir kez kalır;
    # varsa kendi adresindeki kopya.
    by_name: dict[str, dict] = {}
    for e in entries + sorted(added.values(), key=lambda e: e["name"]):
        prev = by_name.get(e["name"])
        if prev is None or (prev.get("slug") != e["name"] and e.get("slug") == e["name"]):
            by_name[e["name"]] = e
    dupes = len(entries) + len(added) - len(by_name)
    data["entries"] = list(by_name.values())
    data["count"] = len(data["entries"])
    data["tamamlama"] = {
        "tarih": datetime.now(timezone.utc).isoformat(),
        "eklenen_madde": len(added),
        "cikarilan_yineleme": dupes,
        "bulunamayan": still,
        "not": "Aynı sayfadaki eşsesli maddeler ilk taramada atlanmıştı; "
               "nisanyan_tamamla.py ile eklendi.",
    }
    tmp = NIS.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(NIS)
    print(f"Eklenen madde: {len(added):,}; çıkarılan yineleme: {dupes:,}; "
          f"hâlâ bulunamayan ad: {len(still)}")
    if still:
        print("  " + ", ".join(still[:40]))
    print(f"Yazıldı: {NIS}  ({data['count']:,} madde)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
