"""3B görselleştirme HTML'ini üretir (tek dosya, bağımlılıksız)."""

from __future__ import annotations

import base64
import json
from collections import Counter
from pathlib import Path

import numpy as np

from . import palette
from .report import FAMILY_OF, family_order


TEMPLATE = Path(__file__).with_name("viz_template.html")

# Tematik küme etiketleri: (aile, çapa sözcüğü, etiket metni).
# Etiket, çapa sözcüğünün uzaydaki konumuna yerleşir — o bölgede aynı
# temadan sözcükler yığıldığı için bölgeyi adlandırmış oluyor.
CLUSTER_LABELS: list[tuple[str, str, str]] = [
    ("Arapça", "mütereddid", "Kişisel durum bildiren Arapça sıfatlar"),
    ("Arapça", "Halebi", "Arapça coğrafi terimler ve yön sıfatları"),
    ("Farsça / İran dilleri", "hudavend",
     "Siyaset, bürokrasi ve din konulu Farsça sözler"),
    ("Farsça / İran dilleri", "bivezn",
     "Olumsuz, küçümseyici Farsça sıfatlar"),
    ("Türk dilleri", "suyurga-/soyurga-",
     "Fiziksel eylem bildiren Eski Türkçe fiiller"),
    ("Türk dilleri", "boyunduruk", "Tarımla ilgili Türkçe sözler"),
    ("Roman dilleri", "tiramola", "İtalyanca denizcilik terimleri"),
    ("Roman dilleri", "şanel", "Fransızca dokumacılık terimleri"),
    ("Yunanca", "hanos", "Yunanca balık isimleri"),
    ("Yunanca", "Bergama", "Yunanca kökenli yer isimleri"),
    ("Ermenice", "civil", "Yiyeceklerle ilgili Ermenice sözler"),
    ("Ermenice", "maşara", "Tarımla ilgili Ermenice sözler"),
    ("Slav dilleri", "kırbaçka", "Tarımla ilgili Slav dilleri kökenli sözler"),
    ("Slav dilleri", "bestra", "Hayvancılıkla ilgili Slav dilleri kökenli sözler"),
    ("Cermen dilleri", "gambot",
     "Taşıtlar ve teknolojileriyle ilgili İngilizce kökenli sözler"),
    ("Cermen dilleri", "divitin", "İngilizce dokumacılık terimleri"),
    # Nişanyan kaynaklı bölgeler — çapaları Tietze'de bulunmayan sözcükler
    # olduğu için bu etiketler yalnız Nişanyan görünürken çıkar.
    ("Roman dilleri", "nekro+", "Teknik terim üreten Fransızca ön ekler"),
    ("Roman dilleri", "anoreksi", "Fransızca tıbbi terimler"),
    ("Cermen dilleri", "proto+", "Teknik terim üreten İngilizce ön ekler"),
    ("Cermen dilleri", "tenis", "Anglosakson kökenli İngilizce oyun isimleri"),
    ("Cermen dilleri", "forward", "İngilizce finans terimleri"),
    ("Slav dilleri", "samizdat", "SSCB dönemi Rusça terimleri"),
]


def _fold(s: str) -> str:
    return s.replace("I", "ı").lower().strip()


def build_labels(points: list[dict], coords, fam_index: dict[str, int]) -> list[dict]:
    """Çapa sözcüklerini konumlarına bağlar.

    Çapa bulunamazsa sessizce atlanmaz — çağıran taraf uyarabilsin diye
    eksikler ayrıca döndürülür.
    """
    lookup: dict[str, int] = {}
    for i, p in enumerate(points):
        lookup.setdefault(_fold(p["word"]), i)

    labels, missing = [], []
    for family, anchor, text in CLUSTER_LABELS:
        idx = lookup.get(_fold(anchor))
        if idx is None:
            missing.append(anchor)
            continue
        labels.append({
            "text": text,
            "anchor": points[idx]["word"],
            "family": fam_index.get(family, 0),
            # Çapa hangi kaynaktan geliyorsa etiket de onunla süzülür:
            # kaynak filtresi çapayı gizlerken etiket ekranda kalmasın.
            "src": 1 if points[idx].get("src") == "N" else 0,
            "x": round(float(coords[idx][0]), 2),
            "y": round(float(coords[idx][1]), 2),
            "z": round(float(coords[idx][2]), 2),
        })
    return labels, missing

