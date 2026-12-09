"""Phase 27 — Türkçe retrieval A/B (YEREL, ücretsiz; yeni model yok).

nomic-embed-text BASELINE olarak korunur. Embedding bir kez üretilir (korpus + sorgu),
sonra YALNIZ keyword normalizasyonu ve hibrit ağırlık varyantları yeniden hesaplanır
(hızlı, tek embedding geçişi). Amaç: Türkçe R@5'i gerilemeye yol açmadan artıracak
yerel bir ayar var mı? Gerilersen varyant REDDEDİLİR.

Çalıştırma (model ısıtılmış, servisler kapalı):
  LACC_DB=/tmp/claude-501/p27_ab.db .venv/bin/python tests/benchmarks/phase27/turkish_ab.py
"""
from __future__ import annotations
import asyncio, json, re, statistics, sys, pathlib
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_v2 import build


def kw_base(query, text):
    qt = {w for w in re.findall(r"\w+", query.lower()) if len(w) > 2}
    if not qt: return 0.0
    tt = set(re.findall(r"\w+", text.lower()))
    return len(qt & tt) / len(qt)


def _tr(s):  # güvenli TR normalizasyonu: İ->i, combining-dot sil (İ yalnız Türkçe; İngilizce'yi bozmaz)
    return s.replace("İ", "i").lower().replace("̇", "")


def kw_tr(query, text):
    qt = {w for w in re.findall(r"\w+", _tr(query)) if len(w) > 2}
    if not qt: return 0.0
    tt = set(re.findall(r"\w+", _tr(text)))
    return len(qt & tt) / len(qt)


_SUF = ("larında", "lerinde", "ları", "leri", "ında", "inde", "unda", "ünde",
        "dan", "den", "tan", "ten", "lar", "ler", "nın", "nin", "nun", "nün",
        "ın", "in", "un", "ün", "da", "de", "ta", "te", "ya", "ye", "yı", "yi")


def _stem(w):
    for s in _SUF:
        if len(w) > len(s) + 2 and w.endswith(s):
            return w[: -len(s)]
    return w


def kw_tr_stem(query, text):
    qt = {_stem(w) for w in re.findall(r"\w+", _tr(query)) if len(w) > 2}
    if not qt: return 0.0
    tt = {_stem(w) for w in re.findall(r"\w+", _tr(text))}
    return len(qt & tt) / len(qt)


def cosine(a, b):
    import math
    s = sum(x * y for x, y in zip(a, b)); na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return s / (na * nb)


async def main():
    from app import db, rag
    db.init_db()
    corpus, qs = build()
    name2did = {}
    for ckey, d in corpus.items():
        res = await rag.ingest(d["name"], d["kind"], d["text"], category=d["meta"], source="ab")
        name2did[d["name"]] = res["id"]  # rag document_id (chunk.document_id ile aynı)
    docs = rag.list_documents(); ragid2gold = {dc["id"]: name2did.get(dc["name"]) for dc in docs}
    conn = db.connect()
    rows = conn.execute("SELECT c.document_id,c.text,c.embedding,d.name FROM doc_chunks c "
                        "JOIN documents d ON d.id=c.document_id").fetchall()
    conn.close()
    chunks = [{"did": r["document_id"], "text": r["text"], "vec": json.loads(r["embedding"])} for r in rows]
    # her sorgu embedding'i bir kez
    qcache = {}
    for q in qs:
        if not q["expect_abstain"]:
            qcache[q["id"]] = await rag.embed_query(q["question"]) if hasattr(rag, "embed_query") \
                else await rag._client.embed(q["question"], rag.EMBED_MODEL)

    def eval_variant(kwfn, w_sem):
        per = {}
        for q in qs:
            if q["expect_abstain"]:
                continue
            qv = qcache[q["id"]]
            sc = []
            for ch in chunks:
                sem = cosine(qv, ch["vec"]); kw = kwfn(q["question"], ch["text"])
                sc.append((w_sem * sem + (1 - w_sem) * kw, ch["did"]))
            sc.sort(key=lambda x: -x[0])
            seen = []
            for _, did in sc:
                if did not in seen: seen.append(did)
                if len(seen) >= 5: break
            gold = {g for g in q["gold_doc_ids"]}
            golddids = {name2did[corpus[g]["name"]] for g in gold} if gold else set()
            r5 = len(golddids & set(seen[:5])) / len(golddids) if golddids else None
            per.setdefault(q["category"], []).append(r5)
        def a(xs): xs = [x for x in xs if x is not None]; return round(statistics.mean(xs), 3) if xs else None
        tr = a(per.get("3_turkish", []))
        allr = a([x for v in per.values() for x in v])
        return tr, allr

    variants = [
        ("baseline (kw.lower, 0.75)", kw_base, 0.75),
        ("tr-norm kw, 0.75", kw_tr, 0.75),
        ("tr-norm+stem kw, 0.75", kw_tr_stem, 0.75),
        ("tr-norm kw, 0.65", kw_tr, 0.65),
        ("tr-norm+stem kw, 0.60", kw_tr_stem, 0.60),
        ("tr-norm+stem kw, 0.50", kw_tr_stem, 0.50),
    ]
    print("=== TÜRKÇE A/B (nomic sabit, tek embedding geçişi) ===")
    print(f"{'variant':34s} {'TR_R@5':>8s} {'OVERALL_R@5':>12s}")
    out = []
    for name, fn, w in variants:
        tr, allr = eval_variant(fn, w)
        out.append({"variant": name, "turkish_r5": tr, "overall_r5": allr})
        print(f"{name:34s} {str(tr):>8s} {str(allr):>12s}")
    (HERE / "results_v2_turkish_ab.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
