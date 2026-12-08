"""
Eren, Gülensoy ve Eyuboğlu maddelerinde kuralların karar veremediği
kökenler için dil modeli (LM Studio).

Tietze için yazılmış `llm.LMStudioClient` istemcisini kullanır; istem
(prompt) ve şema bu üç sözlüğe göre yeniden yazıldı: köken anlamı
`ek_kurallar` modülündeki gibi (yerli sözcük -> "Tk.", eski evre -> "ETk."
/ "OTk." ..., bilinmiyor -> "??"), ve her sözlüğün kendi kısaltma tuzakları
isteme ekleniyor.
"""

from __future__ import annotations

import re

from . import ek_kurallar as K
from . import languages
from .llm import LMStudioClient, LMStudioError, _loads_lenient


# Tietze'de "Rom." Romani, "Slav." Slovence demek; bu kitaplarda ise
# "Rom." Romence, "Slav" Slavca. Karışmasın diye modele gösterilmiyorlar,
# gelirlerse aşağıda düzeltiliyor.
_HIDDEN = {"??", "Rom.", "Slav."}
_CODES = " ".join(sorted(c for c in K.VALID if c not in _HIDDEN))
_REMAP = {"Rom.": "Rum.", "Slav.": "Sl.", "Romence": "Rum.", "Slavca": "Sl."}

SYSTEM_PROMPT = """\
Türkçe etimoloji sözlüklerinden veri çıkaran bir asistansın. Sözlük: {book}.
Metinler taranmış sayfalardan OCR ile okundu; harf hataları, yapışık
sözcükler ve araya karışmış sayfa başlıkları olabilir.

Her madde için şunları döndür:

word   : Madde başı (sözcüğün kendisi), küçük harfle. Homonim numaralarını
         (I, II, 1, 2), etiketleri ((hlk.), (esk.)) ve OCR çöplerini at.
         Fiillerin sonundaki "-" işaretini koru ("yığ-").
origin : Sözcüğün Türkiye Türkçesine DOĞRUDAN hangi dilden geldiği,
         aşağıdaki kodlardan biriyle. Kurallar:
         - Sözcük Türkçe bir kökten türetilmişse ya da yazar Türkçe
           olduğunu söylüyorsa: "Tk."
         - Yazar sözcüğü eski bir Türk dili evresindeki biçime bağlıyorsa
           o evrenin kodu: Eski Türkçe / Göktürk / Uygur -> "ETk.",
           Orta Türkçe / DLT / Karahanlı -> "OTk.", Eski Anadolu Türkçesi
           -> "EOsm.", Osmanlıca -> "Osm.", Çağatayca -> "Çağ.".
         - Zincir varsa ("Fa. < Ar.", "Fr. < Lat.") Türkçeye EN YAKIN dili
           al, yani doğrudan alındığı dili. Örnek: "Balkan Slav dillerinden
           alınmıştır ... Slav dillerine İtalyancadan geçmiştir" -> "Sl.".
         - Yazar kökenin bilinmediğini AÇIKÇA söylüyorsa: "??". Yazar köken
           hakkında hüküm vermiyorsa (yalnız kaynak listesi) null.
         - Madde yalnız başka bir maddeye gönderme ise ("bk. X"), ya da
           metin bir sözlük maddesi değil de tartışma/not parçasıysa: null.
         - Yazarın KENDİ görüşünü al; başka araştırmacıların reddedilen
           görüşlerini ("YANLIŞTIR", "inandırıcı değil") alma.
         - Tahmin yürütme; metinde yazana dayan.
gloss  : Sözcüğün kısa Türkçe anlamı (en çok 8 sözcük); yoksa "".

Geçerli origin kodları:
{codes}

Bu sözlüğün kısaltmaları:
{notes}

Cevabı yalnız JSON olarak ver."""

