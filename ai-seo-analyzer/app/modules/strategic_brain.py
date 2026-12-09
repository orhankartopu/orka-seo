"""ORACLE ONE — Strategic Brain. Oracle'ın merkezi stratejik muhakeme katmanı.

Context Assembly → Problem Framing → Hypothesis Generation → Alternative Comparison →
Recommendation → Structured Output. Gerçek marka/SEO verisinden türetir.

İLKELER:
- Karar puanı yalnız LLM'in öznel puanına dayanmaz: çok-faktörlü, YAPILANDIRILABİLİR ağırlıklı,
  deterministik skor. LLM (model_router) yalnızca anlatı/sentez için opsiyoneldir; skoru/kararı belirlemez.
- Brand Brain güven seviyeleri AŞILMAZ: INFERRED/PROPOSED bilgi VERIFIED gibi sunulmaz.
- Eksik veride yapay kesinlik üretilmez (unknowns açıkça taşınır, confidence düşer).
- Her hipotez birden fazla alternatifle karşılaştırılır; HİÇBİR İŞLEM YAPMAMA seçeneği her zaman dahildir.
- Gerçek karar MEVCUT oracle_decisions üstünde tutulur (intelligence_core); ikinci karar sistemi yok.
"""
from __future__ import annotations

import json
import uuid

from . import strategic_context, intelligence_core, audit, brand_brain
from .. import db

# Çok-faktörlü skor ağırlıkları (yapılandırılabilir). Toplam normalize edilir.
# difficulty/risk/time "düşük iyidir" → skorlamada tersine çevrilir.
DEFAULT_WEIGHTS = {
    "brand_impact": 0.18,
    "audience_relevance": 0.12,
    "evidence_confidence": 0.18,
    "strategic_alignment": 0.14,
    "expected_business_value": 0.16,
    "implementation_difficulty": 0.08,  # inverted
    "time_to_impact": 0.06,             # inverted
    "risk": 0.05,                        # inverted
    "reversibility": 0.03,
}
_INVERTED = {"implementation_difficulty", "time_to_impact", "risk"}

# Mission 38: Öneri ODAĞA DUYARLI olsun — "aynı soruya hep aynı (H1) öneri" sorununu giderir.
# Odakla eşleşen hipoteze KÜÇÜK, ŞEFFAF, deterministik bir skor boost'u eklenir (kanıt/veri DEĞİŞMEZ).
_FOCUS_AFFINITY = {"authority": "H2", "content": "H2", "brand": "H2",
                   "technical": "H3", "growth": "H1", "competitor": "H2"}
_FOCUS_BOOST = 0.08


def _apply_focus_affinity(scored: list[dict], focus: str | None) -> list[dict]:
    """Odakla tematik eşleşen hipoteze şeffaf boost ekler ve yeniden sıralar. Odak yoksa değişmez."""
    label = _FOCUS_AFFINITY.get((focus or "").lower())
    if not label:
        return scored
    for h in scored:
        if h["label"] == label and h["kind"] != "no_action":
            h["score"] = round(min(1.0, h["score"] + _FOCUS_BOOST), 4)
            bd = dict(h.get("score_breakdown") or {})
            bd["focus_affinity"] = _FOCUS_BOOST
            h["score_breakdown"] = bd
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored


def _now() -> str:
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _j(v):
    return json.dumps(v, ensure_ascii=False) if v is not None else None


def _loads(v):
    if not v:
        return None
    try:
        return json.loads(v)
    except Exception:
        return v


# --------------------------------------------------------------------------- framing
def frame_problem(ctx: dict) -> dict:
    """Bağlamdan problem çerçevesi üretir (deterministik)."""
    sec = ctx.get("sections", {})
    goals = sec.get("goals", {}).get("data") or []
    goal_txt = "; ".join(g.get("statement", "") for g in goals[:3]) if goals else None
    opp = sec.get("opportunities", {}).get("data", {})
    opp_count = opp.get("count", 0)
    unknowns = []
    for key in ctx.get("missing_sections", []):
        unknowns.append(f"{key}: veri yok")
    gaps = sec.get("gaps", {}).get("data", {})
    for g in (gaps.get("gaps") or [])[:5]:
        unknowns.append(f"marka eksik: {g.get('category')}·{g.get('attr')}")
    return {
        "problem_statement": ctx.get("strategic_question"),
        "goal": goal_txt or "Tanımlı stratejik hedef yok (DISCOVERY önerilir).",
        "current_state": f"{opp_count} skorlanmış fırsat; "
                         f"veri yeterliliği {ctx.get('data_sufficiency')}.",
        "target_state": "Marka otoritesi ve organik/GEO görünürlüğünde ölçülebilir artış.",
        "constraints": ["Tek marka / tek site", "Yalnız yerel AI", "Canlı SEO mutasyonu yok (preview-only)"],
        "unknowns": unknowns,
        "success_criteria": ["Fırsat → öneri → karar zinciri izlenebilir",
                             "Kanıt güven seviyesiyle sunulur", "Beklenen etki ölçülür"],
    }


