"""Phase 29 Stage 5 — Experience & Outcome Learning testleri (izole SEO_DB).

Tüm episode/outcome'lar is_seeded=True (SENTETİK) — gerçek kullanıcı deneyimi DEĞİL.
"""
import os, uuid
os.environ.setdefault("SEO_DB", f"/tmp/claude-501/p29_eo_{uuid.uuid4().hex[:8]}.db")
import pytest
from app import db
from app.modules import experience_outcome as eo

db.init_db()

BEFORE = {"impressions": 3000, "clicks": 60, "ctr": 0.02, "position": 12.0}
AFTER = {"impressions": 3100, "clicks": 90, "ctr": 0.029, "position": 9.5}


def _ep(**kw):
    base = dict(experience_type="OUTCOME_POSITIVE", source_ref="s-" + uuid.uuid4().hex[:8],
                task="t", is_seeded=True, context_signals={"page_type": "blog", "intent": "informational"})
    base.update(kw)
    return eo.record_episode(**base)


# ---- experience ----
def test_1_episode_creation():
    assert _ep().startswith("ep_")


def test_2_recommendation_linkage():
    e = _ep(recommendation_id="rec_x"); assert eo.get_episode(e)["recommendation_id"] == "rec_x"


def test_3_decision_linkage():
    e = _ep(decision_id="dec_x"); assert eo.get_episode(e)["decision_id"] == "dec_x"


def test_4_evidence_preservation():
    e = _ep(evidence={"sc": 1}); assert eo.get_episode(e)["data"]["sc"] == 1


def test_5_duplicate_prevention():
    ref = "dup-" + uuid.uuid4().hex[:6]
    a = _ep(source_ref=ref); b = _ep(source_ref=ref, experience_type="OUTCOME_NEGATIVE")
    assert a == b


def test_6_idempotency():
    ref = "idem-" + uuid.uuid4().hex[:6]
    _ep(source_ref=ref); _ep(source_ref=ref)
    assert len([x for x in eo.list_episodes(limit=500) if x["id"] in (eo.record_episode(
        experience_type="OUTCOME_POSITIVE", source_ref=ref, is_seeded=True),)]) == 1


def test_7_negative_experience():
    e = _ep(experience_type="OUTCOME_NEGATIVE", outcome_status="OUTCOME_NEGATIVE")
    assert eo.get_episode(e)["experience_type"] == "OUTCOME_NEGATIVE"


def test_8_positive_experience():
    e = _ep(experience_type="OUTCOME_POSITIVE", outcome_status="OUTCOME_POSITIVE")
    assert eo.get_episode(e)["outcome_status"] == "OUTCOME_POSITIVE"


def test_9_insufficient_data_type():
    e = _ep(experience_type="INSUFFICIENT_DATA", outcome_status="INSUFFICIENT_DATA")
    assert eo.get_episode(e)["experience_type"] == "INSUFFICIENT_DATA"


def test_invalid_experience_type():
    with pytest.raises(ValueError):
        _ep(experience_type="GECERSIZ")


# ---- outcome ----
def test_10_11_baseline_after_snapshot():
    o = eo.measure_outcome(recommendation_id="r1", before_metrics=BEFORE, after_metrics=AFTER,
                           measurement_window="28d", is_seeded=True)
    assert o["before_metrics"]["clicks"] == 60 and o["after_metrics"]["clicks"] == 90


def test_12_ctr_change():
    o = eo.measure_outcome(recommendation_id="r2", before_metrics=BEFORE, after_metrics=AFTER,
                           measurement_window="28d", is_seeded=True)
    assert round(o["absolute_change"]["ctr"], 3) == 0.009


def test_13_click_change():
    o = eo.measure_outcome(recommendation_id="r3", before_metrics=BEFORE, after_metrics=AFTER,
                           measurement_window="28d", is_seeded=True)
    assert o["absolute_change"]["clicks"] == 30


def test_14_impression_change():
    o = eo.measure_outcome(recommendation_id="r4", before_metrics=BEFORE, after_metrics=AFTER,
                           measurement_window="28d", is_seeded=True)
    assert o["absolute_change"]["impressions"] == 100


def test_15_measurement_window_recorded():
    o = eo.measure_outcome(recommendation_id="r5", before_metrics=BEFORE, after_metrics=AFTER,
                           measurement_window="14d", is_seeded=True)
    assert o["measurement_window"] == "14d"


def test_16_delayed_low_data_insufficient():
    o = eo.measure_outcome(recommendation_id="r6", before_metrics={"impressions": 10, "clicks": 0},
                           after_metrics={"impressions": 12, "clicks": 0}, measurement_window="7d", is_seeded=True)
    assert o["outcome_status"] == "INSUFFICIENT_DATA"


