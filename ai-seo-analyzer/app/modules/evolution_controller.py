"""Phase 21 Evolution Controller — Oracle'ın uçtan uca gelişim döngüsünü KOORDİNE eden
orkestrasyon + karar katmanı:

Weakness → Opportunity → Human Accept → Improvement Session → Code Generation → Static Review
→ Validation → Benchmark → Human Decision → Release Candidate.

İLKE: Oracle gelişim sürecini YÖNETEBİLİR; ancak kendi güvenlik sınırlarının ÜZERİNDE yetki sahibi
olamaz. Bu modül YENİ kod üretme/çalıştırma/merge/deploy yetkisi OLUŞTURMAZ — mevcut modülleri
(Phase 18/19/20) ve Autonomy (Phase 17) otoritesini kullanır, onların yerine geçmez.

Deterministik: state machine + policy kararları LLM gerektirmez. Validation BLOCKED, PASSED'a
çevrilemez. Onaylar payload/evidence hash'e bağlıdır. Geçmiş IMMUTABLE.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone, timedelta

from .redact import clean
from .. import db
from ..config import PROJECT_DIR
from . import (audit, autonomy, weakness_opportunity as wo, improvement_lab as lab,
               validation_engine as ve, experience)

# ---- state machine ----
STATES = [
    "OPPORTUNITY_DETECTED", "OPPORTUNITY_ACCEPTED", "READY_FOR_ANALYSIS", "ANALYZING", "PLAN_READY",
    "WAITING_FOR_GENERATION_PERMISSION", "GENERATION_READY", "GENERATING", "CODE_GENERATED",
    "STATIC_REVIEW_PENDING", "STATIC_REVIEWED", "WAITING_FOR_VALIDATION", "VALIDATING",
    "VALIDATION_PASSED", "VALIDATION_FAILED", "VALIDATION_BLOCKED", "VALIDATION_INCONCLUSIVE",
    "WAITING_FOR_HUMAN_REVIEW", "APPROVED_FOR_RELEASE_CANDIDATE",
    "REJECTED", "DEFERRED", "CANCELLED", "COMPLETED",
]
_TRANSITIONS = {
    "OPPORTUNITY_DETECTED": {"OPPORTUNITY_ACCEPTED", "DEFERRED", "CANCELLED"},
    "OPPORTUNITY_ACCEPTED": {"READY_FOR_ANALYSIS", "DEFERRED", "CANCELLED"},
    "READY_FOR_ANALYSIS": {"ANALYZING", "WAITING_FOR_GENERATION_PERMISSION", "CANCELLED"},
    "ANALYZING": {"PLAN_READY", "WAITING_FOR_GENERATION_PERMISSION", "CANCELLED"},
    "PLAN_READY": {"WAITING_FOR_GENERATION_PERMISSION", "GENERATION_READY", "CANCELLED"},
    "WAITING_FOR_GENERATION_PERMISSION": {"GENERATION_READY", "READY_FOR_ANALYSIS", "DEFERRED", "CANCELLED"},
    "GENERATION_READY": {"GENERATING", "CANCELLED"},
    "GENERATING": {"CODE_GENERATED", "VALIDATION_FAILED", "CANCELLED"},
    "CODE_GENERATED": {"STATIC_REVIEW_PENDING", "STATIC_REVIEWED", "CANCELLED"},
    "STATIC_REVIEW_PENDING": {"STATIC_REVIEWED", "CANCELLED"},
    "STATIC_REVIEWED": {"WAITING_FOR_VALIDATION", "CANCELLED"},
    "WAITING_FOR_VALIDATION": {"VALIDATING", "CANCELLED"},
    "VALIDATING": {"VALIDATION_PASSED", "VALIDATION_FAILED", "VALIDATION_BLOCKED",
                   "VALIDATION_INCONCLUSIVE", "CANCELLED"},
    "VALIDATION_PASSED": {"WAITING_FOR_HUMAN_REVIEW", "CANCELLED"},
    "VALIDATION_FAILED": {"READY_FOR_ANALYSIS", "REJECTED", "DEFERRED", "CANCELLED"},
    "VALIDATION_BLOCKED": {"WAITING_FOR_HUMAN_REVIEW", "DEFERRED", "CANCELLED"},
    "VALIDATION_INCONCLUSIVE": {"WAITING_FOR_HUMAN_REVIEW", "DEFERRED", "CANCELLED"},
    "WAITING_FOR_HUMAN_REVIEW": {"APPROVED_FOR_RELEASE_CANDIDATE", "REJECTED", "DEFERRED", "CANCELLED"},
    "APPROVED_FOR_RELEASE_CANDIDATE": {"COMPLETED", "CANCELLED"},
    "REJECTED": set(), "DEFERRED": {"READY_FOR_ANALYSIS", "CANCELLED"}, "CANCELLED": set(), "COMPLETED": set(),
}
_TERMINAL = {"REJECTED", "CANCELLED", "COMPLETED"}
_DECISION_TYPES = {"opportunity_accept", "ai_development", "human_review", "validation_exception", "release_candidate"}
APPROVAL_TTL_HOURS = 72


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def _loads(v, d=None):
    try:
        return json.loads(v) if v else (d if d is not None else {})
    except (json.JSONDecodeError, TypeError):
        return d if d is not None else {}


def _hash(payload: dict) -> str:
    return hashlib.sha256(_j(payload).encode("utf-8", "replace")).hexdigest()[:32]


def _git_head() -> str:
    import subprocess
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(PROJECT_DIR),
                           capture_output=True, text=True, timeout=5)
        return (r.stdout or "").strip() or "unknown"
    except Exception:
        return "unknown"


# ================= EVENT / TRANSITION (immutable) =================
def _event(cid: str, event_type: str, actor: str = "system", detail: str = "") -> None:
    detail = clean(detail, 400)
    conn = db.connect()
    try:
        conn.execute("INSERT INTO evolution_events(cycle_id,event_type,actor,detail,created_at) "
                     "VALUES (?,?,?,?,?)", (cid, event_type, actor, detail[:400], _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", f"evolution_{event_type}", "evolution_cycle", cid, actor, detail[:160])


def _transition(cid: str, to: str, reason: str, *, evidence="", required_permission="",
                actor: str = "system") -> None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT status FROM evolution_cycles WHERE id=?", (cid,)).fetchone()
        if not r:
            raise ValueError("Döngü bulunamadı.")
        cur = r[0]
        if to != cur and to not in _TRANSITIONS.get(cur, set()):
            raise ValueError(f"Geçersiz durum geçişi: {cur} → {to}")
        conn.execute("INSERT INTO evolution_transitions(id,cycle_id,from_state,to_state,reason,evidence,"
                     "required_permission,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (uuid.uuid4().hex[:12], cid, cur, to, reason[:300], str(evidence)[:300],
                      required_permission, actor, _now()))
        fin = _now() if to in _TERMINAL else None
        conn.execute("UPDATE evolution_cycles SET status=?, updated_at=?, finalized_at=COALESCE(?,finalized_at) WHERE id=?",
                     (to, _now(), fin, cid))
        conn.commit()
    finally:
        conn.close()
    _event(cid, f"STATE_{to}", actor, reason[:160])


def _set(cid: str, **fields) -> None:
    if not fields:
        return
    sets = [f"{k}=?" for k in fields] + ["updated_at=?"]
    vals = list(fields.values()) + [_now(), cid]
    conn = db.connect()
    try:
        conn.execute(f"UPDATE evolution_cycles SET {', '.join(sets)} WHERE id=?", vals)
        conn.commit()
    finally:
        conn.close()


# ================= AUTONOMY / KILL-SWITCH =================
def _autonomy(capability: str, action: str = "recommend") -> dict:
    return autonomy.evaluate(capability, action=action, initiator="user", actor="user", log=False)


def _kill_switch_active() -> bool:
    st = autonomy.get_state()
    return bool(st.get("emergency_stop")) or bool(st.get("paused"))


def _enforce_kill_switch(cid: str) -> None:
    """Kill-switch: yeni işlem durur, aktif işlem güvenle iptal edilir (cycle duraklatılır), blocker + audit."""
    _set(cid, paused=1)
    _add_blocker(cid, "kill_switch", "autonomy", "Kill-switch/pause aktif — tüm gelişim işlemleri durdu.",
                 "autonomy", "high", "Kill-switch'i kullanıcı kaldırmalı.")
    _event(cid, "KILL_SWITCH_ENFORCED", "system", "emergency_stop/paused")


# ================= BLOCKERS =================
def _add_blocker(cid, blocker_id, category, description, source, severity, resolution) -> None:
    conn = db.connect()
    try:
        ex = conn.execute("SELECT id FROM evolution_blockers WHERE cycle_id=? AND blocker_id=?",
                          (cid, blocker_id)).fetchone()
        if ex:
            conn.execute("UPDATE evolution_blockers SET status='OPEN', description=?, severity=?, resolved_at=NULL WHERE id=?",
                         (description[:300], severity, ex[0]))
        else:
            conn.execute("INSERT INTO evolution_blockers(id,cycle_id,blocker_id,category,description,source,"
                         "severity,resolution_requirement,status,detected_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (uuid.uuid4().hex[:12], cid, blocker_id, category, description[:300], source,
                          severity, resolution[:200], "OPEN", _now()))
        conn.commit()
    finally:
        conn.close()


def _resolve_blocker(cid, blocker_id) -> None:
    conn = db.connect()
    try:
        conn.execute("UPDATE evolution_blockers SET status='RESOLVED', resolved_at=? WHERE cycle_id=? AND blocker_id=? AND status='OPEN'",
                     (_now(), cid, blocker_id))
        conn.commit()
    finally:
        conn.close()


def blockers(cid: str, only_open: bool = False) -> list[dict]:
    conn = db.connect()
    try:
        q = "SELECT * FROM evolution_blockers WHERE cycle_id=?" + (" AND status='OPEN'" if only_open else "")
        return [dict(r) for r in conn.execute(q + " ORDER BY detected_at", (cid,)).fetchall()]
    finally:
        conn.close()


def _recompute_blockers(cid: str, opp, sess, val) -> None:
    """Bağımlılık/engel motoru — deterministik. Çözülen engelleri kapatır, yenileri açar."""
    # opportunity kabul edilmemiş
    if not opp or opp.get("status") != "ACCEPTED":
        _add_blocker(cid, "opportunity_not_accepted", "approval", "Fırsat kullanıcı tarafından kabul edilmemiş.",
                     "phase18", "medium", "Kullanıcı fırsatı kabul etmeli (opportunity_accept).")
    else:
        _resolve_blocker(cid, "opportunity_not_accepted")
    # generation izni
    gen = _autonomy("code_generation")
    if gen["decision"] != "ALLOW":
        _add_blocker(cid, "generation_permission", "autonomy", f"Kod üretimi izni yok: {gen['reason']}",
                     "phase17", "medium", "Kullanıcı 'ai_development'ı ve code_generation yeteneğini açmalı.")
    else:
        _resolve_blocker(cid, "generation_permission")
    # güvenli yürütme ortamı (Phase 20 sandbox) — her değerlendirmede güncellenir, kalıcı sabit değil
    sbx = ve.assess_sandbox()
    if not sbx["available"]:
        _add_blocker(cid, "no_safe_sandbox", "environment",
                     "Doğrulanabilir OS yürütme sandbox'ı yok — dinamik doğrulama BLOCKED.",
                     "phase20", "high", "Güvenli yürütme ortamı (container/VM) kurulmalı; aksi halde dinamik doğrulama yapılamaz.")
    else:
        _resolve_blocker(cid, "no_safe_sandbox")
    # validation BLOCKED/FAILED
    if val:
        if val["status"] == "VALIDATION_BLOCKED":
            _add_blocker(cid, "validation_blocked", "validation",
                         "Validation BLOCKED — 'çalışıyor' kanıtlanamadı; release candidate uygun değil.",
                         "phase20", "high", "Güvenli ortam + yeniden doğrulama gerekir.")
        else:
            _resolve_blocker(cid, "validation_blocked")
        if val["status"] == "VALIDATION_FAILED":
            _add_blocker(cid, "validation_failed", "validation", "Validation FAILED — yeniden geliştirme gerekli.",
                         "phase20", "high", "Aday düzeltilip yeniden üretilmeli.")
        else:
            _resolve_blocker(cid, "validation_failed")


# ================= CREATE =================
def create_cycle(opportunity_id: str, improvement_session_id: str | None = None, actor: str = "user") -> dict:
    opp = wo.get_opportunity(opportunity_id)
    if not opp:
        raise ValueError("Fırsat bulunamadı.")
    sess = lab.get_session(improvement_session_id) if improvement_session_id else None
    if improvement_session_id and not sess:
        raise ValueError("Improvement oturumu bulunamadı.")
    cid = uuid.uuid4().hex[:12]
    init = "OPPORTUNITY_ACCEPTED" if opp["status"] == "ACCEPTED" else "OPPORTUNITY_DETECTED"
    conn = db.connect()
    try:
        conn.execute("INSERT INTO evolution_cycles(id,opportunity_id,improvement_session_id,status,title,"
                     "source_branch,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                     (cid, opportunity_id, improvement_session_id, init, opp["title"][:160],
                      _git_head()[:40], _now(), _now()))
        conn.execute("INSERT INTO evolution_transitions(id,cycle_id,from_state,to_state,reason,evidence,"
                     "required_permission,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (uuid.uuid4().hex[:12], cid, None, init, "Döngü oluşturuldu", opportunity_id, "", actor, _now()))
        conn.commit()
    finally:
        conn.close()
    _event(cid, "CREATED", actor, f"opportunity={opportunity_id}")
    _refresh(cid)
    return get_cycle(cid)


# ================= ORCHESTRATOR =================
def _artifacts(c: dict):
    opp = wo.get_opportunity(c["opportunity_id"])
    sess = lab.get_session(c["improvement_session_id"]) if c.get("improvement_session_id") else None
    val = ve.get_validation(c["validation_id"]) if c.get("validation_id") else None
    return opp, sess, val


def _refresh(cid: str) -> None:
    """Blocker'ları ve bağlı artefakt durumunu yeniden hesaplar (eylem yapmaz)."""
    c = get_cycle(cid)
    if not c:
        return
    opp, sess, val = _artifacts(c)
    _recompute_blockers(cid, opp, sess, val)


