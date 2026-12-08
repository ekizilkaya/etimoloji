"""İstatistiksel özet: kaç sözcük, hangi dilden."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from . import languages


# Dil kısaltmalarının aile gruplaması (özet tablo için).
FAMILIES: dict[str, tuple[str, ...]] = {
    "Arapça": ("Ar.",),
    "Farsça / İran dilleri": ("Fa.", "EFa.", "OFa.", "Pehl.", "Sogd.",
                              "Kürt.", "Kürt. (Zaza)", "Oset.", "Av.", "Tac.",
                              "Harz."),
    "Türk dilleri": ("Tk.", "TTk.", "YTk.", "BSTTk.", "ETk.", "OTk.", "Osm.", "EOsm.",
                     "OOsm.", "Az.", "Az. Tk.", "Çağ.", "Gag.", "Hakas.",
                     "HvarTk.", "KazTat.", "KırTat.", "Kırg.", "Kom.",
                     "Kumuk.", "Özb.", "Şor.", "Tob.", "Tuv.", "Türkm.",
                     "Yak.", "YUyg.", "Uyg.", "Alt.", "Çuv.", "Kaz.", "Tat.",
                     "Kar.", "Kıp.", "Kum.", "Nog.", "Başk.", "Karaç."),
    "Yunanca": ("Yun.", "EYun.", "BizYun.", "Tsak."),
    "Roman dilleri": ("İt.", "Elt.", "Fr.", "EFr.", "Lat.", "YLat.", "İsp.",
                      "Port.", "Prov.", "Rum.", "Arom.", "Ven.", "Ladino"),
    "Cermen dilleri": ("Alm.", "EAlm.", "OAlm.", "İng.", "Eİng.", "Flem.",
                       "EFlem.", "İsv.", "Cerm.", "ECerm."),
    "Slav dilleri": ("Sl.", "Slav.", "Slo.", "Slavo-Mak.", "Sırp-Hırv.",
                     "Bulg.", "Protobulg.", "Rus.", "Ukr.", "Leh.", "Çek."),
    "Ermenice": ("Erm.", "EErm."),
    "Kafkas dilleri": ("Gürc.", "Çerkes.", "Laz.", "Abh."),
    "Diğer Sami dilleri": ("İbr.", "Süry.", "ESür.", "Asur.", "Aram.", "Amh.",
                           "Akad."),
    "Diğer": ("Mac.", "Arn.", "Rom.", "Mo.", "Kalm.", "Çin.", "Jap.",
              "Hind.", "EHind.", "Sansk.", "Malay.", "Kıpt.", "Fin.", "HAvr.",
              # Eren / Gülensoy / Eyuboğlu'nun getirdikleri
              "Süm.", "Hit.", "EAnad.", "EMıs.", "Toh.", "Tib.", "Mançu.",
              "Kor."),
    "Bilinmiyor (??)": ("??",),
}

_FAMILY_OF = {abbr: fam for fam, abbrs in FAMILIES.items() for abbr in abbrs}

# Dışarıdan kullanım için (görselleştirme paleti bunu okuyor).
FAMILY_OF = _FAMILY_OF


def family_order(counts) -> list[str]:
    """Aileleri görselleştirme sırasına dizer.

    Ayrı hue alan (kalabalık) aileler önce, nötr griye düşenler sonra —
    gösterge sırası renk ataması sırasıyla aynı olsun diye.
    """
    from .palette import FAMILY_HUE

    present = [f for f in counts if counts[f] > 0]
    chromatic = sorted(
        (f for f in present if f in FAMILY_HUE),
        key=lambda f: -counts[f],
    )
    neutral = sorted(
        (f for f in present if f not in FAMILY_HUE),
        key=lambda f: -counts[f],
    )
    return chromatic + neutral


def build(rows: list[dict], dataset: list[dict], strict: list[dict]) -> dict:
    """Sayımları hesaplar."""
    total_entries = len(rows)
    with_origin = len(dataset)
    unique_words = len({d["word"].lower() for d in dataset})

    by_origin = Counter(d["origin"] for d in dataset)
    by_family: Counter[str] = Counter()
    for origin, n in by_origin.items():
        by_family[_FAMILY_OF.get(origin, "Sınıflandırılmamış")] += n

    dil_tablosu = [
        {
            "kisaltma": abbr,
            "dil": languages.LANGUAGES.get(abbr, "bilinmiyor"),
            "sozcuk": n,
            "yuzde": round(n / with_origin * 100, 2) if with_origin else 0.0,
        }
        for abbr, n in by_origin.most_common()
    ]
    aile_tablosu = [
        {
            "aile": fam,
            "sozcuk": n,
            "yuzde": round(n / with_origin * 100, 2) if with_origin else 0.0,
        }
        for fam, n in by_family.most_common()
    ]

    return {
        "taranan_madde": total_entries,
        "kokeni_belirtilen": with_origin,
        "benzersiz_sozcuk": unique_words,
        "yuksek_guven": len(strict),
        "farkli_dil_sayisi": len(by_origin),
        "kaynak_dagilimi": dict(Counter(r.get("source") for r in rows)),
        "aile_dagilimi": aile_tablosu,
        "dil_dagilimi": dil_tablosu,
    }


def to_markdown(stats: dict, quality: dict | None = None,
                title: str = "Tietze") -> str:
    """İnsan okunur özet."""
    L: list[str] = []
    a = L.append
    a(f"# {title} Etimoloji Veri Seti — İstatistiksel Özet\n")

    a("## Genel\n")
    a("| | |")
    a("|---|---:|")
    a(f"| Taranan sözlük maddesi | {stats['taranan_madde']:,} |")
    a(f"| Kökeni belirtilen madde | {stats['kokeni_belirtilen']:,} |")
    a(f"| Benzersiz sözcük | {stats['benzersiz_sozcuk']:,} |")
    a(f"| Yüksek güvenli kayıt | {stats['yuksek_guven']:,} |")
    a(f"| Farklı köken dili | {stats['farkli_dil_sayisi']} |")
    if quality:
        a(f"| Doğrulanmış madde başı | {quality['dogrulandi']:,} |")
        a(f"| OCR şüpheli / bozuk | {quality['supheli'] + quality['bozuk']:,} |")
    a("")

    a("## Dil ailelerine göre\n")
    a("| Aile | Sözcük | % |")
    a("|---|---:|---:|")
    for row in stats["aile_dagilimi"]:
        a(f"| {row['aile']} | {row['sozcuk']:,} | {row['yuzde']:.1f} |")
    a("")

    a("## Dillere göre (tümü)\n")
    a("| Kısaltma | Dil | Sözcük | % |")
    a("|---|---|---:|---:|")
    for row in stats["dil_dagilimi"]:
        a(f"| {row['kisaltma']} | {row['dil']} | {row['sozcuk']:,} | {row['yuzde']:.2f} |")
    a("")
    return "\n".join(L)


def to_console(stats: dict, quality: dict | None = None,
               title: str = "Tietze") -> str:
    L: list[str] = []
    a = L.append
    a("=" * 58)
    a(f"  {title.upper()} ETİMOLOJİ VERİ SETİ — ÖZET")
    a("=" * 58)
    a(f"  Taranan sözlük maddesi   : {stats['taranan_madde']:>8,}")
    a(f"  Kökeni belirtilen madde  : {stats['kokeni_belirtilen']:>8,}")
    a(f"  Benzersiz sözcük         : {stats['benzersiz_sozcuk']:>8,}")
    a(f"  Farklı köken dili        : {stats['farkli_dil_sayisi']:>8}")
    if quality:
        tot = max(1, quality["toplam"])
        ok = quality["dogrulandi"]
        a(f"  Dizinle doğrulanan       : {ok:>8,}  (%{ok / tot * 100:.1f})")
        a(f"  OCR şüpheli/bozuk        : "
          f"{quality['supheli'] + quality['bozuk']:>8,}")
    a("")
    a("  DİL AİLELERİNE GÖRE")
    a("  " + "-" * 54)
    for row in stats["aile_dagilimi"]:
        bar = "█" * max(1, round(row["yuzde"] / 2))
        a(f"  {row['aile']:<24s} {row['sozcuk']:>6,}  %{row['yuzde']:>5.1f}  {bar}")
    a("")
    a("  EN SIK 20 DİL")
    a("  " + "-" * 54)
    for row in stats["dil_dagilimi"][:20]:
        a(f"  {row['kisaltma']:<12s} {row['dil']:<26s} {row['sozcuk']:>6,}  "
          f"%{row['yuzde']:>5.2f}")
    a("=" * 58)
    return "\n".join(L)


def write(out_dir: Path, stats: dict, quality: dict | None = None,
          title: str = "Tietze") -> None:
    (out_dir / "istatistik.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "OZET.md").write_text(
        to_markdown(stats, quality, title), encoding="utf-8"
    )
