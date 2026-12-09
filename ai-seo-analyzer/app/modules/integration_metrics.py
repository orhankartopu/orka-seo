"""Oracle — Integration & Quality Metrics (read-model; deterministik, dürüst).

Pipeline bağlanırlığını ve kanıt kapsamını GERÇEK tablolardan sayar. Skor uydurmaz; ölçülemeyeni
NOT_MEASURED/INSUFFICIENT_DATA işaretler. Hallucination benchmark için iskelet (gerçek benchmark ayrı iş).
"""
from __future__ import annotations

from .. import db


def _count(conn, sql, params=()) -> int:
    r = conn.execute(sql, params).fetchone()
    return (r[0] if r else 0) or 0


def pipeline_connectivity() -> dict:
    """Opportunity→Recommendation→Decision→feedback→Experience zincirinin gerçek bağlanırlığı."""
    conn = db.connect()
    try:
        opps = _count(conn, "SELECT COUNT(*) FROM opportunities")
        recs = _count(conn, "SELECT COUNT(*) FROM ai_recommendations")
        recs_from_opp = _count(conn, "SELECT COUNT(*) FROM ai_recommendations WHERE opportunity_id IS NOT NULL")
        recs_with_decision = _count(conn, "SELECT COUNT(*) FROM ai_recommendations WHERE decision_id IS NOT NULL")
        recs_with_evidence = _count(conn, "SELECT COUNT(*) FROM ai_recommendations WHERE evidence IS NOT NULL AND evidence<>'' AND evidence<>'null'")
        feedback = _count(conn, "SELECT COUNT(*) FROM recommendation_feedback")
        episodes_total = _count(conn, "SELECT COUNT(*) FROM oracle_episodes")
        episodes_real = _count(conn, "SELECT COUNT(*) FROM oracle_episodes WHERE is_seeded=0")
        episodes_from_feedback = _count(conn, "SELECT COUNT(*) FROM oracle_episodes WHERE source='recommendation_feedback'")
        # P0-3: kanonik tablo oracle_decisions (phantom 'decisions' değil). Tablo yoksa bu gerçek bir
        # şema hatasıdır — sessizce None'a çevirme; yoksa açık hata olarak işaretle.
        if _table(conn, "oracle_decisions"):
            decisions = _count(conn, "SELECT COUNT(*) FROM oracle_decisions")
        else:
            decisions = "ERROR_TABLE_MISSING:oracle_decisions"
    finally:
        conn.close()
    return {
        "opportunities": opps, "recommendations": recs,
        "recommendations_from_opportunity": recs_from_opp,
        "recommendations_with_decision": recs_with_decision,
        "recommendations_with_evidence": recs_with_evidence,
        "feedback_total": feedback, "episodes_total": episodes_total,
        "episodes_real": episodes_real, "episodes_seeded": episodes_total - episodes_real,
        "episodes_from_real_feedback": episodes_from_feedback,
        "decisions": decisions,
        "connectivity": {
            "opportunity_to_recommendation": _ratio(recs_from_opp, opps),
            "recommendation_to_decision": _ratio(recs_with_decision, recs),
            "recommendation_evidence_coverage": _ratio(recs_with_evidence, recs),
            "feedback_to_experience": _ratio(episodes_from_feedback, feedback),
        },
        "note": ("Gerçek tablo sayımları. real_world_learning ispatı DEĞİL: episodes_real çoğunlukla "
                 "feedback; gerçek outcome ölçümü (uygulama+SC) ayrı. Oranlar payda 0'da None."),
    }


def quality_snapshot() -> dict:
    """Kanıt/güven kalite anlık görüntüsü + ölçülmeyen alanların dürüst listesi."""
    conn = db.connect()
    try:
        recs = _count(conn, "SELECT COUNT(*) FROM ai_recommendations")
        recs_no_evidence = _count(conn, "SELECT COUNT(*) FROM ai_recommendations WHERE evidence IS NULL OR evidence='' OR evidence='null'")
        low_conf = _count(conn, "SELECT COUNT(*) FROM ai_recommendations WHERE confidence IS NOT NULL AND confidence < 0.4")
        profiles = _count(conn, "SELECT COUNT(*) FROM content_profiles") if _table(conn, "content_profiles") else 0
        profiles_low = _count(conn, "SELECT COUNT(*) FROM content_profiles WHERE data_completeness < 0.5") if profiles else 0
    finally:
        conn.close()
    return {
        "recommendations": recs,
        "unsupported_claim_proxy": {"recommendations_without_evidence": recs_no_evidence,
                                    "rate": _ratio(recs_no_evidence, recs)},
        "low_confidence_recommendations": low_conf,
        "content_profiles": profiles, "content_profiles_low_completeness": profiles_low,
        "not_measured": ["citation_accuracy", "hallucination_rate", "abstention_accuracy",
                         "rag_grounding_rate", "api_latency_p50_p95_p99", "db_benchmark_256mb_1gb"],
        "note": ("unsupported_claim_proxy yalnız kanıt-alanı boş recommendation sayımıdır; gerçek "
                 "hallucination ölçümü (iddia-kaynak eşleştirme benchmark'ı) NOT_MEASURED."),
    }


def _ratio(n, d):
    return round(n / d, 3) if d else None


def _table(conn, name) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None
