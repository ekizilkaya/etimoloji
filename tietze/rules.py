"""
Madde metninden kural tabanlı (deterministik) madde başı ve köken çıkarımı.

Bu katman kolay vakaları ucuza çözer; kararsız kaldığı yerleri
`confident=False` ile işaretler ve dil modeline devreder.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import languages


# Madde başından önce gelen kayıt/tabaka etiketleri.
# ('AD.' = Anadolu diyalektleri, 'Osm.' = Osmanlıca, 'RD.' = Rumeli diyalektleri)
# Baştaki parantezli not her zaman bir kullanım/alan/ağız etiketidir:
# (Argo), (Halk ağzı), (Kıbrıs), (gemici dili), (Gelibolu diyal.) ...
# OCR '(' ile kelime arasına boşluk koyabiliyor ve ')' yerine '}' okuyabiliyor.
_LABEL = re.compile(
    r"""^\s*(?:
          \(\s*[^)}\]]{1,45}[)}\]]
        # Tarama etiketi çok farklı biçimlerde okuyabiliyor:
        #   "AD." "Ad." "AD," "AD:" "A D ." "A. D." "AD._hıc" "E Osm."
        | (?:A\s*\.?\s*[Dd]|E\s*O\s*sm|E\s*O|Osm|EOsm|AD|RD|EAT|O|o|Az|ADo)
          \s*[.,:_]+
        | [*]
      )[\s,_]+""",
    re.VERBOSE,
)

# Kaynakça maddeleri ("Abmet'yanov, R[ifkat] 1988 '...'", "Mes'üd (14. yy.) 1925 ...").
# Sözlük maddesinin aksine daha ilk satırda bir yayın yılı taşırlar ve
# köken oku içermezler.
_BIBLIOGRAPHY = re.compile(r"\b(?:1[4-9]\d{2}|20\d{2})\b")

# Anlam tırnağı: HER ZAMAN boşlukla ayrılmış olarak açılır.
# Bu ayrım şart, çünkü Arapça kökenli madde başlarındaki 'ayn' da kesme
# işaretiyle yazılıyor: ma'ada, ma'den, ma'dum, ma'azallah...
# Kelime içindeki kesmeyi tırnak sanmak bu maddeleri "ma" diye kesiyordu.
_GLOSS_QUOTE = r"(?:(?<=\s)|^)['’‘]"

# Madde başını bitiren işaretler.
_HEADWORD_STOP = re.compile(
    rf"""(?=
          {_GLOSS_QUOTE}               # 'anlam' tırnağı
        | <                            # köken oku
        | \bb\s?\.\s?m\s?\.            # "b.m." (bugünkü manada)
        | \bb\s?\.\s                   # "b. xxx" çapraz gönderme
        | \bkrş\.
        | \bDS\s\d
        | \bTS\s\d
        | \s[({{\[]                    # açıklama parantezi (OCR '(' -> '{{')
      )""",                            # not: f-string, süslü parantez çift
    re.VERBOSE,
)

# Madde başı sonundaki homonim numarası: I, II, III, IV ve OCR bozulmaları
# ('1', '11', '111', 'ı', 'il', 'iV', '!', '|' ...). Birden fazla olabilir:
# "ma 1 1 1" aslında "ma III".
_HOMONYM = re.compile(r"(?:[\s,]+(?:[IVXivx1lı!|]{1,4}|\d{1,2}))+\s*$")

# Baştaki tırnak/noktalama artıkları (OCR 'l', 'i' harflerini '!' okuyabiliyor).
_LEADING_JUNK = re.compile(r'^["“”\'’\-–—•·*!|¡.\s]+')

# Örnek cümle işaretleri (❊ / ✳ karakterinin OCR karşılıkları).
_CITATION = re.compile(r"\s(?:[x×✻*❊·]{1,2}|·[>ĚÞ*])\s+(?=[\"'“(A-ZÇĞİÖŞÜ])")


@dataclass
class RuleResult:
    word: str | None
    origin: str | None          # kanonik kısaltma, '??' ya da None (=köken yok)
    confident: bool
    reason: str
    etymology: str              # dil modeline gönderilecek kısaltılmış metin


def etymology_head(text: str, max_chars: int = 600) -> str:
    """Maddenin köken kısmını, örnek cümleleri atarak kısaltır.

    Kökenbilgisi her zaman ilk örnek cümleden önce gelir; bu kesme
    dil modeline giden token miktarını ~5 kat azaltıyor.
    """
    head = text
    m = _CITATION.search(head, 40)
    if m:
        head = head[: m.start()]
    return head[:max_chars].strip()


# Tarama madde başının ilk harfinden sonra boşluk bırakabiliyor:
# "a hlak" -> "ahlak", "a ktüel" -> "aktüel". Yalnız iki parçalı ve ikinci
# parçası küçük harfle başlayan durumlarda birleştiriyoruz; "anlı şanlı"
# gibi gerçek çift sözler bu kalıba uymuyor.
_SPLIT_INITIAL = re.compile(
    r"^([A-Za-zÇĞİÖŞÜçğıöşü])\s+([a-zçğıöşü][^\s]+)$"
)


def _rejoin_split_initial(word: str) -> str:
    m = _SPLIT_INITIAL.match(word)
    return m.group(1) + m.group(2) if m else word


# Varyant listesinin ortasına düşen kayıt etiketleri:
# "küliçe l/AD. külçe"  -> "küliçe/külçe"
# "metalik 11/(konuşma dili) metelik" -> "metalik/metelik"
_INNER_LABEL = re.compile(
    r"(?<=/)\s*(?:\(\s*[^)}\]]{1,45}[)}\]]|(?:AD|Osm|EOsm|EO|RD|EAT)\s*[.:])\s*"
)


# Varyant listesinin ortasındaki homonim numarası:
# "acab 11/aceb il" -> (sondaki 'il' zaten atılıyor) -> "acab 11/aceb" -> "acab/aceb"
_INNER_HOMONYM = re.compile(r"[\s,]+(?:[IVXivx1lı!|]{1,4}|\d{1,2})(?=\s*/)")


def _strip_inner_labels(word: str) -> str:
    word = _INNER_LABEL.sub("", word)
    word = _INNER_HOMONYM.sub("", word)
    return word.strip()


# "Fa.", "Fa.dan", "Ar.'dan", "Yun.daki" ... — kısaltma + Türkçe çekim eki.
_ABBREV_PREFIX = re.compile(r"^([A-ZÇĞİÖŞÜ][A-Za-zçğıöşü-]{0,10}\.)")


def _contains_language_token(word: str) -> bool:
    """Madde başında dil kısaltması geçiyor mu?

    Geçiyorsa bu bir sözlük maddesi değil, dilbilgisi ek notundan
    (kitaptaki ▫ kutuları) kopmuş bir parçadır:
    "bazlamaç Fa", "aded Fa.dan alınma kelimelerdeki -gah".
    """
    for token in word.split():
        if languages.normalize(token):
            return True
        m = _ABBREV_PREFIX.match(token)
        if m and languages.normalize(m.group(1)):
            return True
    return False


def extract_word(text: str) -> str | None:
    """Madde başını çıkarır (kayıt etiketi ve homonim numarası atılır)."""
    # Etiketler üst üste gelebiliyor: "AD. (Kıbrıs) bendo", "Osm. (halk ağzı) cüdam".
    body = text
    for _ in range(3):
        stripped = _LABEL.sub("", body, count=1)
        if stripped == body:
            break
        body = stripped
    body = _LEADING_JUNK.sub("", body)
    stop = _HEADWORD_STOP.search(body)
    word = body[: stop.start()] if stop else body[:60]
    word = word.strip().strip(",;:")
    word = _HOMONYM.sub("", word).strip()
    word = _strip_inner_labels(word)
    word = _rejoin_split_initial(word)
    # Madde başı en fazla birkaç kelimedir ("anlı şanlı", "yekun çek-").
    if not word or len(word) > 60 or len(word.split()) > 6:
        return None
    if not re.search(r"[A-Za-zÇĞİÖŞÜçğıöşü]", word):
        return None
    if _contains_language_token(word):
        return None
    return word


def extract_origin(text: str) -> tuple[str | None, bool, str]:
    """İlk '<' işaretinden sonraki dili bulur.

    Dönüş: (köken, kesin_mi, gerekçe)
      köken None  -> yabancı köken belirtilmemiş (Türkçe içi türetme vb.)
      köken '??'  -> yazar kökeni bilinmiyor demiş
    """
    pos = text.find("<")
    if pos < 0:
        return None, True, "no-arrow"

    tail = text[pos + 1 :].lstrip()
    if not tail:
        return None, True, "empty-after-arrow"

    if languages.detect_orta_turkce(tail):
        return "OTk.", True, "orta-turkce"

    first = tail.split()[0] if tail.split() else ""

    if languages.is_unknown_marker(first):
        return "??", True, "unknown-marker"

    canon = languages.normalize(first)
    if canon:
        return canon, True, "abbrev"

    folded = first.strip("(),;:[]").lower()
    if folded in languages.HEDGES:
        # 'belki İt. ...' olabilir de 'belki bir yer isminden' olabilir de.
        return None, False, f"hedge:{folded}"
    if folded in languages.NOT_A_LANGUAGE:
        return None, True, f"internal:{folded}"

    # Türkçe fiil kökü / isim ("gel-", "baş", "kes-") -> Türkçe içi türetme.
    if re.fullmatch(r"[a-zçğıöşü][a-zçğıöşü/]*-?", first.strip("(),;:")):
        return None, False, "lowercase-token"

    return None, False, f"unrecognized:{first[:20]}"


# Türkçede yapılmış türetme: kök + yabancı ek. Ekin dili kelimenin kökeni
# değildir; Tietze bu kelimeleri o dilden ALINMIŞ değil, o dilin ekiyle
# TÜRETİLMİŞ sayar ("< çevir- + İng. -man'dan alınan -men eki",
# "< ahmak ve Fa. zarf eki -ana", "< bayrak + Fa. -dar 'tutan'").
_HYBRID_LANG = r"(?:Fa|Ar|İng|Fr|İt|Yun|EYun|Erm|Sl|Lat|Alm|Rus|Mo|Kürt|Ven|İsp)"
_HYBRID_SUFFIX = re.compile(
    r"(?:\+|\bve\b|\bil\b|\bile\b)\s*(?:bazı\s+)?" + _HYBRID_LANG +
    r"\s*\.?\s*(?:'?(?:dan|den|tan|ten|ça|çe|ca|ce)\b)?[^<\[\]']{0,45}?"
    r"(?:\s-[a-zçğıöşüâîû]|\beki\b)"
)


def is_hybrid_derivation(etymology: str) -> bool:
    """İlk '<' sonrasındaki açıklama 'kök + yabancı ek' kalıbında mı?

    Yalnız kuralın '<' sonrasında küçük harfli bir kök gördüğü
    (reason='lowercase-token') kayıtlarda kullanılmalı.
    """
    return bool(_HYBRID_SUFFIX.search(_first_clause(etymology)))


def _first_clause(etymology: str, full: bool = False) -> str:
    """İlk '<' sonrası; full=False ise bir sonraki '<' ya da '['a kadar."""
    i = etymology.find("<")
    if i < 0:
        return ""
    text = etymology[i + 1:i + 220]
    return text if full else re.split(r"[<\[]", text, maxsplit=1)[0]


_HOMONYM_NO = r"(?:\d{1,3}|[IVX]{1,4}|ı|il|lll|111|l1|11)"
_GLOSS = r"(?:\s*'[^']{0,40}')?"
# "< aferin ve Fa. bad", "< sağ il + Ar. salim", "< akab 'topuk' + -gir",
# "< kara ve dul; İng. black widow ... calque", "< ihrac + -at"
_COMPOUND = re.compile(
    r"^\s*[a-zçğıöşüâîû][\wçğıöşüâîû'/-]*(?:\s+" + _HOMONYM_NO + r")?" + _GLOSS +
    r"\s*(?:\+|\bve\b)\s"
)
# "< esnaf 1.", "< dehşet I; Ar.dan ...", "< pion 1: ...", "< kapan il; ..."
_HOMONYM_REF = re.compile(
    r"^\s*[a-zçğıöşüâîû][\wçğıöşüâîû'/-]*\s+" + _HOMONYM_NO + r"\s*(?:[.;:,*]|veya\b|$)"
)
# Zincirde eski evre biçimi: "< ETk. içil- a.m.", ". ETk. sokul-",
# "Orta Tü. sağın", "[ < ETk. bütüş-]". Yalnız zincir halkası ya da cümle
# başı sayılır: "krş. ETk.", "yahut ETk.", "Fakat kelimeyi ETk." karşılaştırma
# ya da ikinci görüştür, köken değil.
_STAGE = re.compile(
    r"(?:^|<\s*|\[\s*|(?<![Kk]rş)(?<!\bb)[.;]\s+)"
    r"(ETk|ET|Orta\s+T[üu]\w*|Orta\s+TLi|EOsm)\.?\s+\*?[a-zçğıöşüâîûγ0]"
)
_STAGE_CODE = {"ETk": "ETk.", "ET": "ETk.", "EOsm": "EOsm."}

# Düzyazıyla anlatılan Türkçe türetme: "< parla- fiilinin causativum hali",
# "< ac kelimesinin instrumentalis hali", "< öt- fiilinden gerundium",
# "< geç- fiilinin -en partisipi", "< ay- fiilinin -ik ekiyle yapılan sıfatı",
# "< kirli, kuvvetlendirici ön takı"
_PROSE_DERIV = re.compile(
    r"(?:fiilinin|fiilinden|kelimesinin|isminin|sıfatının|kökünün)\s+[^<;]{0,70}?"
    r"\b(?:hali|halidir|şekli|gerundium|nomen|partisip\w*|participium|fiilsıfatı|backformation)\b"
    r"|\s-[\w()/{}]+\s+(?:[\w()]+\s+){0,6}?"
    r"(?:eki|ekiyle|ekinden|ekidir|ekleri|ekleriyle|genişlemesi|genişlemesiyle)\b"
    r"|kuvvetlendirici\s+ön\s+takı"
)
# Başka bir maddenin değişik biçimi: türetme değil, o maddeye gönderme
_NOT_DERIV = re.compile(r"varyant|kısalt|yanlış\s+okun|bozulmuş|tesiriyle|karışması")

TURKISH = "Tk."


def turkish_formation(etymology: str) -> tuple[str | None, str] | None:
    """Kuralın '<' sonrasında küçük harfli kök gördüğü kayıtlar için
    Tietze'nin yazım kalıbından kararı verir; karar yoksa None.

    Dönüş (köken, gerekçe):
      - zincirde eski evre biçimi -> (ETk./OTk./EOsm., 'stage')
      - kök + ek, 'X ve/+ Y' birleşiği ya da düzyazıyla anlatılan türetme
        ("fiilinin causativum hali") -> ('Tk.', 'formation')
      - başka maddeye gönderme ("< esnaf 1.") -> (None, 'homonym-ref')
    Ekin ya da birleşik öğesinin dili kelimenin kökeni değildir: kelime
    Türkçede yapılmıştır (çevirmen < çevir- + İng.den alınmış -men eki).
    """
    m = _STAGE.search(_first_clause(etymology, full=True))
    if m:
        tag = m.group(1)
        return _STAGE_CODE.get(tag, "OTk."), "stage"
    clause = _first_clause(etymology)
    if _HYBRID_SUFFIX.search(clause) or _COMPOUND.search(clause):
        return TURKISH, "formation"
    if _HOMONYM_REF.search(clause):
        return None, "homonym-ref"
    if _PROSE_DERIV.search(clause) and not _NOT_DERIV.search(clause):
        return TURKISH, "formation"
    return None


# Kuralın 'internal:<ilk sözcük>' dediği, Türkçede üretilmiş sözcük türleri:
# "< ses taklidi kelimelerden", "< ekspresif zarflardan", "< kafiyeli çift söz"
IMITATIVE = {"ses", "ekspresif", "kafiyeli", "onomatope", "tekrar"}


def parse(text: str) -> RuleResult:
    word = extract_word(text)
    origin, confident, reason = extract_origin(text)
    if word is None:
        confident = False
        reason = f"{reason}+no-word"
    return RuleResult(
        word=word,
        origin=origin,
        confident=confident,
        reason=reason,
        etymology=etymology_head(text),
    )


# Madde göstergesi, madde başından hemen sonra gelmeli.
_ENTRY_MARKER = re.compile(
    rf"{_GLOSS_QUOTE}|<|\bb\s?\.\s?m\s?\.|\bb\s?\.\s|\bDS\s\d|\bTS\s\d"
)


def clean_llm_word(word: str | None) -> str | None:
    """Dil modelinin döndürdüğü madde başını kurallarla aynı biçime sokar.

    Modeller kayıt etiketini ("Osm. bimaristan") ve homonim numarasını
    kelimeye dahil etme eğiliminde; aynı temizliği onlara da uyguluyoruz.
    """
    if not word:
        return None
    body = word
    for _ in range(3):
        stripped = _LABEL.sub("", body, count=1)
        if stripped == body:
            break
        body = stripped
    body = _LEADING_JUNK.sub("", body).strip().strip(",;:")
    body = _HOMONYM.sub("", body).strip()
    body = _rejoin_split_initial(body)
    if not body or _contains_language_token(body):
        return None
    return body


def looks_like_entry(text: str) -> bool:
    """Gerçek bir sözlük maddesi mi, yoksa önsöz nesri / ek notu / artık mı?

    Ayırt edici işaret: sözlük maddesinde madde başının hemen ardından
    anlam tırnağı, köken oku ya da çapraz gönderme gelir. Önsöz nesrinde
    bunlar yoktur — oradaki kesme işaretleri ("Tietze'nin") kelime
    içindedir, anlam tırnağı değildir.
    """
    t = text.strip()
    if len(t) < 8:
        return False
    # Ek notları '-lık', '-(ı)ştır-' gibi ek adıyla başlar.
    if re.match(r"^[▫□◊8oDEJ]?\s*-\S", t):
        return False
    # Örnek cümle / kaynak künyesi kırıntısı: madde başı yerine sayfa
    # numarası, cilt işareti ya da kapanan parantezle başlıyor.
    #   "855/145 1 v. 13a). x Şehzadeden ..."   "s. 124). üç buçuk günün ..."
    if re.match(r"^\s*(?:\d|s\s*\.\s*\d|[)\]}])", t):
        return False
    # Kaynakça künyesi: "von LeCoq, Albert", "İnalcık, Halil - Oğuz, Mevlûd"
    # Soyadı, Ad biçiminde başlar ve anlam tırnağı taşımaz.
    if re.match(r"^[A-ZÇĞİÖŞÜ][\wçğıöşü]+,\s+[A-ZÇĞİÖŞÜ]", t) and "<" not in t:
        return False
    if extract_word(t) is None:
        return False
    # Kaynakça: köken oku yok ve daha en baştan bir yayın yılı var.
    if "<" not in t and _BIBLIOGRAPHY.search(t[:55]):
        return False
    marker = _ENTRY_MARKER.search(t)
    # İşaret madde başına yakın olmalı; cümlenin ortasında değil.
    return marker is not None and marker.start() <= 70
