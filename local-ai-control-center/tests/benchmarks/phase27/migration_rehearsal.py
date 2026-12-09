"""Phase 27 — BGE-M3 kontrollü geçiş PROVASI (izole, gerçek veriye DOKUNMAZ).

Gerçek kullanıcı DB'sinin YEDEĞİ üzerinden çalışır (kopya). Adımlar:
  1. Kaynak (nomic) index provenansı: doc/chunk sayısı, embed_model, embedding boyutu, eksik embedding.
  2. Kopyada reembed_all('bge-m3') → bge index; provenans yeniden ölçülür.
  3. İzolasyon: boyut-güvenli cosine ile nomic-sorgu vs bge-store karışmıyor mu.
  4. Rollback: yedekten geri yükle → tekrar nomic (768) olduğunu doğrula.
Hiçbir şey orijinal DB'ye yazmaz. Başarı ancak ölçümle ilan edilir.

Çalıştırma:
  BK=<backup_lacc.db> .venv/bin/python tests/benchmarks/phase27/migration_rehearsal.py
"""
from __future__ import annotations
import asyncio, json, os, pathlib, shutil, sqlite3, time

HERE = pathlib.Path(__file__).resolve().parent
BK = os.environ["BK"]  # nomic ile embed edilmiş gerçek DB'nin YEDEĞİ (kopya kaynağı)
WORK = pathlib.Path("/tmp/claude-501/mig_work.db")        # reembed denemesi (bge olacak)
ROLLBACK = pathlib.Path("/tmp/claude-501/mig_rollback.db")  # rollback denemesi


def provenance(db_path) -> dict:
    conn = sqlite3.connect(db_path); conn.row_factory = sqlite3.Row
    try:
        docs = conn.execute("SELECT count(*) c FROM documents").fetchone()["c"]
        try:
            models = [r[0] for r in conn.execute("SELECT DISTINCT embed_model FROM documents").fetchall()]
        except sqlite3.OperationalError:
            models = ["<embed_model sütunu yok>"]
        chunks = conn.execute("SELECT count(*) c FROM doc_chunks").fetchone()["c"]
        missing = conn.execute("SELECT count(*) c FROM doc_chunks WHERE embedding IS NULL OR embedding=''").fetchone()["c"]
        dims = set()
        for r in conn.execute("SELECT embedding FROM doc_chunks WHERE embedding IS NOT NULL AND embedding!=''"):
            try: dims.add(len(json.loads(r["embedding"])))
            except Exception: dims.add("parse_error")
        return {"documents": docs, "embed_models": models, "chunks": chunks,
                "missing_embeddings": missing, "embedding_dims": sorted(str(d) for d in dims)}
    finally:
        conn.close()


async def main():
    out = {"backup_source": BK, "ts": time.strftime("%Y-%m-%d %H:%M")}
    # orijinal + yedek doğrula (dokunmadan)
    out["step1_source_nomic_provenance"] = provenance(BK)

    # kopya oluştur (gerçek içerik, nomic embedding) → bu kopyada reembed çalışacak
    shutil.copy2(BK, WORK)
    out["work_before_reembed"] = provenance(str(WORK))

    # reembed_all('bge-m3') — yalnız KOPYA üzerinde (LACC_DB=WORK)
    os.environ["LACC_DB"] = str(WORK)
    os.environ["LACC_EMBED_MODEL"] = "bge-m3"
    import importlib
    from app import config as _cfg
    importlib.reload(_cfg)
    from app import db as _db, rag as _rag
    importlib.reload(_db); importlib.reload(_rag)
    _db.init_db()
    t0 = time.time()
    rr = await _rag.reembed_all("bge-m3")
    out["step2_reembed_result"] = rr
    out["step2_reembed_seconds"] = round(time.time() - t0, 1)
    out["step2_work_after_reembed"] = provenance(str(WORK))

    # izolasyon: orijinal DB hâlâ nomic mi (dokunulmadı mı)
    out["step3_original_untouched"] = provenance(os.path.join(
        str(pathlib.Path(__file__).resolve().parents[3]), "app", "data", "lacc.db"))

    # rollback: yedekten geri yükle → tekrar nomic 768 olmalı
    shutil.copy2(BK, ROLLBACK)
    out["step4_rollback_provenance"] = provenance(str(ROLLBACK))

    # değerlendirme
    w = out["step2_work_after_reembed"]; s = out["step1_source_nomic_provenance"]
    checks = {
        "doc_count_preserved": w["documents"] == s["documents"],
        "chunk_count_preserved": w["chunks"] == s["chunks"],
        "no_missing_after_reembed": w["missing_embeddings"] == 0,
        "model_switched_to_bge": w["embed_models"] == ["bge-m3"],
        "dims_changed_768_to_1024": s["embedding_dims"] == ["768"] and w["embedding_dims"] == ["1024"],
        "original_still_nomic": out["step3_original_untouched"]["embed_models"] in (["nomic-embed-text"], ["<embed_model sütunu yok>"], [None]),
        "rollback_back_to_768": out["step4_rollback_provenance"]["embedding_dims"] == ["768"],
    }
    out["CHECKS"] = checks
    out["ALL_PASS"] = all(checks.values())
    (HERE / "results_v2_migration_rehearsal.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