# ------------------------------------------------------------------- hypotheses
def _hyp(label, kind, description, *, evidence=None, assumptions=None, expected_impact="",
         difficulty=0.5, risk=0.4, confidence=0.5, measurement="", failure_condition="",
         dims=None):
    return {
        "label": label, "kind": kind, "description": description,
        "evidence": evidence or [], "assumptions": assumptions or [],
        "expected_impact": expected_impact, "difficulty": difficulty, "risk": risk,
        "confidence": confidence, "measurement": measurement,
        "failure_condition": failure_condition, "dims": dims or {},
    }


def generate_hypotheses(ctx: dict) -> list[dict]:
    """Gerçek bağlamdan birden fazla uygulanabilir hipotez üretir. HİÇBİR İŞLEM seçeneği dahil."""
    sec = ctx.get("sections", {})
    opp = sec.get("opportunities", {}).get("data", {})
    items = opp.get("items") or []
    goals = sec.get("goals", {}).get("data") or []
    brand = sec.get("brand", {}).get("data", {})
    know = brand.get("knowledge") or []
    has_authority = any(k.get("category") == "authority" for k in know)
    exp = sec.get("experience", {}).get("data", {})
    real_episodes = exp.get("real_episode_count", 0)

    hyps: list[dict] = []
    ev_opp = [{"claim": f"Fırsat: {o.get('target_keyword') or o.get('recommended_action')}",
               "source_table": "opportunity_intel", "source_ref": o.get("opportunity_id"),
               "tier": "OBSERVED"} for o in items[:4]]

    # H1 — en yüksek öncelikli fırsat kümesine yatırım
    if items:
        top = items[0]
        hyps.append(_hyp(
            "H1", "hypothesis",
            f"Öncelikli fırsat kümesine ({top.get('target_keyword') or top.get('recommended_action')}) "
            "içerik derinliği + iç link yatırımı yap.",
            evidence=ev_opp,
            assumptions=["Fırsat skorları mevcut SC/pozisyon verisini doğru yansıtıyor"],
            expected_impact="predicted: öncelikli sorgularda tıklama artışı (ölçülmeli)",
            difficulty=0.5, risk=0.35, confidence=min(0.7, 0.4 + 0.05 * len(items)),
            measurement="İlgili URL'lerde SC clicks/position 30/60 gün",
            failure_condition="60 günde pozisyon/clicks değişmezse hipotez reddedilir",
            dims={"brand_impact": 0.6, "audience_relevance": 0.7, "evidence_confidence": 0.6,
                  "strategic_alignment": 0.7, "expected_business_value": 0.65,
                  "implementation_difficulty": 0.5, "time_to_impact": 0.5, "risk": 0.35,
                  "reversibility": 0.8}))

    # H2 — marka otoritesi içerikleri (goal: brand authority)
    goal_authority = any("otorite" in (g.get("statement", "").lower()) or
                         "authority" in (g.get("statement", "").lower()) for g in goals)
    hyps.append(_hyp(
        "H2", "hypothesis",
        "Uzmanlık/otorite içerikleri (vaka, referans, E-E-A-T sinyalleri) geliştirerek marka otoritesini güçlendir.",
        evidence=([{"claim": "Hedef: marka otoritesi", "source_table": "brand_goals",
                    "source_ref": next((g.get("id") for g in goals), None), "tier": "USER_CONFIRMED"}]
                  if goal_authority else []),
        assumptions=["Otorite içeriği dönüşüm ve güveni artırır"],
        expected_impact="predicted: marka sorguları + GEO anılma (ölçülmeli)",
        difficulty=0.65, risk=0.4,
        confidence=0.55 if has_authority else 0.4,
        measurement="Marka sorgu hacmi, geri bağlantı, GEO anılma",
        failure_condition="90 günde otorite sinyali artmazsa gözden geçir",
        dims={"brand_impact": 0.85, "audience_relevance": 0.6, "evidence_confidence": 0.55 if has_authority else 0.35,
              "strategic_alignment": 0.9 if goal_authority else 0.6, "expected_business_value": 0.7,
              "implementation_difficulty": 0.65, "time_to_impact": 0.7, "risk": 0.4, "reversibility": 0.75}))

    # H3 — mevcut hizmet sayfalarını iyileştir (düşük riskli)
    hyps.append(_hyp(
        "H3", "alternative",
        "Mevcut hizmet/servis sayfalarını iyileştir (başlık, içerik tazeleme, iç link) — düşük riskli, hızlı.",
        evidence=ev_opp[:2],
        assumptions=["Mevcut sayfalarda iyileştirilebilir boşluk var"],
        expected_impact="predicted: mevcut sayfalarda CTR/pozisyon küçük artış",
        difficulty=0.3, risk=0.2, confidence=0.55,
        measurement="Sayfa bazlı SC clicks/CTR 30 gün",
        failure_condition="30 günde CTR değişmezse etkisiz",
        dims={"brand_impact": 0.45, "audience_relevance": 0.6, "evidence_confidence": 0.55,
              "strategic_alignment": 0.55, "expected_business_value": 0.5,
              "implementation_difficulty": 0.3, "time_to_impact": 0.35, "risk": 0.2, "reversibility": 0.9}))

    # H4 — veri toplama (eğer gerçek sonuç/kanıt yetersizse)
    if real_episodes == 0 or ctx.get("data_sufficiency", 1) < 0.6:
        hyps.append(_hyp(
            "H4", "alternative",
            "Önce ölçüm altyapısını güçlendir: gerçek sonuç/deney verisi topla, sonra büyük yatırım yap.",
            evidence=[{"claim": f"Gerçek episode sayısı={real_episodes}",
                       "source_table": "oracle_episodes", "source_ref": None, "tier": "OBSERVED"}],
            assumptions=["Karar kalitesi veri olmadan düşük kalır"],
            expected_impact="Doğrudan SEO etkisi yok; karar güvenini artırır",
            difficulty=0.35, risk=0.15, confidence=0.6,
            measurement="Gerçek sonuç kaydı sayısı",
            failure_condition="—",
            dims={"brand_impact": 0.2, "audience_relevance": 0.2, "evidence_confidence": 0.8,
                  "strategic_alignment": 0.5, "expected_business_value": 0.35,
                  "implementation_difficulty": 0.35, "time_to_impact": 0.5, "risk": 0.15, "reversibility": 1.0}))

    # No-action baseline (her zaman)
    hyps.append(_hyp(
        "H0", "no_action",
        "Hiçbir işlem yapma (baseline). Mevcut durumu koru, yalnız gözlemle.",
        evidence=[], assumptions=["Mevcut trend sürer"],
        expected_impact="Değişiklik yok; fırsat maliyeti riski",
        difficulty=0.0, risk=0.3, confidence=0.9,
        measurement="Baseline SC trendi",
        failure_condition="Rakip ilerlerse geri kalınır",
        dims={"brand_impact": 0.05, "audience_relevance": 0.05, "evidence_confidence": 0.9,
              "strategic_alignment": 0.1, "expected_business_value": 0.05,
              "implementation_difficulty": 0.0, "time_to_impact": 0.0, "risk": 0.3, "reversibility": 1.0}))
    return hyps