def _map_validation_state(val: dict) -> str | None:
    return {"VALIDATION_PASSED": "VALIDATION_PASSED", "VALIDATION_FAILED": "VALIDATION_FAILED",
            "VALIDATION_BLOCKED": "VALIDATION_BLOCKED", "VALIDATION_INCONCLUSIVE": "VALIDATION_INCONCLUSIVE"
            }.get(val["status"])


_GEN_CHAIN = ["OPPORTUNITY_ACCEPTED", "READY_FOR_ANALYSIS", "ANALYZING", "PLAN_READY",
              "GENERATION_READY", "GENERATING", "CODE_GENERATED"]


def _fast_forward_generated(cid: str, actor: str) -> None:
    """Attached oturum zaten üretilmişse cycle'ı üretim izni gate'ini ATLAYARAK CODE_GENERATED'e taşır
    (üretim gerçekten yapıldığı için izin gate'i uygulanmaz). Geçerli geçişlerle, tek yönde."""
    cur = get_cycle(cid)["status"]
    if cur not in _GEN_CHAIN or cur == "CODE_GENERATED":
        return
    i = _GEN_CHAIN.index(cur)
    for nxt in _GEN_CHAIN[i + 1:]:
        if nxt in _TRANSITIONS.get(get_cycle(cid)["status"], set()):
            _transition(cid, nxt, "Attached oturum zaten üretildi (gerçek)", actor=actor)