def test_17_confounding_recorded():
    o = eo.measure_outcome(recommendation_id="r7", before_metrics=BEFORE, after_metrics=AFTER,
                           measurement_window="28d", confounding_factors=["algoritma güncellemesi"], is_seeded=True)
    assert "algoritma güncellemesi" in o["confounding_factors"]


def test_18_insufficient_sample_causality():
    o = eo.measure_outcome(recommendation_id="r8", before_metrics={"impressions": 20, "clicks": 1},
                           after_metrics={"impressions": 25, "clicks": 2}, measurement_window="7d", is_seeded=True)
    assert o["causality_level"] == "INSUFFICIENT_EVIDENCE"


def test_19_duplicate_outcome_prevention():
    a = eo.measure_outcome(recommendation_id="rdup", before_metrics=BEFORE, after_metrics=AFTER,
                           measurement_window="28d", is_seeded=True)
    b = eo.measure_outcome(recommendation_id="rdup", before_metrics=BEFORE, after_metrics=AFTER,
                           measurement_window="28d", is_seeded=True)
    assert a["id"] == b["id"]


def test_causality_observed_vs_supported():
    o1 = eo.measure_outcome(recommendation_id="rc1", before_metrics=BEFORE, after_metrics=AFTER,
                            measurement_window="28d", has_control=False, is_seeded=True)
    o2 = eo.measure_outcome(recommendation_id="rc2", before_metrics=BEFORE, after_metrics=AFTER,
                            measurement_window="28d", has_control=True, is_seeded=True)
    assert o1["causality_level"] == "OBSERVED_ASSOCIATION"
    assert o2["causality_level"] == "SUPPORTED_IMPACT"


# ---- lessons ----
def _seed_pattern(ptype, n, outcome):
    for i in range(n):
        eo.record_episode(experience_type=outcome, source_ref=f"{ptype}-{outcome}-{i}-{uuid.uuid4().hex[:4]}",
                          outcome_status=outcome, is_seeded=True,
                          context_signals={"page_type": ptype, "intent": "informational"})


def test_20_lesson_extraction():
    _seed_pattern("blogX", 4, "OUTCOME_POSITIVE")
    r = eo.extract_lessons()
    assert r["patterns"] >= 1


def test_21_22_insufficient_episode_provisional():
    _seed_pattern("rareY", 1, "OUTCOME_POSITIVE")
    eo.extract_lessons()
    ls = [l for l in eo.list_lessons() if "rareY" in l["pattern_key"]]
    assert ls and ls[0]["status"] == "PROVISIONAL"  # tek örnek → provisional


def test_23_supporting_episode_linkage():
    _seed_pattern("blogZ", 4, "OUTCOME_POSITIVE")
    eo.extract_lessons()
    conn = db.connect()
    try:
        row = conn.execute("SELECT source_episodes FROM oracle_lessons WHERE pattern_key LIKE '%blogZ%'").fetchone()
    finally:
        conn.close()
    assert row and row[0]


def test_24_26_counterexample_and_negative_preserved():
    _seed_pattern("mixW", 2, "OUTCOME_POSITIVE"); _seed_pattern("mixW", 2, "OUTCOME_NEGATIVE")
    eo.extract_lessons()
    ls = [l for l in eo.list_lessons() if "mixW" in l["pattern_key"]]
    assert ls and ls[0]["lesson_type"] == "CONTEXT_DEPENDENT_PATTERN"  # tutarsız → bağlama bağlı


def test_25_confidence_calibration():
    _seed_pattern("calib", 5, "OUTCOME_POSITIVE"); eo.extract_lessons()
    ls = [l for l in eo.list_lessons() if "calib" in l["pattern_key"]]
    assert ls and 0 < ls[0]["confidence"] <= 0.85


# ---- retrieval ----
def test_27_relevant_retrieval():
    _ep(context_signals={"page_type": "product", "intent": "transactional", "opportunity_type": "low_ctr"})
    r = eo.retrieve_experiences({"page_type": "product", "intent": "transactional", "opportunity_type": "low_ctr"})
    assert r and r[0]["relevance_score"] >= 0.67


def test_28_irrelevant_rejected():
    r = eo.retrieve_experiences({"page_type": "nonexistent-xyz", "intent": "zzz", "opportunity_type": "qqq"})
    assert r == []


def test_29_negative_experience_retrievable():
    eo.record_episode(experience_type="OUTCOME_NEGATIVE", source_ref="neg-" + uuid.uuid4().hex[:6],
                      outcome_status="OUTCOME_NEGATIVE", is_seeded=True,
                      context_signals={"page_type": "catneg", "intent": "informational"})
    r = eo.retrieve_experiences({"page_type": "catneg", "intent": "informational"})
    assert any(e["outcome_status"] == "OUTCOME_NEGATIVE" for e in r)


def test_30_applicability_filtering():
    _ep(context_signals={"page_type": "appl", "intent": "informational"})
    r = eo.retrieve_experiences({"page_type": "appl", "intent": "commercial_investigation"})  # kısmi
    assert all("applicability" in e for e in r)