# ------------------------------------------------------------------- scoring
def score_hypothesis(dims: dict, weights: dict | None = None) -> dict:
    """Çok-faktörlü, ağırlıklı, deterministik skor. difficulty/risk/time tersine çevrilir."""
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    wsum = sum(w.values()) or 1.0
    contrib = {}
    total = 0.0
    for factor, weight in w.items():
        raw = float(dims.get(factor, 0.0))
        val = (1.0 - raw) if factor in _INVERTED else raw
        c = (weight / wsum) * val
        contrib[factor] = round(c, 4)
        total += c
    return {"score": round(total, 4), "contributions": contrib}


def compare_alternatives(hyps: list[dict], weights: dict | None = None) -> list[dict]:
    """Hipotezleri skorlayıp sıralar. Alternatifler gizlenmez; tümü döner."""
    scored = []
    for h in hyps:
        s = score_hypothesis(h.get("dims", {}), weights)
        scored.append({**h, "score": s["score"], "score_breakdown": s["contributions"]})
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored


# ------------------------------------------------------------------- orchestration
def analyze(strategic_question: str, *, focus: str | None = None,
            weights: dict | None = None, persist: bool = True) -> dict:
    """Tam stratejik analiz. Yapılandırılmış brief döndürür ve (persist) kaydeder."""
    if not strategic_question or not strategic_question.strip():
        raise ValueError("strategic_question zorunlu")
    ctx = strategic_context.assemble(strategic_question, focus=focus)
    frame = frame_problem(ctx)
    hyps = generate_hypotheses(ctx)
    scored = compare_alternatives(hyps, weights)
    scored = _apply_focus_affinity(scored, focus)  # Mission 38: odağa duyarlı öneri (deterministik)
    # Öneri = en yüksek skorlu NON-no_action; hepsi zayıfsa no_action önerilebilir
    actionable = [h for h in scored if h["kind"] != "no_action"]
    recommended = actionable[0] if actionable and actionable[0]["score"] >= scored[-1]["score"] else scored[0]
    for h in scored:
        h["is_recommended"] = (h["label"] == recommended["label"])

    # Güven: veri yeterliliği + önerinin evidence_confidence boyutu (yapay kesinlik yok)
    ev_conf = recommended.get("dims", {}).get("evidence_confidence", 0.4)
    confidence = round(min(0.9, 0.5 * ctx.get("data_sufficiency", 0.5) + 0.5 * ev_conf), 2)

    evidence = strategic_context.evidence_from_context(ctx)
    brief = {
        "id": "sb_" + uuid.uuid4().hex[:12],
        "title": strategic_question[:120],
        "strategic_question": strategic_question,
        "mode": "STRATEGIC",
        "status": "draft",
        "problem_statement": frame["problem_statement"],
        "context_summary": {"present": ctx.get("present_sections"),
                            "missing": ctx.get("missing_sections"),
                            "data_sufficiency": ctx.get("data_sufficiency"),
                            "frame": frame},
        "evidence": evidence,
        "assumptions": sorted({a for h in scored for a in h.get("assumptions", [])}),
        "unknowns": frame["unknowns"],
        "hypotheses": [h for h in scored if h["kind"] == "hypothesis"],
        "alternatives": [h for h in scored if h["kind"] in ("alternative", "no_action")],
        "recommended_strategy": recommended["description"],
        "recommended_label": recommended["label"],
        "rationale": f"En yüksek ağırlıklı skor ({recommended['score']}). "
                     f"Kanıt güveni {ev_conf}, veri yeterliliği {ctx.get('data_sufficiency')}.",
        "risks": [{"label": h["label"], "risk": h["risk"], "failure_condition": h["failure_condition"]}
                  for h in scored],
        "confidence": confidence,
        "confidence_basis": {"data_sufficiency": ctx.get("data_sufficiency"), "evidence_confidence": ev_conf},
        "expected_impact": recommended["expected_impact"],
        "success_metrics": frame["success_criteria"],
        "next_actions": [f"Öneriyi tartış (debate) ve karar ver: {recommended['label']}",
                         "Onaylanırsa recommendation lifecycle'a bağla (preview-only)"],
        "user_decision_required": True,
        "weights": {**DEFAULT_WEIGHTS, **(weights or {})},
        "all_scored": scored,
    }
    if persist:
        _persist_brief(brief)
    return brief