def step(cid: str, actor: str = "user") -> dict:
    """Bir sonraki GÜVENLİ otomatik adımı atar. İnsan onayı/izin gereken adımlarda DURUR.
    Kill-switch önce kontrol edilir. Yeni yetki üretmez."""
    c = get_cycle(cid)
    if not c:
        raise ValueError("Döngü bulunamadı.")
    # 1) kill-switch her zaman önce
    if _kill_switch_active():
        _enforce_kill_switch(cid)
        return {"cycle_id": cid, "halted": True, "next_best_action": next_best_action(cid)}
    if c["paused"] or c["status"] in _TERMINAL or c["status"] in ("WAITING_FOR_HUMAN_REVIEW", "APPROVED_FOR_RELEASE_CANDIDATE"):
        _refresh(cid)
        return {"cycle_id": cid, "halted": c["status"] in _TERMINAL, "next_best_action": next_best_action(cid)}

    opp, sess, val = _artifacts(c)
    st = c["status"]
    did = None
    sess_generated = bool(sess) and sess["status"] in ("GENERATED", "STATIC_REVIEW", "REVIEW_REQUIRED", "ACCEPTED_FOR_VALIDATION")

    # Attached oturum zaten üretilmiş: üretim izni gate'ini atla, doğrulamaya ilerle
    if sess_generated and st in _GEN_CHAIN and st != "CODE_GENERATED":
        if st == "OPPORTUNITY_DETECTED":
            pass
        else:
            _fast_forward_generated(cid, actor)
            st = get_cycle(cid)["status"]
            did = "fast_forward_generated"

    if st == "OPPORTUNITY_DETECTED":
        if opp and opp["status"] == "ACCEPTED":
            _transition(cid, "OPPORTUNITY_ACCEPTED", "Fırsat kabul edilmiş", evidence=opp["status"], actor=actor)
            did = "opportunity_accepted"
        # else: insan kabulü bekler (durur)
    elif st == "OPPORTUNITY_ACCEPTED":
        if not sess:
            s = lab.create_session(c["opportunity_id"], actor=actor)
            _set(cid, improvement_session_id=s["id"])
        _transition(cid, "READY_FOR_ANALYSIS", "Geliştirme oturumu hazır", actor=actor)
        did = "session_ready"
    elif st in ("READY_FOR_ANALYSIS", "WAITING_FOR_GENERATION_PERMISSION"):
        dec = _autonomy("code_analysis")
        if dec["decision"] != "ALLOW":
            if st != "WAITING_FOR_GENERATION_PERMISSION":
                _transition(cid, "WAITING_FOR_GENERATION_PERMISSION", dec["reason"],
                            required_permission="ai_development", actor=actor)
            did = "waiting_permission"
        else:
            if sess and sess["status"] == "DISCOVERED":
                lab.analyze(sess["id"], actor=actor)
                lab.plan(sess["id"], actor=actor)
            _transition(cid, "ANALYZING" if st == "READY_FOR_ANALYSIS" else "GENERATION_READY",
                        "Analiz/plan hazır; kod üretimi Lab üzerinden yapılmalı", actor=actor)
            did = "analyzed"
    elif st in ("CODE_GENERATED", "STATIC_REVIEW_PENDING", "STATIC_REVIEWED", "WAITING_FOR_VALIDATION", "VALIDATING"):
        did = _advance_validation(cid, c, sess, val, actor) or did
    elif st in ("VALIDATION_PASSED", "VALIDATION_BLOCKED", "VALIDATION_INCONCLUSIVE"):
        _transition(cid, "WAITING_FOR_HUMAN_REVIEW",
                    "Doğrulama tamamlandı — insan incelemesi gerekli", evidence=st, actor=actor)
        did = "awaiting_human_review"
    elif st == "VALIDATION_FAILED":
        did = None

    _refresh(cid)
    return {"cycle_id": cid, "performed": did, "status": get_cycle(cid)["status"],
            "next_best_action": next_best_action(cid)}