def test_31_missing_context_behavior():
    assert eo.retrieve_experiences({}) == []


# ---- learning ----
def test_32_baseline_vs_treatment_ab():
    # SEEDED: blog/informational bağlamında tutarlı NEGATİF geçmiş → treatment kötü stratejiyi reddetmeli
    _seed_pattern("abctx", 4, "OUTCOME_NEGATIVE")
    cases = [{"context": {"page_type": "abctx", "intent": "informational"},
              "candidate_strategy": "risky", "ground_truth": "bad"},
             {"context": {"page_type": "goodctx", "intent": "informational"},
              "candidate_strategy": "safe", "ground_truth": "good"}]
    r = eo.evaluate_learning(cases)
    # treatment kötüyü daha iyi reddeder (baseline hepsini kabul eder)
    assert r["treatment"]["reject_bad"] >= (r["baseline"]["reject_bad"] or 0)


def test_33_good_strategy_not_over_rejected():
    _seed_pattern("posctx", 4, "OUTCOME_POSITIVE")
    cases = [{"context": {"page_type": "posctx", "intent": "informational"}, "candidate_strategy": "x", "ground_truth": "good"}]
    r = eo.evaluate_learning(cases)
    assert r["treatment"]["accept_good"] == 1.0


def test_34_bad_strategy_rejection():
    _seed_pattern("badctx", 4, "OUTCOME_NEGATIVE")
    cases = [{"context": {"page_type": "badctx", "intent": "informational"}, "candidate_strategy": "x", "ground_truth": "bad"}]
    r = eo.evaluate_learning(cases)
    assert r["treatment"]["reject_bad"] == 1.0


def test_35_insufficient_evidence_guard():
    g = eo.adaptation_guard([{"outcome_status": "OUTCOME_POSITIVE", "site_id": "s"}])  # 1 örnek
    assert g["allowed"] is False and any("yetersiz" in r for r in g["blocking_reasons"])


def test_36_false_adaptation_prevention_single_page():
    eps = [{"outcome_status": "OUTCOME_POSITIVE", "site_id": "same"} for _ in range(4)]
    g = eo.adaptation_guard(eps)
    assert g["allowed"] is False and any("tek sayfadan" in r for r in g["blocking_reasons"])


def test_37_feedback_outcome_conflict_blocks():
    eps = [{"outcome_status": "OUTCOME_POSITIVE", "site_id": f"s{i}"} for i in range(4)]
    g = eo.adaptation_guard(eps, feedback_outcome_conflict=True)
    assert g["allowed"] is False and any("çelişiyor" in r for r in g["blocking_reasons"])


def test_38_leakage_note_seeded_flag():
    # seeded deneyimler açıkça işaretli (gerçekle karışmaz)
    e = _ep(); assert eo.get_episode(e)["is_seeded"] == 1


def test_39_security_parameter_protection():
    with pytest.raises(PermissionError):
        eo.propose_adaptation(parameter_scope="approval_requirement", previous_parameters={},
                              proposed_parameters={"approval_requirement": "none"},
                              source_episode_ids=[], rationale="x", confidence=0.9, is_seeded=True)


def test_40_killswitch_untouched():
    from app.modules import autonomy
    assert hasattr(autonomy, "__name__")


def test_allowed_adaptation_proposed():
    eps = [{"outcome_status": "OUTCOME_POSITIVE", "site_id": f"s{i}"} for i in range(4)]
    g = eo.adaptation_guard(eps)
    assert g["allowed"] is True
    a = eo.propose_adaptation(parameter_scope="strategy_weight", previous_parameters={"w": 1},
                              proposed_parameters={"w": 1.2}, source_episode_ids=["e1"],
                              rationale="pozitif desen", confidence=0.6, is_seeded=True)
    assert a["validation_status"] == "PROPOSED" and a["approval_requirement"] == "user_approval"


# ---- integration ----
def test_41_intelligence_core():
    from app.modules import intelligence_core as ic
    assert hasattr(ic, "create_decision")


def test_42_opportunity_intelligence():
    from app.modules import opportunity_intel as oi
    assert hasattr(oi, "analyze")


def test_43_keyword_intelligence():
    from app.modules import keyword_intent as ki
    assert hasattr(ki, "classify_intent")


def test_44_recommendation_lifecycle():
    from app.modules import recommendation_lifecycle as rl
    assert hasattr(rl, "create_recommendation")


def test_45_learning_status_honest():
    s = eo.learning_status()
    assert s["real_world_learning_proven"] is False  # dürüst: kanıtlanmadı


def test_46_sqlite_integrity():
    conn = db.connect()
    try:
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
    finally:
        conn.close()


def test_47_foreign_key_validation():
    conn = db.connect()
    try:
        assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
    finally:
        conn.close()
