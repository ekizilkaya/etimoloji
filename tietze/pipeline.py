"""
Uçtan uca akış: PDF -> madde -> (kural | LLM) -> JSON veri seti.

Strateji ("hybrid" varsayılan):
  1. Her madde önce kurallarla ayrıştırılır (ucuz, deterministik).
  2. Kuralların emin olmadığı maddeler dil modeline sorulur.
  3. Sonuçlar JSONL'e artımlı yazılır; betik yeniden çalıştırılınca
     bitmiş maddeler atlanır (resume).
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict
from pathlib import Path

from . import report, rules
from .lexicon import Validator, load_index_lexicon
from .llm import LMStudioClient, LMStudioError
from .pdf_entries import iter_entries


# Ayrıştırma mantığı her değiştiğinde artırın. Eski sürümle yazılmış
# kayıtlar önbellekten yok sayılır; yoksa kural değişikliğinden önce
# üretilmiş (artık geçersiz) maddeler çıktıda kalmaya devam eder.
PARSER_VERSION = 10


@dataclass
class Record:
    id: str
    doc: str
    page: int
    word: str | None
    origin: str | None
    source: str        # 'rule' | 'llm' | 'llm-failed'
    reason: str
    context: str
    v: int = PARSER_VERSION


def entry_id(doc: str, page: int, text: str) -> str:
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]
    return f"{doc}:{page}:{digest}"


def collect_entries(
    pdf_dir: Path,
    docs: list[str] | None = None,
    limit: int | None = None,
    progress=lambda *_: None,
):
    """PDF'lerdeki gerçek sözlük maddelerini toplar (tekrarları eler)."""
    paths = sorted(
        (p for p in pdf_dir.glob("*.pdf") if docs is None or p.name in docs),
        key=lambda p: (len(p.stem), p.stem),
    )
    seen: set[str] = set()
    out = []
    for path in paths:
        count = 0
        for entry in iter_entries(path):
            if not rules.looks_like_entry(entry.text):
                continue
            eid = entry_id(entry.doc, entry.page, entry.text)
            if eid in seen:
                continue
            seen.add(eid)
            out.append((eid, entry))
            count += 1
            if limit and len(out) >= limit:
                progress(path.name, count)
                return out
        progress(path.name, count)
    return out


def load_done(out_path: Path) -> dict[str, dict]:
    """Daha önce yazılmış (ve hâlâ geçerli sürümdeki) kayıtları okur."""
    done: dict[str, dict] = {}
    if not out_path.exists():
        return done
    with out_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if "id" in row and row.get("v") == PARSER_VERSION:
                done[row["id"]] = row
    return done