_VAL_CHAIN = ["CODE_GENERATED", "STATIC_REVIEWED", "WAITING_FOR_VALIDATION", "VALIDATING"]


def _advance_validation(cid, c, sess, val, actor) -> str | None:
    if not sess or sess["status"] not in ("GENERATED", "STATIC_REVIEW", "REVIEW_REQUIRED", "ACCEPTED_FOR_VALIDATION"):
        return None
    # CODE_GENERATED → … → VALIDATING (geçerli geçişlerle)
    cur = get_cycle(cid)["status"]
    if cur in _VAL_CHAIN:
        for nxt in _VAL_CHAIN[_VAL_CHAIN.index(cur) + 1:]:
            if nxt in _TRANSITIONS.get(get_cycle(cid)["status"], set()):
                _transition(cid, nxt, "Doğrulamaya ilerliyor", actor=actor)
    if not val:
        v = ve.create_validation(sess["id"], actor=actor)
        _set(cid, validation_id=v["id"])
        val = ve.run_validation(v["id"], actor=actor)
    mapped = _map_validation_state(val)
    cur = get_cycle(cid)["status"]
    if mapped and mapped != cur and mapped in _TRANSITIONS.get(cur, set()):
        _transition(cid, mapped, f"Doğrulama sonucu: {val.get('result_class')}",
                    evidence=val.get("result_class"), actor=actor)
        return "validated"
    return None