PALETTE_NOTE = (
    "Renkler dil ailelerini gösterir. Nokta bulutunda birbirinden net biçimde "
    "ayrışabilen en fazla beş renk kullanıldığı için belirgin tonlar en "
    "kalabalık beş aileye ayrıldı; diğer aileler gri tonlarında gösterilir. "
    "Ayrıntı için imleci bir noktanın üzerine getirebilir veya Dil tablosunu "
    "açabilirsiniz."
)


# Kaynaklar: kısa ad (düğmeler, araç ipucu), yazar, eser, baskı bilgisi.
SOURCE_META: dict[str, dict] = {
    "T": {"short": "Tietze", "author": "Andreas Tietze",
          "work": "Tarihi ve Etimolojik Türkiye Türkçesi Lugatı",
          "detail": ", 10 cilt (TÜBA, 2020)"},
    "N": {"short": "Nişanyan", "author": "Sevan Nişanyan",
          "work": "Nişanyan Sözlük — Çağdaş Türkçenin Etimolojisi",
          "detail": " (Liberus, 2021)"},
    "E": {"short": "Eren", "author": "Hasan Eren",
          "work": "Türk Dilinin Etimolojik Sözlüğü",
          "detail": " (Ankara, 1999)"},
    "G": {"short": "Gülensoy", "author": "Tuncer Gülensoy",
          "work": "Türkiye Türkçesindeki Türkçe Sözcüklerin Köken Bilgisi Sözlüğü",
          "detail": ", 2 cilt (TDK, 2007)"},
    "Y": {"short": "Eyuboğlu", "author": "İsmet Zeki Eyuboğlu",
          "work": "Türk Dilinin Etimoloji Sözlüğü",
          "detail": " (Sosyal Yayınlar, 1988)"},
}
for _m in SOURCE_META.values():
    _m["cite"] = f"{_m['author']}, <cite>{_m['work']}</cite>{_m['detail']}"
    _m["cite_short"] = f"{_m['author']}, <cite>{_m['work']}</cite>"
SOURCE_ORDER = ["T", "N", "E", "G", "Y"]


def _origins(p: dict) -> dict[str, str]:
    return p.get("origins") or {p.get("src", "T"): p["origin"]}


