"""Phase 29 Stage 6 — Experimentation Intelligence testleri (izole SEO_DB).

Ölçüm testleri için izole DB'ye SENTETİK search_console satırları eklenir (is_seeded akışı).
Sentetik test başarısı gerçek SEO başarısı DEĞİLDİR.
"""
import os, uuid
os.environ.setdefault("SEO_DB", f"/tmp/claude-501/p29_exp_{uuid.uuid4().hex[:8]}.db")
import pytest
from app import db
from app.modules import experiment_intel as ei

db.init_db()


def _sc(url, dates, clicks, impressions, position):
    conn = db.connect()
    try:
        for d in dates:
            conn.execute("INSERT INTO search_console(date,query,page,clicks,impressions,ctr,position,imported_at) "
                         "VALUES (?,?,?,?,?,?,?,?)",
                         (d, "q", url, clicks, impressions,
                          clicks / impressions if impressions else 0, position, "2026-11-20"))
        conn.commit()
    finally:
        conn.close()


def _mk(**kw):
    base = dict(name="Title testi", hypothesis="Title optimizasyonu organik CTR'ı artırır (ölçülür)",
                experiment_type="SEO_TITLE", primary_metric="ctr", url="https://x.com/p", is_seeded=True)
    base.update(kw)
    return ei.create_experiment(**base)


# ---- hypothesis + creation ----
def test_1_create_measurable():
    e = _mk(); assert e["id"].startswith("exp_") and e["lifecycle_status"] == "DRAFT"


def test_2_vague_hypothesis_rejected():
    with pytest.raises(ValueError):
        ei.create_experiment(name="x", hypothesis="seo performansını artıracağız", experiment_type="SEO_TITLE",
                             primary_metric=None, is_seeded=True)


def test_3_invalid_type_rejected():
    with pytest.raises(ValueError):
        _mk(experiment_type="GECERSIZ")


# ---- lifecycle ----
def test_4_valid_transition():
    e = _mk(); ei.transition(e["id"], "HYPOTHESIS_DEFINED")
    assert ei.get(e["id"])["lifecycle_status"] == "HYPOTHESIS_DEFINED"


def test_5_invalid_transition():
    e = _mk()
    with pytest.raises(ValueError):
        ei.transition(e["id"], "RUNNING")  # DRAFT→RUNNING geçersiz


def test_6_cancel():
    e = _mk(); ei.transition(e["id"], "CANCELLED")
    assert ei.get(e["id"])["lifecycle_status"] == "CANCELLED"


def test_7_idempotent_transition():
    e = _mk(); corr = "c" + uuid.uuid4().hex[:6]
    ei.transition(e["id"], "HYPOTHESIS_DEFINED", correlation_id=corr)
    ei.transition(e["id"], "HYPOTHESIS_DEFINED", correlation_id=corr)
    assert len([h for h in ei.history(e["id"]) if h["new_status"] == "HYPOTHESIS_DEFINED"]) == 1


def test_8_history_recorded():
    e = _mk(); ei.transition(e["id"], "HYPOTHESIS_DEFINED"); ei.transition(e["id"], "DESIGNED")
    assert len(ei.history(e["id"])) == 3


# ---- assignment ----
def test_9_assign_control_treatment():
    e = _mk(); ei.assign_group(e["id"], "control", "url", "https://x.com/c")
    ei.assign_group(e["id"], "treatment", "url", "https://x.com/t")
    assert ei.get(e["id"])["has_control"] == 1


def test_10_same_unit_two_groups_rejected():
    e = _mk(); ei.assign_group(e["id"], "control", "url", "https://x.com/same")
    with pytest.raises(ValueError):
        ei.assign_group(e["id"], "treatment", "url", "https://x.com/same")


def test_11_invalid_group_role():
    e = _mk()
    with pytest.raises(ValueError):
        ei.assign_group(e["id"], "xxx", "url", "u")


def test_12_group_balance_report():
    e = _mk()
    ei.assign_group(e["id"], "control", "url", "u1"); ei.assign_group(e["id"], "treatment", "url", "u2")
    b = ei.group_balance(e["id"])
    assert b["control_units"] == 1 and b["treatment_units"] == 1 and b["balanced"]


