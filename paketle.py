#!/usr/bin/env python
"""
Veri paketini (etimoloji_paketi.zip) kurar.

Kullanım
--------
  # Kişiye gönderilecek paket (madde metinleri dahil)
  python paketle.py

  # Web'de yayımlanacak paket: sözlüklerden alınan madde metinleri
  # (`context` alanları) telif nedeniyle çıkarılır
  python paketle.py --yayin --zip site/etimoloji_paketi.zip

Her iki kipte de haritanın kopyasından yazar adı ve site bağlantısı
çıkarılır, sonra paketin tamamı kişisel veri desenlerine karşı taranır;
eşleşme varsa zip yazılmaz. Projedeki dosyalara dokunulmaz.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
sys.path.insert(0, str(ROOT))

from tietze import ek_kurallar  # noqa: E402,F401  (ek dilleri LANGUAGES'a ekler)
from tietze.languages import LANGUAGES  # noqa: E402
from tietze.report import FAMILY_OF  # noqa: E402

VERI = ["etimoloji.csv", "etimoloji.json", "etimoloji_yuksek_guven.json",
        "etimoloji_detayli.json", "OZET.md", "istatistik.json"]
SOZLUKLER = ["eren", "gulensoy", "eyuboglu"]

# Haritadaki yazar künyesi (paket kişisel veri içermesin)
ANONIM = [
    (r'\s*<p class="byline">.*?</p>', ""),
    (r'\s*Haritayı\s+<a href="https://emrekizilkaya\.com"[^>]*>'
     r'Emre Kızılkaya</a>\s+hazırladı\.',
     ""),
    (r'Haritayı\s+hazırlayan\s+<a href="https://emrekizilkaya\.com"[^>]*>'
     r'Emre Kızılkaya</a>,\s+bir\s+maddeyi\s+kaynak\s+olarak\s+kullanmadan\s+'
     r'önce\s+ilgili\s+sözlüğü\s+edinip\s+özgün\s+kaydına\s+bakmanızı\s+önerir\.',
     "Bir maddeyi kaynak olarak kullanmadan önce ilgili sözlüğü edinip özgün "
     "kaydına bakmanız önerilir."),
]

# Yayın kipinde OKUBENI'deki madde metni (context) anışları
OKUBENI_YAYIN = [
    ("şüphede `context` alanındaki\n  madde metnine bakın.",
     "şüphede kaydın `page` alanındaki\n  sayfaya bakın."),
    ("- `context` alanları sözlüklerden kısa alıntılar içerir; doğrulama içindir,\n"
     "  yeniden yayımlanmamalıdır.",
     "- Telif nedeniyle bu sürümde sözlüklerden alınan madde metinleri\n"
     "  (`context`) yer almıyor; her kaydın sözlük ve sayfa bilgisi var."),
    ("sayfa, anlam, yöntem ve madde metniyle tüm kayıtlar",
     "sayfa, anlam ve yöntemle tüm kayıtlar"),
    ("- `context`: maddenin ilk ~300 karakteri\n", ""),
]

KISISEL = re.compile(
    r"kızılkaya|kizilkaya|KIZILKAYA|gmail|@[a-z0-9-]+\.(?:com|net|org)|"
    r"appdata|[a-z]:[\\/]+(?:users|projects)|/users/|/home/|"
    r"127\.0\.0\.1|localhost",
    re.I,
)


def _drop_context(obj):
    if isinstance(obj, dict):
        return {k: _drop_context(v) for k, v in obj.items() if k != "context"}
    if isinstance(obj, list):
        return [_drop_context(v) for v in obj]
    return obj


def build(pkg: Path, okubeni: Path, yayin: bool) -> None:
    def put(src: Path, rel: str) -> None:
        dst = pkg / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if yayin and src.suffix == ".json" and src.name in (
                "etimoloji_detayli.json", "denetim.json"):
            data = _drop_context(json.loads(src.read_text(encoding="utf-8")))
            dst.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                           encoding="utf-8")
        else:
            shutil.copyfile(src, dst)

    for f in VERI:
        put(OUT / f, f"veri/tietze/{f}")
    for tag in SOZLUKLER:
        for f in VERI + ["denetim.json"]:
            put(OUT / "sozlukler" / tag / f, f"veri/{tag}/{f}")
    for f in ["KARSILASTIRMA.md", "karsilastirma.json", "kelimeler.csv",
              "donem_etiketleri.csv"]:
        put(OUT / "karsilastirma" / f, f"karsilastirma/{f}")

    text = okubeni.read_text(encoding="utf-8")
    if yayin:
        for old, new in OKUBENI_YAYIN:
            assert old in text, f"OKUBENI'de bulunamadı: {old[:40]!r}"
            text = text.replace(old, new)
    (pkg / "OKUBENI.md").write_text(text, encoding="utf-8")

    # Köken kodları: dil adı ve aile
    used: Counter[str] = Counter()
    for tag in ["tietze"] + SOZLUKLER:
        for r in json.loads((pkg / f"veri/{tag}/etimoloji.json").read_text(encoding="utf-8")):
            used[r["origin"]] += 1
    with (pkg / "karsilastirma/kelimeler.csv").open(encoding="utf-8-sig") as fh:
        rd = csv.reader(fh)
        head = next(rd)
        cols = [i for i, h in enumerate(head)
                if h in ("Tietze", "Nişanyan", "Eren", "Gülensoy", "Eyuboğlu")]
        for row in rd:
            for i in cols:
                for c in filter(None, (x.strip() for x in row[i].split(" / "))):
                    used[c] += 1
    missing = [c for c in used if c != "??" and c not in LANGUAGES]
    if missing:
        sys.exit(f"Adı bilinmeyen köken kodları: {missing}")
    with (pkg / "kisaltmalar.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["kisaltma", "dil", "aile"])
        for code in sorted(used):
            name = "bilinmiyor" if code == "??" else LANGUAGES[code]
            w.writerow([code, name, FAMILY_OF.get(code, "Diğer")])

    # Harita: yazar künyesi çıkarılmış kopya
    html = (OUT / "viz3" / "etimoloji_3d.html").read_text(encoding="utf-8")
    for pat, rep in ANONIM:
        html, n = re.subn(pat, rep, html, count=1, flags=re.S)
        assert n == 1, f"haritada değiştirilemedi: {pat[:50]}"
    (pkg / "harita").mkdir()
    with (pkg / "harita" / "etimoloji_3d.html").open("w", encoding="utf-8",
                                                    newline="\n") as fh:
        fh.write(html)


def scan(pkg: Path, no_context: bool) -> list[tuple[str, str]]:
    """Kişisel veri desenleri; yayın kipinde madde metni kalıntısı da."""
    hits = []
    for p in sorted(pkg.rglob("*")):
        if p.is_file():
            rel = p.relative_to(pkg).as_posix()
            text = p.read_text(encoding="utf-8-sig")
            hits += [(rel, m.group(0)) for m in KISISEL.finditer(text)]
            if no_context and '"context"' in text:
                hits.append((rel, '"context"'))
    return hits


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zip", type=Path, default=OUT / "etimoloji_paketi.zip")
    ap.add_argument("--okubeni", type=Path, default=ROOT / "paket" / "OKUBENI.md")
    ap.add_argument("--yayin", action="store_true",
                    help="Madde metinlerini (context) çıkar: web'de yayın için")
    args = ap.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        pkg = stage / "etimoloji_paketi"
        pkg.mkdir()
        build(pkg, args.okubeni, args.yayin)
        hits = scan(pkg, args.yayin)
        if hits:
            for h in hits[:30]:
                print("  SORUN:", h)
            print("Paket yazılmadı.")
            return 1
        print("Kişisel veri taraması: temiz"
              + ("; madde metni yok" if args.yayin else ""))

        args.zip.parent.mkdir(parents=True, exist_ok=True)
        if args.zip.exists():
            args.zip.unlink()
        with zipfile.ZipFile(args.zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for p in sorted(pkg.rglob("*")):
                if p.is_file():
                    z.write(p, p.relative_to(stage).as_posix())
        raw = sum(p.stat().st_size for p in pkg.rglob("*") if p.is_file())

    size = args.zip.stat().st_size
    print(f"Yazıldı: {args.zip}  ({size / 1024 / 1024:.1f} MB; "
          f"açılınca {raw / 1024 / 1024:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