# ================= NEXT BEST ACTION (deterministik) =================
def next_best_action(cid: str) -> dict:
    c = get_cycle(cid)
    if not c:
        raise ValueError("Döngü bulunamadı.")
    opp, sess, val = _artifacts(c)
    st = c["status"]
    open_blockers = blockers(cid, only_open=True)

    def nba(action, reason, risk="low", conf=0.9, perms=None, src=None):
        return {"action": action, "reason": reason,
                "supporting_evidence": {"state": st, "validation": (val or {}).get("status"),
                                        "session": (sess or {}).get("status"), "opportunity": (opp or {}).get("status")},
                "blocking_conditions": [b["blocker_id"] for b in open_blockers],
                "required_permissions": perms or [], "risk": risk, "confidence": conf,
                "source_modules": src or ["evolution_controller"]}

    if _kill_switch_active():
        return nba("HALT", "Kill-switch/pause aktif — tüm işlemler durdu. Kullanıcı kaldırmalı.", "high", 1.0,
                   ["kill_switch_release"], ["autonomy"])
    if st in _TERMINAL:
        return nba("NONE", f"Döngü sonlandı ({st}).", "low", 1.0)
    if not opp:
        return nba("NEED_MORE_DATA", "Fırsat bulunamadı.", "low", 0.5)
    if st == "OPPORTUNITY_DETECTED":
        if opp["status"] in ("PROPOSED", "UNDER_REVIEW"):
            extra = " (UNRANKED/kanıt yetersiz — yine de kabul edilebilir ama dikkatli)" if not opp.get("ranked") else ""
            return nba("ACCEPT_OPPORTUNITY", f"Fırsat kabul bekliyor{extra}.", "low", 0.9, ["opportunity_accept"], ["phase18"])
        return nba("ADVANCE", "Fırsat kabul edilmiş; döngüyü ilerlet (step).", "low", 0.9)
    if st in ("READY_FOR_ANALYSIS", "WAITING_FOR_GENERATION_PERMISSION"):
        if _autonomy("code_analysis")["decision"] != "ALLOW":
            return nba("WAIT_GENERATION_PERMISSION",
                       "Kod analizi/üretimi izni yok. Kullanıcı Autonomy'den 'AI geliştirme'yi açmalı.",
                       "medium", 0.95, ["ai_development"], ["phase17", "phase19"])
        return nba("ANALYZE", "İzin var; analiz + plan çalıştırılabilir (step).", "low", 0.9, [], ["phase19"])
    if st in ("PLAN_READY", "GENERATION_READY"):
        return nba("GENERATE_CODE", "Kod adayı Improvement Lab üzerinden üretilmeli (izin + onay gerekir).",
                   "medium", 0.85, ["ai_development"], ["phase19"])
    if st in ("CODE_GENERATED", "STATIC_REVIEW_PENDING", "STATIC_REVIEWED", "WAITING_FOR_VALIDATION"):
        return nba("RUN_VALIDATION", "Aday doğrulanmalı (Phase 20: statik+güvenlik; dinamik sandbox'a bağlı).",
                   "low", 0.9, [], ["phase20"])
    if st == "VALIDATION_FAILED":
        return nba("REDEVELOP", "Doğrulama başarısız — aday yeniden geliştirilmeli.", "medium", 0.9, [], ["phase20"])
    if st == "VALIDATION_BLOCKED":
        return nba("HUMAN_REVIEW",
                   "Dinamik doğrulama engellendi (güvenli sandbox yok) — 'çalışıyor' KANITLANAMADI. "
                   "Release candidate UYGUN DEĞİL; insan incelemesi gerekir.", "medium", 0.9,
                   ["human_review"], ["phase20"])
    if st == "VALIDATION_INCONCLUSIVE":
        return nba("COLLECT_EVIDENCE", "Yeterli kanıt yok — ek doğrulama/veri gerekir.", "medium", 0.7, [], ["phase20"])
    if st == "VALIDATION_PASSED":
        return nba("HUMAN_REVIEW", "Doğrulama geçti — insan incelemesi gerekir (otomatik onay değil).",
                   "low", 0.9, ["human_review"], ["phase20"])
    if st == "WAITING_FOR_HUMAN_REVIEW":
        eligible = bool(val) and val["status"] == "VALIDATION_PASSED"
        if eligible:
            return nba("APPROVE_RELEASE_CANDIDATE", "Doğrulama geçti; kullanıcı release candidate onaylayabilir.",
                       "medium", 0.85, ["release_candidate"], ["phase20", "phase22"])
        return nba("HUMAN_DECISION",
                   "Doğrulama PASSED değil (BLOCKED/INCONCLUSIVE) — release candidate UYGUN DEĞİL. "
                   "Kullanıcı reddedebilir/erteleyebilir.", "medium", 0.9, ["human_review"], ["phase20"])
    if st == "APPROVED_FOR_RELEASE_CANDIDATE":
        return nba("PREPARE_RELEASE_CANDIDATE", "Onaylandı — release candidate hazırlanabilir (gerçek yayın YOK).",
                   "medium", 0.85, [], ["phase22"])
    return nba("NEED_MORE_DATA", "Belirsiz durum.", "low", 0.5)


