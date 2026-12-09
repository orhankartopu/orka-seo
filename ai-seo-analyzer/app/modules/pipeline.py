"""Oracle — Bütünleşik SEO Karar Pipeline'ı (modülleri BAĞLAR; yeni sistem değil).

Kopuk entegrasyonu kapatır: Opportunity (Stage 2) → Recommendation (Stage 4) → Decision (Intelligence Core).
Mevcut modüllerin fonksiyonlarını çağırır; ikinci bir opportunity/recommendation/decision sistemi KURMAZ.
Deterministik: skorlama/eşik kurallara dayanır, LLM değil. Idempotent: fırsat başına tek recommendation
(idempotency_key=opp:<id>). Onaylı recommendation GERÇEK SEO aksiyonu ÇALIŞTIRMAZ (action_engine ayrı + approval).
"""
from __future__ import annotations

from . import opportunity_intel as oi
from . import recommendation_lifecycle as rl
from . import experience_outcome as eo
from . import action_engine as ae
from . import audit

# recommendation_type → action_engine action türü (HEPSİ preview_only; gerçek WP mutasyonu YOK).
_REC_ACTION = {
    "IMPROVE_CTR": "seo_title_update", "ctr_improvement": "seo_title_update",
    "REFRESH_CONTENT": "content_refresh", "content_update": "content_refresh",
    "MERGE_CONTENT": "seo_content_optimization", "cannibalization": "seo_content_optimization",
    "IMPROVE_INTERNAL_LINKING": "seo_internal_link_suggestion", "internal_linking": "seo_internal_link_suggestion",
    "EXPAND_TOPIC": "seo_content_optimization", "CREATE_CONTENT": "seo_content_optimization",
    "new_content": "seo_content_optimization", "TECHNICAL_SEO": "seo_content_optimization",
    "KEYWORD_TARGETING": "growth_opportunity_review", "QUICK_WIN": "growth_opportunity_review",
}


def prepare_action_from_recommendation(rid: str) -> dict:
    """WS B — Recommendation → Action seam'ini KAPATIR (güvenli). Onaylı/incelenmiş bir recommendation'dan
    action_engine'de bir aksiyon HAZIRLAR (preview_only). İKİ KAPI AYRI: bu fonksiyon aksiyonu ONAYLAMAZ ve
    YÜRÜTMEZ — aksiyonun kendi preview+approval+execute akışı gerekir. Gerçek WP/SC mutasyonu YOKTUR.
    Idempotent (action_engine dedup url+kategori). correlation = recommendation id."""
    rec = rl.get(rid)
    if not rec:
        raise ValueError("recommendation bulunamadı")
    atype = _REC_ACTION.get(rec.get("recommendation_type"), "growth_opportunity_review")
    url = rec.get("target_url")
    cap = ae.ACTION_TYPES.get(atype, {})
    conf = float(rec.get("confidence") or 0.5)
    prio = ae._priority(impact=3, urgency=2, confidence=conf, effort=2, risk=1)
    aid = ae._create(
        source="recommendation", source_id=rid, atype=atype,
        title=(rec.get("title") or f"{atype}")[:120],
        description=f"Recommendation {rid} ({rec.get('recommendation_type')}) → {atype} (preview_only)",
        payload={"url": url, "recommendation_id": rid},
        context={"recommendation_id": rid, "opportunity_id": rec.get("opportunity_id"),
                 "decision_id": rec.get("decision_id")},
        prio=prio, risk=cap.get("risk", "low"), confidence=conf)
    audit.log("system", "action_prepared_from_recommendation", "action", aid or rid, "user",
              f"rec={rid} type={atype} execution={cap.get('execution')}")
    return {"recommendation_id": rid, "action_id": aid, "action_type": atype,
            "execution_mode": cap.get("execution", "not_implemented"), "merged": aid is None,
            "note": ("İki kapı AYRI: aksiyon HAZIRLANDI ama ONAYLANMADI/YÜRÜTÜLMEDİ. SEO aksiyonları "
                     "preview_only — gerçek WordPress/SC mutasyonu yoktur. Aksiyonun kendi onayı gerekir.")}


def actions_for_recommendation(rid: str) -> list[dict]:
    """Bir recommendation'dan hazırlanmış aksiyonlar (Action History + merged çözümü). source_id=rid."""
    from .. import db
    conn = db.connect()
    try:
        ids = [r[0] for r in conn.execute(
            "SELECT id FROM actions WHERE source='recommendation' AND source_id=? "
            "ORDER BY created_at DESC", (rid,)).fetchall()]
    finally:
        conn.close()
    return [a for a in (ae.get(i) for i in ids) if a]


