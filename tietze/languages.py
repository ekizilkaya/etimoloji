"""
Tietze sözlüğünün dil kısaltmaları ve OCR varyantları.

Kısaltmalar kitabın kendi "Genel Kısaltmalar" listesinden alındı
(3.pdf s. 22-24). `origin` alanına kitaptaki kısaltmanın kendisi
(Fr., Fa., ETk. ...) yazılır; buradaki tablo OCR bozulmalarını bu
kanonik biçime geri döndürmek ve dil olmayan token'ları elemek için.

Dikkat edilmesi gereken iki nokta (kitabın listesinden):
  Rom. = Roma dili / Kıptice / Çingenece  (Romence DEĞİL)
  Rum. = Rumence
  Elt. = Eski İtalyanca  (OCR 'Eİt.'i böyle okuyor)
"""

from __future__ import annotations

import re


# Kitabın kısaltma listesindeki diller (bibliyografik olmayanlar).
LANGUAGES: dict[str, str] = {
    # Türk dilleri
    "Tk.": "Türkçe",
    "TTk.": "Türkiye Türkçesi",
    "BSTTk.": "Bugünkü Standart Türkiye Türkçesi",
    "ETk.": "Eski Türkçe",
    "OTk.": "Orta Türkçe",
    "Osm.": "Osmanlıca",
    "EOsm.": "Eski Osmanlıca",
    "OOsm.": "Orta Osmanlıca",
    # Nişanyan Sözlük'ten gelen ek kısaltmalar
    "YTk.": "Yeni Türkçe (Dil Devrimi)",
    "Az.": "Azerbaycan Türkçesi",
    "Az. Tk.": "Azerbaycan Türkçesi",
    "Çağ.": "Çağatayca",
    "Gag.": "Gagavuzca",
    "Hakas.": "Hakasça",
    "HvarTk.": "Hvarezm Türkçesi",
    "KazTat.": "Kazan Tatarcası",
    "KırTat.": "Kırım Tatarcası",
    "Kırg.": "Kırgızca",
    "Kom.": "Komanca",
    "Kumuk.": "Kumukça",
    "Özb.": "Özbekçe",
    "Şor.": "Şorca",
    "Tob.": "Tobol diyalekti",
    "Tuv.": "Tuvaca",
    "Türkm.": "Türkmence",
    "Yak.": "Yakutça",
    "YUyg.": "Yeni Uygurca",
    "Uyg.": "Uygurca",
    "Alt.": "Altayca",
    "Çuv.": "Çuvaşça",
    "Kaz.": "Kazakça",
    "Tat.": "Tatarca",
    "Kar.": "Karaimce",
    "Kıp.": "Kıpçakça",
    "Kum.": "Kumanca",
    "Nog.": "Nogayca",
    "Başk.": "Başkurtça",
    # Sami dilleri
    "Ar.": "Arapça",
    "Asur.": "Asurca",
    "İbr.": "İbranice",
    "Süry.": "Süryanice",
    "ESür.": "Eski Süryanice",
    "Aram.": "Aramice",
    "Amh.": "Amharca",
    # İran dilleri
    "Fa.": "Farsça",
    "EFa.": "Eski Farsça",
    "OFa.": "Orta Farsça",
    "Pehl.": "Pehlevice",
    "Sogd.": "Sogdca",
    "Kürt.": "Kürtçe",
    "Kürt. (Zaza)": "Kürtçe-Zazaca",
    "Oset.": "Osetçe",
    # Roman dilleri
    "Lat.": "Latince",
    "YLat.": "Yeni Latince",
    "Fr.": "Fransızca",
    "EFr.": "Eski Fransızca",
    "İt.": "İtalyanca",
    "Elt.": "Eski İtalyanca",
    "İsp.": "İspanyolca",
    "Port.": "Portekizce",
    "Prov.": "Provansal",
    "Rum.": "Rumence",
    "Arom.": "Aromunca",
    "Ven.": "Venedikçe",
    "Ladino": "Ladino (Yahudi İspanyolcası)",
    # Cermen dilleri
    "Cerm.": "Cermence",
    "ECerm.": "Eski Cermence",
    "Alm.": "Almanca",
    "EAlm.": "Eski Almanca",
    "OAlm.": "Orta Almanca",
    "İng.": "İngilizce",
    "Eİng.": "Eski İngilizce",
    "Flem.": "Flemenkçe",
    "EFlem.": "Eski Flemenkçe",
    "İsv.": "İsveççe",
    # Yunanca
    "Yun.": "Yunanca",
    "EYun.": "Klasik Yunanca",
    "BizYun.": "Bizans Yunancası",
    "Tsak.": "Yunancanın Tsakonia diyalekti",
    # Slav dilleri
    "Sl.": "Slav/Slavca",
    "Slav.": "Slovence",
    "Slo.": "Slovakça",
    "Slavo-Mak.": "Slavo-Makedonca",
    "Sırp-Hırv.": "Sırpça-Hırvatça",
    "Bulg.": "Bulgarca",
    "Protobulg.": "Proto-Bulgarca",
    "Rus.": "Rusça",
    "Ukr.": "Ukraynaca",
    "Leh.": "Lehçe (Polonezce)",
    "Çek.": "Çekçe",
    # Diğer
    "Erm.": "Ermenice",
    "EErm.": "Eski Ermenice",
    "Gürc.": "Gürcüce",
    "Çerkes.": "Çerkesçe",
    "Laz.": "Lazca",
    "Abh.": "Abhazca",
    "Arn.": "Arnavutça",
    "Mac.": "Macarca",
    "Rom.": "Roma dili, Kıptice, Çingenece",
    "Mo.": "Moğolca",
    "Kalm.": "Kalmükçe",
    "Çin.": "Çince",
    "Jap.": "Japonca",
    "Hind.": "Hintçe",
    "EHind.": "Eski Hintçe",
    "Sansk.": "Sanskrit",
    "Malay.": "Malayca",
    "Kıpt.": "Kıptice",
    "Fin.": "Fince",
    "HAvr.": "Hint-Avrupa Anadili",
}

