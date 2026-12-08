"""
LM Studio (OpenAI uyumlu) istemcisi.

Kararsız kalan maddeleri toplu (batch) halinde modele gönderir ve
JSON şeması ile kısıtlanmış cevap ister. Şema desteklenmiyorsa
düz JSON ayrıştırmaya düşer.
"""

from __future__ import annotations

import json
import re
import time

import requests

from . import languages


DEFAULT_BASE_URL = "http://127.0.0.1:1234"

SYSTEM_PROMPT = """\
Sen Andreas Tietze'nin "Tarihi ve Etimolojik Türkiye Türkçesi Lugatı" \
adlı sözlüğünden veri çıkaran bir asistansın. Metinler taranmış (OCR) \
olduğu için harf hataları içerir.

Sana sözlük maddelerinin köken (etimoloji) kısmı verilecek. Her madde için:

1. word  : Maddenin madde başı (lemma). Baştaki kayıt etiketlerini
           (AD., Osm., EOsm., RD., (Argo), (Halk ağzı) vb.) ve
           homonim numaralarını (I, II, III) ATMA listesine al, yani
           bunları word'e DAHİL ETME. Varyantlar eğik çizgiyle
           yazılmışsa ("merhem/melhem") olduğu gibi bırak.

2. origin: Kelimenin HANGİ DİLDEN alındığını gösteren kısaltma.
           Yazar kökeni "<" işaretinden sonra verir.
           Kitaptaki kısaltmayı AYNEN kullan: Ar., Fa., Fr., ETk., Yun.,
           İt., Erm., İng., Rus., Bulg., Lat., Alm., Mo., Kürt., Gürc.,
           EYun., BizYun., Sl., Çağ., Az., Mac., Sırp-Hırv., İsp., Rom. ...

ÖNEMLİ KURALLAR:
- Birden fazla "<" varsa DOĞRUDAN ALINDIĞI ilk dili al.
  Örn: "< Fr. alternatif [Lat. alternare]"        -> origin = "Fr."
  Örn: "< İt. damigiana < Fr. dame-jeanne"        -> origin = "İt."
- "<" işaretinden sonra dil değil de Türkçe bir kök/ek açıklaması
  geliyorsa (örn. "< anla- fiilinin passivum hali", "< bağ + -cuk eki",
  "< ses taklidi kelimelerden", "< krş. ...") bu YABANCI KÖKEN DEĞİLDİR:
  origin = null.
- KELİME TÜRKÇEDE YAPILMIŞSA origin = null. Kullanılan ek ya da öğelerden
  biri yabancı kökenli olsa BİLE: ekin ya da öğenin dili, kelimenin
  kökeni değildir.
  Örn: "< çevir- + İng. -man'dan alınan -men eki"  -> null
  Örn: "< ahmak ve Fa. zarf eki -ana"               -> null
  Örn: "< akli + Ar. -at çoğul eki"                 -> null
  Örn: "< asil ve Fa. -zada 'doğmuş'"               -> null
  Örn: "< kara 1 ve sevda" (Türkçede birleşik)      -> null
  Örn: "< esrar + Fa. keş 'çeken', b. abkeş"        -> null
  Örn: "< akıt- + fiilden isim yapan -ma eki"       -> null
- "<" işaretinden sonra sözlüğün BAŞKA BİR MADDESİNE gönderme varsa
  (örn. "< esnaf 1.", "< ahır I", "< din 1"), yani kelime Türkçedeki
  başka bir kelimeden geliyorsa origin = null.
- Türkçe kökten gelen kelimede yazar o kelimenin eski evredeki biçimini
  veriyorsa evrenin kısaltmasını al: "< sök-, ETk. sökül- ..." -> "ETk.",
  "< sub a.m. ... Orta Tü. suw" -> "OTk.". Evre adı geçmiyorsa null;
  yalnız sözlük künyesi (Clauson, Redhouse) evre sayılmaz.
- "<" işaretinden sonra küçük harfle yazılmış kelime TÜRKÇE DEĞİL de
  yabancı kelimenin kendisiyse onun dilini ver.
  Örn: "< ferryboat a.m. [ferry ... boat ...]"      -> "İng."
  Örn: "< taş kırma makinesi < Fr. concasseur"      -> "Fr."
  Örn: "< bütün Slav dillerinde baran a.m."         -> "Sl."
- "<" işaretinden sonra bir ARAŞTIRMACI ADI geliyorsa (örn.
  "< M. Räsänen 1969 s. 65'e göre Fa. vaznan", "< Ch. Tzitzilis'e göre
  Yun. ...", "< R. Dankoff ...'e göre EErm. ...") araştırmacıyı DEĞİL,
  onun işaret ettiği DİLİ al. Yukarıdaki örneklerde "Fa.", "Yun.", "EErm.".
- "< belki İt. ..." / "< muhtemelen Ar. ..." gibi ihtiyatlı ifadelerde
  dil belirtilmişse onu al. "< belki bir yer isminden" gibi dil
  içermeyenlerde origin = null.
- Yazar kökeni bilmiyorsa ("< ??") origin = "??".
- Metinde hiç "<" yoksa origin = null.
- OCR bozulmalarını düzelt: "Si." -> "Sl.", "Güre." -> "Gürc.",
  "it." -> "İt.", "Orta Tü." -> "OTk.".
- ASLA tahmin yürütme. Sadece metinde yazana bak.

Cevabı yalnızca JSON olarak ver."""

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
                },
                "required": ["id", "word", "origin"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["results"],
    "additionalProperties": False,
}


