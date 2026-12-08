#!/usr/bin/env python
"""
Eren, Gülensoy ve Eyuboğlu etimoloji sözlüklerinden kelime/köken veri
seti çıkarır (`to_be_processed/` klasöründeki PDF'ler).

Kullanım
--------
  # Üç sözlük (LM Studio açık olmalı)
  python extract_sozlukler.py

  # Yalnız biri, dil modeli olmadan
  python extract_sozlukler.py --only eren --mode rules

  # Kural doğruluğunu ölç: kuralların kesin dediği 150 maddeyi modele de sor
  python extract_sozlukler.py --audit 150

Çıktılar `output/sozlukler/<sözlük>/` klasörüne yazılır:
  etimoloji.json          -> [{"word": ..., "origin": ...}]
  etimoloji.csv           -> aynı veri, Excel için
  etimoloji_detayli.json  -> sayfa, anlam, gerekçe ve bağlamla tam kayıtlar
  istatistik.json, OZET.md
  llm_cache.jsonl         -> model cevapları (yeniden çalıştırınca tekrar sorulmaz)

OCR sonuçları `output/ocr/<sözlük>/` altında önbelleğe alınır; ilk
çalıştırma Tesseract ile yaklaşık 1.700 sayfa okur.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tietze.ek_llm import EkClient
from tietze.ek_pipeline import run
from tietze.llm import DEFAULT_BASE_URL
from tietze.sozlukler import SOZLUKLER


ROOT = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Eren, Gülensoy ve Eyuboğlu sözlüklerinden köken veri seti.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--pdf-dir", type=Path, default=ROOT / "to_be_processed")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "output" / "sozlukler")
    ap.add_argument("--ocr-dir", type=Path, default=ROOT / "output" / "ocr")
    ap.add_argument("--only", nargs="*", choices=list(SOZLUKLER), default=None,
                    help="Yalnız bu sözlükler (varsayılan: hepsi)")
    ap.add_argument("--mode", choices=["hybrid", "rules"], default="hybrid",
                    help="hybrid: kurallar + kararsızlar için dil modeli. "
                         "rules: yalnız kurallar.")
    ap.add_argument("--audit", type=int, default=0, metavar="N",
                    help="Kuralların kesin dediği N maddeyi modele de sorup "
                         "uyuşmayı ölç")
    ap.add_argument("--limit", type=int, default=None,
                    help="Yalnız ilk N madde (deneme için)")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL)
    ap.add_argument("--model", default=None)
    ap.add_argument("--batch-size", type=int, default=4)
    ap.add_argument("--parallel", type=int, default=4,
                    help="Eşzamanlı istek (LM Studio'daki paralel ayarıyla aynı)")
    ap.add_argument("--ocr-workers", type=int, default=16)
    ap.add_argument("--no-schema", action="store_true")
    args = ap.parse_args(argv)

    def log(*parts, end="\n"):
        print(*parts, end=end, flush=True)

    for tag in args.only or list(SOZLUKLER):
        s = SOZLUKLER[tag]
        client = None
        if args.mode == "hybrid" or args.audit:
            client = EkClient(tag, s.citation, base_url=args.base_url,
                              model=args.model, use_schema=not args.no_schema,
                              timeout=600)
        run(tag, args.pdf_dir, args.out_dir, args.ocr_dir, mode=args.mode,
            client=client, batch_size=args.batch_size, parallel=args.parallel,
            limit=args.limit, audit_n=args.audit, workers=args.ocr_workers, log=log)
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
