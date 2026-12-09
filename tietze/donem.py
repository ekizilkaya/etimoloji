"""
Nişanyan Sözlük'ün dönem etiketleri: Yeni Osmanlıca ve Yeni Türkçe.

Nişanyan her tarihî tanığa (main_histories) bir dil/dönem etiketi koyar.
İki etiket sözcüğün hangi dönemde üretildiğini gösteriyor; sitedeki
açıklamaları:

  Yeni Osmanlıca : "19.-20. yy'da Arapça ve Farsça köklerden üretilen
                   Osmanlı idari, teknik ve edebi tabirleri"
  Yeni Türkçe    : "Dil Devrimi döneminde (1934-1983) üretilen veya yeni
                   anlam yüklenen Türkçe sözcükler"

Etiket madde başına değil tanığa konduğu için iki düzey ayrılır:

  sözcük : maddenin en eski tanığı o dönemden; sözcüğün kendisi bu
           dönemde üretilmiş (belediye 1858, beynelmilel 1892; kurul 1935)
  anlam  : sözcüğün daha eski tanıkları var, bu dönemde ona yeni bir anlam
           yüklenmiş (asır 1310 "çağ" -> 1876 "yüzyıl"; göze "pınar" ->
           1935 "hücre")

Tanıklar tarih sırasıyla dizili (iki etiketin 933 maddesinin hepsinde
denetlendi), bu yüzden "en eski" = ilk kayıt. Hiçbir madde iki etiketi
birden taşımıyor.

Madde içinde verilen türevler (phrase_histories: ekser -> ekseriyet) de
aynı etiketleri taşıyabilir. Türevin Nişanyan'da kendi maddesi yoksa işaret,
haritada o türevin noktasına bağlanır.

Not metnindeki ("note_text") geçişler kullanılmaz: çoğu sözcüğün kendi
dönemini değil, karşılığı olduğu başka bir sözcüğü anlatır (bakan:
"Yeni Osmanlıca nāẓır sözcüğünün çevirisidir").
"""

from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from pathlib import Path

from .karsilastirma import family, harmonize, keys_of
from .nisanyan import _first_bold, map_language

# Kod -> Nişanyan'daki etiket. Sıra şablondaki dönem sırasıdır.
PERIODS: dict[str, str] = {"YO": "Yeni Osmanlıca", "YT": "Yeni Türkçe"}
PERIOD_OF = {label: code for code, label in PERIODS.items()}
SOZCUK, ANLAM = 2, 1          # şablondaki bit maskesiyle aynı değerler
LEVEL_NAME = {SOZCUK: "sözcük", ANLAM: "anlam"}


def _period(hs: list[dict]) -> str | None:
    for h in hs:
        if h.get("language") in PERIOD_OF:
            return PERIOD_OF[h["language"]]
    return None


def _sense(hs: list[dict], label: str) -> str:
    """Dönem tanıklarından ilk boş olmayan anlam ("... yüzyıl" -> "yüzyıl")."""
    for h in hs:
        if h.get("language") == label:
            d = re.sub(r"\s+", " ", (h.get("definition") or "")).strip()
            d = re.sub(r"^(?:\.\.\.|…)\s*", "", d)
            if d:
                return d
    return ""


def _record(word: str, hs: list[dict], period: str, origin: str | None,
            gloss: str, via: str | None) -> dict:
    label = PERIODS[period]
    first_tagged = next(h for h in hs if h.get("language") == label)
    return {
        "word": word,
        "period": period,
        "origin": origin,
        "level": SOZCUK if hs[0].get("language") == label else ANLAM,
        "date": first_tagged.get("date") or "",
        "first": hs[0].get("date") or "",
        "sense": _sense(hs, label),
        # Eşsesli ayıklaması için Nişanyan'ın bu sözcüğe verdiği anlamlar
        "defs": " ".join([gloss] + [h.get("definition") or "" for h in hs]),
        "via": via,
    }