async def prepare_action_preview(rid: str) -> dict:
    """Mobil için: recommendation'dan aksiyonu HAZIRLA + plan + preview (tek çağrı). GERÇEK preview döner.
    İKİ KAPI korunur: aksiyon kendi PENDING_APPROVAL kapısında kalır; ONAYLANMAZ/YÜRÜTÜLMEZ; execution BLOCKED."""
    prep = prepare_action_from_recommendation(rid)
    aid = prep.get("action_id")
    if aid is None:  # merged (idempotent) → mevcut aksiyonu döndür
        existing = actions_for_recommendation(rid)
        return {**prep, "action": existing[0] if existing else None}
    action = None
    try:
        await ae.plan(aid)      # deterministik (Ollama varsa kullanır, yoksa fallback)
        ae.preview(aid)         # before/after + execution_mode + note doldurur; PENDING_APPROVAL'a taşır
        action = ae.get(aid)
    except Exception as exc:    # preview hazırlanamasa bile aksiyon oluştu (DISCOVERED)
        audit.log("system", "action_preview_prepare_failed", "action", aid, "system", str(exc)[:200])
        action = ae.get(aid)
    return {**prep, "action": action}

# opportunity_type → recommendation_type (serbest alan; okunur kanonik etiket).
_REC_TYPE = {
    "quick_win": "QUICK_WIN", "content_update": "REFRESH_CONTENT", "content_expansion": "EXPAND_TOPIC",
    "new_content": "CREATE_CONTENT", "technical_fix": "TECHNICAL_SEO", "internal_linking": "IMPROVE_INTERNAL_LINKING",
    "ctr_improvement": "IMPROVE_CTR", "keyword_targeting": "KEYWORD_TARGETING", "cannibalization": "MERGE_CONTENT",
}
# INSUFFICIENT_DATA ve (opsiyonel) LOW öncelikliler için recommendation üretme (gürültü/erken öneri önleme).
_SKIP_PRIORITIES = {"INSUFFICIENT_DATA"}


def opportunity_to_recommendation(item: dict, *, auto_link_decision: bool = True) -> dict:
    """Skorlanmış bir opportunity analizi kaydından Recommendation üretir (idempotent) + Decision bağlar.
    item = opportunity_intel.analyze()['opportunities'][i]."""
    oid = item["opportunity_id"]
    priority = item.get("priority")
    if priority in _SKIP_PRIORITIES:
        return {"opportunity_id": oid, "created": False, "reason": "INSUFFICIENT_DATA — recommendation üretilmedi"}
    rec_type = _REC_TYPE.get(item.get("opportunity_type"), (item.get("opportunity_type") or "SEO_TASK").upper())
    title = item.get("recommended_action") or f"{rec_type}: {item.get('target_url') or item.get('target_keyword') or oid}"
    # WS4: geçmiş GERÇEK benzer deneyimleri tüket (Experience→Future-Decision döngüsü kapanır).
    # Deterministik + seeded-güvenli; yeterli gerçek precedent yoksa ETKİSİZ.
    ctx = {"intent": item.get("intent"), "opportunity_type": item.get("opportunity_type")}
    prior = eo.experience_prior(ctx)
    base_conf = item.get("confidence")
    adj_conf = base_conf
    if base_conf is not None and prior["influenced"]:
        adj_conf = round(min(0.95, max(0.05, float(base_conf) * prior["confidence_factor"])), 2)
    risks = list(item.get("risks") or [])
    if prior["net_signal"] == "NEGATIVE":
        risks.append(f"Benzer bağlamda geçmiş GERÇEK olumsuz deneyim ({prior['negative']}) — güven düşürüldü.")
    elif prior["net_signal"] == "POSITIVE":
        risks.append(f"Benzer bağlamda geçmiş GERÇEK olumlu precedent ({prior['positive']}) — destekleyici (kanıt şişirilmedi).")
    evidence = {"opportunity_score": item.get("score"), "scoring_explanation": item.get("scoring_explanation"),
                "factor_contributions": item.get("factor_contributions"),
                "observed": (item.get("evidence") or {}).get("observed"),
                "source_records": (item.get("evidence") or {}).get("source_records"),
                "data_completeness": item.get("data_completeness"), "source": "opportunity_intel.analyze",
                "experience_prior": prior}
    rec = rl.create_recommendation(
        title=title[:200], recommendation_type=rec_type, target_url=item.get("target_url"),
        target_keyword=item.get("target_keyword"), opportunity_id=oid, priority=priority,
        confidence=adj_conf, expected_impact=item.get("predicted_impact"),
        predicted_impact=item.get("predicted_impact"), evidence=evidence,
        assumptions=item.get("assumptions"), risks=risks,
        description=f"Fırsat {oid} ({item.get('opportunity_type')}) skor={item.get('score')} → {rec_type}",
        idempotency_key=f"opp:{oid}")
    rid = rec["id"]
    decision_id = None
    if auto_link_decision:
        try:
            link = rl.link_decision(rid)
            decision_id = link.get("decision_id")
        except Exception as exc:  # decision bağlama başarısızsa recommendation yine de geçerli
            audit.log("system", "pipeline_link_decision_failed", "ai_recommendation", rid, "system", str(exc)[:200])
    return {"opportunity_id": oid, "created": True, "recommendation_id": rid, "decision_id": decision_id,
            "recommendation_type": rec_type, "priority": priority, "reused": rec.get("current_status") is not None,
            "experience_influenced": prior["influenced"], "experience_signal": prior["net_signal"],
            "confidence_base": base_conf, "confidence_adjusted": adj_conf}


