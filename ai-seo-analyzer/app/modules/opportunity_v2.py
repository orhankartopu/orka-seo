"""WS2 — Unified Growth Opportunity Engine V2 (shadow; V1 KORUNUR).

V1 (`opportunity_intel.score_opportunity`) DEĞİŞMEZ ve golden referans kalır. V2 AYRI, dört-boyutlu,
açıklanabilir bir model: Attractiveness / Evidence-Confidence / Expected-Impact / Implementation-Difficulty.
Tek sayıya ezmez. Intent çift-sayımı düzeltildi (V1'de intent_alignment+business_value aynı katsayıdandı →
V2'de TEK intent_value). Yeni faktörler yalnız VERİ VARSA katkı yapar (data-gated); yoksa confidence düşer,
uydurulmaz. Deterministik; LLM yok. Graph bağlamı (WS3) opportunity_graph_context'ten beslenir, çift-sayılmaz.

V2 production default DEĞİLDİR — yalnız shadow/compare. Tarihsel SC duplicate olduğundan, şişkin SC'ye dayanan
skorlar `sc_data_caveat` ile işaretlenir (gerçek-veri doğrulaması temiz SC sonrası).
"""
from __future__ import annotations

from . import opportunity_intel as v1

# --- Factor registry (dokümante) ---
# name: (dimension, weight, source, missing_behavior)
FACTOR_REGISTRY = {
    "search_demand":     {"dim": "attractiveness", "weight": 20, "source": "search_console.impressions",
                          "missing": "faktör katılmaz; completeness düşer", "provenance": "connected_source"},
    "ctr_gap":           {"dim": "attractiveness", "weight": 18, "source": "clicks/impr vs beklenen CTR(position)",
                          "missing": "clicks yoksa katılmaz", "provenance": "connected_source"},
    "position":          {"dim": "attractiveness", "weight": 12, "source": "search_console.position",
                          "missing": "katılmaz", "provenance": "connected_source"},
    "intent_value":      {"dim": "attractiveness", "weight": 18, "source": "keyword_intent (TEK faktör)",
                          "missing": "katılmaz", "provenance": "model_inference"},
    "content_gap":       {"dim": "attractiveness", "weight": 12, "source": "graph: yüksek impr + düşük topic coverage",
                          "missing": "graph/coverage yoksa katılmaz", "provenance": "knowledge_graph"},
    "internal_link":     {"dim": "attractiveness", "weight": 8,  "source": "graph: linksiz ilgili sayfalar",
                          "missing": "graph yoksa katılmaz", "provenance": "knowledge_graph"},
    "competitor_gap":    {"dim": "attractiveness", "weight": 6,  "source": "rakip gözlemi (VARSA)",
                          "missing": "rakip verisi yoksa UYDURULMAZ; katılmaz", "provenance": "external_observation"},
    "topic_authority_gap": {"dim": "attractiveness", "weight": 6, "source": "graph: topic coverage zayıflığı",
                          "missing": "graph yoksa katılmaz", "provenance": "knowledge_graph"},
}
_ATTRACT_WEIGHTS = {k: v["weight"] for k, v in FACTOR_REGISTRY.items() if v["dim"] == "attractiveness"}