class LMStudioError(RuntimeError):
    pass


class LMStudioClient:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        model: str | None = None,
        temperature: float = 0.0,
        timeout: int = 180,
        max_retries: int = 3,
        use_schema: bool = True,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.temperature = temperature
        self.timeout = timeout
        self.max_retries = max_retries
        self.use_schema = use_schema
        self.session = requests.Session()

    # ---------------------------------------------------------------- setup
    def list_models(self) -> list[str]:
        r = self.session.get(f"{self.base_url}/v1/models", timeout=15)
        r.raise_for_status()
        return [m["id"] for m in r.json().get("data", [])]

    def ensure_model(self) -> str:
        """Model adı verilmediyse sunucudaki ilk modeli seçer."""
        if self.model:
            return self.model
        models = self.list_models()
        if not models:
            raise LMStudioError(
                f"{self.base_url} üzerinde yüklü model yok. "
                "LM Studio'da bir model yükleyip sunucuyu başlatın."
            )
        self.model = models[0]
        return self.model

    # ------------------------------------------------------------- requests
    def _chat(self, messages: list[dict], schema: dict | None) -> str:
        payload = {
            "model": self.ensure_model(),
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": 2048,
            "stream": False,
        }
        if schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "extraction", "strict": True, "schema": schema},
            }

        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                r = self.session.post(
                    f"{self.base_url}/v1/chat/completions",
                    json=payload,
                    timeout=self.timeout,
                )
                if r.status_code == 400 and schema is not None:
                    # Model/sunucu json_schema desteklemiyor -> şemasız dene.
                    payload.pop("response_format", None)
                    schema = None
                    continue
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
            except Exception as exc:  # ağ hatası, timeout, 5xx ...
                last_err = exc
                time.sleep(1.5 * (attempt + 1))
        raise LMStudioError(f"LM Studio isteği başarısız: {last_err}")

    # --------------------------------------------------------------- public
    def extract_batch(self, items: list[tuple[int, str]]) -> dict[int, dict]:
        """items: [(id, etimoloji_metni)] -> {id: {'word':..., 'origin':...}}"""
        lines = [f"### {i}\n{text}" for i, text in items]
        user = (
            f"Aşağıda {len(items)} sözlük maddesi var. Her biri için 'id', "
            "'word' ve 'origin' döndür. Sırayı ve id'leri koru.\n\n"
            + "\n\n".join(lines)
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ]
        raw = self._chat(messages, RESPONSE_SCHEMA if self.use_schema else None)
        return self._parse(raw, {i for i, _ in items})

    @staticmethod
    def _parse(raw: str, valid_ids: set[int]) -> dict[int, dict]:
        data = _loads_lenient(raw)
        if data is None:
            raise LMStudioError(f"Model JSON döndürmedi: {raw[:200]!r}")
        rows = data.get("results", data) if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise LMStudioError(f"Beklenen liste değil: {raw[:200]!r}")

        out: dict[int, dict] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                rid = int(row.get("id"))
            except (TypeError, ValueError):
                continue
            if rid not in valid_ids:
                continue
            out[rid] = {
                "word": _clean_word(row.get("word")),
                "origin": _clean_origin(row.get("origin")),
            }
        return out


def _loads_lenient(raw: str):
    """Model bazen JSON'u ```json bloğuna sarar ya da önüne laf ekler."""
    raw = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", raw, re.S)
    if fence:
        raw = fence.group(1).strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # İlk { ... } veya [ ... ] bloğunu yakalamayı dene
    for opener, closer in (("{", "}"), ("[", "]")):
        start, end = raw.find(opener), raw.rfind(closer)
        if 0 <= start < end:
            try:
                return json.loads(raw[start : end + 1])
            except json.JSONDecodeError:
                continue
    return None


def _clean_word(value) -> str | None:
    if not isinstance(value, str):
        return None
    word = value.strip().strip(",;:")
    return word or None


def _clean_origin(value) -> str | None:
    """Modelin verdiği kökeni kanonik kısaltmaya oturtur."""
    if value is None:
        return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or text.lower() in {"null", "none", "yok", "-"}:
        return None
    if languages.is_unknown_marker(text):
        return "??"
    canon = languages.normalize(text)
    if canon:
        return canon
    # Model tam ad yazmış olabilir ("Fransızca")
    canon = languages.FULL_NAMES.get(text.lower())
    if canon:
        return canon
    # Tanınmayan bir şey uydurmuşsa kabul etme.
    return None
