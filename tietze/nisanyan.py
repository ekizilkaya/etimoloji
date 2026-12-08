"""
Nişanyan Sözlük (Çağdaş Türkçenin Etimolojisi) verisini okur.

Tietze'de bulunmayan sözcükleri, Tietze veri setiyle aynı biçime
(word · origin · gloss) çevirir. Böylece iki kaynak tek bir semantik
uzayda yan yana durabiliyor.

Köken sinyali: maddenin `etymology_nodes` yapısındaki İLK KALIN düğüm
kaynak dilini veriyor ("Farsça bān ... sözcüğünden alıntıdır"). Bu,
düz metni ayrıştırmaktan çok daha sağlam.
"""

from __future__ import annotations

import json
import re
from pathlib import Path


# Nişanyan'ın açık dil adı -> Tietze kısaltması.
# Parantezli niteleyiciler ("Arapça (Suriye)") önce kırpılır.
LANG_MAP: dict[str, str] = {
    "arapça": "Ar.",
    "fransızca": "Fr.",
    "ingilizce": "İng.", "i̇ngilizce": "İng.",
    "eski türkçe": "ETk.",
    "farsça": "Fa.",
    "orta farsça": "OFa.",
    "türkiye türkçesi": "TTk.",
    "yeni türkçe": "YTk.",
    "osmanlıca": "Osm.",
    "orta türkçe": "OTk.",
    "çağatayca": "Çağ.",
    "azerice": "Az.",
    "kıpçakça": "Kıp.",
    "tatarca": "Tat.",
    "kırgızca": "Kırg.",
    "uygurca": "Uyg.",
    "karaçay-balkar türkçesi": "Karaç.",
    "italyanca": "İt.", "i̇talyanca": "İt.",
    "venedikçe": "Ven.",
    "yunanca": "Yun.",
    "eski yunanca": "EYun.",
    "orta yunanca": "BizYun.",
    "latince": "Lat.",
    "geç latince": "Lat.",
    "yeni latince": "YLat.",
    "ispanyolca": "İsp.", "i̇spanyolca": "İsp.",
    "portekizce": "Port.",
    "romence": "Rum.",
    "ladino": "Ladino",
    "almanca": "Alm.",
    "orta yüksek almanca": "OAlm.",
    "felemenkçe": "Flem.",
    "ermenice": "Erm.",
    "gürcüce": "Gürc.",
    "abhazca": "Abh.",
    "rusça": "Rus.",
    "bulgarca": "Bulg.",
    "sırpça": "Sırp-Hırv.",
    "makedonca": "Slavo-Mak.",
    "macarca": "Mac.",
    "arnavutça": "Arn.",
    "kürtçe": "Kürt.",
    "moğolca": "Mo.",
    "çince": "Çin.",
    "japonca": "Jap.",
    "modern hintçe": "Hind.",
    "sanskritçe": "Sansk.",
    "soğdca": "Sogd.",
    "ibranice": "İbr.", "i̇branice": "İbr.",
    "modern ibranice": "İbr.", "modern i̇branice": "İbr.",
    "aramice-süryanice": "Aram.",
    "amharca": "Amh.",
    "fince": "Fin.",
    "roma dili (çingenece)": "Rom.",
    "hintavrupa anadili": "HAvr.",
}

# Dil olmayan köken açıklamaları — Tietze'de de bunlar köken sayılmıyor.
_NOT_LANGUAGE = re.compile(
    r"yansıma|ünlem|çocuk dili|ticari mark|özel ism|özel isim", re.IGNORECASE
)

_PAREN = re.compile(r"\s*\([^)]*\)\s*$")
_QUOTE = re.compile(r"[“\"]([^”\"]{2,200})[”\"]")


def _first_bold(entry: dict) -> str | None:
    for para in entry.get("etymology_nodes") or []:
        for node in para:
            if node.get("type") == "bold":
                text = "".join(c.get("text", "") for c in node.get("children", []))
                return text.strip()
    return None


def map_language(label: str | None) -> str | None:
    """Nişanyan dil adını Tietze kısaltmasına çevirir; dil değilse None."""
    if not label:
        return None
    if _NOT_LANGUAGE.search(label):
        return None
    key = label.strip().lower()
    if key in LANG_MAP:
        return LANG_MAP[key]
    # "Arapça (Suriye)", "Kürtçe (Kurmanci)" ... niteleyiciyi at
    base = _PAREN.sub("", label).strip().lower()
    return LANG_MAP.get(base)


def extract_gloss(entry: dict) -> str:
    """Anlamı önce tarihçe kaydından, yoksa etimoloji metnindeki
    tırnak içi karşılıktan alır."""
    for h in entry.get("main_histories") or []:
        d = (h.get("definition") or "").strip()
        if len(d) > 1:
            return re.sub(r"\s+", " ", d)[:200]
    m = _QUOTE.search(entry.get("etymology_text") or "")
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip()[:200]
    return ""


def fold(word: str) -> str:
    """Tietze ile karşılaştırma anahtarı (eşsesli numarası atılır: kav2 -> kav)."""
    word = re.sub(r"(?:(?<=[^\W\d_])|(?<=\+))\d+$", "", word.strip())
    return word.replace("I", "ı").lower().strip(" -+")


def load_new_words(
    path: Path, tietze_words: set[str], log=print
) -> tuple[list[dict], dict]:
    """Tietze'de bulunmayan, kökeni ve anlamı olan Nişanyan sözcükleri.

    tietze_words: Tietze'nin TÜM madde başlarından üretilmiş normalize küme
    (yalnız görselleştirilenler değil — "Tietze'de yok" demek için tam
    kapsam gerekiyor).
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    entries = data["entries"]

    stats = {
        "toplam": len(entries),
        "tietzede_var": 0,
        "kokeni_dil_degil": 0,
        "kokeni_taninmadi": 0,
        "tanimi_yok": 0,
        "eklenen": 0,
    }
    unmapped: dict[str, int] = {}
    out: list[dict] = []
    seen: set[str] = set()

    for e in entries:
        name = (e.get("name") or "").strip()
        if not name:
            continue
        key = fold(name)
        if not key or key in seen:
            continue
        if key in tietze_words:
            stats["tietzede_var"] += 1
            continue

        label = _first_bold(e)
        origin = map_language(label)
        if origin is None:
            if label and _NOT_LANGUAGE.search(label):
                stats["kokeni_dil_degil"] += 1
            else:
                stats["kokeni_taninmadi"] += 1
                if label:
                    unmapped[label] = unmapped.get(label, 0) + 1
            continue

        gloss = extract_gloss(e)
        if not gloss:
            stats["tanimi_yok"] += 1
            continue

        seen.add(key)
        out.append({
            "word": name,
            "origin": origin,
            "gloss": gloss,
            "src": "N",
            "doc": "nisanyan",
            "page": 0,
            "url": e.get("url", ""),
        })
        stats["eklenen"] += 1

    if unmapped:
        top = sorted(unmapped.items(), key=lambda kv: -kv[1])[:12]
        log("  [uyarı] eşlenmeyen köken etiketleri: " +
            ", ".join(f"{k} ({v})" for k, v in top))
    return out, stats