def load(nisanyan_json: Path) -> list[dict]:
    """Dönem etiketli maddeler ve türevler (her kaydın `period` alanı var).

    Bir türevin Nişanyan'da kendi maddesi varsa o maddenin tanıkları esas
    alınır, türev kaydı atlanır.
    """
    from .nisanyan import extract_gloss

    data = json.loads(Path(nisanyan_json).read_text(encoding="utf-8"))
    heads: set[str] = set()
    for e in data["entries"]:
        heads.update(keys_of((e.get("name") or "").strip()))

    out: list[dict] = []
    for e in data["entries"]:
        name = (e.get("name") or "").strip()
        if not name:
            continue
        hs = e.get("main_histories") or []
        if (p := _period(hs)):
            out.append(_record(name, hs, p, map_language(_first_bold(e)),
                               extract_gloss(e), None))

        groups: dict[str, list[dict]] = defaultdict(list)
        for h in e.get("phrase_histories") or []:
            if h.get("phrase_name"):
                groups[h["phrase_name"].strip()].append(h)
        for phrase, phs in groups.items():
            p = _period(phs)
            if p is None or any(k in heads for k in keys_of(phrase)):
                continue
            out.append(_record(phrase, phs, p, None, "", name))
    return out


def _stems(text: str) -> set[str]:
    text = text.replace("I", "ı").replace("İ", "i").lower()
    return {w[:4] for w in re.findall(r"\w{4,}", text)}


# Türkçede yapılmış sözcük: Arapça/Farsça öğelerden Türkçede kurulmuş bir
# terim de olabilir (Tietze emrivaki, duhuliye "Tk.", Nişanyan Ar.).
_TK_FORMATION = {"Tk.", "TTk.", "YTk."}
_TURKIC = family("ETk.")


def _compatible(p: dict, rec: dict) -> bool:
    """Nokta ile Nişanyan kaydı aynı sözcük olabilir mi?

    karsilastirma._pick, Nişanyan'da bir yazılışın tek bir aileden kökeni
    varsa onu o yazılıştaki bütün noktalara bağlar. Dönem işareti için bu
    yetmez. Noktanın kendi kökeni Nişanyan'ınkiyle başka aileden olduğunda
    nokta başka bir sözcük sayılır, eğer:
      - noktanın kökeni Eski/Orta Türkçe gibi tarihî bir Türk dili evresiyse
        (Tietze temin 'demin' ETk. ↔ Nişanyan temin Ar.; hars/pars 'yaban
        kedisi' ↔ hars 'tarım, kültür'); Türkçede yapılmış sözcükler (Tk.)
        bu kapsamda değil;
      - madde başı özel adsa ve Nişanyan'ınki değilse (Tietze Leyli/Leyla
        'kız ismi' Fa. ↔ Nişanyan leyli 'geceye ait' Ar.). Aynı aileden
        büyük harfli kurum adları aynı sözcüktür (Darülfünun, Hariciye).
    """
    own = p.get("origin")
    if not rec["origin"] or family(own) == family(rec["origin"]):
        return True
    if family(own) == _TURKIC and own not in _TK_FORMATION:
        return False
    if p["word"][:1].isupper() != rec["word"][:1].isupper():
        return False
    return True


def _narrow(cands: list[int], rec: dict, points: list[dict]) -> list[int]:
    """Aynı yazılışlı birden çok nokta (Tietze'nin eşsesli maddeleri:
    fırka 'tümen' / fırka 'toka') arasından Nişanyan maddesine uyanları seçer.

    Önce noktanın kendi kökeni Nişanyan'ınkiyle aynı aileden mi; sonra
    noktanın anlamı Nişanyan tanıklarının anlamlarıyla bir sözcük kökü
    (ilk dört harf) paylaşıyor mu. Ayıklama hiç aday bırakmazsa adaylar
    olduğu gibi kalır.
    """
    if len(cands) > 1 and rec["origin"]:
        fam = family(rec["origin"])
        same = [i for i in cands if family(points[i]["origin"]) == fam]
        if same:
            cands = same
    if len(cands) > 1:
        want = _stems(rec["defs"] + " " + rec["sense"])
        hit = [i for i in cands if _stems(points[i].get("gloss") or "") & want]
        if hit:
            cands = hit
    return cands