def _pack_bits(flags: list[bool]) -> str:
    buf = bytearray((len(flags) + 7) // 8)
    for i, f in enumerate(flags):
        if f:
            buf[i >> 3] |= 1 << (i & 7)
    return base64.b64encode(bytes(buf)).decode("ascii")


def build_payload(points: list[dict], coords: np.ndarray,
                  pairs: list[dict] | None = None,
                  donem: dict | None = None,
                  kubbealti: dict | None = None) -> dict:
    """Şablona gömülecek JSON verisini hazırlar.

    Noktalarda `origins` ({kaynak: köken}) varsa her kaynak için ayrı köken
    dizisi üretilir: kaynak seçildiğinde harita o sözlüğün kökenleriyle
    yeniden boyanır.

    `donem`: Nişanyan'ın dönem etiketleri (donem.payload: Yeni Osmanlıca,
    Yeni Türkçe); verilirse sol çubukta Dönem süzgeci çıkar.
    """
    counts = Counter(p["origin"] for p in points)
    # Tüm kaynakların kökenleri: yalnız bir sözlüğün verdiği diller de
    # dil listesinde ve renk tablosunda yer almalı.
    all_counts: Counter[str] = Counter()
    for p in points:
        all_counts.update(_origins(p).values())

    # Aileleri sözcük sayısına göre sırala; kromatik hue alanlar önce.
    fam_counts: Counter[str] = Counter()
    fam_all: Counter[str] = Counter()
    for abbr, n in counts.items():
        fam_counts[FAMILY_OF.get(abbr, "Diğer")] += n
    for abbr, n in all_counts.items():
        fam_all[FAMILY_OF.get(abbr, "Diğer")] += n
    families = family_order(fam_all)

    fam_index = {name: i for i, name in enumerate(families)}

    # Her ailenin dilleri, sıklık sırasına göre (renk basamağı buna bağlı).
    by_family: dict[str, list[str]] = {name: [] for name in families}
    for abbr, _ in all_counts.most_common():
        by_family[FAMILY_OF.get(abbr, "Diğer")].append(abbr)

    colors = palette.build(by_family, dark=False)
    colors_dark = palette.build(by_family, dark=True)

    languages: list[dict] = []
    lang_index: dict[str, int] = {}
    from . import languages as langmod

    for fam in families:
        for abbr in by_family[fam]:
            lang_index[abbr] = len(languages)
            languages.append({
                "abbr": abbr,
                "name": langmod.LANGUAGES.get(abbr, "bilinmiyor"),
                "family": fam_index[fam],
                "color": colors[abbr],
                "colorDark": colors_dark[abbr],
                "count": counts[abbr],
            })

    xs, ys, zs = (np.round(coords[:, i], 2).tolist() for i in range(3))

    labels, missing = build_labels(points, coords, fam_index)
    if missing:
        print(f"  [uyarı] çapa sözcüğü bulunamadı: {', '.join(missing)}")

    present = [k for k in SOURCE_ORDER
               if any(k in _origins(p) for p in points)]
    multi = any("origins" in p for p in points)
    src_index = {k: i for i, k in enumerate(present)}
    sources = []
    for k in present:
        meta = SOURCE_META[k]
        name = meta["short"]
        if k == "N" and not multi:
            name = "Nişanyan (Tietze'de yok)"
        sources.append({
            "key": k, "name": name, "short": meta["short"], "cite": meta["cite"],
            "count": sum(1 for p in points if k in _origins(p)),
        })
    # Kaynak başına köken dizisi (-1: o sözlükte yok)
    per_src = [[lang_index[_origins(p)[k]] if k in _origins(p) else -1
                for p in points] for k in present]

    payload = {
        "labels": labels,
        "families": [
            {
                "name": f,
                "color": palette.family_color(f, dark=False),
                "colorDark": palette.family_color(f, dark=True),
                "count": fam_counts[f],
            }
            for f in families
        ],
        "languages": languages,
        "x": xs, "y": ys, "z": zs,
        "w": [p["word"] for p in points],
        "l": [lang_index[p["origin"]] for p in points],
        "g": [(p["gloss"] or "")[:110] for p in points],
        # Birincil kaynak: noktanın haritaya hangi sözlükten girdiği
        "s": [src_index.get(p.get("src", "T"), 0) for p in points],
        "o": per_src,
        "sources": sources,
        "paletteNote": PALETTE_NOTE,
    }
    if pairs:
        payload["pairs"] = pairs
    if donem and donem.get("marks"):
        payload["donem"] = donem
    if kubbealti and kubbealti.get("points"):
        from . import kubbealti as kubmod

        k_pts = kubbealti["points"]
        k_crd = kubbealti["coords"]
        k_xs, k_ys, k_zs = (np.round(k_crd[:, i], 2).tolist() for i in range(3))
        all_lang_names = {**langmod.LANGUAGES, **kubmod.EXTRA_LANG_NAMES, "??": "bilinmiyor"}
        used_k_langs = {p.get("origin") for p in k_pts if p.get("origin")}
        kub_obj = {
            "name": "Kubbealtı Lugatı",
            "color": "#16a34a",
            "colorDark": "#4ade80",
            "x": k_xs, "y": k_ys, "z": k_zs,
            "w": [p["word"] for p in k_pts],
            "g": [(p.get("gloss") or "")[:100] for p in k_pts],
            "p": [p.get("pos") or "" for p in k_pts],
            "o": [p.get("origin") or "" for p in k_pts],
            "langNames": {c: all_lang_names.get(c, c) for c in sorted(used_k_langs)},
            "stats": kubbealti.get("stats") or {},
        }
        if kubbealti.get("ref_in_kub") and len(kubbealti["ref_in_kub"]) == len(points):
            kub_obj["inK"] = _pack_bits(kubbealti["ref_in_kub"])
        payload["kubbealti"] = kub_obj
    # Etiketin çapa noktası (kaynak/aile süzgeci etiketi de gizlesin)
    lookup = {}
    for i, p in enumerate(points):
        lookup.setdefault(_fold(p["word"]), i)
    for L in labels:
        L["i"] = lookup[_fold(L["anchor"])]
    return payload


def render(payload: dict, out_html: Path, download: str | None = None,
           download_size: str | None = None) -> Path:
    """`download` verilirse sağ üstteki düğmelerin yanına ve yöntem notuna
    veri paketinin indirme bağlantısı eklenir (yayın sürümü için)."""
    html = TEMPLATE.read_text(encoding="utf-8")
    if download:
        size = f" ({download_size})" if download_size else ""
        href = download.replace("&", "&amp;").replace('"', "&quot;")
        html = html.replace(
            "<!--INDIRME-->",
            f'<a id="download" class="tbtn" href="{href}" download>'
            '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
            'stroke-linejoin="round" aria-hidden="true">'
            '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
            '<polyline points="7 10 12 15 17 10"/>'
            '<line x1="12" y1="15" x2="12" y2="3"/></svg>'
            '<span>Veriyi indir</span></a>')
        html = html.replace(
            "<!--INDIRME_NOT-->",
            "<h4>Veri paketi</h4>\n      <p>\n"
            "        Haritanın dayandığı tüm verileri tek bir arşiv dosyası\n"
            "        olarak indirebilirsiniz:\n"
            f'        <a href="{href}" download>{href.rsplit("/", 1)[-1]}</a>{size}.\n'
            "        Pakette her sözlük için CSV ve JSON formatında sözcük-köken\n"
            "        tabloları, sayfa numarası ve çıkarım yöntemini de içeren\n"
            "        ayrıntılı kayıtlar, sözlükler arası karşılaştırma verileri,\n"
            "        doğrulama sonuçları ve köken kısaltmaları yer alıyor.\n"
            "        Dosyaların ve alanların ayrıntılı açıklamalarına paketteki\n"
            "        <code>OKUBENI.md</code> dosyasından ulaşabilirsiniz.\n"
            "      </p>")

    # Başlık veriden türetiliyor: aynı şablon hem yalnız Tietze'li hem de
    # Nişanyan eklenmiş sürüme doğru adla hizmet etsin.
    n_points = len(payload["x"])
    srcs = payload.get("sources", [])
    merged = any(s["key"] == "N" and s["count"] for s in srcs)
    cites = " · ".join(s["cite"] for s in srcs) if srcs else ""
    # Sol raydaki kısa künye: iki kaynakta tam künye sığıyor, beşte
    # yalnız yazar + eser adı (tam künye yöntem notunun sonunda).
    if len(srcs) > 2:
        short = " · ".join(SOURCE_META[s["key"]]["cite_short"] for s in srcs)
    else:
        short = cites
    if len(srcs) > 2:
        h1 = "Türkçenin Etimoloji Atlası"
        title = (f"Türkçenin Etimoloji Atlası — {len(srcs)} sözlükten "
                 f"{n_points:,} sözcük 3B semantik uzayda".replace(",", "."))
    elif merged:
        h1 = "Türkçenin Etimoloji Atlası"
        title = (f"Türkçenin Etimoloji Atlası — Tietze ve Nişanyan Sözlük'ten "
                 f"{n_points:,} sözcük 3B semantik uzayda".replace(",", "."))
    else:
        h1 = "Tietze Etimoloji Atlası"
        title = ("Tietze Etimoloji Atlası — Türkçenin alıntı sözvarlığı "
                 "3B semantik uzayda")

    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    # </script> dizisi veri içinde geçerse şablonu kırar.
    data = data.replace("</", "<\\/")
    html = (html.replace("__TITLE__", title)
                .replace("__H1__", h1)
                .replace("__SOURCES_SHORT__", short)
                .replace("__SOURCES__", cites)
                .replace("__DATA__", data))
    out_html.write_text(html, encoding="utf-8")
    return out_html