def _attractiveness(factors: dict, graph: dict | None) -> dict:
    g = graph or {}
    contrib, expl, available = {}, [], 0
    impr = factors.get("impressions")
    clicks = factors.get("clicks")
    position = factors.get("position")
    intent = factors.get("intent")

    if impr is not None:
        contrib["search_demand"] = round(_ATTRACT_WEIGHTS["search_demand"] * min(1.0, impr / 5000.0), 1)
        expl.append(f"talep: {impr} gösterim"); available += 1
    if impr not in (None, 0) and clicks is not None and position is not None:
        cur = clicks / impr
        exp = v1._expected_ctr(position) or 0
        gap = max(0.0, exp - cur)
        contrib["ctr_gap"] = round(_ATTRACT_WEIGHTS["ctr_gap"] * min(1.0, gap / 0.05), 1)
        expl.append(f"CTR açığı bekl {exp:.3f} vs {cur:.3f}"); available += 1
    if position is not None:
        pb = 1.0 if 8 <= position <= 20 else (0.5 if position <= 30 else 0.1)
        contrib["position"] = round(_ATTRACT_WEIGHTS["position"] * pb, 1)
        expl.append(f"pozisyon {position}"); available += 1
    if intent is not None:
        iv = {"transactional": 1.0, "commercial_investigation": 0.85, "local": 0.7,
              "navigational": 0.3, "informational": 0.4, "mixed": 0.5}.get(intent, 0.5)
        contrib["intent_value"] = round(_ATTRACT_WEIGHTS["intent_value"] * iv, 1)
        expl.append(f"niyet {intent} (TEK faktör; çift-sayım yok)"); available += 1
    # --- graph-fed, data-gated ---
    tcov = g.get("topic_coverage_pages")
    if impr not in (None, 0) and tcov is not None and not g.get("related_pages_missing", True):
        # yüksek talep + düşük topic coverage → içerik boşluğu sinyali
        gap_strength = 1.0 if tcov <= 1 else (0.5 if tcov <= 3 else 0.1)
        contrib["content_gap"] = round(_ATTRACT_WEIGHTS["content_gap"] * gap_strength, 1)
        expl.append(f"içerik boşluğu (topic {tcov} sayfa)"); available += 1
    ilc = g.get("internal_link_count")
    if ilc:
        contrib["internal_link"] = round(_ATTRACT_WEIGHTS["internal_link"] * min(1.0, ilc / 5.0), 1)
        expl.append(f"iç link fırsatı ({ilc} aday)"); available += 1
    tag = g.get("topic_authority")
    if tag and tag.get("page_count") is not None and tag.get("page_count") <= 1:
        contrib["topic_authority_gap"] = round(_ATTRACT_WEIGHTS["topic_authority_gap"] * 0.8, 1)
        expl.append("zayıf topic otoritesi"); available += 1
    # competitor_gap: rakip verisi YOK → UYDURULMAZ (katılmaz)

    used = sum(_ATTRACT_WEIGHTS[k] for k in contrib)
    score = round(100 * sum(contrib.values()) / used, 1) if used else 0.0
    return {"score": score, "contributions": contrib, "explanation": "; ".join(expl),
            "factors_available": available, "factors_total": len(_ATTRACT_WEIGHTS)}


def _evidence_confidence(factors: dict, graph: dict | None, traceable: bool, dim_cov: dict | None) -> dict:
    g = graph or {}
    present = sum(1 for k in ("impressions", "clicks", "position", "intent") if factors.get(k) is not None)
    completeness = round(present / 4, 2)
    trace = 1.0 if traceable else 0.6
    # SC boyut kapsamı (page/date) — eksikse güven düşer
    dimc = 1.0
    caveat = []
    if dim_cov is not None:
        if not dim_cov.get("has_page_dimension"):
            dimc *= 0.85; caveat.append("page boyutu yok")
        if not dim_cov.get("has_date_dimension"):
            dimc *= 0.9; caveat.append("date boyutu yok")
    graph_conf = 0.0 if g.get("related_pages_missing", True) else 0.1
    score = round(min(0.95, (0.25 + 0.5 * completeness) * trace * dimc + graph_conf), 2)
    return {"score": score, "data_completeness": completeness, "evidence_traceable": traceable,
            "dimension_caveats": caveat, "basis": "completeness × traceability × dim-coverage × graph"}


def _difficulty(factors: dict, otype: str | None) -> dict:
    effort = factors.get("effort") or 3
    complexity = {"technical_fix": "high", "new_content": "high", "content_update": "medium",
                  "internal_linking": "low", "ctr_improvement": "low", "quick_win": "low"}.get(otype, "medium")
    needs_content = otype in ("new_content", "content_update", "content_expansion")
    return {"effort": effort, "complexity": complexity, "content_production": needs_content,
            "requires_approval": True, "risk": "mutasyon preview-only; onay gerekli",
            "difficulty_label": "high" if effort >= 4 else ("low" if effort <= 2 else "medium")}