def mark(points: list[dict], records: list[dict]) -> dict[tuple[int, str], dict]:
    """(nokta sırası, dönem) -> kayıt. Bir nokta iki dönemden de işaret
    alabilir.

    Madde başı kaydı, yalnız Nişanyan kökeni o noktada da aynı olan
    noktalara bağlanır (noktanın Nişanyan kökeni karsilastirma.build_points
    eşsesli kuralıyla seçilmiştir; farklıysa nokta başka bir sözcüktür).
    Türev kayıtlarında ve Nişanyan'ın kökenini belirsiz bıraktığı ya da
    yazmadığı maddelerde (kuşku, üçgen) köken yoktur; yazılış yeterli sayılır.
    """
    by_key: dict[str, list[int]] = defaultdict(list)
    for i, p in enumerate(points):
        for k in keys_of(p["word"]):
            by_key[k].append(i)

    # Aynı noktaya aynı dönemden iki kayıt düşerse sözcük düzeyi anlam
    # düzeyinden, madde başı kaydı türev kaydından önce gelir.
    def prio(r: dict) -> tuple[int, bool]:
        return r["level"], r["via"] is None

    marks: dict[tuple[int, str], dict] = {}
    for rec in records:
        cands = list(dict.fromkeys(i for k in keys_of(rec["word"])
                                   for i in by_key.get(k, [])))
        if rec["origin"]:
            want = harmonize(rec["origin"])
            cands = [i for i in cands
                     if (o := (points[i].get("origins") or {}).get("N"))
                     and harmonize(o) == want]
        cands = [i for i in cands if _compatible(points[i], rec)]
        for i in _narrow(cands, rec, points):
            key = (i, rec["period"])
            if key not in marks or prio(rec) > prio(marks[key]):
                marks[key] = rec
    return marks


EXCEPTIONS = Path(__file__).with_name("donem_istisnalar.json")


def apply_exceptions(marks: dict[tuple[int, str], dict], points: list[dict],
                     path: Path = EXCEPTIONS) -> tuple[dict, list[dict], list[dict]]:
    """Elle denetlenmiş eşsesli istisnalarını (donem_istisnalar.json) çıkarır.

    Kurallar ayırt edemiyor: Tietze giz 'yan yelken ipi' (İt.) ile Yeni Türkçe
    giz 'sır' aynı yazılışlı, ikisi de Nişanyan'ın tek giz maddesine
    bağlanıyor. Döndürür: (kalan işaretler, çıkarılanlar, hiçbir noktaya
    uymayan istisnalar). Uymayan istisna, verinin değiştiğini gösterir.
    """
    if not path.exists():
        return marks, [], []
    rules = json.loads(path.read_text(encoding="utf-8"))["istisnalar"]
    used = [False] * len(rules)
    kept, dropped = {}, []
    for (i, p), r in marks.items():
        q = points[i]
        hit = next((n for n, x in enumerate(rules)
                    if x["donem"] == p and x["nokta"] == q["word"]
                    and (q.get("gloss") or "").startswith(x.get("anlam", ""))), None)
        if hit is None:
            kept[(i, p)] = r
        else:
            used[hit] = True
            dropped.append(rules[hit])
    return kept, dropped, [x for x, u in zip(rules, used) if not u]


def payload(marks: dict[tuple[int, str], dict]) -> dict:
    """Şablona gömülen biçim.

    periods: [{key, name}] (şablondaki sıra)
    marks:   [nokta, dönem sırası, düzey, dönem tanığının tarihi, anlam,
              türev ise Nişanyan maddesi]
    """
    order = list(PERIODS)
    return {
        "periods": [{"key": k, "name": PERIODS[k]} for k in order],
        "marks": [[i, order.index(p), r["level"], r["date"], r["sense"], r["via"] or ""]
                  for (i, p), r in sorted(marks.items(),
                                          key=lambda kv: (kv[0][0], order.index(kv[0][1])))],
    }


def write_csv(records: list[dict], marks: dict[tuple[int, str], dict],
              points: list[dict], path: Path) -> Path:
    on_map: dict[int, list[str]] = defaultdict(list)
    for (i, _), r in marks.items():
        on_map[id(r)].append(points[i]["word"])
    path.parent.mkdir(parents=True, exist_ok=True)
    order = list(PERIODS)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["sozcuk", "donem", "duzey", "donem_tanigi", "ilk_tanik",
                    "donem_anlami", "nisanyan_kokeni", "nisanyan_maddesi",
                    "haritadaki_nokta"])
        for r in sorted(records, key=lambda r: (order.index(r["period"]),
                                                r["word"].lower(), r["via"] or "")):
            w.writerow([r["word"], PERIODS[r["period"]], LEVEL_NAME[r["level"]],
                        r["date"], r["first"], r["sense"], r["origin"] or "",
                        r["via"] or r["word"], " | ".join(on_map.get(id(r), []))])
    return path


def summary(marks: dict[tuple[int, str], dict]) -> dict[str, tuple[int, int]]:
    """Dönem -> (sözcük düzeyinde nokta, anlam düzeyinde nokta)."""
    out = {p: [0, 0] for p in PERIODS}
    for (_, p), r in marks.items():
        out[p][0 if r["level"] == SOZCUK else 1] += 1
    return {p: tuple(v) for p, v in out.items()}
