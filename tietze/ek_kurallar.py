"""
Eren, Gülensoy ve Eyuboğlu sözlükleri için kural tabanlı ayrıştırma.

`origin` alanının anlamı Tietze'dekiyle aynı: sözcüğün Türkçeye
DOĞRUDAN geçtiği dil, Tietze'nin kısaltma dizgesiyle (Ar., Fa., Yun. ...).

Yerli sözcükler
---------------
Tietze Türkçe içi türetmeleri (`< kızıl + -cık`) köken saymıyor, boş
bırakıyordu. Bu üç sözlük ise asıl olarak Türkçe sözcüklerin kökenini
inceliyor (Gülensoy'un başlığı bile "Türkçe Sözcüklerin Köken Bilgisi");
"bu sözcük Türkçedir" onların temel etimolojik hükmü. Bunu atmak
Gülensoy'un neredeyse tamamını veri setinin dışında bırakırdı. Bu yüzden:

    yazar sözcüğü Türkçe sayıyorsa       -> "Tk."
    yazar daha eski bir Türk dili
    evresini KAYNAK olarak gösteriyorsa  -> "ETk." / "OTk." / "Osm." ...
    yazar kökeni bilinmiyor diyorsa      -> "??"
    yalnız gönderme ("bk. X")            -> köken yok

Kısaltmaların ANLAMI sözlükten sözlüğe değişiyor; tablolar her kitabın
kendi listesinden alındı. Tuzaklar:
    Tietze    Rum. = Rumence      Rom. = Roma dili (Çingenece)
    Gülensoy  Rum./R. = Rumca      Rom. = Romence
    Eren      R = Rumca (Yunanca)  Gr = Grekçe (Klasik Yunanca)
    Eyuboğlu  rum. = Rumca         gr. = Grekçe     rom. = Romence
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import languages


# Tietze tablosunda bulunmayan, yeni sözlüklerin kullandığı diller.
EXTRA_LANGUAGES: dict[str, str] = {
    "Süm.": "Sümerce",
    "Hit.": "Hititçe",
    "Akad.": "Akadca",
    "Av.": "Avestaca (Zend)",
    "EAnad.": "Eski Anadolu dilleri",
    "Toh.": "Toharca",
    "Tib.": "Tibetçe",
    "Mançu.": "Mançuca",
    "Kor.": "Korece",
    "Tac.": "Tacikçe",
    "Harz.": "Harezmce",
    "EMıs.": "Eski Mısırca",
}
for _k, _v in EXTRA_LANGUAGES.items():
    languages.LANGUAGES.setdefault(_k, _v)
VALID = set(languages.LANGUAGES) | {"??"}


def _table(pairs: str) -> dict[str, str]:
    """'ar=Ar. far=Fa. ...' biçimindeki tabloyu sözlüğe çevirir."""
    out = {}
    for item in pairs.split():
        k, v = item.split("=")
        out[k.lower()] = v
    return out


# --------------------------------------------------------------------- Eren
# Eren kısaltmaları noktasız yazıyor: "< Far gil", "< R κυπρίνι", "< İtal".
EREN_LANG = _table("""
ar=Ar. arap=Ar. far=Fa. efar=EFa. ofar=OFa. yfar=Fa. pehl=Pehl. sogd=Sogd.
soğd=Sogd. kürt=Kürt. oset=Oset. tac=Tac.
r=Yun. rum=Yun. gr=EYun. ogr=BizYun. ygr=Yun.
ital=İt. it=İt. ven=Ven. fr=Fr. lat=Lat. ylat=YLat. isp=İsp. port=Port. rom=Rum.
alm=Alm. ing=İng. hol=Flem.
erm=Erm. eerm=EErm. gürc=Gürc. laz=Laz. çerk=Çerkes. abh=Abh.
sl=Sl. slav=Sl. bulg=Bulg. rus=Rus. ukr=Ukr. leh=Leh. sırp=Sırp-Hırv. srp=Sırp-Hırv.
hırv=Sırp-Hırv. mak=Slavo-Mak.
mac=Mac. macar=Mac. arn=Arn. çing=Rom. big=Bulg. blg=Bulg.
moğ=Mo. mo=Mo. kalm=Kalm. mançu=Mançu.
çin=Çin. tib=Tib. kor=Kor. jap=Jap. skr=Sansk. sanskr=Sansk. hint=Hind. toh=Toh.
ibr=İbr. süry=Süry. aram=Aram. akad=Akad. fin=Fin.
""")

# Eren'in karşılaştırmada kullandığı Türk dili kısaltmaları: bunların
# listelenmesi ("~ Tkm kızıl - Nog kızıl") sözcüğün Türkçe olduğunu söyler.
EREN_TURKIC = {
    "tkm", "az", "nog", "kklp", "kkip", "kzk", "krg", "kırg", "özb", "şor", "alt",
    "tel", "yak", "çuv", "uyg", "yuyg", "tatk", "tatu", "bşk", "blk", "krç",
    "kmk", "kum", "hak", "tuv", "gag", "kar", "sag", "koy", "kaça", "leb",
    "kuu", "bar", "tob", "tara", "sal", "sarı", "kıp", "kıg", "çağ",
}

# Bir Türk dilinden alıntı ("katık < Tkm gatık")
TURKIC_LANG = _table("""
tkm=Türkm. az=Az. kzk=Kaz. kaz=Kaz. krg=Kırg. kırg=Kırg. nog=Nog. özb=Özb.
tat=Tat. tatk=KazTat. kırtat=KırTat. yak=Yak. çuv=Çuv. alt=Alt. bşk=Başk.
başk=Başk. kum=Kum. kmk=Kumuk. krç=Karaç. hak=Hakas. tuv=Tuv. gag=Gag.
kar=Kar. yuyg=YUyg. trkm=Türkm. ker=Türkm. ttk=Tk.
""")

# Daha eski Türk dili evreleri kaynak olarak gösterilirse
TURKIC_STAGE = _table("""
etü=ETk. et=ETk. etk=ETk. eski=ETk. kt=ETk. orh=ETk. euyg=Uyg. uyg=Uyg.
otü=OTk. ot=OTk. otk=OTk. eat=EOsm. eatü=EOsm. osm=Osm. os=Osm. çağ=Çağ.
kıp=Kıp. tü=Tk. tk=Tk. tr=Tk. tt=Tk. gt=Tk. at=Tk.
""")


# ---------------------------------------------------------------- Gülensoy
# "Diller, Ağızlar, Aytışlar" listesi (PDF s. 35–37)
GUL_LANG = _table("""
ar=Ar. fars=Fa. far=Fa. fa=Fa. efars=EFa. ofars=OFa. yfars=Fa. pehl=Pehl.
soğd=Sogd. kürt=Kürt. oset=Oset. tac=Tac. ave=Av. av=Av. hint=Hind.
rum=Yun. r=Yun. yun=Yun. lat=Lat. it=İt. isp=İsp. fr=Fr. rom=Rum.
alm=Alm. ing=İng. erm=Erm. gür=Gürc. lez=Çerkes. laz=Laz.
slav=Sl. gslav=Sl. blg=Bulg. rus=Rus. srp=Sırp-Hırv. mak=Slavo-Mak.
mac=Mac. arn=Arn. fin=Fin. mord=Fin. moğ=Mo. mo=Mo. halh=Mo. kalm=Kalm.
mançu=Mançu. çin=Çin. tib=Tib. kor=Kor. jap=Jap. j=Jap. sankr=Sansk. snkr=Sansk.
tohA=Toh. tohB=Toh. toh=Toh. tung=Mançu.
""")


# ---------------------------------------------------------------- Eyuboğlu
# Kitapta dil kısaltmaları listesi yok (Kısaltmalar yalnız kaynak eserler);
# tablo madde başlarından sonra gelen kısaltmaların sıklığından kuruldu.
# OCR varyantları ('ir.' 'nr.' 'iti.') aynı satırda.
EYU_LANG = _table("""
tr=Tk. ir=Tk. 1r=Tk. tw=Tk. türk=Tk. ttr=Tk.
es.tr=ETk. estr=ETk. es.ir=ETk. cs.tr=ETk. oes.tr=ETk. es=ETk.
os.tr=Osm. os=Osm.
ar=Ar. nr=Ar. or=Ar. arap=Ar.
fars=Fa. far=Fa. favs=Fa. fnrs=Fa. es.fars=EFa. peh=Pehl. pehl=Pehl. zend=Av.
soğ=Sogd. kürt=Kürt. har=Harz.
gr=EYun. egr=EYun. er=EYun. rum=Yun. yun=Yun.
fr=Fr. itl=İt. iti=İt. ill=İt. ital=İt. tl=İt. lat=Lat. jat=Lat. isp=İsp. sp=İsp.
port=Port. rom=Rum.
alm=Alm. ing=İng. ger=Cerm. frank=Cerm. hol=Flem.
moğ=Mo. çin=Çin. sanskr=Sansk. sansk=Sansk. hint=Hind.
erm=Erm. çerk=Çerkes. gürc=Gürc.
isl=Sl. sl=Sl. slav=Sl. rus=Rus. bulg=Bulg. sırp=Sırp-Hırv.
mac=Mac. arn=Arn.
ibr=İbr. süry=Süry. aram=Aram. akad=Akad. süm=Süm. hit=Hit.
kop=EMıs. kopt=EMıs. es.an=EAnad. sür=Süry. ces.tr=ETk. ös.tr=ETk.
""")

# Türk dili evreleri: zincirin sonunda görünürlerse "Türkçeye geçiş"
# anlamına gelir, yabancı bir aracı dil değildir.
_TURKIC_CODES = {"Tk.", "ETk.", "OTk.", "Osm.", "EOsm.", "Çağ.", "Uyg.", "Kıp."}


@dataclass
class Parsed:
    word: str | None
    origin: str | None
    confident: bool
    reason: str
    gloss: str
    etymology: str      # dil modeline gidecek kısaltılmış metin


# ----------------------------------------------------------- ortak yardımcı
_QUOTE_OPEN = "'‘“\"„"
_QUOTE_ANY = "'‘’“”\"„?*"


def first_gloss(text: str, start: int = 0) -> str:
    """İlk tırnak içi anlam. OCR kapanış tırnağını '?' ya da '*' okuyabiliyor."""
    m = re.search(rf"[{_QUOTE_OPEN}*]([^{_QUOTE_ANY}<]{{2,220}})[{_QUOTE_ANY}]",
                  text[start:])
    if not m:
        return ""
    g = re.sub(r"\s+", " ", m.group(1)).strip(" ;:,.")
    return g


def _outside_parens(text: str, ch: str) -> int:
    """`ch`nin parantez DIŞINDAKİ ilk konumu; yoksa -1."""
    depth = 0
    for i, c in enumerate(text):
        if c in "([":
            depth += 1
        elif c in ")]" and depth:
            depth -= 1
        elif c == ch and depth == 0:
            return i
    return -1


def tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


_UNKNOWN = re.compile(
    r"kök(?:en)?(?:ini|ünü)\s+bilmiyoruz|kök(?:en)?i\s+(?:bilinmiyor|bilinmemektedir|"
    r"karanlık|belirsiz|açık\s+değil|belli\s+değil)|kökeni\s+aydınlatılamamış",
    re.IGNORECASE,
)


# --------------------------------------------------------------------- Eren
_EREN_WORD = re.compile(
    r"^[*\W]*([a-zçğıöşüâîûA-ZÇĞİÖŞÜ][^\s'‘“\"*?(<>~]*"
    r"(?:\s*[—–]\s*[a-zçğıöşüâîû][^\s'‘“\"*?(<]*){0,3})"
)
_EREN_LABELS = re.compile(
    r"\s+(?:I{1,3}|[1l]{1,3}|\d)\b|\s+(?:yer|argo|esk|hlk|ağz|kaba|den|tıp)\.",
)


def eren_word(text: str) -> str | None:
    m = _EREN_WORD.match(text)
    if not m:
        return None
    w = m.group(1).strip(" ,;:.")
    # "kirmen (> kirman)", "arkıt — argıt": ilk biçim madde başıdır
    w = re.split(r"\s*[—–]\s*", w)[0]
    w = re.sub(r"\d+$", "", w).strip(" ,;:.")
    if not w or len(w) > 40 or not re.search(r"[a-zçğıöşüâîû]", w):
        return None
    return w


_LANG_TOKEN = re.compile(r"\s*([A-ZÇĞİÖŞÜ*a-zçğıöşü][A-Za-zÇĞİÖŞÜçğıöşüâîû]{0,7})\.?")
_ARROWS = "<«"


def arrow_tail(text: str, lines: list[str] | None,
               head_lines: int = 3, max_lines: int = 16) -> str | None:
    """Köken okundan (<) sonraki metin.

    Ok, maddenin köken satırında ve satır BAŞINDA durur; ilk birkaç
    satırda (anlamın hemen ardından) satır içinde de olabilir. Tartışma
    paragraflarındaki oklar ("Farsçaya da geçmiştir (> ...)", "... < Far")
    maddenin kökenini değil, karşılaştırılan bir biçimin kökenini verir.
    """
    if not lines:
        for ch in _ARROWS:
            pos = _outside_parens(text, ch)
            if pos >= 0:
                return text[pos + 1:].lstrip()
        return None
    for i, line in enumerate(lines[:max_lines]):
        t = line.strip().lstrip("|!'`.,: ")
        if t[:1] in _ARROWS:
            rest = " ".join([t[1:]] + [l.strip() for l in lines[i + 1:i + 4]])
            return rest.lstrip()
        if i < head_lines:
            for ch in _ARROWS:
                pos = _outside_parens(t, ch)
                # Madde başı satırındaki "fildekoz < fildekos", "bohça < boğça":
                # eski biçim gösterir, köken değil. Anlam tırnağından önce,
                # küçük harfli bir biçimle devam eden oku atla.
                while i == 0 and 0 < pos < 30 and re.match(r"\s*[a-zçğıöşüâîû]", t[pos + 1:]):
                    nxt = _outside_parens(t[pos + 1:], ch)
                    pos = pos + 1 + nxt if nxt >= 0 else -1
                if pos > 0:
                    rest = " ".join([t[pos + 1:]] + [l.strip() for l in lines[i + 1:i + 4]])
                    return rest.lstrip()
    return None


def eren_parse(text: str, lines: list[str] | None = None) -> Parsed:
    word = eren_word(text)
    gloss = first_gloss(text)
    ety = text[:700]

    tail = arrow_tail(text, lines)
    if tail is not None:
        tok_m = _LANG_TOKEN.match(tail)
        tok = tok_m.group(1) if tok_m else ""
        key = tr_lower(tok)
        # "<Rkixho" : R + Yunan harflerinin OCR çöpü
        if key not in EREN_LANG and key[:1] == "r" and tok[:1] == "R" \
                and len(tok) > 1 and tok[1:2].islower():
            key = "r"
        if key not in EREN_LANG and tok[:1].isupper():
            # Yapışık OCR: "<Farlor'a dish" -> Far + lor
            for pre in ("efar", "ofar", "far", "ital", "erm", "ar", "fr", "lat",
                        "bulg", "rus", "moğ", "kürt", "ven"):
                if key.startswith(pre) and len(key) > len(pre) + 1:
                    key = pre
                    break
        if key in EREN_LANG:
            return Parsed(word, EREN_LANG[key], True, f"arrow:{tok}", gloss, ety)
        full = languages.FULL_NAMES.get(key)
        if full:
            return Parsed(word, full, True, f"arrow-full:{tok}", gloss, ety)
        if key in TURKIC_LANG and tok[:1].isupper():
            return Parsed(word, TURKIC_LANG[key], True, f"arrow-turkic:{tok}",
                          gloss, ety)
        if key in TURKIC_STAGE and tok[:1].isupper():
            return Parsed(word, TURKIC_STAGE[key], True, f"arrow-turkic:{tok}",
                          gloss, ety)
        # "< kızıl + -cık eki", "< *kıd-" : Türkçe içi türetme
        if tok[:1].islower() or tok.startswith("*"):
            if re.match(r"^[*]?[a-zçğıöşüâîû()-]+\s*[+#*]", tail) or \
                    re.search(r"\beki\b|ekiyle|\+", tail[:60]):
                return Parsed(word, "Tk.", True, "derivation", gloss, ety)
            return Parsed(word, "Tk.", False, f"lowercase:{tok}", gloss, ety)
        return Parsed(word, None, False, f"arrow-unknown:{tok}", gloss, ety)

    head = text[:500]
    if _UNKNOWN.search(head):
        # Yalnız kesin dil anılmıyorsa: "boc'un kökenini bilmiyoruz" gibi
        # kısmi hükümler modele kalsın.
        if not re.search(r"\b(?:Arapça|Farsça|Rumca|Ermenice|Moğolca|alınmış)", head):
            return Parsed(word, "??", True, "unknown", gloss, ety)
        return Parsed(word, None, False, "unknown-partial", gloss, ety)

    # Düzyazı köken cümlesi: "Arapçadan alındığı anlaşılıyor", "Rumca
    # yoluyla İtalyancadan geçmiştir" (aracı dil doğrudan kaynaktır).
    prose = _eren_prose(text[:420])
    if prose:
        return Parsed(word, prose, True, "prose", gloss, ety)

    # Türk dillerinden karşılaştırma listesi -> yerli sözcük
    toks = re.findall(r"(?:^|[\s—–\-~>»'.])([A-ZÇĞİÖŞÜ][a-zA-ZçğıöşüÇĞİÖŞÜ]{1,4})\s+[a-zçğıöşüâäöüıŋə]",
                      head)
    turkic = [t for t in toks if t.lower() in EREN_TURKIC]
    if len(turkic) >= 2 and not re.search(
            r"alınm|alındığ|geçtiği\s+anlaşıl|geçmiş(?:tir)?\b.*(?:dil|ca|ce)den", head):
        return Parsed(word, "Tk.", True, "cognates", gloss, ety)
    return Parsed(word, None, False, "no-arrow", gloss, ety)


# Eren'in düzyazıda andığı diller (ayrılma ekiyle: "Arapçadan")
_PROSE_LANG = {
    "arapça": "Ar.", "farsça": "Fa.", "rumca": "Yun.", "yunanca": "Yun.",
    "italyanca": "İt.", "venedikçe": "İt.", "ermenice": "Erm.", "moğolca": "Mo.",
    "fransızca": "Fr.", "bulgarca": "Bulg.", "sırpça": "Sırp-Hırv.",
    "macarca": "Mac.", "almanca": "Alm.", "latince": "Lat.", "ingilizce": "İng.",
    "rusça": "Rus.", "kürtçe": "Kürt.", "gürcüce": "Gürc.", "lazca": "Laz.",
    "arnavutça": "Arn.", "rumence": "Rum.", "çince": "Çin.", "soğdca": "Sogd.",
    "tibetçe": "Tib.", "sanskritçe": "Sansk.", "ibranice": "İbr.",
    "süryanice": "Süry.", "çingenece": "Rom.", "ispanyolca": "İsp.",
    "slav dilleri": "Sl.", "balkan slav dilleri": "Sl.", "güney slav dilleri": "Sl.",
}
_PROSE_NAME = "|".join(sorted((re.escape(k) for k in _PROSE_LANG), key=len, reverse=True))
_PROSE = re.compile(
    rf"(?:\b({_PROSE_NAME})\s+(?:\([^)]*\)\s+)?yoluyla\s+)?"
    rf"\b({_PROSE_NAME})(?:n)?(?:dan|den|tan|ten)\s+(?:[^.;:]{{0,25}}?\s)?"
    r"(?:alın(?:dığı|mıştır|mış|dı)|geç(?:tiği|miştir|miş|ti))",
    re.IGNORECASE,
)


def _eren_prose(head: str) -> str | None:
    """İlk köken cümlesi. Sonrakiler zincirin eski halkalarını anlatıyor
    ("Balkan Slav dillerinden alınmıştır ... Slav dillerine İtalyancadan
    geçmiştir" -> Sl.). "Türkçeden Sırpçaya geçmiştir" gibi dışa vermeler
    eşleşmez: Türkçe dil listesinde yok."""
    m = _PROSE.search(tr_lower(head))
    if not m:
        return None
    via, src = m.group(1), m.group(2)
    return _PROSE_LANG[via.lower()] if via else _PROSE_LANG[src.lower()]


# ----------------------------------------------------------------- Gülensoy
# Gülensoy köken satırında üç işaret kullanıyor (satır başında):
#     < eş-tür-          türetme / kaynak biçim
#     = OT. eştür-       Orta Türkçedeki aynı sözcük
#     → yığ-[dır-]       Türkçe kökten türetme
# OCR "=" ve "→" işaretlerini çoğunlukla ">" okuyor. Satır başındaki ">"
# güvenle ok sayılabilir: dışa verilen alıntılar ("Tü. > Ar. ...") satıra
# "Tü." ile başlıyor.
_GUL_MARKS = ("<", "«", "=", ">", "→", "->", "—>", "=>", "»")

_GUL_WORD = re.compile(
    r"^[\W]*?([*+\-]?[a-zçğıöşüâîûA-ZÇĞİÖŞÜ(][^\s'‘“\"(<=,]*"
    r"(?:\s+(?!bk\b)[a-zçğıöşüâîû][^\s'‘“\"(<=,]*){0,2})"
)


def gul_word(text: str) -> str | None:
    m = _GUL_WORD.match(text)
    if not m:
        return None
    w = m.group(1).strip(" ,;:.")
    # Fiil işareti "-[" ve üst simge homonim numaraları ('¹' -> '!', '|', '?')
    w = re.sub(r"[\[\]|!?”’'`\d]+$", "", w).strip(" ,;:.")
    w = re.sub(r"\s+(?:I{1,3}|[1l]{1,3})$", "", w)
    if not w or len(w) > 40:
        return None
    return w


_GUL_STAGE_DASH = re.compile(
    r"^[—–\-]\s*(?=(?:ET|OT|ETü|OTü|EAT|Kt|Orh|Osm|Çağ|Uyg|DLT|KB)\b)")


def _gul_marker(text: str, lines: list[str] | None) -> tuple[str, str] | None:
    """İlk köken işareti ve ardındaki metin.

    İşaret ya bir satırın başında ya da anlam tırnağının hemen ardında
    durur. "— ET., OT. ilgerü" biçimindeki tire de işarettir (TT. biçimi
    eski evredeki biçimin devamı), ama yalnız ardından bir evre kısaltması
    geliyorsa; metin içindeki tireler sıradan noktalama olabilir.
    """
    src = [l.strip() for l in (lines if lines else [text])][:20]
    joined, starts = "", []
    for l in src:
        starts.append(len(joined))
        joined += l + " "

    def at(t: str) -> tuple[str, int] | None:
        for mk in _GUL_MARKS:
            if t.startswith(mk):
                return mk, len(mk)
        m = _GUL_STAGE_DASH.match(t)
        if m:
            return "—", m.end()
        return None

    cands = []
    for off, l in zip(starts, src):
        t = l.lstrip("|!'`.,: ")
        hit = at(t)
        if hit:
            p = off + (len(l) - len(t)) + hit[1]
            cands.append((off, hit[0], p))
    g = re.search(rf"[{_QUOTE_OPEN}*][^{_QUOTE_ANY}<]{{2,220}}[{_QUOTE_ANY}]", joined)
    if g:
        rest = joined[g.end():]
        t = re.sub(r"^[\s|!.,:]*(?:\((?:[^()]{0,30})\)\s*)?", "", rest)
        hit = at(t)
        if hit:
            p = g.end() + (len(rest) - len(t)) + hit[1]
            cands.append((g.end(), hit[0], p))
    if not cands:
        return None
    _, mk, p = min(cands)
    return mk, joined[p:p + 400].lstrip()


# OCR bozulmaları: "Mogğ.", "Sogd.", "OoT.", "Or.", "TTr.", "Tuü."
_GUL_OCR = {
    "mog": "moğ", "mogğ": "moğ", "moğğ": "moğ", "mogg": "moğ", "moq": "moğ",
    "sogd": "soğd", "soğ": "soğd", "oot": "ot", "ootr": "ot", "otr": "ot",
    "or": "ot", "o": "ot", "ttr": "tt", "tuü": "tü", "tu": "tü", "tüu": "tü",
    "dlt": "ot", "kb": "ot", "etü": "et", "eu": "et",
}


_FOREIGN_NAME = re.compile(
    r"\b(?:Arapça|Farsça|Moğolca|Ermenice|Rumca|Yunanca|Soğdca|Çince|Tibetçe|"
    r"Sanskritçe|Toharca|Latince|İtalyanca|Fransızca|Slavca|Rusça)",
)


def gul_parse(text: str, lines: list[str] | None = None) -> Parsed:
    word = gul_word(text)
    gloss = first_gloss(text)
    ety = text[:700]
    if word and (word[:1] in "+-(" or (word[:1] == "*" and re.search(r"\bek(?:i|leri)?\b", gloss))):
        # Ek maddesi ("+la", "-mAklA", "-(I)ntı"): sözcük değil
        return Parsed(word, None, True, "suffix", gloss, ety)

    # Gönderme maddesi: "niye, bk. neye", "kıraç, bk. kır"
    if re.match(r"^\S+(?:\s+\S+)?\s*,?\s*bk\.", text):
        return Parsed(word, None, True, "crossref", gloss, ety)

    hit = _gul_marker(text, lines)
    if hit is not None:
        mark, tail = hit
        tail = re.sub(r"^[\s.,:;<>(|?]+", "", tail)
        tail = re.sub(r"^\*\s+", "*", tail)
        # "<(1,2 için) *yal(a)-": anlam numarası açıklaması
        tail = re.sub(r"^\([^()]{0,20}\)\s*", "", tail)
        # Yıldızlı kök çözümlemesinde OCR çöpü: "*#şâk-la-", "10-pt(U)ş",
        # "Âüçtlü", "£ö:-r" -> Türkçe kökten türetme
        if re.match(r"^[*#£»Â/\d]+\s*[a-zçğıöşüâîû]", tail):
            return Parsed(word, "Tk.", True, f"derivation{mark}", gloss, ety)
        m = re.match(r"([*]?[A-Za-zÇĞİÖŞÜçğıöşüâîû]{1,8})(\.?)", tail)
        tok = m.group(1) if m else ""
        key = tr_lower(tok).lstrip("*")
        key = _GUL_OCR.get(key, key)
        dotted = bool(m and m.group(2))
        if tok[:1].isupper() and (dotted or key in GUL_LANG or key in TURKIC_STAGE):
            if key in GUL_LANG:
                return Parsed(word, GUL_LANG[key], True, f"mark{mark}:{tok}", gloss, ety)
            if key in TURKIC_STAGE:
                return Parsed(word, TURKIC_STAGE[key], True, f"stage{mark}:{tok}",
                              gloss, ety)
            if key in TURKIC_LANG:
                return Parsed(word, TURKIC_LANG[key], True, f"stage{mark}:{tok}",
                              gloss, ety)
            return Parsed(word, None, False, f"mark-unknown:{tok}", gloss, ety)
        # OCR evre kısaltmasını küçük harfle okumuş: "<or. akur" = "< OT. akur"
        if dotted and tok in ("or", "ot", "oT", "et", "eT") and key in TURKIC_STAGE:
            return Parsed(word, TURKIC_STAGE[key], True, f"stage{mark}:{tok}",
                          gloss, ety)
        # Küçük harfli ya da büyük harfle dizilmiş Türkçe biçim
        # ("< eş-tür-", "< ENE", "→ yığ-[dır-]", "< *kıd-"): Türkçe kökten
        if tok:
            return Parsed(word, "Tk.", True, f"derivation{mark}", gloss, ety)
        return Parsed(word, None, False, f"mark-empty{mark}", gloss, ety)

    if _UNKNOWN.search(text[:400]):
        return Parsed(word, "??", True, "unknown", gloss, ety)
    # İşaret yok: sözlük köken vermemiş. Ancak metinde yabancı bir dil
    # adı geçiyorsa (OCR işareti yutmuş olabilir) modele sor.
    if _FOREIGN_NAME.search(text[:500]):
        return Parsed(word, None, False, "no-mark+lang", gloss, ety)
    return Parsed(word, None, True, "no-mark", gloss, ety)


# ---------------------------------------------------------------- Eyuboğlu
_EYU_HEAD = re.compile(
    r"^[\W\d]*?([A-ZÇĞİÖŞÜÂÎÛ][A-ZÇĞİÖŞÜÂÎÛ'’\-]*(?:[ /][A-ZÇĞİÖŞÜÂÎÛ'’\-]{2,}){0,3})"
    r"(?:\s*\(([^)]{1,30})\))?\s*(?:[IVX1l|]{1,3}\.?)?"
    # Madde başını virgül bitirir; OCR bazen nokta okuyor ya da yutuyor
    # ("DÖRT. es.tr.", "EŞARP fr,"). Yutulduysa ardından dil kısaltması gelmeli.
    r"(?:\s*[,.;:]|(?=\s+[a-zçğıöşü]{1,6}[.,]\s))"
)


def eyu_word(text: str) -> str | None:
    m = _EYU_HEAD.match(text)
    if not m:
        return None
    w = m.group(1).strip(" -'’")
    w = w.split("/")[0].strip()
    w = re.sub(r"\s+[IVX]{1,4}$", "", w)      # homonim: "AR II", "TAVLA I"
    if len(w) < 2:
        return None
    return tr_lower(w)


_EYU_LANG_TOK = re.compile(
    # "es.tr.", "os. tr.", "es.an." gibi iki parçalılar yalnız bilinen
    # öneklerle: genel bir önek "fr. are, tr." dizisini tek kısaltma sanıyordu.
    r"(?<![A-Za-zçğıöşüÇĞİÖŞÜ])((?:(?:es|os|cs|ces|oes|ös)\.\s?)?[a-zçğıöşü]{1,6})[.,](?=\s|$)"
)
_ALTERNATIVE = re.compile(
    r"\bya\s+da\b|\bveya\b|\bbelki\b|\bsanırım\b|kanımızca|bize\s+kalırsa|"
    r"\bgeçti\b|\bgeçmiştir\b|\bgeçmedi\b|\bdeğil\b|\bdenemez\b|başkadır",
    re.IGNORECASE,
)


def _eyu_clause(rest: str) -> str:
    """Madde başından sonraki ilk köken cümlesi.

    Cümle sonu: '...' ya da '. ' + BÜYÜK harf; ama noktadan önceki sözcük
    bir dil kısaltmasıysa ("sanskr. Sramana", "gr. Iykeion") cümle
    bitmemiştir — etimon büyük harfle başlıyordur.
    """
    for m in re.finditer(r"\.\.\.|\.\s+['’‘\"`|,]*\s*(?=[A-ZÇĞİÖŞÜ])", rest):
        if m.group(0).startswith("..."):
            return rest[: m.start()]
        # Noktadan önceki son belirteç TAM bir dil kısaltması mı?
        # ("semâver. Fars." cümle sonudur; "-ver" 'er.' kısaltması değil.)
        prev = re.search(r"(?:^|[\s(,])((?:[a-zçğıöşüâîû]+\.\s?)?[a-zçğıöşüâîû]+)$",
                         rest[: m.start()])
        key = re.sub(r"\s", "", prev.group(1)).lower() if prev else ""
        if key in EYU_LANG:
            continue
        return rest[: m.start()]
    return rest[:300]


# Sık OCR karışmaları: Türkçe kısaltması 'tr.' -> '1r.', 'ir.', 'Ir.'
_EYU_OCR = [
    (re.compile(r"(?<![A-Za-zçğıöşü])[1Il|]r\."), "tr."),
    (re.compile(r"\bes\.\s?[1il]r\."), "es.tr."),
]


def _eyu_normalize(text: str) -> str:
    for rx, rep in _EYU_OCR:
        text = rx.sub(rep, text)
    return text


def _strip_parens(s: str) -> str:
    out, depth = [], 0
    for c in s:
        if c == "(":
            depth += 1
        elif c == ")" and depth:
            depth -= 1
        elif depth == 0:
            out.append(c)
    return "".join(out)


def eyu_parse(text: str) -> Parsed:
    text = _eyu_normalize(text)
    word = eyu_word(text)
    m = _EYU_HEAD.match(text)
    rest = text[m.end():].strip() if m else text
    clause = _eyu_clause(rest)
    parens = re.findall(r"\(([^()]{2,160})\)", clause)
    gloss = parens[-1].strip() if parens else ""
    ety = text[:650]

    if re.match(r"^bk\.", rest):
        return Parsed(word, None, True, "crossref", gloss, ety)

    flat = _strip_parens(clause)
    seq: list[tuple[str, int]] = []
    for tm in _EYU_LANG_TOK.finditer(" " + flat):
        key = re.sub(r"\s", "", tm.group(1)).lower()
        code = EYU_LANG.get(key)
        if code:
            seq.append((code, tm.start()))
    if not seq:
        return Parsed(word, None, False, "no-lang", gloss, ety)

    # Zincir: "lat. candela (...)dan ar. kandil" -> doğrudan veren Arapça.
    # İki dil arasında ayrılma eki (-dan/-den/-tan/-ten) varsa zincir;
    # virgül ya da "ile" varsa eşköken/bileşik, ilk dil kalır.
    donor = seq[0][0]
    chain = [seq[0][0]]
    for (prev, ppos), (cur, cpos) in zip(seq, seq[1:]):
        between = (" " + flat)[ppos:cpos]
        if re.search(r"(?:d|t)[ae]n\b|'(?:d|t)[ae]n|adından", between):
            chain.append(cur)
    foreign = [c for c in chain if c not in _TURKIC_CODES]
    if len(chain) > 1:
        donor = foreign[-1] if foreign else chain[-1]

    risky = _ALTERNATIVE.search(text[:500]) is not None
    distinct = {c for c, _ in seq}
    confident = not risky and (len(distinct) == 1 or len(chain) > 1)
    reason = "chain:" + ">".join(chain) if len(chain) > 1 else f"first:{seq[0][0]}"
    if risky:
        reason += "+hedge"
    return Parsed(word, donor, confident, reason, gloss, ety)


PARSERS = {"eren": eren_parse, "gulensoy": gul_parse, "eyuboglu": eyu_parse}


def parse(tag: str, text: str, lines: list[str] | None = None) -> Parsed:
    if tag == "eyuboglu":
        return eyu_parse(text)
    return PARSERS[tag](text, lines)


def looks_like_entry(tag: str, text: str) -> bool:
    """Önsöz nesri, kaynakça satırı, çerçeve formülü değil mi?"""
    t = text.strip()
    if len(t) < 6:
        return False
    if tag == "eyuboglu":
        # Önsöz/açıklama parçaları "XII. yy. dan bu yana..." gibi başlıyor
        if re.match(r"^[\W]*[IVXL]{1,5}\.\s*yy", t):
            return False
        return eyu_word(t) is not None
    if tag == "eren":
        # Bölütleme geometrik ve güvenilir; yalnız gönderme maddeleri
        # ("varsam bk. barsam.") ve kırıntılar elenir.
        if re.match(r"^\S+(?:\s+\S+)?\s+bk\.", t) and len(t) < 70:
            return False
        return eren_word(t) is not None and len(t) >= 12
    if tag == "gulensoy":
        return _gul_ok(t)
    return True


def _gul_ok(t: str) -> bool:
    """Gülensoy maddesi mi, yoksa NOT/tartışma paragrafından kırıntı mı?

    Madde: küçük harfli baş sözcük, ardından (etiket ve varyantlardan
    sonra) tırnak içinde anlam. Tartışma paragraflarının satır başları da
    sola dayalı olduğundan geometri tek başına yetmiyor.
    """
    w = gul_word(t)
    if not w:
        return False
    if re.match(r"^\S+(?:\s+\S+)?\s*,?\s*bk\.", t):
        return True
    m = re.search(rf"[{_QUOTE_OPEN}]", t)
    end = t.find(w[:3]) + len(w) if w[:3] in t else len(w)
    dist = m.start() - end if m else 999
    if w[:1].isupper():
        # Özel adlar ("Barlas", "Şumnu"): tek sözcük, hemen ardından anlam
        return bool(re.fullmatch(r"[A-ZÇĞİÖŞÜ][a-zçğıöşüâîû]{2,}", w)) and dist <= 3
    if dist <= 25:
        return True
    # Anlamı verilmemiş kısa türev maddesi: "dönele- < dön-e-le-"
    return bool(re.match(r"^[a-zçğıöşüâîû][^\s<>]*\s*[<>]\s*\S", t))

