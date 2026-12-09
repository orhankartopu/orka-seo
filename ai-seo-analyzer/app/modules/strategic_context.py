"""ORACLE ONE — Strategic Context Assembly (deterministik; LLM YOK).

Bir stratejik görev için İLGİLİ bağlamı mevcut sistemlerden toplar. Tüm veriyi gelişigüzel
prompt'a doldurmaz: göreve göre seçer, kaynak kimliklerini korur, veri yoksa bunu AÇIKÇA belirtir.
İkinci bir veri sistemi kurmaz — mevcut brand_brain / opportunity / recommendation / graph /
experience / decision modüllerini okur.
"""
from __future__ import annotations

from . import brand_brain, opportunity_intel, recommendation_lifecycle, experience_outcome
from . import intelligence_core, graph_signals
from .. import db

# Odak anahtar kelimeleri → hangi bağlam bölümleri önceliklenir (token israfını önler).
_FOCUS_HINTS = {
    "content": ["brand", "goals", "opportunities", "content", "graph"],
    "authority": ["brand", "goals", "authority", "opportunities", "experience"],
    "competitor": ["brand", "competitive", "opportunities", "market"],
    "technical": ["opportunities", "recommendations", "graph"],
    "growth": ["brand", "goals", "opportunities", "experience", "decisions"],
}


def _section(data, source: str, *, missing: bool = False, note: str | None = None) -> dict:
    return {"data": data, "source": source, "missing": missing, "note": note}


def _safe(fn, default):
    try:
        return fn()
    except Exception as exc:  # bağlam toplama tek bir modül hatasında çökmemeli
        return {"__error__": str(exc), "__default__": default}


def assemble(strategic_question: str, *, focus: str | None = None,
             opportunity_limit: int = 15) -> dict:
    """Göreve göre ilgili bağlamı toplar. Her bölüm {data, source, missing, note} taşır."""
    wanted = set(_FOCUS_HINTS.get((focus or "").lower(), []))
    include_all = not wanted  # odak yoksa temel bölümleri getir

    def want(key: str) -> bool:
        return include_all or key in wanted

    ctx: dict[str, dict] = {}
    conn = db.connect()
    try:
        # --- Brand (identity/voice/service/authority) ---
        if want("brand") or want("authority") or want("competitive"):
            bsum = brand_brain.summary()
            know = brand_brain.list_knowledge()
            ctx["brand"] = _section(
                {"summary": bsum, "knowledge": know},
                "brand_knowledge", missing=not know,
                note=None if know else "Marka bilgisi yok — DISCOVERY gerekli.")
            # güven seviyesi dağılımı dürüstçe taşınır
            ctx["brand"]["tier_distribution"] = bsum.get("by_tier", {})

        # --- Goals / strategic constraints ---
        if want("goals") or want("brand"):
            goals = brand_brain.list_goals()
            ctx["goals"] = _section(goals, "brand_goals", missing=not goals,
                                    note=None if goals else "Stratejik hedef tanımlı değil.")

        # --- Opportunities (scored) ---
        if want("opportunities"):
            opp = opportunity_intel.analyze(limit=opportunity_limit)
            ctx["opportunities"] = _section(
                {"items": opp.get("opportunities", [])[:opportunity_limit],
                 "by_priority": opp.get("by_priority", {}), "count": opp.get("count", 0)},
                "opportunity_intel", missing=not opp.get("opportunities"),
                note=None if opp.get("opportunities") else "Fırsat verisi yok.")

        # --- Recommendations in flight ---
        if want("opportunities") or want("decisions"):
            recs = recommendation_lifecycle.list_recommendations(limit=25)
            ctx["recommendations"] = _section(
                recs, "ai_recommendations", missing=not recs,
                note=None if recs else "Aktif öneri yok.")

        # --- Historical decisions ---
        if want("decisions") or include_all:
            decs = intelligence_core.list_decisions(limit=15)
            ctx["decisions"] = _section(decs, "oracle_decisions", missing=not decs,
                                       note=None if decs else "Geçmiş karar yok.")

        # --- Experience / outcomes (seeded hariç gerçek) ---
        if want("experience"):
            lessons = experience_outcome.list_lessons()
            real = experience_outcome.list_episodes(include_seeded=False, limit=50)
            ctx["experience"] = _section(
                {"lessons": lessons, "real_episode_count": len(real)},
                "oracle_episodes+lessons", missing=not real,
                note="Gerçek sonuç verisi yok — öğrenme KANITLANMAMIŞ." if not real else None)

        # --- Content / SEO performance snapshot ---
        if want("content") or want("opportunities"):
            pages = conn.execute("SELECT COUNT(*) c FROM pages").fetchone()["c"]
            sc = conn.execute("SELECT COUNT(*) c, COALESCE(SUM(clicks),0) clk FROM search_console").fetchone()
            ctx["seo_performance"] = _section(
                {"pages": pages, "sc_rows": sc["c"], "sc_total_clicks": sc["clk"]},
                "pages+search_console", missing=(sc["c"] == 0),
                note="Search Console verisi yok." if sc["c"] == 0 else None)

        # --- Graph context for the focus (if keyword-ish) ---
        if want("graph"):
            ctx["graph"] = _section({"available": True}, "memory_nodes+page_topics",
                                    note="İlişki keşfi talep üzerine (opportunity_graph_context).")

        # --- Open brand gaps / conflicts (strateji engelleyen eksikler) ---
        gaps = brand_brain.knowledge_gaps()
        ctx["gaps"] = _section(gaps, "brand_brain.knowledge_gaps",
                               missing=not gaps.get("gaps"),
                               note="Eksik marka bilgisi stratejik kararı sınırlayabilir." if gaps.get("gaps") else None)
    finally:
        conn.close()

    # Dürüst kapsam özeti
    present = [k for k, v in ctx.items() if not v.get("missing")]
    missing = [k for k, v in ctx.items() if v.get("missing")]
    return {
        "strategic_question": strategic_question,
        "focus": focus,
        "sections": ctx,
        "present_sections": present,
        "missing_sections": missing,
        "data_sufficiency": round(len(present) / max(1, len(ctx)), 2),
    }


def evidence_from_context(ctx: dict, max_items: int = 12) -> list[dict]:
    """Bağlamdan izlenebilir kanıt listesi üretir (claim + source_ref + tier). Uydurma kaynak yok."""
    out: list[dict] = []
    sec = ctx.get("sections", {})
    brand = sec.get("brand", {}).get("data", {})
    for k in (brand.get("knowledge") or [])[:max_items]:
        out.append({
            "claim": f"{k.get('category')}·{k.get('attr')}: {k.get('value')}",
            "source_table": "brand_knowledge", "source_ref": k.get("id"),
            "tier": k.get("confidence_tier"), "confidence": None,
        })
    opp = sec.get("opportunities", {}).get("data", {})
    for o in (opp.get("items") or [])[:max_items]:
        out.append({
            "claim": f"Fırsat: {o.get('recommended_action') or o.get('target_keyword')}",
            "source_table": "opportunity_intel", "source_ref": o.get("opportunity_id"),
            "tier": "OBSERVED", "confidence": o.get("confidence"),
        })
    return out[:max_items]