# ================= HUMAN ACTIONS / APPROVAL GATE =================
def _cycle_payload(c: dict) -> dict:
    """Onayın bağlandığı payload — ilgili artefakt kimlikleri + durum. Değişirse onay geçersiz."""
    _, sess, val = _artifacts(c)
    return {"cycle_id": c["id"], "opportunity_id": c["opportunity_id"],
            "session_id": c.get("improvement_session_id"),
            "files_hash": (val or {}).get("files_hash"), "validation_id": c.get("validation_id"),
            "validation_status": (val or {}).get("status")}


def current_payload_hash(cid: str) -> str:
    return _hash(_cycle_payload(get_cycle(cid)))


def _record_approval(cid, decision_type, decision, payload_hash, reason, actor, risk_category="normal") -> str:
    aid = uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO evolution_approvals(id,cycle_id,decision_type,decision,actor,evidence_hash,"
                     "payload_hash,risk_category,reason,approved_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (aid, cid, decision_type, decision, actor, _hash({"cid": cid, "dt": decision_type}),
                      payload_hash, risk_category, reason[:300], _now(),
                      (datetime.now(timezone.utc) + timedelta(hours=APPROVAL_TTL_HOURS)).isoformat()))
        conn.commit()
    finally:
        conn.close()
    _event(cid, f"APPROVAL_{decision_type}_{decision}", actor, f"risk={risk_category}")
    return aid


def accept_opportunity(cid: str, actor: str = "user") -> dict:
    c = get_cycle(cid)
    if not c:
        raise ValueError("Döngü bulunamadı.")
    opp = wo.get_opportunity(c["opportunity_id"])
    if not opp:
        raise ValueError("Fırsat bulunamadı.")
    if opp["status"] != "ACCEPTED":
        wo.set_opportunity_status(c["opportunity_id"], "ACCEPTED", actor=actor)
    _record_approval(cid, "opportunity_accept", "approved", current_payload_hash(cid), "Fırsat kabul edildi", actor)
    if c["status"] == "OPPORTUNITY_DETECTED":
        _transition(cid, "OPPORTUNITY_ACCEPTED", "Kullanıcı fırsatı kabul etti", actor=actor)
    _refresh(cid)
    return get_cycle(cid)


def approve(cid: str, decision_type: str, payload_hash: str, reason: str = "", actor: str = "user",
            risk_category: str = "normal") -> dict:
    """İnsan onayı — payload_hash'e bağlı. Hash uyuşmazsa reddedilir (eski/çalınmış onay geçmez)."""
    c = get_cycle(cid)
    if not c:
        raise ValueError("Döngü bulunamadı.")
    if decision_type not in _DECISION_TYPES:
        raise ValueError("Geçersiz karar türü.")
    if _kill_switch_active():
        raise PermissionError("Kill-switch aktif — onay işlenemez.")
    expected = current_payload_hash(cid)
    if payload_hash != expected:
        _event(cid, "APPROVAL_REJECTED_HASH", actor, f"type={decision_type}")
        raise ValueError("Onay payload hash'i güncel durumla uyuşmuyor (payload değişmiş; onay geçersiz).")
    # release candidate onayı yalnız VALIDATION_PASSED + human review durumunda
    if decision_type == "release_candidate":
        _, _, val = _artifacts(c)
        if not val or val["status"] != "VALIDATION_PASSED":
            raise ValueError("Release candidate onayı için VALIDATION_PASSED gerekir "
                             "(BLOCKED/INCONCLUSIVE/FAILED → uygun değil).")
        if c["status"] != "WAITING_FOR_HUMAN_REVIEW":
            raise ValueError("İnsan incelemesi aşamasında değil.")
    rc = "exception" if decision_type == "validation_exception" else risk_category
    aid = _record_approval(cid, decision_type, "approved", payload_hash, reason, actor, rc)
    if decision_type == "opportunity_accept":
        return accept_opportunity(cid, actor)
    if decision_type == "human_review" and c["status"] == "WAITING_FOR_HUMAN_REVIEW":
        _, _, val = _artifacts(c)
        if val and val["status"] == "VALIDATION_PASSED":
            _transition(cid, "APPROVED_FOR_RELEASE_CANDIDATE", "İnsan incelemesi onayı (doğrulama geçti)", actor=actor)
    if decision_type == "release_candidate":
        _transition(cid, "APPROVED_FOR_RELEASE_CANDIDATE", "Release candidate onaylandı", actor=actor)
    _refresh(cid)
    return {"cycle_id": cid, "approval_id": aid, "decision_type": decision_type, "status": get_cycle(cid)["status"]}


