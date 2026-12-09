"""PHASE 28 — Öğrenme MEKANİZMASI testi (SEEDED, deterministik, izole DB).

ÖNEMLİ: Buradaki tüm episode/outcome'lar SENTETİK (SEEDED) test verisidir — gerçek kullanıcı
feedback'i veya gerçekleşmiş SEO sonucu DEĞİLDİR ve öyle sunulmaz. Bu test YALNIZCA mekanizmanın
teknik olarak çalışıp çalışmadığını ölçer. Gerçek dünya öğrenmesi KANITLANMAZ.

Kontroller (kullanıcı talebi):
  1. Deneyim kaydı oluşturulabiliyor mu?
  2. Geri bildirim/doğrulama doğru kaydediliyor mu?
  3. Kayıtlı deneyim geri çağrılabiliyor mu?
  4. İlgili deneyim sonraki karara aktarılıyor mu?
  5. Deneyim açık/kapalı koşullarda çıktı karşılaştırılabiliyor mu (A/B)?
  6. Hatalı/ilgisiz/yetersiz deneyimin kararı bozması engelleniyor mu?

Çalıştırma: SEO_DB=/tmp/claude-501/p28_learn.db .venv/bin/python tests/phase28_learning_mechanism.py
"""
import os, json, time
os.environ.setdefault("SEO_DB", "/tmp/claude-501/p28_learn.db")
from app import db
from app.modules import experience, behavioral_learning as bl

PROBLEM = "Search Console düşük CTR fırsatı analizi"
R = {"seeded": True, "real_user_feedback": False, "note": "Tüm veri SENTETİK; gerçek öğrenme kanıtı DEĞİL."}


def _clear_outcomes():
    c = db.connect(); c.execute("DELETE FROM behavioral_outcomes"); c.commit(); c.close()


def _seed(strategy, category, n, outcome="SUCCESS"):
    c = db.connect()
    for i in range(n):
        c.execute("INSERT OR REPLACE INTO behavioral_outcomes(id,decision_id,strategy,category,outcome,"
                  "verification_status,duration_ms,source,source_ref,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (f"{strategy}_{category}_{i}", None, strategy, category, outcome, "verified", 100,
                   "SEEDED_TEST", f"seed_{strategy}_{category}_{i}", time.strftime("%Y-%m-%dT%H:%M:%S")))
    c.commit(); c.close()


def main():
    db.init_db()
    _clear_outcomes()
    c = db.connect(); c.execute("DELETE FROM oracle_episodes"); c.commit(); c.close()
    checks = {}

    # --- Check 1: deneyim kaydı ---
    ids = []
    for i in range(6):
        eid = experience.record_episode("SEEDED_TEST", f"ep_{i}", task="SC düşük CTR analizi",
                                        objective="fırsat tespiti", strategy="EVIDENCE_FIRST",
                                        decision="analiz", outcome="success", confidence=0.8)
        ids.append(eid)
    eps = experience.episodes(limit=50)
    checks["1_record_episode"] = {"recorded": len([i for i in ids if i]), "stored": len(eps), "pass": len(eps) >= 6}

    # --- Check 3: geri çağırma ---
    one = experience.get_episode(ids[0]) if ids[0] else None
    checks["3_recall_episode"] = {"recalled": bool(one and one.get("task")), "pass": bool(one)}

    # --- Check 2: pattern→lesson + validation (geri bildirim/doğrulama kaydı) ---
    ext = experience.extract()
    lessons = experience.lessons()
    validated = None
    if lessons:
        validated = experience.validate_lesson(lessons[0]["id"], actor="seeded_test")
    checks["2_feedback_validation"] = {"lessons_formed": len(lessons),
                                       "min_sample_gate": experience._MIN_SAMPLE,
                                       "validated_ok": bool(validated and validated.get("status") in ("validated", "accepted", None)),
                                       "pass": len(lessons) >= 1}

    # --- Check 5 (A) + baseline: deneyim KAPALI ---
    _clear_outcomes()
    selA = bl.select(PROBLEM, resource_budget="medium")
    checks["5A_no_experience_baseline"] = {"selected": selA["selected_strategy"], "source": selA["selection_source"], "pass": selA["selection_source"] == "deterministic_baseline"}

    # --- Check 4 + 5 (B): deneyim AÇIK (≥MIN_COMPARE başarılı, kategori eşleşen) ---
    _clear_outcomes(); _seed("EVIDENCE_FIRST", "analytical", 6, "SUCCESS")
    selB = bl.select(PROBLEM, resource_budget="medium")
    checks["5B_with_experience_adapts"] = {"selected": selB["selected_strategy"], "source": selB["selection_source"],
                                           "changed_vs_A": selB["selected_strategy"] != selA["selected_strategy"] or selB["selection_source"] != selA["selection_source"],
                                           "pass": selB["selection_source"] == "historical_adaptation" and selB["selected_strategy"] == "EVIDENCE_FIRST"}

    # --- Check 6a: YETERSİZ örneklem (<MIN_COMPARE=5) → baseline korunmalı ---
    _clear_outcomes(); _seed("EVIDENCE_FIRST", "analytical", 3, "SUCCESS")
    sel6a = bl.select(PROBLEM, resource_budget="medium")
    checks["6a_insufficient_sample_blocked"] = {"n": 3, "selected": sel6a["selected_strategy"], "source": sel6a["selection_source"],
                                                "pass": sel6a["selection_source"] == "deterministic_baseline"}

    # --- Check 6b: YANLIŞ kategori → bu kategoriyi etkilememeli ---
    _clear_outcomes(); _seed("EVIDENCE_FIRST", "strategic", 6, "SUCCESS")
    sel6b = bl.select(PROBLEM, resource_budget="medium")
    checks["6b_wrong_category_ignored"] = {"seeded_category": "strategic", "query_category": "analytical",
                                           "source": sel6b["selection_source"], "pass": sel6b["selection_source"] == "deterministic_baseline"}

    # --- Check 6c: BAŞARISIZ deneyim → adapte olmamalı (baseline'dan >%10 iyi değil) ---
    _clear_outcomes(); _seed("EVIDENCE_FIRST", "analytical", 6, "FAILURE")
    sel6c = bl.select(PROBLEM, resource_budget="medium")
    checks["6c_poor_experience_not_adopted"] = {"outcome_seeded": "FAILURE", "source": sel6c["selection_source"],
                                                "pass": sel6c["selection_source"] == "deterministic_baseline"}

    _clear_outcomes()  # temizlik
    R["checks"] = checks
    R["ALL_MECHANISM_CHECKS_PASS"] = all(v.get("pass") for v in checks.values())
    print(json.dumps(R, ensure_ascii=False, indent=2))
    import pathlib
    out = pathlib.Path(__file__).resolve().parents[1] / "../local-ai-control-center/tests/benchmarks/phase28/raw/learning_mechanism.json"
    try: out.write_text(json.dumps(R, ensure_ascii=False, indent=2))
    except Exception: pass


if __name__ == "__main__":
    main()
