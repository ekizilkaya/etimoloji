#!/usr/bin/env python
"""
Etimoloji veri setinden 3 boyutlu interaktif görselleştirme üretir.

Her sözcük, anlamına göre 3B semantik uzaya yerleştirilir; rengi köken
dilini gösterir. Vektörler LM Studio'daki embedding modelinden alınır.

Kullanım
--------
  # LM Studio'da bir embedding modeli yüklü olmalı
  python visualize.py

  # Farklı model / adres
  python visualize.py --model text-embedding-qwen3-embedding-8b

  # Vektörler hazırsa yalnız izdüşümü ve HTML'i yenile
  python visualize.py --skip-embed

  # Yalnız şablon değiştiyse: koordinatlar da önbellekten, sadece HTML
  python visualize.py --coklu --only-html

  # Yayın sürümü: indirme bağlantılı sayfa (bkz. paketle.py)
  python visualize.py --coklu --only-html --html site/index.html \\
      --indirme etimoloji_paketi.zip --indirme-boyut "5 MB"

  # Beş sözlük: Tietze + Nişanyan haritasına (output/viz2) Eren, Gülensoy
  # ve Eyuboğlu eklenir; her sözcük her sözlüğün verdiği kökeni taşır.
  # Önce: python extract_sozlukler.py
  python visualize.py --coklu

Çıktı: output/viz/etimoloji_3d.html  (tek dosya, internet gerektirmez)
       --coklu ile output/viz3/etimoloji_3d.html
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--detay", type=Path,
                   default=ROOT / "output" / "etimoloji_detayli.json")
    p.add_argument("--out-dir", type=Path, default=None,
                   help="Çıktı klasörü (varsayılan: output/viz, --coklu ile output/viz3)")
    p.add_argument("--base-url", default="http://127.0.0.1:1234")
    p.add_argument("--model", default="text-embedding-qwen3-embedding-8b")
    p.add_argument("--batch-size", type=int, default=64)
    p.add_argument("--nisanyan", type=Path, default=None,
                   help="Nişanyan Sözlük JSON'u; Tietze'de olmayan sözcükler eklenir")
    p.add_argument("--reuse", type=Path, nargs="*", default=None,
                   help="Vektörleri yeniden kullanılacak önceki çıktı klasörleri")
    p.add_argument("--coklu", action="store_true",
                   help="Beş sözlüklü harita (Tietze, Nişanyan, Eren, Gülensoy, Eyuboğlu)")
    p.add_argument("--kubbealti", type=Path, nargs="?", const=ROOT / "output" / "sozlukler" / "kubbetalti" / "maddeler.json",
                   default=None,
                   help="Kubbealtı Lugatı maddeleri (maddeler.json); açılıp kapanabilir ek katman olarak gömülür")
    p.add_argument("--no-kubbealti", action="store_true",
                   help="Önbellekte Kubbealtı katmanı olsa bile HTML'e ekleme")
    p.add_argument("--base-dir", type=Path, default=ROOT / "output" / "viz2",
                   help="--coklu: noktaları ve vektörleri alınacak Tietze+Nişanyan haritası")
    p.add_argument("--skip-embed", action="store_true",
                   help="Vektörleri yeniden hesaplama, önbellekten oku")
    p.add_argument("--html", type=Path, default=None,
                   help="HTML'in yazılacağı yol (varsayılan: <out-dir>/etimoloji_3d.html)")
    p.add_argument("--indirme", default=None, metavar="URL",
                   help="Sayfaya veri paketinin indirme bağlantısını ekle "
                        "(ör. etimoloji_paketi.zip)")
    p.add_argument("--indirme-boyut", default=None, metavar="METİN",
                   help="Bağlantının yanında gösterilecek boyut (ör. '5 MB')")
    p.add_argument("--only-html", action="store_true",
                   help="Vektör ve 3B koordinatları önbellekten al, yalnız HTML'i "
                        "yeniden üret (şablon değişikliklerinden sonra)")
    p.add_argument("--n-neighbors", type=int, default=18,
                   help="UMAP komşu sayısı (küçük=yerel, büyük=küresel yapı)")
    p.add_argument("--min-dist", type=float, default=0.08)
    args = p.parse_args(argv)

    if args.out_dir is None:
        args.out_dir = ROOT / "output" / ("viz3" if args.coklu else "viz")
    if not args.detay.exists():
        p.error(f"{args.detay} yok. Önce 'python extract.py' çalıştırın.")

    from tietze import embed, project, viz

    def log(*a, **k):
        print(*a, **k, flush=True)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    vec_path = args.out_dir / "vektorler.npy"
    pairs = None
    cmp_json = ROOT / "output" / "karsilastirma" / "karsilastirma.json"

    if args.only_html:
        args.skip_embed = True
    if args.skip_embed and vec_path.exists():
        points = json.loads((args.out_dir / "noktalar.json").read_text(encoding="utf-8"))
        vectors = np.load(vec_path)
        log(f"Önbellekten: {len(points)} nokta, {vectors.shape}")
    elif args.coklu:
        from tietze import karsilastirma as K

        base_pts = args.base_dir / "noktalar.json"
        if not base_pts.exists():
            p.error(f"{base_pts} yok. Önce Tietze + Nişanyan haritasını üretin "
                    "(--nisanyan ... --out-dir output/viz2).")
        nis = args.nisanyan or ROOT / "full_documents" / "nisanyan.json"
        index, res, sources = K.run(ROOT, nis, cmp_json.parent, log=log)
        present = [k for k, _ in K.SOURCES if k in sources]
        base = json.loads(base_pts.read_text(encoding="utf-8"))
        points = K.build_points(index, base, present, log=log,
                                tietze_now=K.tietze_origins(args.detay))
        vectors = embed.embed_points(
            points, args.out_dir, args.base_url, args.model, args.batch_size,
            reuse_dirs=[args.base_dir] + list(args.reuse or []), log=log,
        )
    else:
        points, vectors = embed.run(
            args.detay, args.out_dir, args.base_url, args.model,
            args.batch_size, nisanyan_json=args.nisanyan,
            reuse_dirs=args.reuse, log=log,
        )

    if args.coklu and cmp_json.exists():
        res = json.loads(cmp_json.read_text(encoding="utf-8"))
        pairs = [{k: q[k] for k in ("a", "b", "ortak", "ayni_dil_yuzde", "ayni_aile_yuzde")}
                 for q in res["ikili"]]

    coords_path = args.out_dir / "koordinat3d.npy"
    coords = np.load(coords_path) if args.only_html and coords_path.exists() else None
    if coords is not None and len(coords) == len(points):
        log(f"3B koordinatlar önbellekten: {coords_path.name}")
    else:
        log("\nBoyut indirgeme...")
        coords = project.reduce_3d(
            vectors, n_neighbors=args.n_neighbors, min_dist=args.min_dist, log=log
        )
        coords = project.normalize(coords)
        np.save(coords_path, coords)

    donem_data = None
    nis_json = args.nisanyan or ROOT / "full_documents" / "nisanyan.json"
    if args.coklu and nis_json.exists():
        from tietze import donem

        records = donem.load(nis_json)
        marks, dropped, stale = donem.apply_exceptions(
            donem.mark(points, records), points)
        donem_data = donem.payload(marks)
        csv_path = donem.write_csv(records, marks, points,
                                   cmp_json.parent / "donem_etiketleri.csv")
        log(f"\nDönem etiketleri (Nişanyan) -> {csv_path.name}")
        for code, (n_word, n_sense) in donem.summary(marks).items():
            log(f"  {donem.PERIODS[code]:<15s} {n_word + n_sense:>4,} nokta "
                f"({n_word:,} sözcük, {n_sense:,} anlam)")
        log(f"  Elle çıkarılan eşsesli: {len(dropped)}")
        for x in stale:
            log(f"  [uyarı] istisna hiçbir noktaya uymadı: "
                f"{x['donem']} {x['nokta']} '{x.get('anlam', '')}'")

    kub_data = None
    kub_dir = args.out_dir / "kubbealti"
    if args.coklu and not args.no_kubbealti:
        from tietze import kubbealti as kubmod

        if args.only_html:
            kub_data = kubmod.prepare_layer(
                args.kubbealti or (ROOT / "output" / "sozlukler" / "kubbetalti" / "maddeler.json"),
                points, vectors, coords, kub_dir,
                only_cached=True, log=log,
            )
        elif args.kubbealti is not None:
            if not args.kubbealti.exists():
                p.error(f"{args.kubbealti} yok. Önce 'python extract_kubbealti.py' çalıştırın.")
            kub_data = kubmod.prepare_layer(
                args.kubbealti, points, vectors, coords, kub_dir,
                base_url=args.base_url, model=args.model,
                batch_size=args.batch_size, log=log,
            )
        elif (kub_dir / "koordinat3d.npy").exists():
            kub_data = kubmod.prepare_layer(
                ROOT / "output" / "sozlukler" / "kubbetalti" / "maddeler.json",
                points, vectors, coords, kub_dir,
                only_cached=True, log=log,
            )

    log("\nHTML üretiliyor...")
    payload = viz.build_payload(points, coords, pairs, donem=donem_data,
                                kubbealti=kub_data)
    out_html = args.html or args.out_dir / "etimoloji_3d.html"
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out = viz.render(payload, out_html, download=args.indirme,
                     download_size=args.indirme_boyut)
    size_mb = out.stat().st_size / 1024 / 1024

    log(f"\nHazır: {out}  ({size_mb:.1f} MB)")
    kub_note = f" · +{len(kub_data['points']):,} Kubbealtı" if kub_data else ""
    log(f"  {len(points):,} nokta{kub_note} · {len(payload['languages'])} dil · "
        f"{len(payload['families'])} aile · {len(payload['sources'])} kaynak")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
