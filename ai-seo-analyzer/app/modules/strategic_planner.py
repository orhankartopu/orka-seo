"""Oracle — Strategic Planner (read-model; yeni task sistemi KURMAZ).

Mevcut Opportunity analizi + Recommendation Lifecycle üstünde 30 günlük yol haritası üretir.
Deterministik; LLM yok. Her görev mevcut opportunity/recommendation'a bağlanır (ikinci task altyapısı yok).
Tahmini etki GERÇEK sonuç değildir (labeled). Veri yetersizse DATA_COLLECTION_NEEDED kategorisine düşer.
"""
from __future__ import annotations

from . import opportunity_intel as oi
from . import recommendation_lifecycle as rl
from .. import db

# Opportunity priority → gün penceresi (yüksek öncelik önce).
_WINDOW = {"CRITICAL": "0-7 gün", "HIGH": "0-14 gün", "MEDIUM": "14-30 gün", "LOW": "30+ gün",
           "INSUFFICIENT_DATA": "veri toplama"}


def thirty_day_plan(limit: int = 50, weights: dict | None = None) -> dict:
    """30 günlük SEO planı: skorlanmış fırsatlar + mevcut recommendation durumu. Yeni görev tablosu yok."""
    analysis = oi.analyze(limit=limit, weights=weights)
    # mevcut recommendation'ları opportunity_id ile eşle (pipeline çalıştıysa bağlı olur)
    conn = db.connect()
    try:
        rec_by_opp: dict[str, dict] = {}
        for r in conn.execute("SELECT id,opportunity_id,current_status,decision_id FROM ai_recommendations "
                              "WHERE opportunity_id IS NOT NULL").fetchall():
            rec_by_opp[r["opportunity_id"]] = dict(r)
    finally:
        conn.close()
    tasks = []
    for item in analysis["opportunities"]:
        oid = item["opportunity_id"]
        prio = item.get("priority")
        rec = rec_by_opp.get(oid)
        category = _category(item)
        tasks.append({
            "task": item.get("recommended_action") or category,
            "priority": prio, "category": category, "window": _WINDOW.get(prio, "30+ gün"),
            "target_url": item.get("target_url"), "target_keyword": item.get("target_keyword"),
            "rationale": item.get("scoring_explanation"),
            "estimated_effort": (item.get("factor_contributions") or {}).get("ease"),
            "expected_impact": item.get("predicted_impact"),
            "risk": item.get("risks"),
            "success_metric": "SC clicks/impressions/position (uygulama + ölçüm gerektirir)",
            "measurement_date": "uygulama + 28 gün (Stage 5/6)",
            "opportunity_id": oid, "confidence": item.get("confidence"),
            "data_completeness": item.get("data_completeness"),
            "recommendation_id": (rec or {}).get("id"),
            "recommendation_status": (rec or {}).get("current_status"),
            "decision_id": (rec or {}).get("decision_id"),
            "linked": rec is not None,
        })
    rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INSUFFICIENT_DATA": 4}
    tasks.sort(key=lambda t: (rank.get(t["priority"], 9)))
    return {"horizon_days": 30, "task_count": len(tasks), "by_priority": analysis["by_priority"],
            "linked_to_recommendation": sum(1 for t in tasks if t["linked"]), "tasks": tasks,
            "note": ("Mevcut Opportunity+Recommendation üstünde read-model; yeni task sistemi yok. "
                     "Tahmini etki GERÇEK sonuç değildir. Veri yetersiz fırsatlar DATA_COLLECTION_NEEDED.")}


def plan_v2(limit: int = 50) -> dict:
    """WS2/WS3 — V2 dört-boyutlu + graph bağlamıyla görev üretimi (shadow). INSUFFICIENT_DATA fırsatı
    UYDURMA öneri DEĞİL, ARAŞTIRMA görevi üretir. Yeni planlayıcı değil; mevcut read-model üstünde."""
    from . import opportunity_v2 as v2
    cmp = v2.compare(limit=limit)
    tasks = []
    for r in cmp["opportunities"]:
        attr = r["v2_attractiveness"]
        conf = r["v2_evidence_confidence"]
        diff = r["v2_difficulty"]
        # Zayıf kanıt → yüksek çekicilik bile olsa ARAŞTIRMA görevi (uydurma SEO önerisi değil)
        if conf < 0.4:
            task_type, action = "INVESTIGATION", "Kanıt yetersiz — veri topla (SC page/date, topic coverage)."
        elif r["opportunity_type"] == "technical_fix":
            task_type, action = "TECHNICAL_SEO", "Teknik düzeltme (preview + onay)."
        elif r["graph_context"].get("internal_link_count"):
            task_type, action = "INTERNAL_LINKING", "İç link ekle (ilgili linksiz sayfalar)."
        elif (r["graph_context"].get("topic_coverage_pages") or 99) <= 1:
            task_type, action = "NEW_CONTENT", "Konu kapsamını artır (içerik boşluğu)."
        elif attr >= 60 and diff == "low":
            task_type, action = "QUICK_WIN", "Düşük efor / yüksek çekicilik."
        else:
            task_type, action = "CONTENT_IMPROVEMENT", "İçerik/CTR iyileştir."
        tasks.append({
            "task": action, "task_type": task_type,
            "attractiveness": attr, "evidence_confidence": conf, "difficulty": diff,
            "expected_impact": r["v2_expected_impact"], "rank_change_vs_v1": r["rank_change"],
            "target_url": r["target_url"], "target_keyword": r["target_keyword"],
            "opportunity_id": r["opportunity_id"],
            "related_pages": [p["url"] for p in r["graph_context"].get("related_pages", [])][:3],
            "evidence": r["explanation"], "missing_evidence": r["missing_evidence"],
            "sc_data_caveat": r["sc_data_caveat"],
        })
    # önce yüksek çekicilik + yüksek güven; araştırma görevleri ayrı
    tasks.sort(key=lambda t: (t["task_type"] == "INVESTIGATION", -(t["attractiveness"] * t["evidence_confidence"])))
    return {"mode": "shadow_v2", "task_count": len(tasks),
            "investigation_tasks": sum(1 for t in tasks if t["task_type"] == "INVESTIGATION"),
            "tasks": tasks,
            "note": "V2 shadow; INSUFFICIENT_DATA → araştırma görevi (uydurma öneri değil). "
                    "Mevcut 30-gün plan (V1) korunur; bu ayrı read-model."}


def _category(item: dict) -> str:
    """Opportunity'yi stratejik kategoriye ayırır (deterministik)."""
    if item.get("priority") == "INSUFFICIENT_DATA" or (item.get("data_completeness") or 0) < 0.4:
        return "DATA_COLLECTION_NEEDED"
    t = (item.get("opportunity_type") or "").lower()
    m = {"quick_win": "QUICK_WIN", "technical_fix": "TECHNICAL_BLOCKER", "new_content": "CONTENT_GAP",
         "content_update": "CONTENT_REFRESH", "content_expansion": "CONTENT_GAP",
         "keyword_targeting": "KEYWORD_EXPANSION", "cannibalization": "CANNIBALIZATION",
         "internal_linking": "INTERNAL_LINKING", "ctr_improvement": "HIGH_IMPACT"}
    if t in m:
        return m[t]
    ease = (item.get("factor_contributions") or {}).get("ease") or 0
    return "QUICK_WIN" if ease and item.get("priority") in ("HIGH", "CRITICAL") else "HIGH_IMPACT"
