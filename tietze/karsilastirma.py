"""
Beş sözlüğün kökenlerini sözcük sözcük karşılaştırır.

Kaynaklar
---------
    T  Tietze     output/etimoloji_detayli.json
    N  Nişanyan   full_documents/nisanyan.json (TÜM maddeler, ilk kalın düğüm)
    E  Eren       output/sozlukler/eren/etimoloji_detayli.json
    G  Gülensoy   output/sozlukler/gulensoy/etimoloji_detayli.json
    Y  Eyuboğlu   output/sozlukler/eyuboglu/etimoloji_detayli.json

Eşleştirme anahtarı
-------------------
Küçük harf (Türkçe kurallı), düzeltme işaretleri atılmış (â -> a),
eğik çizgili varyantların her biri ayrı anahtar ("böyü-/büyü-"). Eylemler
dört sözlükte gövde + tire ("sat-"), Eyuboğlu'nda mastar ("SATMAK")
biçiminde: Eyuboğlu'nun -mak/-mek ile biten bir sözcüğü, gövdesi başka
bir sözlükte eylem olarak geçiyorsa o eyleme bağlanır. "satmak" ile
"kaymak" (ad) karışmasın diye bu bağlama yalnız eylem gövdesi gerçekten
varsa yapılıyor.

Karşılaştırma ölçütleri
-----------------------
Aynı dil  : iki sözlüğün verdiği köken kodları örtüşüyor (Türkiye
            Türkçesi / Yeni Türkçe / Türkçe aynı sayılır).
Aynı aile : köken dilleri aynı aileden (report.FAMILIES).
Eşsesli madde başları (bar 'meyhane' Fr. / bar 'yük' Tk.) aynı anahtara
düşer; iki sözlükten birinin kökenlerinden biri ötekininkiyle örtüşüyorsa
uyuşma sayılır.

Tietze'nin Türkçede yapılmış saydığı sözcükler (kök + ek, birleşik, ses
taklidi; eki yabancı olsa da: çevirmen) `Tk.`; köken vermeden başka maddeye
gönderen maddeler kökensizdir.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from . import languages
from .report import FAMILY_OF


SOURCES: list[tuple[str, str]] = [
    ("T", "Tietze"), ("N", "Nişanyan"), ("E", "Eren"),
    ("G", "Gülensoy"), ("Y", "Eyuboğlu"),
]
SOURCE_NAME = dict(SOURCES)
SOZLUK_TAG = {"E": "eren", "G": "gulensoy", "Y": "eyuboglu"}

# Dil düzeyinde aynı sayılan kodlar
_SAME = {"TTk.": "Tk.", "YTk.": "Tk.", "BSTTk.": "Tk.", "Az. Tk.": "Az."}


def harmonize(code: str) -> str:
    return _SAME.get(code, code)


def family(code: str | None) -> str | None:
    if code is None:
        return None
    return FAMILY_OF.get(code, "Diğer")


# --------------------------------------------------------------- anahtar
_CIRC = str.maketrans("âîûêôÂÎÛ", "aiueoaiu")


def _norm(w: str) -> str:
    w = w.replace("I", "ı").replace("İ", "i").lower().translate(_CIRC)
    # Nişanyan eşsesli numarası: "kav2" -> "kav", "küt3 böreği" -> "küt böreği"
    w = re.sub(r"(?:(?<=[^\W\d_])|(?<=\+))\d+(?=[\s+-]|$)", "", w)
    w = re.sub(r"\s+", " ", w).strip(" +.,;:'’")
    return w


def keys_of(word: str) -> list[str]:
    """Bir madde başının eşleştirme anahtarları (varyantlar ayrı)."""
    out: list[str] = []
    for part in word.split("/"):
        part = part.strip()
        if not part:
            continue
        variants = {re.sub(r"[()]", "", part)}           # (kara)koncolos -> karakoncolos
        if "(" in part:
            variants.add(re.sub(r"\([^)]*\)", "", part))  # -> koncolos
        for v in variants:
            k = _norm(v)
            if k and k not in out:
                out.append(k)
    return out


# --------------------------------------------------------------- okuyucular
def load_tietze(path: Path) -> list[dict]:
    from .embed import extract_gloss

    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for r in rows:
        if r.get("word") and r.get("origin"):
            out.append({"word": r["word"], "origin": r["origin"],
                        "gloss": extract_gloss(r.get("context", ""))})
    return out


def load_nisanyan(path: Path) -> list[dict]:
    from .nisanyan import _first_bold, extract_gloss, map_language

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for e in data["entries"]:
        name = (e.get("name") or "").strip()
        origin = map_language(_first_bold(e))
        if name and origin:
            out.append({"word": name, "origin": origin, "gloss": extract_gloss(e),
                        "url": e.get("url", "")})
    return out


def load_sozluk(path: Path) -> list[dict]:
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    return [{"word": r["word"], "origin": r["origin"], "gloss": r.get("gloss") or "",
             "page": r.get("page")}
            for r in rows if r.get("word") and r.get("origin")]


def load_all(root: Path, nisanyan_json: Path | None, log=print) -> dict[str, list[dict]]:
    src: dict[str, list[dict]] = {}
    t = root / "output" / "etimoloji_detayli.json"
    if t.exists():
        src["T"] = load_tietze(t)
    if nisanyan_json and Path(nisanyan_json).exists():
        src["N"] = load_nisanyan(nisanyan_json)
    for k, tag in SOZLUK_TAG.items():
        p = root / "output" / "sozlukler" / tag / "etimoloji_detayli.json"
        if p.exists():
            src[k] = load_sozluk(p)
    for k, rows in src.items():
        log(f"  {SOURCE_NAME[k]:<10s} {len(rows):>7,} kökenli madde")
    return src


# ------------------------------------------------------------------- dizin
def build_index(sources: dict[str, list[dict]]) -> dict[str, dict]:
    """anahtar -> {"word", "o": {kaynak: Counter(köken)}, "g": {kaynak: anlam}}"""
    verbs = set()
    for k, rows in sources.items():
        if k == "Y":
            continue
        for r in rows:
            for key in keys_of(r["word"]):
                if key.endswith("-"):
                    verbs.add(key)

    index: dict[str, dict] = {}
    for k, rows in sources.items():
        for r in rows:
            keys = keys_of(r["word"])
            if k == "Y":
                # Mastar -> eylem gövdesi, gövde başka sözlükte eylemse
                keys = [key[:-3] + "-" if re.search(r"m[ae]k$", key)
                        and key[:-3] + "-" in verbs else key for key in keys]
            for key in keys:
                ent = index.get(key)
                if ent is None:
                    ent = index[key] = {"word": r["word"].split("/")[0].strip(),
                                        "o": {}, "g": {}}
                ent["o"].setdefault(k, Counter())[r["origin"]] += 1
                if r.get("gloss") and k not in ent["g"]:
                    ent["g"][k] = r["gloss"]
    return index


def primary(counter: Counter) -> str:
    return counter.most_common(1)[0][0]


def _overlap(a: Counter, b: Counter, f=harmonize) -> bool:
    return bool({f(x) for x in a} & {f(x) for x in b})


# ------------------------------------------------------------ karşılaştırma
def compare(index: dict[str, dict], present: list[str],
            sources: dict[str, list[dict]]) -> dict:
    res: dict = {"kaynaklar": [{"kod": k, "ad": SOURCE_NAME[k]} for k in present]}

    # Kaynak başına aile dağılımı: benzersiz madde başı, birincil köken
    # (varyantlar ve eşsesliler tek sayılır)
    dist = {}
    for k in present:
        per_word: dict[str, Counter] = defaultdict(Counter)
        for r in sources[k]:
            per_word[_norm(r["word"])][r["origin"]] += 1
        fams = Counter(family(primary(c)) for c in per_word.values())
        n = len(per_word)
        dist[k] = {"sozcuk": n,
                   "aile": {f: round(v / n * 100, 2) for f, v in fams.most_common()}}
    res["aile_dagilimi"] = dist

    # İkili uyuşma
    pairs = []
    for a, b in combinations(present, 2):
        common = [e for e in index.values() if a in e["o"] and b in e["o"]]
        if not common:
            continue
        same_lang = sum(_overlap(e["o"][a], e["o"][b]) for e in common)
        same_fam = sum(_overlap(e["o"][a], e["o"][b], family) for e in common)
        conf = Counter()
        examples = []
        for e in common:
            if not _overlap(e["o"][a], e["o"][b], family):
                fa, fb = family(primary(e["o"][a])), family(primary(e["o"][b]))
                conf[(fa, fb)] += 1
                examples.append((e["word"], primary(e["o"][a]), primary(e["o"][b])))
        # Türk ailesini dışarıda bırakan uyuşma: alıntılarda sözlükler
        # gerçekten aynı soruyu (hangi dilden?) yanıtlıyor.
        loans = [e for e in common
                 if family(primary(e["o"][a])) != "Türk dilleri"
                 and family(primary(e["o"][b])) != "Türk dilleri"]
        loans_same = sum(_overlap(e["o"][a], e["o"][b]) for e in loans)
        examples.sort()
        pairs.append({
            "a": a, "b": b, "ortak": len(common),
            "ayni_dil": same_lang, "ayni_aile": same_fam,
            "ayni_dil_yuzde": round(same_lang / len(common) * 100, 1),
            "ayni_aile_yuzde": round(same_fam / len(common) * 100, 1),
            "iki_tarafta_alinti": len(loans),
            "alintida_ayni_dil_yuzde": round(loans_same / len(loans) * 100, 1)
            if loans else None,
            "en_sik_ayrisma": [{"a_aile": x, "b_aile": y, "sozcuk": n}
                               for (x, y), n in conf.most_common(8)],
            "ornekler": [{"word": w, a: oa, b: ob} for w, oa, ob in examples[:: max(1, len(examples) // 40)][:40]],
        })
    res["ikili"] = pairs

    # Kaç sözlükte geçiyor
    cover = Counter(len(e["o"]) for e in index.values())
    res["kapsam"] = {str(n): cover[n] for n in sorted(cover)}

    # Hepsinde ortak olanlar
    full = [e for e in index.values() if all(k in e["o"] for k in present)]
    agree = [e for e in full
             if len({family(primary(e["o"][k])) for k in present}) == 1]
    res["hepsinde_ortak"] = {
        "sozcuk": len(full),
        "ayni_aile": len(agree),
        "ornek_ayrisan": [
            {"word": e["word"], **{k: primary(e["o"][k]) for k in present}}
            for e in sorted(full, key=lambda e: e["word"])
            if e not in agree][:40],
    }
    return res


# ---------------------------------------------------------------- yazdırma
def to_markdown(res: dict) -> str:
    L: list[str] = []
    a = L.append
    names = {s["kod"]: s["ad"] for s in res["kaynaklar"]}
    codes = [s["kod"] for s in res["kaynaklar"]]
    a(f"# {len(codes)} Etimoloji Sözlüğünün Karşılaştırması\n")
    a("Köken: sözcüğün Türkçeye **doğrudan** geçtiği dil. Türkçede yapılmış "
      "sözcükler (kök + ek, birleşik, ses taklidi; eki ya da bir öğesi yabancı "
      "olsa da: *çevirmen* < çevir- + İng. -men) Türkçe sayıldı. Yalnız başka "
      "bir maddeye gönderen maddeler kökensiz.\n")

    a("## Sözlük başına aile dağılımı (%)\n")
    fams = []
    for k in codes:
        for f in res["aile_dagilimi"][k]["aile"]:
            if f not in fams:
                fams.append(f)
    a("| Aile | " + " | ".join(names[k] for k in codes) + " |")
    a("|---|" + "---:|" * len(codes))
    a("| *Kökenli sözcük* | " + " | ".join(
        f"{res['aile_dagilimi'][k]['sozcuk']:,}" for k in codes) + " |")
    for f in fams:
        a(f"| {f} | " + " | ".join(
            f"{res['aile_dagilimi'][k]['aile'].get(f, 0):.1f}" for k in codes) + " |")
    a("")

    a("## İkili uyuşma\n")
    a("| Çift | Ortak sözcük | Aynı dil % | Aynı aile % | İki tarafta da alıntı | Alıntıda aynı dil % |")
    a("|---|---:|---:|---:|---:|---:|")
    for p in res["ikili"]:
        lo = p["alintida_ayni_dil_yuzde"]
        a(f"| {names[p['a']]} – {names[p['b']]} | {p['ortak']:,} | "
          f"{p['ayni_dil_yuzde']:.1f} | {p['ayni_aile_yuzde']:.1f} | "
          f"{p['iki_tarafta_alinti']:,} | {'' if lo is None else f'{lo:.1f}'} |")
    a("")

    a("## En sık aile ayrışmaları\n")
    for p in res["ikili"]:
        if not p["en_sik_ayrisma"]:
            continue
        a(f"**{names[p['a']]} – {names[p['b']]}**: " + "; ".join(
            f"{d['a_aile']} ↔ {d['b_aile']} ({d['sozcuk']})"
            for d in p["en_sik_ayrisma"][:5]))
        a("")

    a("## Kapsam\n")
    a("| Kaç sözlükte | Sözcük |")
    a("|---:|---:|")
    for n, c in res["kapsam"].items():
        a(f"| {n} | {c:,} |")
    a("")
    h = res["hepsinde_ortak"]
    a(f"{len(codes)} sözlüğün hepsinde kökeni verilen sözcük: **{h['sozcuk']:,}**; "
      f"bunların **{h['ayni_aile']:,}** tanesinde hepsi aynı aileyi gösteriyor.\n")
    if h["ornek_ayrisan"]:
        a("| Sözcük | " + " | ".join(names[k] for k in codes) + " |")
        a("|---|" + "---|" * len(codes))
        for r in h["ornek_ayrisan"][:25]:
            a(f"| {r['word']} | " + " | ".join(r[k] for k in codes) + " |")
        a("")
    return "\n".join(L)


def write(index: dict[str, dict], res: dict, out_dir: Path, present: list[str]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "karsilastirma.json").write_text(
        json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "KARSILASTIRMA.md").write_text(to_markdown(res), encoding="utf-8")
    with (out_dir / "kelimeler.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["anahtar", "sozcuk"] + [SOURCE_NAME[k] for k in present]
                   + ["sozluk_sayisi", "aile_uyusmasi"])
        for key in sorted(index):
            e = index[key]
            fams = {family(primary(c)) for c in e["o"].values()}
            w.writerow([key, e["word"]]
                       + [" / ".join(e["o"][k]) if k in e["o"] else "" for k in present]
                       + [len(e["o"]), "evet" if len(fams) == 1 else "hayır"])


# ------------------------------------------------------- görselleştirme
def _pick(counter: Counter, prefer_family: str | None) -> str | None:
    """Eşsesli madde başlarında, noktanın kendi ailesine uyan kökeni seç.

    Öbür sözlükte aynı yazılışın farklı ailelerden birden çok maddesi varsa
    ve hiçbiri noktanın ailesine uymuyorsa hangisinin aynı sözcük olduğu
    bilinemez: None (ör. Tietze kav 'gururlu' Kürt. ↔ Nişanyan kav 'ağaç
    kabuğu' ETk. / kav2 'içki mahzeni' Fr.; ikisi de başka sözcük)."""
    if prefer_family:
        for code, _ in counter.most_common():
            if family(code) == prefer_family:
                return code
        if len({family(code) for code in counter}) > 1:
            return None
    return primary(counter)


TietzeNow = dict[tuple[str, int, str], list[tuple[str | None, str]]]


def tietze_origins(detay_json: Path) -> TietzeNow:
    """Güncel Tietze kayıtları: (cilt, sayfa, madde başı) -> [(köken, bağlam)].

    Aynı sayfada aynı madde başlı birden çok kayıt olabilir ("baş 1",
    "baş 2 < baş 1."), bu yüzden anahtar başına liste tutulur.
    """
    rows = json.loads(Path(detay_json).read_text(encoding="utf-8"))
    out: TietzeNow = {}
    for r in rows:
        if r.get("word"):
            key = (r["doc"], int(r["page"]), r["word"])
            out.setdefault(key, []).append((r.get("origin"), r.get("context") or ""))
    return out


def _current_origin(cands: list[tuple[str | None, str]], origin: str | None,
                    gloss: str | None) -> str | None:
    """Önceki haritadaki noktanın güncel kökeni. Nokta kayıt kimliği
    taşımadığı için: eski köken adaylardan birinde hâlâ varsa değişmez;
    tek aday varsa onunki; birden çoksa anlamı bağlamında geçen tek aday;
    karar verilemezse eski köken kalır."""
    if any(o == origin for o, _ in cands):
        return origin
    if len(cands) == 1:
        return cands[0][0]
    if gloss:
        hit = {o for o, ctx in cands if gloss in ctx}
        if len(hit) == 1:
            return hit.pop()
    return origin


def build_points(index: dict[str, dict], base_points: list[dict],
                 present: list[str], log=print,
                 tietze_now: TietzeNow | None = None,
                 ) -> list[dict]:
    """Görselleştirme noktaları: önceki haritanın (Tietze + Nişanyan)
    noktaları korunur, yeni sözlüklerden gelen ve haritada olmayan
    sözcükler eklenir. Her nokta her sözlüğün o sözcüğe verdiği kökeni
    `origins` alanında taşır.

    Birincil köken (tüm kaynaklar görünürken renk) ve birincil kaynak
    (`src`): önceki noktalarda olduğu gibi; yenilerde sözlük sırasıyla
    ilk kökeni veren.

    `tietze_now` verilirse önceki haritadaki Tietze noktalarının kökeni
    güncel kayıtlardan okunur: köken değiştiyse güncellenir, Tietze artık
    köken vermiyorsa nokta öbür sözlüklerden birine geçer ya da (hiçbiri
    vermiyorsa) haritadan çıkar.
    """
    covered: set[str] = set()
    points: list[dict] = []
    changed = moved = dropped = merged = 0
    order = [k for k, _ in SOURCES]
    # Önceki haritada Nişanyan noktası yalnız Tietze'de olmayan sözcükler
    # içindi. Anahtar artık bir Tietze noktasıyla eşleşiyorsa (ör. "kav2"
    # eşsesli numarası atılınca "kav") Nişanyan'ın kökeni o noktada
    # gösterilir; ayrı nokta yinelemedir.
    t_keys = {k for p in base_points if p["src"] == "T" for k in keys_of(p["word"])}
    for p in base_points:
        q = dict(p)
        own, origin = q["src"], q["origin"]
        if own == "N" and any(k in t_keys for k in keys_of(q["word"])):
            covered.update(keys_of(q["word"]))
            merged += 1
            continue
        if own == "T" and tietze_now is not None:
            key3 = (q.get("doc"), int(q.get("page") or 0), q["word"])
            if key3 in tietze_now:
                new = _current_origin(tietze_now[key3], origin, q.get("gloss"))
                if new != origin:
                    origin = new
                    changed += 1
        origins = {own: origin} if origin else {}
        fam = family(origin)
        for key in keys_of(q["word"]):
            covered.add(key)
            ent = index.get(key)
            if not ent:
                continue
            for k, c in ent["o"].items():
                # Noktanın kendi kaynağı yalnız kendi kaydından gelir
                if k != own and k not in origins:
                    picked = _pick(c, fam)
                    if picked:
                        origins[k] = picked
        if not origins:
            dropped += 1
            continue
        if own not in origins:
            own = next(k for k in order if k in origins)
            moved += 1
        q["src"], q["origin"], q["origins"] = own, origins[own], origins
        points.append(q)
    if tietze_now is not None:
        log(f"  Tietze kökeni güncellenen nokta: {changed:,} "
            f"(başka sözlüğe geçen {moved:,}, haritadan çıkan {dropped:,})")
    if merged:
        log(f"  Tietze noktasına katılan Nişanyan noktası: {merged:,}")

    added = Counter()
    seen: set[tuple[str, str]] = set()
    for key, ent in index.items():
        if key in covered:
            continue
        srcs = [k for k in present if k in ent["o"]]
        if not srcs:
            continue
        gloss = next((ent["g"][k] for k in present if ent["g"].get(k)), "")
        if not gloss:
            continue
        word = ent["word"]
        sig = (word.lower(), gloss)
        if sig in seen:
            continue
        seen.add(sig)
        src = srcs[0]
        origin = primary(ent["o"][src])
        fam = family(origin)
        points.append({
            "word": word, "origin": origin, "gloss": gloss, "src": src,
            "origins": {k: o for k in srcs if (o := _pick(ent["o"][k], fam))},
            "text": f"{word}: {gloss}",
        })
        added[src] += 1
    log(f"  Önceki haritadan {len(base_points):,} nokta, yeni "
        f"{sum(added.values()):,} nokta (" +
        ", ".join(f"{SOURCE_NAME[k]} {n:,}" for k, n in added.most_common()) + ")")
    return points


def run(root: Path, nisanyan_json: Path | None, out_dir: Path, log=print):
    log("Kaynaklar okunuyor...")
    sources = load_all(root, nisanyan_json, log)
    present = [k for k, _ in SOURCES if k in sources]
    index = build_index(sources)
    log(f"  {len(index):,} benzersiz sözcük anahtarı")
    res = compare(index, present, sources)
    write(index, res, out_dir, present)
    log(f"Yazıldı: {out_dir / 'KARSILASTIRMA.md'}")
    return index, res, sources


if __name__ == "__main__":  # pragma: no cover
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    root = Path(__file__).resolve().parent.parent
    run(root, root / "full_documents" / "nisanyan.json", root / "output" / "karsilastirma")