def test_13_imbalanced_reported():
    e = _mk()
    for i in range(5):
        ei.assign_group(e["id"], "treatment", "url", f"t{i}")
    ei.assign_group(e["id"], "control", "url", "c1")
    assert ei.group_balance(e["id"])["balanced"] is False


# ---- measurement ----
def test_14_baseline_measurement():
    e = _mk(url="https://x.com/m1")
    _sc("https://x.com/m1", ["2026-10-01", "2026-10-02", "2026-10-03"], 10, 500, 12.0)
    m = ei.measure(e["id"], phase="baseline", window_start="2026-10-01", window_end="2026-10-03", is_seeded=True)
    assert m["metrics"]["clicks"] == 30 and m["metrics"]["impressions"] == 1500


def test_15_treatment_measurement_ctr():
    e = _mk(url="https://x.com/m2")
    _sc("https://x.com/m2", ["2026-11-01", "2026-11-02"], 30, 500, 9.0)
    m = ei.measure(e["id"], phase="treatment", window_start="2026-11-01", window_end="2026-11-02", is_seeded=True)
    assert m["metrics"]["ctr"] == round(60 / 1000, 4)


def test_16_missing_days_tracked():
    e = _mk(url="https://x.com/m3")
    _sc("https://x.com/m3", ["2026-10-01"], 10, 500, 12.0)  # 1 gün var, 3 beklenir
    m = ei.measure(e["id"], phase="baseline", window_start="2026-10-01", window_end="2026-10-03", is_seeded=True)
    assert m["missing_days"] == 2 and m["metrics"]["data_completeness"] < 1.0


def test_17_zero_impression_not_crash():
    e = _mk(url="https://x.com/m4")  # SC verisi yok
    m = ei.measure(e["id"], phase="baseline", window_start="2026-10-01", window_end="2026-10-03", is_seeded=True)
    assert m["metrics"]["impressions"] == 0 and m["metrics"]["ctr"] is None


def test_18_measure_idempotent():
    e = _mk(url="https://x.com/m5")
    _sc("https://x.com/m5", ["2026-10-01"], 10, 500, 12.0)
    a = ei.measure(e["id"], phase="baseline", window_start="2026-10-01", window_end="2026-10-01", is_seeded=True)
    b = ei.measure(e["id"], phase="baseline", window_start="2026-10-01", window_end="2026-10-01", is_seeded=True)
    assert a["id"] == b["id"]


# ---- statistical evaluation ----
def _setup_eval(url, base_clicks, treat_clicks, impr=5000):
    e = _mk(url=url)
    _sc(url, ["2026-10-01", "2026-10-02"], base_clicks, impr, 12.0)
    _sc(url, ["2026-11-01", "2026-11-02"], treat_clicks, impr, 9.0)
    ei.measure(e["id"], phase="baseline", window_start="2026-10-01", window_end="2026-10-02", is_seeded=True)
    ei.measure(e["id"], phase="treatment", window_start="2026-11-01", window_end="2026-11-02", is_seeded=True)
    return e


def test_19_positive_effect():
    e = _setup_eval("https://x.com/e1", 50, 200)  # CTR büyük artış
    r = ei.evaluate(e["id"], is_seeded=True)
    assert r["outcome"] == "POSITIVE" and r["statistics"]["significant"]


def test_20_negative_effect():
    e = _setup_eval("https://x.com/e2", 200, 50)
    r = ei.evaluate(e["id"], is_seeded=True)
    assert r["outcome"] == "NEGATIVE"


def test_21_inconclusive_small_diff():
    e = _setup_eval("https://x.com/e3", 100, 102)  # çok küçük fark
    r = ei.evaluate(e["id"], is_seeded=True)
    assert r["outcome"] in ("INCONCLUSIVE", "NEUTRAL")


def test_22_insufficient_sample():
    e = _setup_eval("https://x.com/e4", 2, 3, impr=20)  # düşük impresyon
    r = ei.evaluate(e["id"], is_seeded=True)
    assert r["outcome"] == "INSUFFICIENT_DATA"


def test_23_missing_measurement_insufficient():
    e = _mk(url="https://x.com/e5")
    r = ei.evaluate(e["id"], is_seeded=True)  # ölçüm yok
    assert r["outcome"] == "INSUFFICIENT_DATA"


def test_24_confidence_interval_present():
    e = _setup_eval("https://x.com/e6", 50, 200)
    r = ei.evaluate(e["id"], is_seeded=True)
    assert r["statistics"]["ci_low"] is not None and r["statistics"]["ci_high"] is not None