NOTES = {
    "eren": """\
- "<" işaretinden HEMEN sonra gelen dil doğrudan kaynaktır; sonraki "<"
  işaretleri daha eski aşamalardır: "< R köhne < İtal colpo" -> "Yun.",
  "< Far sapad" -> "Fa.". "R" kısaltmasından sonraki Yunan harfleri OCR'da
  bozuk görünür ("<R Ayrâpı", "<R yepotv"): bunlar da "Yun.".
- "X yoluyla Y'den alınmıştır": doğrudan kaynak X ("Arapça yoluyla Rumcadan"
  -> "Ar."; "Rumca yoluyla İtalyancadan" -> "Yun.").
- "Türkçe bir türev olduğu anlaşılıyor", "Türkçe ... fiilinden yapıldığı
  açıktır" -> "Tk.". "Türkçeden Sırpçaya geçmiştir" gibi DIŞA verme
  cümleleri köken değildir.
- "R" ve "Rum." Rumca (Yeni Yunanca) demek -> "Yun."; "Gr" Eski Yunanca -> "EYun."
- "Far" -> "Fa.", "Ar" -> "Ar.", "Erm" -> "Erm.", "İtal" -> "İt.", "Ven" -> "İt.",
  "Bulg" -> "Bulg.", "Moğ" -> "Mo.", "Rom" -> "Rum." (Romence)
- Madde içinde Türk dillerinden (Az, Tkm, Kzk, Kırg, Uyg, Özb, Tat, Çuv ...)
  karşılaştırma listesi varsa bu sözcüğün Türkçe olduğunu gösterir -> "Tk.";
  bunlar alıntı kaynağı DEĞİLDİR.
- "Kökünü bilmiyoruz", "kökeni karanlık" -> "??".""",
    "gulensoy": """\
- "ET." Eski Türkçe -> "ETk."; "OT." Orta Türkçe -> "OTk."; "TT." Türkiye
  Türkçesi; "GT." Genel Türkçe -> "Tk."; "Tü." Türkçe.
- Köken satırındaki işaretler: "<" kaynak/türetme, "=" ya da "—" eski evredeki
  aynı biçim, "→" Türkçe kökten türetme. OCR bunları ">" okuyabilir.
- "Tü. > Ar." gibi ifadeler sözcüğün Türkçeden BAŞKA bir dile geçtiğini
  gösterir; köken değildir.
- "Rum." ve "R." Rumca (Yeni Yunanca) -> "Yun."; "Rom." Romence -> "Rum.";
  "Moğ." -> "Mo."; "Sogd." -> "Sogd."
- "NOT:" bölümlerinde başka yazarların görüşleri tartışılır.""",
    "eyuboglu": """\
- "tr." Türkçe -> "Tk."; "es. tr." Eski Türkçe -> "ETk."; "os. tr." -> "Osm."
- "rum." Rumca (Yeni Yunanca) -> "Yun."; "gr." Eski Yunanca -> "EYun.";
  "rom." Romence -> "Rum."; "fars." -> "Fa."; "ar." -> "Ar."; "fr." -> "Fr.";
  "itl." -> "İt."; "moğ." -> "Mo."; "sanskr." -> "Sansk."; "zend" -> "Av."
- Madde başından hemen sonraki İLK dil kısaltması doğrudan kaynaktır
  ("MADEM, ar. devâm ...dan madem" -> "Ar."). OCR bu kısaltmayı bozabilir:
  "imoğ." = "moğ.", "or." = "ar.", "1r." / "ir." = "tr.".
- Maddenin sonunda "Fr. ..., alm. ..., lat. ..., ing. ..." gibi BAŞKA
  dillerdeki karşılıkların listesi verilir: bunlar köken DEĞİLDİR.
- "X ile tr. etmek'ten" birleşik eylemlerde köken X'in dilidir.
- "...den geçti", "... aracılığıyla" zincirinde Türkçeye en yakın dili al.""",
}

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "word": {"type": "string"},
                    "origin": {"type": ["string", "null"]},
                    "gloss": {"type": "string"},
                },
                "required": ["id", "word", "origin", "gloss"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["results"],
    "additionalProperties": False,
}


def clean_origin(value) -> tuple[str | None, bool]:
    """(kanonik kod, geçerli mi). Tanınmayan kod geçersiz sayılır."""
    if value is None:
        return None, True
    if not isinstance(value, str):
        return None, False
    t = value.strip()
    if not t or t.lower() in {"null", "none", "yok", "-"}:
        return None, True
    if languages.is_unknown_marker(t) or t == "??":
        return "??", True
    t = _REMAP.get(t, _REMAP.get(t + ".", t))
    if t in K.VALID:
        return t, True
    if not t.endswith(".") and t + "." in K.VALID:
        return t + ".", True
    canon = languages.normalize(t)
    if canon and canon in K.VALID:
        return canon, True
    canon = languages.FULL_NAMES.get(K.tr_lower(t))
    if canon:
        return canon, True
    return None, False


class EkClient(LMStudioClient):
    def __init__(self, tag: str, book: str, **kw):
        super().__init__(**kw)
        self.tag = tag
        self.system = SYSTEM_PROMPT.format(book=book, codes=_CODES, notes=NOTES[tag])

    def extract_batch(self, items: list[tuple[int, str, str | None]]) -> dict[int, dict]:
        """items: [(id, madde_metni, kural_madde_başı)] -> {id: {...}}

        Model büyük id'leri 1..n diye yeniden numaralandırabiliyor; bu
        yüzden istekte yerel numaralar (1..n) kullanılıp geri eşleniyor.
        """
        local = {k + 1: gid for k, (gid, _, _) in enumerate(items)}
        blocks = []
        for k, (_, text, word) in enumerate(items, 1):
            hint = f"(madde başı büyük olasılıkla: {word})\n" if word else ""
            blocks.append(f"### {k}\n{hint}{text}")
        user = (f"Aşağıda {len(items)} madde var (id 1..{len(items)}). Her biri için "
                "id, word, origin, gloss döndür.\n\n" + "\n\n".join(blocks))
        msgs = [{"role": "system", "content": self.system},
                {"role": "user", "content": user}]
        raw = self._chat(msgs, RESPONSE_SCHEMA if self.use_schema else None)
        data = _loads_lenient(raw)
        if data is None:
            raise LMStudioError(f"Model JSON döndürmedi: {raw[:200]!r}")
        rows = data.get("results", data) if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise LMStudioError(f"Beklenen liste değil: {raw[:200]!r}")
        rows = [r for r in rows if isinstance(r, dict)]
        out: dict[int, dict] = {}
        for pos, row in enumerate(rows):
            try:
                rid = local.get(int(row.get("id")))
            except (TypeError, ValueError):
                rid = None
            if rid is None and len(rows) == len(items):
                rid = items[pos][0]
            if rid is None or rid in out:
                continue
            origin, valid = clean_origin(row.get("origin"))
            word = row.get("word")
            word = word.strip(" ,;:.") if isinstance(word, str) else None
            gloss = row.get("gloss") if isinstance(row.get("gloss"), str) else ""
            gloss = gloss.strip().strip("\"'“”‘’").strip()
            out[rid] = {"word": word or None, "origin": origin,
                        "origin_raw": row.get("origin"), "valid": valid,
                        "gloss": re.sub(r"\s+", " ", gloss).strip()[:120]}
        return out