def _persist_brief(brief: dict) -> None:
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO strategic_briefs(id,title,strategic_question,mode,status,problem_statement,"
            "context_summary,evidence,assumptions,unknowns,recommended_strategy,rationale,risks,confidence,"
            "confidence_basis,expected_impact,success_metrics,next_actions,user_decision_required,weights,"
            "created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (brief["id"], brief["title"], brief["strategic_question"], brief["mode"], brief["status"],
             brief["problem_statement"], _j(brief["context_summary"]), _j(brief["evidence"]),
             _j(brief["assumptions"]), _j(brief["unknowns"]), brief["recommended_strategy"],
             brief["rationale"], _j(brief["risks"]), brief["confidence"], _j(brief["confidence_basis"]),
             brief["expected_impact"], _j(brief["success_metrics"]), _j(brief["next_actions"]),
             1 if brief["user_decision_required"] else 0, _j(brief["weights"]), _now()))
        for h in brief["all_scored"]:
            conn.execute(
                "INSERT INTO strategic_hypotheses(id,brief_id,label,kind,description,evidence,assumptions,"
                "expected_impact,difficulty,risk,confidence,measurement,failure_condition,score,score_breakdown,"
                "is_recommended,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("sh_" + uuid.uuid4().hex[:12], brief["id"], h["label"], h["kind"], h["description"],
                 _j(h.get("evidence")), _j(h.get("assumptions")), h.get("expected_impact"),
                 h.get("difficulty"), h.get("risk"), h.get("confidence"), h.get("measurement"),
                 h.get("failure_condition"), h.get("score"), _j(h.get("score_breakdown")),
                 1 if h.get("is_recommended") else 0, _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "strategic_brief_created", "strategic_brief", brief["id"], "oracle",
              f"rec={brief['recommended_label']} conf={brief['confidence']}")