def run_pipeline(*, limit: int = 50, min_priority: str | None = None, auto_link_decision: bool = True,
                 weights: dict | None = None) -> dict:
    """SC→Opportunity→(skor)→Recommendation→Decision zincirini çalıştırır (idempotent).
    min_priority verilirse yalnız o ve üstü öncelikler recommendation olur."""
    analysis = oi.analyze(limit=limit, weights=weights)
    rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INSUFFICIENT_DATA": 4}
    threshold = rank.get(min_priority, 99) if min_priority else 99
    results, created, skipped = [], 0, 0
    for item in analysis["opportunities"]:
        if min_priority and rank.get(item.get("priority"), 9) > threshold:
            skipped += 1
            continue
        r = opportunity_to_recommendation(item, auto_link_decision=auto_link_decision)
        results.append(r)
        created += 1 if r.get("created") else 0
        skipped += 0 if r.get("created") else 1
    audit.log("system", "pipeline_run", "ai_recommendation", None, "system",
              f"opps={analysis['count']} recommendations={created} skipped={skipped}")
    return {"opportunities_analyzed": analysis["count"], "recommendations_created_or_reused": created,
            "skipped": skipped, "by_priority": analysis["by_priority"], "results": results,
            "note": "Idempotent (opp:<id>). Recommendation onayı GERÇEK aksiyon çalıştırmaz (action_engine + approval ayrı)."}


def chain(opportunity_id: str) -> dict:
    """Bir fırsatın uçtan uca zincirini (read-model) döndürür: Opportunity → Recommendation → Decision →
    feedback → Experience. Kanıt görünür kılınır."""
    from .. import db
    conn = db.connect()
    try:
        opp = conn.execute("SELECT id,type,title,url,keywords,score,status FROM opportunities WHERE id=?",
                           (opportunity_id,)).fetchone()
        recs = conn.execute("SELECT id,recommendation_type,current_status,decision_id,confidence,priority "
                            "FROM ai_recommendations WHERE opportunity_id=?", (opportunity_id,)).fetchall()
        rec_ids = [r["id"] for r in recs]
        feedback, episodes = [], []
        if rec_ids:
            ph = ",".join("?" for _ in rec_ids)
            feedback = [dict(r) for r in conn.execute(
                f"SELECT id,recommendation_id,feedback_type,created_at FROM recommendation_feedback "
                f"WHERE recommendation_id IN ({ph})", rec_ids).fetchall()]
            episodes = [dict(r) for r in conn.execute(
                f"SELECT id,experience_type,is_seeded,recommendation_id FROM oracle_episodes "
                f"WHERE recommendation_id IN ({ph})", rec_ids).fetchall()]
    finally:
        conn.close()
    return {"opportunity": dict(opp) if opp else None, "found": opp is not None,
            "recommendations": [dict(r) for r in recs], "feedback": feedback, "experiences": episodes,
            "connected": {"opportunity_to_recommendation": bool(recs),
                          "recommendation_to_decision": any(r["decision_id"] for r in recs),
                          "feedback_to_experience": bool(episodes)},
            "note": "Gerçek zincir durumu; eksik halkalar connected=false ile görünür."}