# --------------------------------------------------------------------------
# OCR varyantları -> kanonik kısaltma.
# Tarama 'l'yi 'i'/'1', 'c'yi 'e', 'İ'yi 'i'/'l' okuyor.
# --------------------------------------------------------------------------
OCR_ALIASES: dict[str, str] = {
    # Si. aslında Sl. (Slav/Slavca) — tarayıcı 'l'yi 'i' okumuş.
    "si.": "Sl.", "s1.": "Sl.", "sl.": "Sl.",
    # Güre. aslında Gürc. — 'c' -> 'e'.
    "güre.": "Gürc.", "gure.": "Gürc.", "gürc.": "Gürc.", "gurc.": "Gürc.",
    # İ ile başlayanlar
    "it.": "İt.", "lt.": "İt.", "ıt.": "İt.",
    "ing.": "İng.", "lng.": "İng.", "ıng.": "İng.", "i ng.": "İng.",
    "isp.": "İsp.", "lsp.": "İsp.",
    "ibr.": "İbr.", "lbr.": "İbr.",
    "isv.": "İsv.", "lsv.": "İsv.",
    # Eski İtalyanca: kitapta Elt. olarak dizilmiş
    "elt.": "Elt.", "eit.": "Elt.", "eİt.": "Elt.",
    "eing.": "Eİng.", "elng.": "Eİng.",
    # 'rn' -> 'm' bozulması
    "am.": "Arn.",
    # Sırp-Hırv. varyantları
    "sirp-hirv.": "Sırp-Hırv.", "sırp-hirv.": "Sırp-Hırv.",
    "sirp-hırv.": "Sırp-Hırv.", "sırp-hrv.": "Sırp-Hırv.",
    # Diğer
    "kaim.": "Kalm.", "kürd.": "Kürt.", "kurd.": "Kürt.", "kurt.": "Kürt.",
    "cag.": "Çağ.", "çag.": "Çağ.",
    "türkm.": "Türkm.", "tlirkm.": "Türkm.", "turkm.": "Türkm.",
    "ttk.": "TTk.", "tlirkçe": "Tk.",
    "çerkes.": "Çerkes.", "çerk.": "Çerkes.", "cerkes.": "Çerkes.",
    "protobulg.": "Protobulg.",
    "slavo-mak.": "Slavo-Mak.",
    "sansk.": "Sansk.", "skr.": "Sansk.",
    "biz.yun.": "BizYun.", "bizyun.": "BizYun.",
    "e'ık.": "ETk.", "e'tk.": "ETk.", "etk.": "ETk.",
}