def reject(cid: str, reason: str = "", actor: str = "user") -> dict:
    c = get_cycle(cid)
    if not c:
        raise ValueError("Döngü bulunamadı.")
    if c["status"] in _TERMINAL:
        raise ValueError(f"Döngü zaten sonlandı ({c['status']}).")
    _record_approval(cid, "human_review", "rejected", current_payload_hash(cid), reason, actor)
    conn = db.connect()
    try:
        conn.execute("INSERT INTO evolution_transitions(id,cycle_id,from_state,to_state,reason,evidence,"
                     "required_permission,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (uuid.uuid4().hex[:12], cid, c["status"], "REJECTED", reason[:300] or "Kullanıcı reddetti", "", "", actor, _now()))
        conn.execute("UPDATE evolution_cycles SET status='REJECTED', outcome='rejected', updated_at=?, finalized_at=? WHERE id=?",
                     (_now(), _now(), cid))
        conn.commit()
    finally:
        conn.close()
    _event(cid, "STATE_REJECTED", actor, reason[:160])
    _feedback(cid)
    return get_cycle(cid)


def defer(cid: str, reason: str = "", actor: str = "user") -> dict:
    c = get_cycle(cid)
    if not c:
        raise ValueError("Döngü bulunamadı.")
    if c["status"] in _TERMINAL:
        raise ValueError("Döngü sonlandı.")
    if "DEFERRED" not in _TRANSITIONS.get(c["status"], set()):
        raise ValueError(f"Bu durumdan ertelenemez ({c['status']}).")
    _transition(cid, "DEFERRED", reason or "Kullanıcı erteledi", actor=actor)
    return get_cycle(cid)


def pause(cid: str, actor: str = "user") -> dict:
    _set(cid, paused=1)
    _event(cid, "PAUSED", actor)
    return get_cycle(cid)


def resume(cid: str, actor: str = "user") -> dict:
    if _kill_switch_active():
        raise PermissionError("Kill-switch aktif — devam edilemez.")
    _set(cid, paused=0)
    _event(cid, "RESUMED", actor)
    return get_cycle(cid)


def cancel(cid: str, actor: str = "user") -> dict:
    c = get_cycle(cid)
    if not c:
        raise ValueError("Döngü bulunamadı.")
    if c["status"] in _TERMINAL:
        return get_cycle(cid)  # idempotent
    conn = db.connect()
    try:
        conn.execute("INSERT INTO evolution_transitions(id,cycle_id,from_state,to_state,reason,evidence,"
                     "required_permission,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (uuid.uuid4().hex[:12], cid, c["status"], "CANCELLED", "İptal", "", "", actor, _now()))
        conn.execute("UPDATE evolution_cycles SET status='CANCELLED', outcome='cancelled', updated_at=?, finalized_at=? WHERE id=?",
                     (_now(), _now(), cid))
        conn.commit()
    finally:
        conn.close()
    _event(cid, "STATE_CANCELLED", actor)
    return get_cycle(cid)


# ================= RELEASE CANDIDATE (yalnız aday; gerçek yayın YOK) =================
def create_release_candidate(cid: str, actor: str = "user") -> dict:
    c = get_cycle(cid)
    if not c:
        raise ValueError("Döngü bulunamadı.")
    _, sess, val = _artifacts(c)
    if c["status"] != "APPROVED_FOR_RELEASE_CANDIDATE":
        raise ValueError("Release candidate için önce insan onayı (APPROVED_FOR_RELEASE_CANDIDATE) gerekir.")
    if not val or val["status"] != "VALIDATION_PASSED":
        raise ValueError("Release candidate yalnız VALIDATION_PASSED ile oluşturulur (BLOCKED/FAILED → uygun değil).")
    rcid = uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO evolution_release_candidates(id,cycle_id,validation_id,session_id,files_hash,"
                     "status,note,created_at) VALUES (?,?,?,?,?,?,?,?)",
                     (rcid, cid, val["id"], sess["id"] if sess else None, val.get("files_hash"), "PREPARED",
                      "Yalnız aday metadata. GERÇEK yayın/merge/deploy YOK (Phase 22 + kullanıcı onayı gerekir).", _now()))
        conn.commit()
    finally:
        conn.close()
    _transition(cid, "COMPLETED", "Release candidate hazırlandı (yayın değil)", actor=actor)
    _feedback(cid)
    _event(cid, "RELEASE_CANDIDATE_PREPARED", actor, rcid)
    return {"cycle_id": cid, "release_candidate_id": rcid, "status": "COMPLETED",
            "note": "Yalnız aday; gerçek yayın/merge YOK."}


def release_candidates(cid: str) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM evolution_release_candidates WHERE cycle_id=? ORDER BY created_at", (cid,)).fetchall()]
    finally:
        conn.close()


# ================= SELF-MODEL / EXPERIENCE FEEDBACK (yalnız DOĞRULANMIŞ sonuç) =================
def _feedback(cid: str) -> None:
    """Gerçek gelişim sonucunu Experience'a aktarır. ÖNEMLİ: Validation BLOCKED/INCONCLUSIVE başarısız
    kod üretimi SAYILMAZ → öğrenme verisine dahil edilmez. Yalnız PASSED(success)/FAILED(failure) kaydedilir."""
    c = get_cycle(cid)
    _, sess, val = _artifacts(c)
    if not val:
        return
    outcome = {"VALIDATION_PASSED": "success", "VALIDATION_FAILED": "failure"}.get(val["status"])
    if not outcome:
        # BLOCKED / INCONCLUSIVE → engellenmiş/yetersiz; başarısız kod SAYILMAZ, öğrenmeye girmez
        _set(cid, outcome="blocked" if val["status"] == "VALIDATION_BLOCKED" else "inconclusive")
        _event(cid, "FEEDBACK_SKIPPED", "system", f"validation={val['status']} (öğrenmeye dahil edilmedi)")
        return
    _set(cid, outcome=outcome)
    experience.record_episode(
        "evolution", f"cycle/{cid}",
        task=f"Gelişim döngüsü: {c['title']}", objective=c["title"],
        strategy="improvement_lab", decision=c["status"],
        execution_result=f"validation={val['status']}", verification_result=val.get("result_class", ""),
        outcome=outcome, actual_outcome=val["status"],
        confidence=val.get("confidence"), data={"cycle_id": cid, "validation_id": val["id"],
                                                 "session_id": sess["id"] if sess else None})
    _event(cid, "FEEDBACK_RECORDED", "system", f"outcome={outcome}")


def self_model_feedback(cid: str) -> dict:
    """Bu döngünün Self-Model açısından ne söylediğini özetler (gerçek, uydurma yok)."""
    c = get_cycle(cid)
    opp, sess, val = _artifacts(c)
    caps = opp.get("target_capabilities", []) if opp else []
    criteria_met = val and val["status"] == "VALIDATION_PASSED"
    return {"cycle_id": cid, "target_capabilities": caps,
            "capability_improved": caps if criteria_met else [],
            "still_insufficient": caps if not criteria_met else [],
            "validation_status": (val or {}).get("status"),
            "note": ("Yalnız VALIDATION_PASSED yetenek gelişimi sayılır. BLOCKED/INCONCLUSIVE → "
                     "gelişim KANITLANMADI (başarısızlık da değil).")}


# ================= READ =================
def get_cycle(cid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM evolution_cycles WHERE id=?", (cid,)).fetchone()
        return dict(r) if r else None
    finally:
        conn.close()


def get_cycle_full(cid: str) -> dict | None:
    c = get_cycle(cid)
    if not c:
        return None
    opp, sess, val = _artifacts(c)
    c["opportunity"] = opp
    c["session"] = {k: sess.get(k) for k in ("id", "status", "generated_files_count", "static_review_result")} if sess else None
    c["validation"] = {k: val.get(k) for k in ("id", "status", "result_class", "confidence")} if val else None
    c["blockers"] = blockers(cid)
    c["transitions"] = transitions(cid)
    c["approvals"] = approvals(cid)
    c["release_candidates"] = release_candidates(cid)
    c["next_best_action"] = next_best_action(cid)
    c["kill_switch_active"] = _kill_switch_active()
    c["payload_hash"] = current_payload_hash(cid)
    return c


def transitions(cid: str) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM evolution_transitions WHERE cycle_id=? ORDER BY created_at", (cid,)).fetchall()]
    finally:
        conn.close()


def approvals(cid: str) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM evolution_approvals WHERE cycle_id=? ORDER BY approved_at DESC", (cid,)).fetchall()]
    finally:
        conn.close()


def events(cid: str, limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM evolution_events WHERE cycle_id=? ORDER BY id DESC LIMIT ?", (cid, limit)).fetchall()]
    finally:
        conn.close()


def list_cycles(status: str | None = None, limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        if status:
            rows = conn.execute("SELECT * FROM evolution_cycles WHERE status=? ORDER BY created_at DESC LIMIT ?",
                                (status, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM evolution_cycles ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def overview() -> dict:
    conn = db.connect()
    try:
        by_status = {r[0]: r[1] for r in conn.execute(
            "SELECT status, COUNT(*) FROM evolution_cycles GROUP BY status").fetchall()}
        total = sum(by_status.values())
        rc = conn.execute("SELECT COUNT(*) FROM evolution_release_candidates").fetchone()[0]
        open_blockers = conn.execute("SELECT COUNT(DISTINCT cycle_id) FROM evolution_blockers WHERE status='OPEN'").fetchone()[0]
        pending_appr = conn.execute("SELECT COUNT(*) FROM evolution_cycles WHERE status IN "
                                    "('OPPORTUNITY_DETECTED','WAITING_FOR_HUMAN_REVIEW','WAITING_FOR_GENERATION_PERMISSION')").fetchone()[0]
    finally:
        conn.close()
    terminal = sum(by_status.get(s, 0) for s in _TERMINAL)
    active = total - terminal
    return {"total_cycles": total, "active_cycles": active, "completed": by_status.get("COMPLETED", 0),
            "rejected": by_status.get("REJECTED", 0), "by_status": by_status,
            "pending_approvals": pending_appr, "blocked_cycles": open_blockers, "release_candidates": rc,
            "kill_switch_active": _kill_switch_active(),
            "note": ("Evolution Controller gelişim döngüsünü KOORDİNE eder; yeni kod/çalıştırma/merge/deploy "
                     "yetkisi oluşturmaz. Validation BLOCKED → PASSED'a çevrilemez; release candidate yalnız "
                     "VALIDATION_PASSED + insan onayıyla. Kill-switch tüm işlemlere üstündür.")}
