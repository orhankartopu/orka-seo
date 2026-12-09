"""Oracle — Uçtan uca bütünleşik pipeline testi (izole SEO_DB).

Opportunity → Recommendation → Decision → feedback → Experience zincirinin GERÇEKTEN bağlandığını
kanıtlar (endpoint 200 değil, veri akışı). Sentetik veri; gerçek SEO sonucu DEĞİLDİR.
"""
import os
import uuid
import json

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/p_e2e_{uuid.uuid4().hex[:8]}.db")

from app import db
from app.modules import pipeline as pl
from app.modules import recommendation_lifecycle as rl
from app.modules import strategic_planner as sp
from app.modules import integration_metrics as im

db.init_db()
_TS = "2026-11-21T00:00:00+00:00"


def _opp(oid, otype="content_update", url="https://x.com/p", kw="wordpress seo",
         impressions=800, clicks=20, position=12.0, effort=2, status="inbox", empty=False):
    observed = {} if empty else {"impressions": impressions, "clicks": clicks, "position": position}
    ev = {"observed": observed}
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO opportunities(id,type,title,url,keywords,score,impact,effort,data_confidence,"
            "evidence,source,status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (oid, otype, f"{otype} fırsatı", url, kw, 50, 3, effort, "high",
             json.dumps(ev), "search_console", status, _TS))
        conn.commit()
    finally:
        conn.close()


# ---------- pipeline ----------
def test_1_opportunity_to_recommendation_and_decision():
    _opp("opp_e2e_1")
    res = pl.run_pipeline()
    assert res["recommendations_created_or_reused"] >= 1
    r = [x for x in res["results"] if x["opportunity_id"] == "opp_e2e_1"][0]
    assert r["created"] and r["recommendation_id"].startswith("rec_")
    rec = rl.get(r["recommendation_id"])
    assert rec["opportunity_id"] == "opp_e2e_1"          # Opportunity→Recommendation bağlandı
    assert rec["decision_id"]                             # Recommendation→Decision bağlandı
    assert rec["evidence"]                                # kanıt taşınıyor


def test_2_pipeline_idempotent():
    pl.run_pipeline(); pl.run_pipeline()
    conn = db.connect()
    try:
        n = conn.execute("SELECT COUNT(*) FROM ai_recommendations WHERE opportunity_id='opp_e2e_1'").fetchone()[0]
    finally:
        conn.close()
    assert n == 1   # fırsat başına tek recommendation (idempotency_key=opp:<id>)


def test_3_insufficient_data_skipped():
    _opp("opp_e2e_low", kw="", empty=True)
    res = pl.run_pipeline()
    low = [x for x in res["results"] if x["opportunity_id"] == "opp_e2e_low"]
    assert low and low[0]["created"] is False   # INSUFFICIENT_DATA → recommendation üretilmez


# ---------- feedback → experience ----------
def test_4_feedback_creates_real_experience():
    _opp("opp_e2e_fb", kw="teknik seo")
    pl.run_pipeline()
    rid = [r["id"] for r in rl.list_recommendations() if r.get("recommendation_type")][0]
    fb = rl.add_feedback(rid, "ACCEPTED", actor_type="user")
    assert fb["experience_episode_id"]   # GERÇEK feedback → episode
    conn = db.connect()
    try:
        ep = conn.execute("SELECT experience_type,is_seeded,source FROM oracle_episodes WHERE id=?",
                          (fb["experience_episode_id"],)).fetchone()
    finally:
        conn.close()
    assert ep["experience_type"] == "RECOMMENDATION_ACCEPTED"
    assert ep["is_seeded"] == 0                     # gerçek (seeded DEĞİL)
    assert ep["source"] == "recommendation_feedback"


def test_5_feedback_idempotent_episode():
    _opp("opp_e2e_fb2", kw="site hizi")
    pl.run_pipeline()
    rid = rl.create_recommendation(title="x", recommendation_type="TECHNICAL_SEO")["id"]
    f1 = rl.add_feedback(rid, "REJECTED", actor_type="user")
    f2 = rl.add_feedback(rid, "REJECTED", actor_type="user")
    # iki ayrı feedback → iki ayrı episode (farklı source_ref=fid); ama aynı fid tekrar idempotent olur
    assert f1["experience_episode_id"] and f2["experience_episode_id"]
    assert f1["experience_episode_id"] != f2["experience_episode_id"]


def test_6_rejected_maps_to_rejected_experience():
    rid = rl.create_recommendation(title="y", recommendation_type="CREATE_CONTENT")["id"]
    fb = rl.add_feedback(rid, "TOO_RISKY", actor_type="user")
    conn = db.connect()
    try:
        et = conn.execute("SELECT experience_type FROM oracle_episodes WHERE id=?",
                          (fb["experience_episode_id"],)).fetchone()[0]
    finally:
        conn.close()
    assert et == "RECOMMENDATION_REJECTED"


def test_7_non_user_feedback_no_episode():
    rid = rl.create_recommendation(title="z", recommendation_type="QUICK_WIN")["id"]
    fb = rl.add_feedback(rid, "ACCEPTED", actor_type="system")
    assert fb.get("experience_episode_id") is None   # yalnız gerçek kullanıcı feedback'i episode olur


# ---------- chain read-model ----------
def test_8_chain_fully_connected():
    _opp("opp_e2e_chain", kw="wordpress bakim")
    pl.run_pipeline()
    rid = [r["id"] for r in rl.list_recommendations() if rl.get(r["id"])["opportunity_id"] == "opp_e2e_chain"][0]
    rl.add_feedback(rid, "ACCEPTED", actor_type="user")
    ch = pl.chain("opp_e2e_chain")
    assert ch["found"]
    assert ch["connected"]["opportunity_to_recommendation"]
    assert ch["connected"]["recommendation_to_decision"]
    assert ch["connected"]["feedback_to_experience"]


# ---------- planner ----------
def test_9_thirty_day_plan_linked():
    plan = sp.thirty_day_plan()
    assert plan["task_count"] >= 1
    assert plan["linked_to_recommendation"] >= 1
    assert all("success_metric" in t for t in plan["tasks"])


def test_10_plan_insufficient_data_category():
    plan = sp.thirty_day_plan()
    cats = {t["category"] for t in plan["tasks"]}
    assert "DATA_COLLECTION_NEEDED" in cats   # opp_e2e_low veri yetersiz


# ---------- metrics ----------
def test_11_pipeline_connectivity_counts():
    m = im.pipeline_connectivity()
    assert m["recommendations_from_opportunity"] >= 1
    assert m["recommendations_with_decision"] >= 1
    assert m["episodes_from_real_feedback"] >= 1
    assert m["episodes_real"] >= 1


def test_12_quality_snapshot_honest_not_measured():
    q = im.quality_snapshot()
    assert "hallucination_rate" in q["not_measured"]     # dürüstçe ölçülmedi
    assert "rate" in q["unsupported_claim_proxy"]