# Açık yazılmış dil adları ("< Slavca (Rus., Ukr.) truba", "< Karaçay ...").
FULL_NAMES: dict[str, str] = {
    "türkçe": "Tk.", "arapça": "Ar.", "farsça": "Fa.", "fransızca": "Fr.",
    "italyanca": "İt.", "i̇talyanca": "İt.", "yunanca": "Yun.",
    "ermenice": "Erm.", "gürcüce": "Gürc.", "rusça": "Rus.",
    "bulgarca": "Bulg.", "slavca": "Sl.", "slavcadan": "Sl.",
    "ingilizce": "İng.", "i̇ngilizce": "İng.", "almanca": "Alm.",
    "latince": "Lat.", "kürtçe": "Kürt.", "moğolca": "Mo.",
    "çince": "Çin.", "macarca": "Mac.", "arnavutça": "Arn.",
    "rumence": "Rum.", "sırpça": "Sırp-Hırv.", "hırvatça": "Sırp-Hırv.",
    "lehçe": "Leh.", "ukraynaca": "Ukr.", "japonca": "Jap.",
    "sanskrit": "Sansk.", "süryanice": "Süry.", "i̇branice": "İbr.",
    "ibranice": "İbr.", "çağatayca": "Çağ.", "özbekçe": "Özb.",
    "kazakça": "Kaz.", "kırgızca": "Kırg.", "tatarca": "Tat.",
    "azerice": "Az.", "türkmence": "Türkm.", "portekizce": "Port.",
    "ispanyolca": "İsp.", "i̇spanyolca": "İsp.",
    # Kitapta bazen etnonimle yazılıyor
    "karaçay": "Karaç.", "karaçayca": "Karaç.",
}
LANGUAGES.setdefault("Karaç.", "Karaçayca")

# Noktasız yazılmış biçimler (OCR noktayı yutmuş): 'Fa', 'Yun', 'Erm', 'ET' ...
for _canon in list(LANGUAGES):
    if _canon.endswith("."):
        OCR_ALIASES.setdefault(_canon[:-1].lower(), _canon)
OCR_ALIASES.setdefault("et", "ETk.")
OCR_ALIASES.setdefault("etk", "ETk.")

# '<' sonrasında dil DEĞİL, Türkçe içi türetme ya da bilimsel atıf geldiğini
# gösteren belirteçler.
NOT_A_LANGUAGE = {
    "krş.", "krş", "kr$.", "bkz.", "b.", "b", "bk.", "bak.",
    "ses", "ekspresif", "kafiyeli", "onomatope", "tekrar",
    "gibi", "aynı", "aym", "bir", "bu", "şu", "iki", "üç", "dört",
    "kelimenin", "kelime", "kelimeden", "yukarıdaki", "aşağıdaki",
    "eski", "yeni", "ilk", "son", "mana", "manaca", "menşei",
    "aslı", "asıl", "hem", "her", "böyle", "çok", "az", "daha",
    "muhtelif", "çeşitli", "yerli", "yabancı", "halk", "çocuk",
}

# 'Belki / muhtemelen ...' — arkasından gerçek dil gelebilir, LLM'e sorulur.
HEDGES = {"belki", "muhtemelen", "galiba", "herhalde", "ihtimalle", "sanırım"}

# Menşei bilinmiyor işaretleri ('??' OCR'da '77' olabiliyor).
UNKNOWN_MARKERS = {"??", "?", "??.", "?.", "??,", "77", "77.", "7?", "?7", "???"}

# 'Orta Tü.' — OCR 'Tü.'yü 'Tı.i.', 'TLi.', 'Tu.', 'Tı.' diye okuyor.
_ORTA_TR = re.compile(r"^Orta\s+T[^\s]{0,4}\.?\s", re.IGNORECASE)


def _fold(token: str) -> str:
    """Karşılaştırma için token'ı sadeleştirir (Türkçe 'I' tuzağına dikkat)."""
    return token.strip().strip("(),;:[]").replace("I", "ı").lower()


def normalize(token: str) -> str | None:
    """Token'ı kanonik dil kısaltmasına çevirir; dil değilse None döner."""
    raw = token.strip().strip("(),;:[]")
    if not raw:
        return None
    if raw in LANGUAGES:
        return raw
    folded = _fold(raw)
    if folded in OCR_ALIASES:
        return OCR_ALIASES[folded]
    if folded in FULL_NAMES:
        return FULL_NAMES[folded]
    # "Fa.'da", "Ar.'nın" gibi ekli biçimleri kırp
    base = re.split(r"['’]", raw)[0]
    if base and base != raw:
        return normalize(base)
    return None


def detect_orta_turkce(text: str) -> bool:
    """'< Orta Tü. ...' kalıbını OCR varyantlarıyla tanır."""
    return bool(_ORTA_TR.match(text.strip()))


def is_unknown_marker(token: str) -> bool:
    return token.strip().strip("(),;:[]") in UNKNOWN_MARKERS


VALID_ORIGINS = set(LANGUAGES) | {"??"}
