"""WS4 — Experience → Future Decision closure (izole SEO_DB).

Geçmiş GERÇEK (seeded değil) güçlü precedent'lerin yeni recommendation güvenini/riskini deterministik
etkilediğini; SENTETİK deneyimin ASLA etkilemediğini; yetersiz veride ETKİSİZ kaldığını kanıtlar.
Sentetik test; gerçek SEO sonucu DEĞİL.
"""
import os
import uuid

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/ws4_{uuid.uuid4().hex[:8]}.db")

from app import db
from app.modules import experience_outcome as eo
from app.modules import pipeline as pl
from app.modules import recommendation_lifecycle as rl

db.init_db()


def _episode(exp_type, intent, otype, *, seeded, rel_ctx=True):
    """Belirli bağlamda bir episode kaydeder (context_signals ile)."""
    ctx = {"intent": intent, "opportunity_type": otype} if rel_ctx else {"intent": "other", "opportunity_type": "other"}
    return eo.record_episode(
        experience_type=exp_type, source=f"test_{uuid.uuid4().hex[:8]}", source_ref=uuid.uuid4().hex,
        task="ws4", context_signals=ctx, outcome_status=exp_type, is_seeded=seeded)


def _item(oid, intent="transactional", otype="content_update", confidence=0.8):
    return {"opportunity_id": oid, "opportunity_type": otype, "target_url": None,
            "target_keyword": "wordpress seo", "score": 70, "priority": "HIGH", "confidence": confidence,
            "data_completeness": 0.8, "scoring_explanation": "test", "factor_contributions": {"ctr_gap": 5},
            "intent": intent, "evidence": {"observed": {"impressions": 1000, "clicks": 5}},
            "assumptions": [], "risks": [], "predicted_impact": {"type": "predicted", "available": True},
            "recommended_action": "test action"}


# ---------- experience_prior unit ----------
def test_1_no_precedent_neutral():
    p = eo.experience_prior({"intent": "navigational", "opportunity_type": "x_none"})
    assert p["influenced"] is False and p["confidence_factor"] == 1.0 and p["net_signal"] == "NONE"


def test_2_real_negative_precedent_lowers():
    _episode("RECOMMENDATION_REJECTED", "commercial_investigation", "keyword_targeting", seeded=False)
    p = eo.experience_prior({"intent": "commercial_investigation", "opportunity_type": "keyword_targeting"})
    assert p["influenced"] and p["net_signal"] == "NEGATIVE" and p["confidence_factor"] == 0.8
    assert p["negative"] >= 1 and p["episode_ids"]


def test_3_real_positive_precedent_raises():
    _episode("OUTCOME_POSITIVE", "informational", "new_content", seeded=False)
    p = eo.experience_prior({"intent": "informational", "opportunity_type": "new_content"})
    assert p["net_signal"] == "POSITIVE" and p["confidence_factor"] == 1.1


def test_4_seeded_never_influences():
    _episode("OUTCOME_POSITIVE", "local", "ctr_improvement", seeded=True)
    _episode("RECOMMENDATION_REJECTED", "local", "ctr_improvement", seeded=True)
    p = eo.experience_prior({"intent": "local", "opportunity_type": "ctr_improvement"})
    assert p["influenced"] is False and p["confidence_factor"] == 1.0 and p["seeded_ignored"] >= 2


def test_5_provenance_is_historical_experience():
    p = eo.experience_prior({"intent": "x", "opportunity_type": "y"})
    assert p["provenance"] == "historical_experience"


# ---------- pipeline integration ----------
def test_6_recommendation_confidence_lowered_by_negative_precedent():
    _episode("OUTCOME_NEGATIVE", "transactional", "content_update", seeded=False)
    r = pl.opportunity_to_recommendation(_item("opp_ws4_neg", confidence=0.8), auto_link_decision=False)
    assert r["experience_influenced"] and r["experience_signal"] == "NEGATIVE"
    assert r["confidence_adjusted"] < r["confidence_base"]        # 0.8 * 0.8 = 0.64
    rec = rl.get(r["recommendation_id"])
    assert rec["evidence"]["experience_prior"]["net_signal"] == "NEGATIVE"
    assert any("olumsuz" in x for x in (rec["risks"] or []))      # risk eklendi


def test_7_recommendation_unchanged_without_precedent():
    r = pl.opportunity_to_recommendation(_item("opp_ws4_none", intent="navigational",
                                               otype="technical_fix", confidence=0.7), auto_link_decision=False)
    assert r["experience_influenced"] is False
    assert r["confidence_adjusted"] == r["confidence_base"] == 0.7


def test_8_seeded_precedent_does_not_change_recommendation():
    _episode("OUTCOME_NEGATIVE", "mixed", "cannibalization", seeded=True)
    r = pl.opportunity_to_recommendation(_item("opp_ws4_seed", intent="mixed",
                                               otype="cannibalization", confidence=0.8), auto_link_decision=False)
    assert r["experience_influenced"] is False and r["confidence_adjusted"] == 0.8


def test_9_evidence_carries_episode_provenance():
    _episode("STRATEGY_FAILURE", "commercial_investigation", "content_expansion", seeded=False)
    r = pl.opportunity_to_recommendation(_item("opp_ws4_prov", intent="commercial_investigation",
                                               otype="content_expansion", confidence=0.6), auto_link_decision=False)
    ep = rl.get(r["recommendation_id"])["evidence"]["experience_prior"]
    assert ep["episode_ids"] and ep["provenance"] == "historical_experience"


def test_10_learning_status_still_honest():
    # gerçek outcome ölçümü yok → real_world_learning_proven False kalmalı (şişirme yok)
    st = eo.learning_status()
    assert st.get("real_world_learning_proven") is False
