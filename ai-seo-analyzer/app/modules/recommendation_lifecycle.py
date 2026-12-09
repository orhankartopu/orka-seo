"""Phase 29 Stage 4 — Recommendation Lifecycle Intelligence.

Mevcut ai_recommendations tablosunu KORUR/genişletir (ikinci sistem yok). Formal state machine +
değiştirilemez transition geçmişi + çoklu feedback + Intelligence Core/opportunity bağlantısı.

Güvenlik: öneri oluşturmak/onaylamak GERÇEK mutasyon DEĞİLDİR. 'Recommendation approval' ile
'action approval/execution' AYRIDIR — bu modül action_engine'i ÇALIŞTIRMAZ. Kullanıcı feedback
yorumu VERİDİR, talimat olarak yürütülmez. Deterministik; LLM/embedding çağırmaz.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from .. import db
from . import audit

# State machine (sadeleştirilmiş ama anlamları açık)
TRANSITIONS = {
    "DRAFT": ["PROPOSED", "CANCELLED"],
    "PROPOSED": ["UNDER_REVIEW", "CANCELLED", "EXPIRED"],
    "UNDER_REVIEW": ["APPROVED", "REJECTED", "DEFERRED", "REVISION_REQUIRED", "CANCELLED"],
    "REVISION_REQUIRED": ["PROPOSED", "CANCELLED"],
    "DEFERRED": ["UNDER_REVIEW", "CANCELLED", "EXPIRED"],
    "APPROVED": ["READY_FOR_EXECUTION", "CANCELLED"],
    "READY_FOR_EXECUTION": ["EXECUTING", "CANCELLED"],
    "EXECUTING": ["EXECUTED", "EXECUTION_FAILED"],
    "EXECUTION_FAILED": ["READY_FOR_EXECUTION", "CANCELLED"],
    "EXECUTED": ["VERIFYING"],
    "VERIFYING": ["VERIFIED", "EXECUTION_FAILED"],
    "VERIFIED": ["COMPLETED"],
}
TERMINAL = {"COMPLETED", "REJECTED", "CANCELLED", "EXPIRED"}
ALL_STATES = set(TRANSITIONS) | TERMINAL | {"READY_FOR_EXECUTION"}
FEEDBACK_TYPES = {"ACCEPTED", "REJECTED", "NOT_RELEVANT", "ALREADY_IMPLEMENTED", "TOO_RISKY",
                  "TOO_EXPENSIVE", "LOW_IMPACT", "INSUFFICIENT_EVIDENCE", "NEEDS_MORE_DATA",
                  "DEFERRED", "OTHER"}
PRIORITIES = {"CRITICAL", "HIGH", "MEDIUM", "LOW", "INSUFFICIENT_DATA"}
_JSON = ("expected_impact", "predicted_impact", "actual_impact", "evidence", "assumptions", "risks")


class InvalidTransition(ValueError):
    pass


class ConcurrencyConflict(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _j(v):
    return None if v is None else json.dumps(v, ensure_ascii=False)


def _loads(v):
    if v is None:
        return None
    try:
        return json.loads(v)
    except (json.JSONDecodeError, TypeError):
        return v


def create_recommendation(*, title: str, recommendation_type: str, site_id: str | None = None,
                          opportunity_id: str | None = None, decision_id: str | None = None,
                          description: str = "", target_url: str | None = None,
                          target_keyword: str | None = None, priority: str | None = None,
                          confidence: float | None = None, expected_impact=None, predicted_impact=None,
                          implementation_effort: int | None = None, evidence=None, assumptions=None,
                          risks=None, approval_requirement: str = "user_approval",
                          agent: str = "oracle", model: str = "deterministic",
                          idempotency_key: str | None = None) -> dict:
    if not title or not recommendation_type:
        raise ValueError("title ve recommendation_type zorunlu")
    if priority and priority not in PRIORITIES:
        raise ValueError(f"geçersiz priority: {priority}")
    if confidence is not None and not (0.0 <= float(confidence) <= 1.0):
        raise ValueError("confidence 0..1")
    key = idempotency_key
    conn = db.connect()
    try:
        if key:
            ex = conn.execute("SELECT id FROM ai_recommendations WHERE idempotency_key=?", (key,)).fetchone()
            if ex:
                audit.log("system", "recommendation_idempotent_hit", "ai_recommendation", ex["id"], "system", f"key={key}")
                return get(ex["id"])
        rid = "rec_" + uuid.uuid4().hex[:12]
        ts = _now()
        conn.execute(
            "INSERT INTO ai_recommendations(id,agent,model,task_type,input_summary,recommendation,"
            "ref_type,ref_id,created_at,updated_at,current_status,site_id,opportunity_id,decision_id,"
            "title,description,recommendation_type,target_url,target_keyword,priority,confidence,"
            "expected_impact,predicted_impact,implementation_effort,evidence,assumptions,risks,"
            "approval_requirement,idempotency_key,lifecycle_version) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)",
            (rid, agent, model, recommendation_type, (description or title)[:500], (description or title),
             "opportunity" if opportunity_id else None, opportunity_id, ts, ts, "DRAFT", site_id,
             opportunity_id, decision_id, title, description, recommendation_type, target_url,
             target_keyword, priority, confidence, _j(expected_impact), _j(predicted_impact),
             implementation_effort, _j(evidence), _j(assumptions), _j(risks), approval_requirement, key))
        conn.execute("INSERT INTO recommendation_transitions(id,recommendation_id,previous_status,new_status,"
                     "actor_type,actor_id,reason,created_at) VALUES (?,?,?,?,?,?,?,?)",
                     ("rt_" + uuid.uuid4().hex[:12], rid, None, "DRAFT", "system", agent, "created", ts))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "recommendation_created", "ai_recommendation", rid, "system", f"type={recommendation_type}")
    return get(rid)


def get(rid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM ai_recommendations WHERE id=?", (rid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        for f in _JSON:
            if f in d:
                d[f] = _loads(d[f])
        return d
    finally:
        conn.close()


def transition(rid: str, new_status: str, *, actor_type: str = "user", actor_id: str | None = None,
               reason: str = "", correlation_id: str | None = None, metadata: dict | None = None,
               expected_status: str | None = None) -> dict:
    """Kontrollü geçiş: geçerlilik + optimistic concurrency + idempotency + değiştirilemez history."""
    if new_status not in ALL_STATES:
        raise InvalidTransition(f"bilinmeyen status: {new_status}")
    conn = db.connect()
    try:
        r = conn.execute("SELECT current_status, lifecycle_version FROM ai_recommendations WHERE id=?",
                         (rid,)).fetchone()
        if not r:
            raise ValueError("recommendation bulunamadı")
        cur, ver = r["current_status"], r["lifecycle_version"]
        # idempotency: aynı correlation_id ile geçiş zaten işlendiyse tekrar yazma
        if correlation_id:
            dup = conn.execute("SELECT new_status FROM recommendation_transitions WHERE recommendation_id=? "
                               "AND correlation_id=?", (rid, correlation_id)).fetchone()
            if dup:
                return get(rid)
        if expected_status is not None and cur != expected_status:
            raise ConcurrencyConflict(f"beklenen {expected_status}, mevcut {cur}")
        if new_status not in TRANSITIONS.get(cur, []):
            raise InvalidTransition(f"{cur} → {new_status} geçersiz")
        ts = _now()
        # optimistic lock: yalnız beklenen version'da güncelle
        cur_upd = conn.execute("UPDATE ai_recommendations SET current_status=?, lifecycle_version=lifecycle_version+1, "
                               "updated_at=? WHERE id=? AND lifecycle_version=? AND current_status=?",
                               (new_status, ts, rid, ver, cur))
        if cur_upd.rowcount == 0:
            raise ConcurrencyConflict("eşzamanlı güncelleme algılandı (version değişti)")
        conn.execute("INSERT INTO recommendation_transitions(id,recommendation_id,previous_status,new_status,"
                     "actor_type,actor_id,reason,metadata,correlation_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     ("rt_" + uuid.uuid4().hex[:12], rid, cur, new_status, actor_type, actor_id, reason,
                      _j(metadata), correlation_id, ts))
        conn.commit()
    finally:
        conn.close()
    audit.log("user_decision", "recommendation_transition", "ai_recommendation", rid, actor_type,
              f"{cur}→{new_status}")
    return get(rid)


def history(rid: str) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT previous_status,new_status,actor_type,actor_id,reason,metadata,correlation_id,created_at "
            "FROM recommendation_transitions WHERE recommendation_id=? ORDER BY created_at", (rid,)).fetchall()]
    finally:
        conn.close()


def add_feedback(rid: str, feedback_type: str, *, reason: str | None = None, comment: str | None = None,
                 actor_type: str = "user", actor_id: str | None = None, related_evidence=None,
                 metadata: dict | None = None) -> dict:
    if feedback_type not in FEEDBACK_TYPES:
        raise ValueError(f"geçersiz feedback_type: {feedback_type}")
    conn = db.connect()
    try:
        if not conn.execute("SELECT 1 FROM ai_recommendations WHERE id=?", (rid,)).fetchone():
            raise ValueError("recommendation bulunamadı")
        fid = "fb_" + uuid.uuid4().hex[:12]
        # comment/reason KULLANICI VERİSİDİR — yalnız saklanır, asla talimat olarak yürütülmez.
        conn.execute("INSERT INTO recommendation_feedback(id,recommendation_id,feedback_type,reason,comment,"
                     "actor_type,actor_id,related_evidence,metadata,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (fid, rid, feedback_type, reason, comment, actor_type, actor_id, _j(related_evidence),
                      _j(metadata), _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("user_decision", "recommendation_feedback", "ai_recommendation", rid, actor_type, feedback_type)
    # GERÇEK kullanıcı feedback'ini Stage 5 Experience'a akıt (is_seeded=0). Best-effort, non-breaking:
    # episode kaydı başarısız olursa feedback yine de geçerli kalır. Seeded test verisinden AYRIDIR.
    episode_id = None
    if actor_type == "user":
        try:
            episode_id = _feedback_to_experience(rid, fid, feedback_type)
        except Exception as exc:
            audit.log("system", "feedback_experience_link_failed", "ai_recommendation", rid, "system", str(exc)[:200])
    return {"feedback_id": fid, "recommendation_id": rid, "feedback_type": feedback_type,
            "experience_episode_id": episode_id}


# feedback_type → Stage 5 experience_type eşlemesi (gerçek kullanıcı davranışı).
_FEEDBACK_EXPERIENCE = {
    "ACCEPTED": "RECOMMENDATION_ACCEPTED",
    "REJECTED": "RECOMMENDATION_REJECTED", "NOT_RELEVANT": "RECOMMENDATION_REJECTED",
    "TOO_RISKY": "RECOMMENDATION_REJECTED", "TOO_EXPENSIVE": "RECOMMENDATION_REJECTED",
    "LOW_IMPACT": "RECOMMENDATION_REJECTED",
    "INSUFFICIENT_EVIDENCE": "INSUFFICIENT_DATA", "NEEDS_MORE_DATA": "INSUFFICIENT_DATA",
    "DEFERRED": "INSUFFICIENT_DATA",
    "ALREADY_IMPLEMENTED": "USER_CORRECTION", "OTHER": "USER_CORRECTION",
}


def _feedback_to_experience(rid: str, fid: str, feedback_type: str) -> str | None:
    """GERÇEK feedback'i Experience episode'una dönüştürür (idempotent source_ref=fid, is_seeded=0)."""
    from . import experience_outcome as eo
    exp_type = _FEEDBACK_EXPERIENCE.get(feedback_type)
    if not exp_type:
        return None
    rec = get(rid)
    return eo.record_episode(
        experience_type=exp_type, source="recommendation_feedback", source_ref=fid,
        task=f"recommendation_feedback:{feedback_type}", recommendation_id=rid,
        decision_id=(rec or {}).get("decision_id"), opportunity_id=(rec or {}).get("opportunity_id"),
        site_id=(rec or {}).get("site_id"), action_taken=f"user_feedback:{feedback_type}",
        context=f"rec_type={(rec or {}).get('recommendation_type')}", is_seeded=False)


def feedback_list(rid: str) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT id,feedback_type,reason,comment,actor_type,actor_id,created_at FROM recommendation_feedback "
            "WHERE recommendation_id=? ORDER BY created_at", (rid,)).fetchall()]
    finally:
        conn.close()


def latest_feedback(rid: str) -> dict | None:
    fl = feedback_list(rid)
    return fl[-1] if fl else None


def list_recommendations(status: str | None = None, limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        if status:
            rows = conn.execute("SELECT id,title,recommendation_type,current_status,priority,confidence,created_at "
                                "FROM ai_recommendations WHERE current_status=? ORDER BY created_at DESC LIMIT ?",
                                (status, limit)).fetchall()
        else:
            rows = conn.execute("SELECT id,title,recommendation_type,current_status,priority,confidence,created_at "
                                "FROM ai_recommendations ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---- review kısayolları (RECOMMENDATION-düzeyi onay; ACTION execution DEĞİL) ----
def _ensure_review(rid):
    cur = get(rid)
    if cur and cur["current_status"] == "PROPOSED":
        transition(rid, "UNDER_REVIEW", actor_type="user", reason="review başladı")


def approve(rid, actor_id=None, reason="kullanıcı onayı"):
    """RECOMMENDATION onayı — gerçek SEO aksiyonu ÇALIŞTIRMAZ. Action execution ayrı akış (action_engine)."""
    _ensure_review(rid)
    return transition(rid, "APPROVED", actor_type="user", actor_id=actor_id, reason=reason)


def reject(rid, actor_id=None, reason="reddedildi"):
    _ensure_review(rid)
    r = transition(rid, "REJECTED", actor_type="user", actor_id=actor_id, reason=reason)
    add_feedback(rid, "REJECTED", reason=reason, actor_type="user", actor_id=actor_id)
    return r


def defer(rid, actor_id=None, reason="ertelendi"):
    _ensure_review(rid)
    return transition(rid, "DEFERRED", actor_type="user", actor_id=actor_id, reason=reason)


def request_revision(rid, actor_id=None, reason="revizyon istendi"):
    _ensure_review(rid)
    return transition(rid, "REVISION_REQUIRED", actor_type="user", actor_id=actor_id, reason=reason)


def link_decision(rid: str) -> dict:
    """Intelligence Core Decision Object ile ilişkilendir (varsa yeniden kullan; mükerrer üretme)."""
    from . import intelligence_core as ic
    rec = get(rid)
    if not rec:
        raise ValueError("recommendation bulunamadı")
    if rec.get("decision_id"):
        return {"recommendation_id": rid, "decision_id": rec["decision_id"], "reused": True}
    # P0-2: TEK kanonik idempotency anahtarı `rec:{rid}` (eski `rec_link:` kaldırıldı) —
    # from_recommendation ile aynı anahtar → rec başına tek Decision (duplicate yok).
    dec = ic.create_decision(analysis_type=f"recommendation:{rec['recommendation_type']}",
                             site_id=rec.get("site_id"), task_id=rid,
                             observations=[rec.get("title")] if rec.get("title") else None,
                             proposed_actions=[{"recommendation": rec.get("title")}],
                             approval_requirement="none", idempotency_key=f"rec:{rid}")
    did = dec["decision_id"]
    ic.link_source(did, "ai_recommendations", rid)
    if rec.get("evidence"):
        ic.add_evidence(did, source_type="recommendation", provenance="SYSTEM_OBSERVATION",
                        source_id=rid, evidence_text=str(rec.get("evidence"))[:1000])
    conn = db.connect()
    try:
        conn.execute("UPDATE ai_recommendations SET decision_id=?, updated_at=? WHERE id=?", (did, _now(), rid))
        conn.commit()
    finally:
        conn.close()
    return {"recommendation_id": rid, "decision_id": did, "reused": False}