def score_v2(factors: dict, *, graph_context: dict | None = None, traceable: bool = False,
             dimension_coverage: dict | None = None, otype: str | None = None,
             sc_inflated: bool = True) -> dict:
    """Dört-boyutlu V2 skor. V1'i ÇAĞIRMAZ/ETKİLEMEZ. sc_inflated=True (varsayılan) → şişkin SC uyarısı."""
    attr = _attractiveness(factors, graph_context)
    conf = _evidence_confidence(factors, graph_context, traceable, dimension_coverage)
    impact = v1.predicted_impact(factors)   # observed vs estimated ayrımı korunur
    diff = _difficulty(factors, otype)
    return {
        "attractiveness": attr, "evidence_confidence": conf,
        "expected_impact": impact, "implementation_difficulty": diff,
        "sc_data_caveat": ("Skor TARİHSEL DUPLICATE SC'ye dayanıyor olabilir (uzlaştırma onay bekliyor); "
                           "gerçek-veri doğrulaması temiz SC sonrası." if sc_inflated else None),
        "note": ("Dört boyut AYRI: yüksek çekicilik + zayıf kanıt = yüksek-güven DEĞİL. "
                 "Eksik veri uydurulmadı; tahmin ≠ gerçek. V2 production default değildir."),
    }


# --- V1 vs V2 comparison (shadow) ---
def compare(limit: int = 50, weights: dict | None = None) -> dict:
    """Aynı fırsat seti için V1 skoru + V2 dört boyutu + sıralama değişimi + açıklama (shadow)."""
    from . import graph_signals as gs
    v1_analysis = v1.analyze(limit=limit, weights=weights)
    items = v1_analysis["opportunities"]
    gm = gs.GraphReadModel()
    try:
        from .. import repositories as repo
        dim_cov = repo.search_console.dimension_coverage()
    except Exception:
        dim_cov = None
    # REAL_DATA_ONLY modunda aktif SC verisi SEEDED'den ayrıştırılmış, dedup'lanmış gerçek GSC'dir
    # → "tarihsel duplicate" şişkinliği YOKTUR. demo/all modunda seeded aktif olduğundan uyarı korunur.
    try:
        from ..config import settings as _settings
        sc_inflated = (getattr(_settings, "DATA_MODE", "real") != "real")
    except Exception:
        sc_inflated = True
    rows = []
    for it in items:
        obs = (it.get("evidence") or {}).get("observed", {})
        intent = it.get("intent")
        factors = {"impressions": obs.get("impressions"), "clicks": obs.get("clicks"),
                   "position": obs.get("position"), "intent": intent,
                   "effort": None}
        gctx = gs.opportunity_graph_context(it.get("target_url"), it.get("target_keyword"), model=gm)
        v2 = score_v2(factors, graph_context=gctx, traceable=bool(it.get("evidence_traceable")),
                      dimension_coverage=dim_cov, otype=it.get("opportunity_type"),
                      sc_inflated=sc_inflated)
        rows.append({
            "opportunity_id": it["opportunity_id"], "opportunity_type": it.get("opportunity_type"),
            "target_url": it.get("target_url"), "target_keyword": it.get("target_keyword"),
            "v1_score": it["score"], "v1_priority": it["priority"],
            "v2_attractiveness": v2["attractiveness"]["score"],
            "v2_evidence_confidence": v2["evidence_confidence"]["score"],
            "v2_expected_impact": v2["expected_impact"].get("estimated_value"),
            "v2_difficulty": v2["implementation_difficulty"]["difficulty_label"],
            "v2_factor_contributions": v2["attractiveness"]["contributions"],
            "missing_evidence": v2["evidence_confidence"]["dimension_caveats"],
            "explanation": v2["attractiveness"]["explanation"], "graph_context": gctx,
            "sc_data_caveat": v2["sc_data_caveat"],
        })
    # sıralama değişimi: V1 (score) vs V2 (attractiveness)
    v1_rank = {r["opportunity_id"]: i for i, r in enumerate(sorted(rows, key=lambda x: -x["v1_score"]))}
    v2_rank = {r["opportunity_id"]: i for i, r in enumerate(
        sorted(rows, key=lambda x: -(x["v2_attractiveness"])))}
    for r in rows:
        oid = r["opportunity_id"]
        r["rank_change"] = v1_rank[oid] - v2_rank[oid]   # + yukarı, - aşağı
    return {"mode": "shadow", "count": len(rows), "opportunities": rows,
            "note": "V2 shadow; production default DEĞİL. V1 skorları değişmedi. "
                    "Çift-sayım düzeltmesi nedeniyle intent-ağır fırsatlar V2'de görece düşebilir."}