def get_brief(brief_id: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM strategic_briefs WHERE id=?", (brief_id,)).fetchone()
        if not r:
            return None
        out = dict(r)
        for col in ("context_summary", "evidence", "assumptions", "unknowns", "risks",
                    "confidence_basis", "success_metrics", "next_actions", "weights"):
            out[col] = _loads(out.get(col))
        out["hypotheses"] = [_hyp_row(h) for h in conn.execute(
            "SELECT * FROM strategic_hypotheses WHERE brief_id=? ORDER BY score DESC", (brief_id,)).fetchall()]
        return out
    finally:
        conn.close()


def _hyp_row(r) -> dict:
    d = dict(r)
    for col in ("evidence", "assumptions", "score_breakdown"):
        d[col] = _loads(d.get(col))
    d["is_recommended"] = bool(d.get("is_recommended"))
    return d


def list_briefs(status: str | None = None, limit: int = 50) -> list[dict]:
    conn = db.connect()
    try:
        q = "SELECT id,title,strategic_question,mode,status,recommended_strategy,confidence,decision_id,created_at FROM strategic_briefs"
        params: list = []
        if status:
            q += " WHERE status=?"
            params.append(status)
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        return [dict(r) for r in conn.execute(q, params).fetchall()]
    finally:
        conn.close()


def decide(brief_id: str, *, chosen_label: str, rationale: str, actor: str = "user",
           site_id: str | None = None) -> dict:
    """Kullanıcı kararını MEVCUT oracle_decisions'a yazar ve brief'e bağlar. Oracle tek başına karar vermez."""
    brief = get_brief(brief_id)
    if not brief:
        raise ValueError("brief bulunamadı")
    chosen = next((h for h in brief["hypotheses"] if h["label"] == chosen_label), None)
    if chosen is None:
        # alternatifler ayrı tabloda değil; tüm hipotezler strategic_hypotheses'te
        raise ValueError(f"seçenek bulunamadı: {chosen_label}")
    dec = intelligence_core.create_decision(
        analysis_type="strategic", site_id=site_id,
        observations=[brief["problem_statement"]],
        assumptions=brief.get("assumptions"),
        opportunities=[chosen["description"]],
        risks=brief.get("risks"),
        proposed_actions=[chosen["description"]],
        confidence=brief.get("confidence"),
        confidence_basis=brief.get("confidence_basis"),
        approval_requirement="user_approval",
        status="PROPOSED",
        idempotency_key=f"strategic:{brief_id}:{chosen_label}")
    did = dec["decision_id"]
    intelligence_core.add_evidence(
        did, source_type="strategic_brief", provenance="MODEL_INFERENCE",
        source_reference=brief_id, evidence_text=f"Kullanıcı kararı: {chosen_label}. Gerekçe: {rationale}",
        confidence=brief.get("confidence"))
    intelligence_core.link_source(did, "strategic_briefs", brief_id, relation="decided_from")
    conn = db.connect()
    try:
        conn.execute("UPDATE strategic_briefs SET status='decided', decision_id=?, updated_at=? WHERE id=?",
                     (did, _now(), brief_id))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "strategic_decision", "decision", did, actor, f"brief={brief_id} choice={chosen_label}")
    return {"brief_id": brief_id, "decision_id": did, "chosen": chosen_label, "status": "decided"}