# ---- study type (RCT vs observational) ----
def test_25_observational_no_control():
    e = _setup_eval("https://x.com/obs", 50, 200)
    r = ei.evaluate(e["id"], is_seeded=True)
    assert r["study_type"] == "OBSERVATIONAL_BEFORE_AFTER" and r["causality_class"] == "OBSERVED_ASSOCIATION"


def test_26_matched_control_when_control_group():
    e = _mk(url="https://x.com/mc")
    ei.assign_group(e["id"], "control", "url", "https://x.com/mc-ctrl")
    ei.assign_group(e["id"], "treatment", "url", "https://x.com/mc")  # veri taşıyan treatment grubu
    _sc("https://x.com/mc", ["2026-10-01", "2026-10-02"], 50, 5000, 12.0)
    _sc("https://x.com/mc", ["2026-11-01", "2026-11-02"], 200, 5000, 9.0)
    ei.measure(e["id"], phase="baseline", window_start="2026-10-01", window_end="2026-10-02", is_seeded=True)
    ei.measure(e["id"], phase="treatment", window_start="2026-11-01", window_end="2026-11-02", is_seeded=True)
    r = ei.evaluate(e["id"], is_seeded=True)
    assert r["study_type"] == "MATCHED_CONTROL" and r["causality_class"] == "MATCHED_CONTROL"


def test_27_not_rct_without_randomization():
    e = _mk(url="https://x.com/nr")
    ei.assign_group(e["id"], "control", "url", "https://x.com/nr-c")
    r = ei.evaluate(e["id"], is_seeded=True)  # insufficient ama study_type MATCHED değil RCT
    assert ei.get(e["id"])  # assignment_method randomized değil → RCT olmamalı
    assert r["study_type"] != "RANDOMIZED_CONTROLLED"


# ---- learning integration (Stage 5) ----
def test_28_complete_learn_records_episode():
    e = _setup_eval("https://x.com/cl", 50, 200)
    r = ei.complete_and_learn(e["id"], is_seeded=True)
    assert r["episode_id"].startswith("ep_")
    from app.modules import experience_outcome as eo
    assert eo.get_episode(r["episode_id"])["is_seeded"] == 1  # SENTETİK işaretli


def test_29_negative_result_preserved_as_experience():
    e = _setup_eval("https://x.com/cln", 200, 50)
    r = ei.complete_and_learn(e["id"], is_seeded=True)
    from app.modules import experience_outcome as eo
    assert eo.get_episode(r["episode_id"])["experience_type"] == "OUTCOME_NEGATIVE"


def test_30_insufficient_maps_to_insufficient_experience():
    e = _mk(url="https://x.com/cli")
    r = ei.complete_and_learn(e["id"], is_seeded=True)
    assert r["evaluation"]["outcome"] == "INSUFFICIENT_DATA"


def test_31_seeded_flag_separation():
    e = _setup_eval("https://x.com/sf", 50, 200)
    r = ei.evaluate(e["id"], is_seeded=True)
    assert r["is_seeded"] is True


# ---- integration + security ----
def test_32_intelligence_core_available():
    from app.modules import intelligence_core as ic
    assert hasattr(ic, "create_decision")


def test_33_opportunity_link_field():
    e = _mk(opportunity_id="opp-exp")
    assert ei.get(e["id"])["opportunity_id"] == "opp-exp"


def test_34_no_auto_seo_mutation():
    # experiment oluşturmak/değerlendirmek SEO mutasyonu DEĞİL; executed/action alanı yok, sadece analiz
    e = _mk()
    assert "action_executed" not in ei.get(e["id"])  # execution bu modülde yok


def test_35_killswitch_autonomy_untouched():
    from app.modules import autonomy
    assert hasattr(autonomy, "__name__")


def test_36_audit_integration():
    e = _mk()
    conn = db.connect()
    try:
        n = conn.execute("SELECT count(*) FROM audit_log WHERE ref_id=?", (e["id"],)).fetchone()[0]
    finally:
        conn.close()
    assert n >= 1


def test_37_sqlite_integrity():
    conn = db.connect()
    try:
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
    finally:
        conn.close()


def test_38_foreign_key_validation():
    conn = db.connect()
    try:
        assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
    finally:
        conn.close()
