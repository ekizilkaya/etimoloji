#!/usr/bin/env python
"""
Tietze "Tarihi ve Etimolojik Türkiye Türkçesi Lugatı" PDF'lerinden
kelime/köken veri seti çıkarır.

Kullanım
--------
  # Önce küçük bir denemeyle doğrula (LM Studio açık olmalı)
  python extract.py --limit 200

  # Tüm ciltler
  python extract.py

  # Dil modeli olmadan, yalnız kural tabanlı
  python extract.py --mode rules

  # Her maddeyi modele sor (yavaş ama en tutarlı)
  python extract.py --mode all

Çıktılar `output/` klasörüne yazılır:
  etimoloji.json          -> [{"word": ..., "origin": ...}]   (istenen veri seti)
  etimoloji.csv           -> aynı veri, Excel için
  etimoloji_detayli.json  -> sayfa/kaynak/bağlam bilgisiyle tam kayıtlar
  records.jsonl           -> artımlı ham kayıtlar (yeniden çalıştırınca devam eder)
  istatistik.json         -> dil dağılımı ve sayımlar
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tietze.llm import DEFAULT_BASE_URL, LMStudioClient
from tietze.pipeline import export, reask, run


ROOT = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Tietze sözlüğünden kelime kökeni veri seti çıkarır.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--pdf-dir", type=Path, default=ROOT / "full_documents",
        help="PDF klasörü (varsayılan: full_documents)",
    )
    parser.add_argument(
        "--out-dir", type=Path, default=ROOT / "output",
        help="Çıktı klasörü (varsayılan: output)",
    )
    parser.add_argument(
        "--mode", choices=["hybrid", "all", "rules"], default="hybrid",
        help="hybrid: kurallar + kararsızlar için LLM (varsayılan). "
             "all: her maddeyi LLM'e sor. rules: LLM kullanma.",
    )
    parser.add_argument(
        "--docs", nargs="*", default=None,
        help="Yalnız belirtilen dosyalar, ör: --docs 1.pdf 2.pdf",
    )
    parser.add_argument(
        "--limit", type=int, default=None,
        help="Yalnız ilk N maddeyi işle (deneme için)",
    )
    parser.add_argument(
        "--base-url", default=DEFAULT_BASE_URL,
        help=f"LM Studio adresi (varsayılan: {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--model", default=None,
        help="Model adı (varsayılan: sunucudaki ilk model)",
    )
    parser.add_argument(
        "--batch-size", type=int, default=8,
        help="Tek istekte kaç madde gönderilsin (varsayılan: 8)",
    )
    parser.add_argument(
        "--no-schema", action="store_true",
        help="json_schema kullanma (model desteklemiyorsa)",
    )
    parser.add_argument(
        "--export-only", action="store_true",
        help="Yeniden işleme, mevcut records.jsonl'den çıktıları üret",
    )
    parser.add_argument(
        "--reask-hybrids", action="store_true",
        help="Modelin küçük harfli kökte dil verdiği kayıtları (melez türetme "
             "adayları) güncel istemle yeniden sor, sonra çıktıları üret",
    )
    parser.add_argument(
        "--parallel", type=int, default=4,
        help="--reask-hybrids: eşzamanlı istek sayısı (varsayılan: 4)",
    )
    parser.add_argument(
        "--fresh", action="store_true",
        help="Önbelleği (records.jsonl) silip sıfırdan başla",
    )
    parser.add_argument(
        "--index-pdf", type=Path, default=None,
        help="Madde başlarını doğrulamak için kullanılacak dizin cildi "
             "(varsayılan: <pdf-dir>/10.pdf)",
    )
    parser.add_argument(
        "--no-check", action="store_true",
        help="Madde başı denetimini atla",
    )
    args = parser.parse_args(argv)

    if not args.pdf_dir.is_dir():
        parser.error(f"PDF klasörü bulunamadı: {args.pdf_dir}")

    args.out_dir.mkdir(parents=True, exist_ok=True)

    def log(*parts, end="\n"):
        print(*parts, end=end, flush=True)

    if args.export_only or args.reask_hybrids:
        jsonl = args.out_dir / "records.jsonl"
        if not jsonl.exists():
            parser.error(f"{jsonl} yok; önce betiği normal çalıştırın.")
        if args.reask_hybrids:
            client = LMStudioClient(base_url=args.base_url, model=args.model,
                                    use_schema=not args.no_schema)
            pairs = reask(args.pdf_dir, args.out_dir, client,
                          batch_size=min(args.batch_size, 4),
                          parallel=args.parallel, log=log)
            changed = [(o, n) for o, n in pairs if o.get("origin") != n.get("origin")]
            log(f"{len(pairs)} kayıt yeniden soruldu, {len(changed)} kaydın kökeni değişti:")
            for o, n in changed[:40]:
                log(f"  {o.get('word')}: {o.get('origin')} -> {n.get('origin')}")
    else:
        if args.fresh:
            (args.out_dir / "records.jsonl").unlink(missing_ok=True)
            log("Önbellek silindi, sıfırdan başlanıyor.")
        client = LMStudioClient(
            base_url=args.base_url,
            model=args.model,
            use_schema=not args.no_schema,
        )
        jsonl = run(
            pdf_dir=args.pdf_dir,
            out_dir=args.out_dir,
            mode=args.mode,
            docs=args.docs,
            limit=args.limit,
            batch_size=args.batch_size,
            client=client,
            log=log,
        )

    index_pdf = args.index_pdf or (args.pdf_dir / "10.pdf")
    export(jsonl, args.out_dir, None if args.no_check else index_pdf, log=log)
    return 0


if __name__ == "__main__":
    sys.exit(main())
