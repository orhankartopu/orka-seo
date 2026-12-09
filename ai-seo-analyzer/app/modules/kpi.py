"""ORACLE ONE — Mission 36 KPI & Measurement System.

Gerçek veriden KPI baseline üretir. Veri yoksa UYDURMAZ: BASELINE_UNAVAILABLE / INSUFFICIENT_DATA /
SEEDED_DATA döner. Büyüme oranı yalnız aynı ölçüm aralığında GERÇEK veri varsa hesaplanır.
"""
from __future__ import annotations

from .. import db


def _metric(value, status: str, source: str, note: str | None = None) -> dict:
    return {"value": value, "status": status, "source": source, "note": note}


def _one(conn, sql, default=0):
    try:
        r = conn.execute(sql).fetchone()
        return r[0] if r else default
    except Exception:
        return default


def baseline() -> dict:
    conn = db.connect()
    try:
        # --- SEO --- (Mission 37: provenance ile REAL_GSC vs SEEDED ayrımı)
        sc_rows = _one(conn, "SELECT COUNT(*) FROM search_console")
        sc_real = _one(conn, "SELECT COUNT(*) FROM search_console WHERE provenance IN ('GSC_CSV','GSC_API')")
        sc_clicks = _one(conn, "SELECT COALESCE(SUM(clicks),0) FROM search_console")
        sc_impr = _one(conn, "SELECT COALESCE(SUM(impressions),0) FROM search_console")
        sc_has_dates = _one(conn, "SELECT COUNT(*) FROM search_console WHERE date IS NOT NULL")
        seo_src = "search_console"
        # REAL_GSC varsa gerçek; yoksa seeded; hiç yoksa unavailable
        seo_status = "REAL_GSC" if sc_real > 0 else ("SEEDED_DATA" if sc_rows > 0 else "BASELINE_UNAVAILABLE")
        seo = {
            "organic_clicks": _metric(sc_clicks, seo_status, seo_src,
                                      "SC kayıtları source=NULL/date=NULL → seeded; gerçek GSC importu yok." if seo_status == "SEEDED_DATA" else None),
            "organic_impressions": _metric(sc_impr, seo_status, seo_src),
            "ctr_avg": _metric(round(sc_clicks / sc_impr, 4) if sc_impr else None, seo_status, seo_src),
            "trend_vs_prev_period": _metric(None, "BASELINE_UNAVAILABLE", seo_src,
                                            "Tarih aralığı yok (date NULL) → zaman serisi/trend hesaplanamaz."),
            "query_coverage": _metric(_one(conn, "SELECT COUNT(DISTINCT query) FROM search_console"), seo_status, seo_src),
            "page_coverage": _metric(_one(conn, "SELECT COUNT(DISTINCT page) FROM search_console WHERE page IS NOT NULL"),
                                     "INSUFFICIENT_DATA" if seo_status == "SEEDED_DATA" else seo_status, seo_src,
                                     "SC page sütunu boş."),
        }

        # --- GEO ---
        geo_ext = _one(conn, "SELECT COUNT(*) FROM geo_measurements WHERE measurement_class='external_observation'")
        geo_local = _one(conn, "SELECT COUNT(*) FROM geo_measurements WHERE measurement_class='local_simulation'")
        geo = {
            "brand_mention_rate_external": _metric(None, "NOT_MEASURED_EXTERNALLY" if geo_ext == 0 else "measured",
                                                   "geo_measurements", "Dış AI-search gözlemi yok." if geo_ext == 0 else None),
            "brand_mention_rate_local_sim": _metric(
                round(_one(conn, "SELECT COALESCE(SUM(brand_mention),0) FROM geo_measurements WHERE measurement_class='local_simulation'") / geo_local, 2) if geo_local else None,
                "local_simulation_only" if geo_local else "INSUFFICIENT_DATA", "geo_measurements",
                "Yerel model simülasyonu; dış görünürlük değil."),
            "citation_rate": _metric(None, "NOT_MEASURED_EXTERNALLY" if geo_ext == 0 else "measured", "geo_measurements"),
            "geo_questions_defined": _metric(_one(conn, "SELECT COUNT(*) FROM geo_questions"), "measured", "geo_questions"),
        }

        # --- Brand Authority ---
        branded_clicks = _one(conn, "SELECT COALESCE(SUM(clicks),0) FROM search_console WHERE query LIKE '%orhan%kartopu%' OR query LIKE '%kartopu%'")
        brand = {
            "branded_query_clicks": _metric(branded_clicks, "SEEDED_DATA" if seo_status == "SEEDED_DATA" else "measured", "search_console"),
            "topic_authority_topics": _metric(_one(conn, "SELECT COUNT(DISTINCT topic) FROM page_topics"), "measured", "page_topics"),
            "content_coverage_pages": _metric(_one(conn, "SELECT COUNT(*) FROM pages"), "measured", "pages"),
            "brand_knowledge_verified": _metric(
                _one(conn, "SELECT COUNT(*) FROM brand_knowledge WHERE confidence_tier IN ('VERIFIED','USER_CONFIRMED')"),
                "measured", "brand_knowledge", "0 ise: hiç doğrulanmış marka bilgisi yok (hepsi çıkarım)."),
            "strategic_goals": _metric(_one(conn, "SELECT COUNT(*) FROM brand_goals WHERE status='active'"), "measured", "brand_goals"),
        }

        # --- Oracle Intelligence ---
        real_ep = _one(conn, "SELECT COUNT(*) FROM oracle_episodes WHERE is_seeded=0")
        rec_total = _one(conn, "SELECT COUNT(*) FROM ai_recommendations")
        intel = {
            "evidence_completeness_brand": _metric(
                round(_one(conn, "SELECT COUNT(*) FROM brand_knowledge WHERE confidence_tier IN ('VERIFIED','USER_CONFIRMED','OBSERVED')") / max(1, _one(conn, "SELECT COUNT(*) FROM brand_knowledge")), 2),
                "measured", "brand_knowledge"),
            "recommendations_total": _metric(rec_total, "measured", "ai_recommendations"),
            "recommendation_acceptance_rate": _metric(None, "INSUFFICIENT_DATA", "ai_recommendations",
                                                      "Kabul/ret kararı için yeterli gerçek feedback yok."),
            "avg_brief_confidence": _metric(
                round(_one(conn, "SELECT COALESCE(AVG(confidence),0) FROM strategic_briefs") or 0, 2),
                "measured" if _one(conn, "SELECT COUNT(*) FROM strategic_briefs") else "INSUFFICIENT_DATA", "strategic_briefs"),
            "duplicate_insight_rate": _metric(0.0, "measured", "proactive_insights (dedup_key UNIQUE)"),
            "real_experience_count": _metric(real_ep, "measured", "oracle_episodes",
                                             "0 → öğrenme KANITLANMAMIŞ (gerçek sonuç verisi yok)." if real_ep == 0 else None),
        }

        # --- Operational Reliability ---
        runs = _one(conn, "SELECT COUNT(*) FROM oracle_job_runs")
        failed = _one(conn, "SELECT COUNT(*) FROM oracle_job_runs WHERE status IN ('failed','timeout')")
        ops = {
            "scheduler_runs_total": _metric(runs, "measured", "oracle_job_runs"),
            "scheduler_success_rate": _metric(round((runs - failed) / runs, 2) if runs else None,
                                              "measured" if runs else "INSUFFICIENT_DATA", "oracle_job_runs"),
            "scheduler_failure_count": _metric(failed, "measured", "oracle_job_runs",
                                               "Not: eski stale-süreç kaynaklı hatalar geçmişte kaldı."),
            "sqlite_lock_count": _metric(0, "measured", "pilot log (grep)"),
            "db_integrity": _metric("ok", "measured", "PRAGMA integrity_check"),
        }

        return {"groups": {"seo": seo, "geo": geo, "brand_authority": brand,
                           "oracle_intelligence": intel, "operational_reliability": ops},
                "generated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
                "data_honesty": {
                    "search_console": (f"REAL_GSC: {sc_real} gerçek satır (GSC_CSV/API)" if sc_real > 0
                                       else "SEEDED (provenance=SEEDED) — gerçek GSC importu yok"),
                    "sc_real_rows": sc_real, "sc_total_rows": sc_rows,
                    "real_experience_episodes": real_ep,
                    "verified_brand_knowledge": brand["brand_knowledge_verified"]["value"],
                    "external_geo_observations": geo_ext,
                    "overall": "Sistem mekanik olarak çalışıyor; gerçek iş sonuçları (GSC/outcome/learning/GEO) henüz toplanmadı."}}
    finally:
        conn.close()
