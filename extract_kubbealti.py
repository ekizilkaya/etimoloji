#!/usr/bin/env python
"""
Kubbealtı Lugatı'ndan (genel Türkçe sözlük) madde başı + ilk anlam çıkarır.

Etimoloji sözlüklerinin yanında haritaya ek bir katman olarak gömülür
(bkz. visualize.py --coklu --kubbealti). Yöntem: tietze/kubbealti.py.

Kullanım
--------
  python extract_kubbealti.py                 # tüm sözlük (~1.400 sayfa)
  python extract_kubbealti.py --pages 999 1000  # yalnız bu sayfalar (deneme)
  python extract_kubbealti.py --export-only   # önbellekten yeniden dışa aktar

Çıktılar (PDF'in klasöründe, output/sozlukler/kubbetalti/):
  maddeler.json   [{word, forms, pos, origin, gloss, xref, page, ...}]
  maddeler.csv    aynı veri, Excel için
  istatistik.json, OZET.md
  sayfalar.jsonl  sayfa önbelleği (Tesseract okumaları dahil)
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    from tietze import kubbealti as K

    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pdf", type=Path, default=ROOT / K.PDF_DEFAULT)
    p.add_argument("--out-dir", type=Path, default=None)
    p.add_argument("--pages", type=int, nargs="*", default=None,
                   help="0 tabanlı sayfa numaraları (varsayılan: sözlük gövdesi)")
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--no-ocr", action="store_true",
                   help="Madde başlarını yalnız metin katmanından al (hızlı, eksik)")
    p.add_argument("--export-only", action="store_true")
    args = p.parse_args(argv)

    out_dir = args.out_dir or args.pdf.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    cache = out_dir / "sayfalar.jsonl"
    pages = args.pages if args.pages else list(range(K.FIRST_PAGE, K.LAST_PAGE + 1))

    def log(*a):
        print(*a, flush=True)

    if args.export_only:
        done = K.extract_pages(args.pdf, cache, [], log=log)
        done = {k: v for k, v in done.items() if k in set(pages)}
    else:
        done = K.extract_pages(args.pdf, cache, pages, workers=args.workers,
                               ocr=not args.no_ocr, log=log)
        done = {k: v for k, v in done.items() if k in set(pages)}
    entries = K.build_entries(done)
    if args.pages:
        out_dir = out_dir / "deneme"
        out_dir.mkdir(exist_ok=True)

    # Dışa aktarım: ham gövde (body) ve OCR ayrıntısı yalnız ayrıntılı dosyada
    public_keys = ("word", "forms", "pos", "origin", "gloss", "xref", "labels",
                   "kind", "page", "head_src")
    public = [{k: e[k] for k in public_keys} for e in entries]
    (out_dir / "maddeler.json").write_text(
        json.dumps(public, ensure_ascii=False, indent=0), encoding="utf-8")
    (out_dir / "maddeler_detayli.json").write_text(
        json.dumps(entries, ensure_ascii=False, indent=0), encoding="utf-8")
    with (out_dir / "maddeler.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["word", "forms", "pos", "origin", "gloss", "xref", "page", "kind", "head_src"])
        for e in entries:
            w.writerow([e["word"], " / ".join(e["forms"]), e["pos"], e["origin"] or "",
                        e["gloss"], e["xref"] or "", e["page"], e["kind"], e["head_src"]])

    n = len(entries)
    kinds = Counter(e["kind"] for e in entries)
    srcs = Counter(e["head_src"].split("+")[0] for e in entries)
    resort = sum(1 for e in entries if e["head_src"].endswith("+sira"))
    origins = Counter(e["origin"] or "—" for e in entries)
    with_gloss = sum(1 for e in entries if e["gloss"])
    xrefs = sum(1 for e in entries if e["xref"])
    words = {K.fold(e["word"]) for e in entries}
    stats = {
        "sayfa": len(done),
        "madde": n,
        "benzersiz_sozcuk": len(words),
        "tur": dict(kinds),
        "madde_basi_kaynagi": dict(srcs),
        "alfabetik_sirayla_duzeltilen": resort,
        "reddedilen_baslangic": getattr(K.build_entries, "rejected", 0),
        "tanimli": with_gloss,
        "gonderme": xrefs,
        "tanimsiz": n - with_gloss - xrefs,
        "koken": dict(origins.most_common()),
    }
    (out_dir / "istatistik.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    pct = lambda x: f"%{100 * x / max(1, n):.1f}".replace(".", ",")
    lines = [
        "# Kubbealtı Lugatı — çıkarım özeti", "",
        f"- Sayfa: {len(done):,}".replace(",", "."),
        f"- Madde: {n:,} ({len(words):,} benzersiz yazılış)".replace(",", "."),
        f"- Ana madde: {kinds['main'] + kinds['lost']:,}; türemiş (•) madde: "
        f"{kinds['derived']:,}".replace(",", "."),
        f"- Madde başı metin katmanında yoktu (görüntüden okundu): "
        f"{kinds['lost']:,} ({pct(kinds['lost'])})".replace(",", "."),
        f"- Madde başı kaynağı: iki okuma uyuşuyor {pct(srcs['uyusan'])}, "
        f"yalnız OCR {pct(srcs['ocr'])}, yalnız metin katmanı {pct(srcs['metin'])}, "
        f"şüpheli {pct(srcs['supheli'])}; alfabetik sırayla düzeltilen {resort}",
        f"- Tanımlı: {with_gloss:,} ({pct(with_gloss)}); gönderme (Bk.): {xrefs:,}; "
        f"tanımsız: {n - with_gloss - xrefs:,}".replace(",", "."),
        "", "## Sözlüğün verdiği köken", "", "| Köken | Madde |", "|---|---:|",
    ]
    for o, c in origins.most_common(25):
        lines.append(f"| {o} | {c:,} |".replace(",", "."))
    (out_dir / "OZET.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    log(f"\n{n:,} madde -> {out_dir}")
    log("\n".join(lines[2:9]))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