def run(
    pdf_dir: Path,
    out_dir: Path,
    mode: str = "hybrid",
    docs: list[str] | None = None,
    limit: int | None = None,
    batch_size: int = 8,
    client: LMStudioClient | None = None,
    log=print,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / "records.jsonl"

    log("PDF'ler taranıyor...")
    entries = collect_entries(
        pdf_dir, docs, limit,
        progress=lambda name, n: log(f"  {name}: {n} madde"),
    )
    log(f"Toplam {len(entries)} madde bulundu.")

    done = load_done(jsonl_path)
    if done:
        log(f"{len(done)} madde daha önce işlenmiş, atlanıyor.")

    pending_llm: list[tuple[str, object, rules.RuleResult]] = []
    fh = jsonl_path.open("a", encoding="utf-8")

    def write(rec: Record):
        fh.write(json.dumps(asdict(rec), ensure_ascii=False) + "\n")

    # ---------------------------------------------------------- 1) kurallar
    for eid, entry in entries:
        if eid in done:
            continue
        result = rules.parse(entry.text)
        needs_llm = mode == "all" or (mode == "hybrid" and not result.confident)
        if needs_llm and mode != "rules":
            pending_llm.append((eid, entry, result))
        else:
            write(Record(
                id=eid, doc=entry.doc, page=entry.page,
                word=result.word, origin=result.origin,
                source="rule", reason=result.reason,
                context=result.etymology[:300],
            ))
    fh.flush()

    # -------------------------------------------------------------- 2) LLM
    if pending_llm and mode != "rules":
        if client is None:
            client = LMStudioClient()
        try:
            model = client.ensure_model()
        except Exception as exc:
            fh.close()
            raise SystemExit(
                f"\nLM Studio'ya bağlanılamadı ({client.base_url}): {exc}\n"
                "LM Studio'yu açıp 'Local Server'ı başlatın, ya da\n"
                "--mode rules ile yalnız kural tabanlı çıkarım yapın."
            )
        log(f"\nDil modeli: {model}")
        log(f"{len(pending_llm)} madde modele gönderilecek (batch={batch_size}).")

        total = len(pending_llm)
        for start in range(0, total, batch_size):
            chunk = pending_llm[start : start + batch_size]
            items = [(i, res.etymology) for i, (_, _, res) in enumerate(chunk)]
            try:
                answers = client.extract_batch(items)
            except LMStudioError as exc:
                log(f"  [uyarı] batch başarısız ({exc}); tek tek deneniyor")
                answers = {}
                for i, text in items:
                    try:
                        answers.update(client.extract_batch([(i, text)]))
                    except LMStudioError:
                        pass

            for i, (eid, entry, res) in enumerate(chunk):
                ans = answers.get(i)
                if ans is None:
                    # Model cevap vermedi -> kuralın tahminine düş.
                    write(Record(
                        id=eid, doc=entry.doc, page=entry.page,
                        word=res.word, origin=res.origin,
                        source="llm-failed", reason=res.reason,
                        context=res.etymology[:300],
                    ))
                else:
                    # Madde başı için kuralı tercih ediyoruz: modeller
                    # "Osm. bimaristan" gibi kayıt etiketini kelimeye
                    # dahil etmeye meyilli. Modelin asıl katkısı köken.
                    write(Record(
                        id=eid, doc=entry.doc, page=entry.page,
                        word=res.word or rules.clean_llm_word(ans["word"]),
                        origin=ans["origin"],
                        source="llm", reason=res.reason,
                        context=res.etymology[:300],
                    ))
            fh.flush()
            seen_n = min(start + batch_size, total)
            log(f"  {seen_n}/{total} ({seen_n / total * 100:.1f}%)", end="\r")
        log("")

    fh.close()
    return jsonl_path


def is_hybrid_candidate(row: dict) -> bool:
    """Kuralın küçük harfli kök gördüğü, modelin yine de dil verdiği kayıt."""
    return (row.get("source") == "llm" and bool(row.get("origin"))
            and str(row.get("reason", "")).startswith("lowercase-token"))


def reask(
    pdf_dir: Path,
    out_dir: Path,
    client: LMStudioClient,
    select=is_hybrid_candidate,
    batch_size: int = 4,
    parallel: int = 4,
    log=print,
) -> list[tuple[dict, dict]]:
    """Seçilen kayıtları güncel istemle modele yeniden sorar.

    Yeni satırlar records.jsonl'in sonuna eklenir; load_done aynı id için
    son satırı aldığı için eskilerinin yerine geçer. Madde metni PDF'ten
    yeniden okunur (önbellekteki bağlam 300 karakterle kısaltılmış).
    Dönüş: [(eski kayıt, yeni kayıt)].
    """
    jsonl_path = out_dir / "records.jsonl"
    done = load_done(jsonl_path)
    targets = {k: r for k, r in done.items() if select(r)}
    if not targets:
        log("Yeniden sorulacak kayıt yok.")
        return []
    docs = sorted({r["doc"] for r in targets.values()})
    log(f"{len(targets)} kayıt yeniden sorulacak; maddeler okunuyor ({', '.join(docs)})...")
    found = {eid: e for eid, e in collect_entries(pdf_dir, docs) if eid in targets}
    missing = len(targets) - len(found)
    if missing:
        log(f"  [uyarı] {missing} kaydın maddesi PDF'te bulunamadı; eski hâli kalıyor.")

    todo = [(eid, found[eid], rules.parse(found[eid].text)) for eid in found]
    chunks = [todo[i:i + batch_size] for i in range(0, len(todo), batch_size)]
    model = client.ensure_model()
    log(f"Dil modeli: {model} — {len(chunks)} istek ({parallel} paralel)")

    def ask(chunk):
        items = [(i, res.etymology) for i, (_, _, res) in enumerate(chunk)]
        try:
            return chunk, client.extract_batch(items)
        except LMStudioError:
            answers = {}
            for i, text in items:
                try:
                    answers.update(client.extract_batch([(i, text)]))
                except LMStudioError:
                    pass
            return chunk, answers

    pairs: list[tuple[dict, dict]] = []
    with jsonl_path.open("a", encoding="utf-8") as fh, \
            ThreadPoolExecutor(max_workers=parallel) as pool:
        for n, (chunk, answers) in enumerate(pool.map(ask, chunks), 1):
            for i, (eid, entry, res) in enumerate(chunk):
                ans = answers.get(i)
                if ans is None:
                    continue          # cevap yok: eski kayıt kalır
                old = targets[eid]
                new = asdict(Record(
                    id=eid, doc=entry.doc, page=entry.page,
                    word=old.get("word") or res.word,
                    origin=ans["origin"], source="llm", reason=res.reason,
                    context=res.etymology[:300],
                ))
                new["yeniden_soruldu"] = True
                fh.write(json.dumps(new, ensure_ascii=False) + "\n")
                pairs.append((old, new))
            fh.flush()
            log(f"  {n}/{len(chunks)}", end="\r")
    log("")
    return pairs


def is_high_confidence(row: dict) -> bool:
    """Kökenin metinde açıkça yazdığı vakalar mı, yoruma dayalı mı?

    Riskli olan tek grup: kuralın '<' sonrasında küçük harfli bir Türkçe
    kök gördüğü, modelin yine de bir dil bulduğu maddeler. Bunlar genelde
    melez türetmelerdir -- "ahmak + Fa. zarf eki -ane", "abes + -at" gibi.
    Kelimenin o dilden ALINDIĞI değil, o dilin ekiyle TÜRETİLDİĞİ söylenir.
    Modelin burada eki dil kökeni sayması tartışmaya açık (ör. "akıtma <
    akıt- + -ma eki" için ETk. demesi yanlış).
    """
    if row.get("source") != "llm":
        return True
    # '+formation' / '+stage' gibi ekli gerekçeler yazım kalıbıyla verilmiş
    # kararlardır (bkz. _apply_hybrid_rule); yalnız modelin yorumu kalanlar riskli.
    return str(row.get("reason", "")) != "lowercase-token"


MANUAL_FIXES = Path(__file__).with_name("elle_duzeltmeler.json")


def _apply_hybrid_rule(rows: list[dict], log=print) -> list[dict]:
    """Kuralın küçük harfli kök gördüğü, modele sorulan kayıtlarda kararı
    Tietze'nin yazım kalıbına göre verir (bkz. rules.turkish_formation):
    eski evre biçimi -> evre; Türkçede yapılmış türetme/birleşik -> Tk.;
    başka maddeye gönderme -> köken yok. Model bu ayrımda tutarsız olduğu
    için kalıp tanınınca kural geçerli; deterministik, her dışa aktarmada
    uygulanır. Kuralın 'internal:ses' gibi işaretlediği ses taklidi,
    ekspresif ve kafiyeli sözcükler de Türkçede üretilmiştir -> Tk.
    Ardından elle düzeltmeler (elle_duzeltmeler.json)."""
    counts: Counter[str] = Counter()
    for r in rows:
        reason = str(r.get("reason", ""))
        if (r.get("source") == "rule" and not r.get("origin")
                and reason.split(":", 1)[-1] in rules.IMITATIVE
                and reason.startswith("internal:")):
            r["origin"] = rules.TURKISH
            r["reason"] = f"{reason}+imitative"
            counts["imitative"] += 1
            continue
        if r.get("source") != "llm" or not reason.startswith("lowercase-token"):
            continue
        verdict = rules.turkish_formation(r.get("context") or "")
        if verdict is None:
            continue
        origin, why = verdict
        if origin != r.get("origin"):
            r["llm_origin"] = r.get("origin")
            r["origin"] = origin
            counts[why] += 1
        r["reason"] = f"lowercase-token+{why}"
    if counts:
        log("Türkçede yapılmış sözcük kuralı: " + ", ".join(
            f"{k} {v}" for k, v in counts.most_common()) + " kayıt değişti.")

    if MANUAL_FIXES.exists():
        fixes = json.loads(MANUAL_FIXES.read_text(encoding="utf-8"))
        by_id = {r["id"]: r for r in rows}
        applied = 0
        for f in fixes:
            r = by_id.get(f["id"])
            if r is None:
                log(f"  [uyarı] elle düzeltme: kayıt yok {f['id']} ({f.get('word')})")
                continue
            r["origin"] = f["origin"]
            r["source"] = "manual"
            r["reason"] = f"manual: {f.get('not', '')}"
            applied += 1
        log(f"Elle düzeltme: {applied} kayıt.")
    return rows


def _rederive_words(rows: list[dict], log=print) -> list[dict]:
    """Madde başlarını güncel kurallarla yeniden türetir.

    Madde başı çıkarımı önbellek yazıldıktan sonra iyileşmiş olabilir.
    Kökeni yeniden hesaplamak dil modelini tekrar çalıştırmak demek olurdu;
    oysa madde başı tamamen metinden türetiliyor ve saklanan `context`
    her zaman maddenin başından başlıyor. Bu yüzden LLM cevaplarını
    koruyup yalnız kelimeyi yeniden üretiyoruz.
    """
    kept: list[dict] = []
    changed = dropped = 0
    for row in rows:
        ctx = row.get("context") or ""
        if not rules.looks_like_entry(ctx):
            dropped += 1
            continue
        word = rules.extract_word(ctx)
        if word != row.get("word"):
            row["word"] = word
            changed += 1
        kept.append(row)
    if changed or dropped:
        log(f"Madde başları güncel kurallarla yenilendi: "
            f"{changed} düzeltildi, {dropped} kayıt elendi.")
    return kept


def run_quality_check(rows: list[dict], index_pdf: Path, log=print) -> dict:
    """Madde başlarını kitabın dizin cildiyle karşılaştırıp işaretler.

    `rows` yerinde güncellenir: her kayda 'dogrulama' ve 'oneri' eklenir.
    """
    if not index_pdf.exists():
        log(f"  [atlandı] dizin cildi yok: {index_pdf}")
        return {}

    log(f"  Dizin cildi okunuyor: {index_pdf.name}")
    lexicon = load_index_lexicon(index_pdf)
    log(f"  Dizinde {len(lexicon):,} madde başı bulundu.")

    validator = Validator(lexicon)
    counts: Counter[str] = Counter()
    prio: Counter[int] = Counter()
    for row in rows:
        result = validator.check(row.get("word"))
        row["dogrulama"] = result["durum"]
        row["oneri"] = result["oneri"]
        row["oncelik"] = result["oncelik"]
        counts[result["durum"]] += 1
        if result["durum"] == "supheli" and row.get("origin"):
            prio[result["oncelik"]] += 1

    return {
        "toplam": len(rows),
        "sozvarligi": len(lexicon),
        "dogrulandi": counts.get("dogrulandi", 0),
        "supheli": counts.get("supheli", 0),
        "bozuk": counts.get("bozuk", 0),
        "dizinde_yok": counts.get("dizinde_yok", 0),
        "bos": counts.get("bos", 0),
        "supheli_oncelik_kokenli": {f"oncelik_{k}": v for k, v in sorted(prio.items())},
    }


def export(
    jsonl_path: Path,
    out_dir: Path,
    index_pdf: Path | None = None,
    log=print,
) -> dict:
    """records.jsonl -> istenen sade veri seti + istatistik."""
    rows = list(load_done(jsonl_path).values())
    rows = _rederive_words(rows, log=log)
    rows = _apply_hybrid_rule(rows, log=log)

    quality: dict = {}
    if index_pdf is not None:
        log("\nMadde başları denetleniyor...")
        quality = run_quality_check(rows, index_pdf, log=log)

    # İstenen çıktı: sadece word + origin, kökeni belirtilmiş olanlar.
    dataset = []
    strict = []
    seen: set[tuple[str, str]] = set()
    seen_strict: set[tuple[str, str]] = set()
    for r in rows:
        word, origin = r.get("word"), r.get("origin")
        if not word or not origin:
            continue
        key = (word, origin)
        if key not in seen:
            seen.add(key)
            dataset.append({"word": word, "origin": origin})
        if is_high_confidence(r) and key not in seen_strict:
            seen_strict.add(key)
            strict.append({"word": word, "origin": origin})

    by_word = lambda d: (d["word"].lower(), d["origin"])
    dataset.sort(key=by_word)
    strict.sort(key=by_word)

    main = out_dir / "etimoloji.json"
    main.write_text(
        json.dumps(dataset, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    strict_path = out_dir / "etimoloji_yuksek_guven.json"
    strict_path.write_text(
        json.dumps(strict, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Kaynak bilgisiyle birlikte tam sürüm (denetim / hata ayıklama için).
    full = out_dir / "etimoloji_detayli.json"
    full.write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # CSV (Excel'de doğru açılması için BOM'lu UTF-8)
    csv_path = out_dir / "etimoloji.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["word", "origin"])
        writer.writerows([d["word"], d["origin"]] for d in dataset)

    # OCR şüpheli madde başlarının ayrı listesi (elle gözden geçirmek için).
    if quality:
        # Yalnız veri setine giren (kökeni olan) kayıtlar gözden geçirilmeye
        # değer; kökensiz kayıtlar zaten etimoloji.json'a girmiyor.
        flagged = [
            {
                "word": r["word"],
                "origin": r["origin"],
                "durum": r["dogrulama"],
                "oncelik": r.get("oncelik", 3),
                "oneri": r["oneri"],
                "doc": r["doc"],
                "page": r["page"],
                "context": r["context"][:200],
            }
            for r in rows
            if r.get("dogrulama") in {"supheli", "bozuk"}
            and r.get("word") and r.get("origin")
        ]
        flagged.sort(key=lambda d: (d["oncelik"], d["word"].lower()))
        (out_dir / "ocr_supheli.json").write_text(
            json.dumps(flagged, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        with (out_dir / "ocr_supheli.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as fh:
            w = csv.writer(fh)
            w.writerow(["oncelik", "word", "onerilen", "origin", "durum",
                        "diger_oneriler", "cilt", "sayfa"])
            for d in flagged:
                w.writerow([d["oncelik"], d["word"],
                            d["oneri"][0] if d["oneri"] else "",
                            d["origin"], d["durum"],
                            " | ".join(d["oneri"][1:]), d["doc"], d["page"]])
        quality["gozden_gecirilecek"] = len(flagged)

    stats = report.build(rows, dataset, strict)
    stats["yoruma_acik"] = len(dataset) - len(strict)
    if quality:
        stats["madde_basi_denetimi"] = quality
    report.write(out_dir, stats, quality or None)

    log("\nYazıldı:")
    log(f"  {main}   ({len(dataset)} kayıt)")
    log(f"  {strict_path}   ({len(strict)} kayıt)")
    log(f"  {csv_path}")
    log(f"  {full}")
    if quality:
        log(f"  {out_dir / 'ocr_supheli.json'} / .csv")
    log(f"  {out_dir / 'istatistik.json'}")
    log(f"  {out_dir / 'OZET.md'}")
    log("")
    log(report.to_console(stats, quality or None))
    return stats

