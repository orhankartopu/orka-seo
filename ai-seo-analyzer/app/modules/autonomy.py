"""Phase 17 Autonomy Manager — Oracle'ın otonom hareketleri için DETERMINISTIK güvenlik katmanı.

Yeni bir execution sistemi DEĞİL; mevcut Action Engine + Approval + Verification + Audit'in
ÖNÜNE yerleşen bir policy/permission kapısıdır. "Oracle ne yapabilir, neyi yalnız önerir, ne
onay gerektirir, neyi kesinlikle yapamaz" sorusuna KODLA (AI değil) cevap verir.

İLKELER:
- Karar deterministik policy engine'indir; AI modeli sonucu DEĞİŞTİREMEZ (yalnız öneri yapar).
- Güvenli varsayılan: global A1, otonom execution kapalı, sandbox/AI-development kapalı.
- Kill-switch (emergency stop) restart sonrası korunur; AI-generated kod onu bypass edemez.
- Mevcut Action Engine davranışı (approval hash binding, idempotency, verification) korunur.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .. import db
from . import audit, self_model

# Autonomy seviyeleri
LEVELS = {0: "A0_OBSERVE", 1: "A1_ANALYZE", 2: "A2_RECOMMEND", 3: "A3_CONTROLLED", 4: "A4_ADAPTIVE"}
# Her aksiyon kategorisi için gereken minimum seviye
ACTION_MIN_LEVEL = {"observe": 0, "analyze": 1, "recommend": 2, "execute": 3, "sandbox_execute": 3}
RISK_RANK = {"low": 1, "medium": 2, "high": 3}
DECISIONS = ("ALLOW", "ALLOW_SANDBOX_ONLY", "REQUIRE_APPROVAL", "DENY", "PAUSED", "BUDGET_EXCEEDED")

# Güvenli varsayılan izin matrisi — Phase 14'ün 23 yeteneğiyle eşleşir.
# execute_policy: none (yalnız analiz/öneri) | allowed | approval | sandbox
_ANALYSIS = {"max_level": 2, "execute_policy": "none", "approval_required": 1, "risk": "low", "enabled": 1}
_EXECUTE = {"max_level": 3, "execute_policy": "allowed", "approval_required": 0, "risk": "low", "enabled": 1}
_MUTATION = {"max_level": 3, "execute_policy": "approval", "approval_required": 1, "risk": "medium", "enabled": 1}
_SANDBOX = {"max_level": 1, "execute_policy": "sandbox", "approval_required": 1, "risk": "high", "enabled": 0}

DEFAULT_PERMISSIONS: dict[str, dict] = {
    # Salt-okuma / analiz (yürütme YOK, en fazla öneri)
    "seo_analysis": _ANALYSIS, "website_crawling": _ANALYSIS, "technical_seo": _ANALYSIS,
    "content_analysis": _ANALYSIS, "keyword_analysis": _ANALYSIS, "traffic_trend_analysis": _ANALYSIS,
    "decision_making": _ANALYSIS, "causal_analysis": _ANALYSIS, "memory_retrieval": _ANALYSIS,
    "prediction": _ANALYSIS, "prediction_validation": _ANALYSIS, "self_analysis": _ANALYSIS,
    "security_analysis": {"max_level": 2, "execute_policy": "approval", "approval_required": 1, "risk": "high", "enabled": 1},
    # Yürütme yapabilen (dahili, güvenli) — Action Engine + onay zaten mutasyonu korur
    "action_planning": _EXECUTE, "mission_planning": _EXECUTE, "system_diagnostics": _EXECUTE,
    "experiment_design": _MUTATION, "action_execution": _MUTATION, "verification": _EXECUTE,
    "benchmarking": {"max_level": 2, "execute_policy": "sandbox", "approval_required": 1, "risk": "medium", "enabled": 1},
    # Henüz UYGULANMAMIŞ (sandbox-only, varsayılan KAPALI) — Phase 19/20'de gelecek
    "code_analysis": _SANDBOX, "code_generation": _SANDBOX, "autonomous_testing": _SANDBOX,
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ================= STATE (singleton, kalıcı) =================
def _ensure_seeded() -> None:
    conn = db.connect()
    try:
        if not conn.execute("SELECT 1 FROM autonomy_state WHERE id=1").fetchone():
            conn.execute("INSERT INTO autonomy_state(id,global_level,autonomous_execution,ai_development,"
                         "sandbox_enabled,scheduled_enabled,emergency_stop,paused,resource_budget,updated_at,updated_by)"
                         " VALUES (1,1,0,0,0,0,0,0,20,?,?)", (_now(), "system"))
        have = {r[0] for r in conn.execute("SELECT capability_id FROM capability_permissions").fetchall()}
        # Phase 14 kataloğundaki tüm yetenekler için izin satırı (güvenli varsayılan).
        for cap in self_model.CAPABILITIES:
            cid = cap["id"]
            if cid in have:
                continue
            d = DEFAULT_PERMISSIONS.get(cid, {"max_level": 1, "execute_policy": "none",
                                              "approval_required": 1, "risk": "low", "enabled": 1})
            conn.execute("INSERT INTO capability_permissions(capability_id,max_level,execute_policy,"
                         "approval_required,risk_level,environment,enabled,last_modified,modified_by) "
                         "VALUES (?,?,?,?,?,?,?,?,?)",
                         (cid, d["max_level"], d["execute_policy"], d["approval_required"], d["risk"],
                          "local", d.get("enabled", 1), _now(), "system"))
        conn.commit()
    finally:
        conn.close()


def get_state() -> dict:
    _ensure_seeded()
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM autonomy_state WHERE id=1").fetchone()
        return dict(r)
    finally:
        conn.close()


def get_permission(cid: str) -> dict | None:
    _ensure_seeded()
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM capability_permissions WHERE capability_id=?", (cid,)).fetchone()
        return dict(r) if r else None
    finally:
        conn.close()


def permissions() -> list[dict]:
    _ensure_seeded()
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM capability_permissions ORDER BY capability_id").fetchall()]
    finally:
        conn.close()


def kill_switch_engaged() -> bool:
    """Acil durdurma aktif mi. Durum okunamiyorsa guvenli tarafta True (calistirma yok)."""
    try:
        return bool(get_state().get("emergency_stop"))
    except Exception:
        return True


# ================= DETERMINISTIK POLICY ENGINE =================
def evaluate(capability_id: str, action: str = "execute", *, risk: str | None = None,
             environment: str = "local", has_approval: bool = False, approval_valid: bool = True,
             in_sandbox: bool = False, initiator: str = "autonomous", actor: str = "system",
             execution_id: str | None = None, log: bool = True) -> dict:
    """13 deterministik kontrol → tek karar. AI bu kararı değiştiremez.
    initiator='user' → insan yetkisi: seviye kontrolleri gevşer ama kill-switch/onay/budget korunur."""
    state = get_state()
    perm = get_permission(capability_id)
    required = ACTION_MIN_LEVEL.get(action, 3)
    gl = state["global_level"]

    def out(decision: str, reason: str) -> dict:
        res = {"decision": decision, "reason": reason, "capability_id": capability_id, "action": action,
               "required_level": required, "global_level": gl, "global_level_name": LEVELS.get(gl, "?"),
               "initiator": initiator, "risk": risk, "emergency_stop": bool(state["emergency_stop"])}
        if log:
            _audit(capability_id, action, initiator, required, gl, decision, reason,
                   "present" if has_approval else "absent", risk, environment, execution_id, actor)
        return res

    exec_like = action in ("execute", "sandbox_execute")
    read_only = action in ("observe", "analyze")

    # 1) kayıtlı mı
    if not perm:
        return out("DENY", "Yetenek izin matrisinde kayıtlı değil.")
    # 2) etkin mi (devre dışı = tamamen kapalı)
    if not perm["enabled"]:
        return out("DENY", "Yetenek devre dışı (kullanıcı ayarı).")

    # Read-only (observe/analyze): kill-switch altında bile izleme devam edebilir.
    if read_only:
        if initiator == "user" or gl >= required:
            return out("ALLOW", "Salt-okuma/izleme izinli.")
        return out("DENY", f"Global autonomy {LEVELS.get(gl)} < gerekli {LEVELS.get(required)}.")

    # --- Non-read-only (recommend/execute/sandbox): hard-stop → seviye → toggle → policy ---
    # 12/13) kill-switch & pause (en yüksek öncelik)
    if state["emergency_stop"]:
        return out("PAUSED", "Acil durdurma (kill-switch) aktif — yeni execution başlamaz.")
    if state["paused"]:
        return out("PAUSED", "Global autonomy duraklatıldı.")
    # 3/4) seviye kontrolleri (kullanıcı başlattıysa insan yetkisiyle atlanır)
    if initiator != "user":
        if gl < required:
            return out("DENY", f"Global autonomy {LEVELS.get(gl)} < gerekli {LEVELS.get(required)}.")
        if perm["max_level"] < required:
            return out("DENY", f"Yetenek max {LEVELS.get(perm['max_level'])} < gerekli {LEVELS.get(required)}.")
    # Otonom execution / sandbox / AI-development anahtarları
    if action == "execute" and initiator == "autonomous" and not state["autonomous_execution"]:
        return out("PAUSED", "Otonom execution kapalı (yalnız kullanıcı başlatabilir).")
    if action == "sandbox_execute" and not state["sandbox_enabled"]:
        return out("PAUSED", "Sandbox devre dışı.")
    if capability_id in ("code_analysis", "code_generation", "autonomous_testing") and not state["ai_development"]:
        return out("PAUSED", "AI geliştirme (self-development) kapalı.")
    # 5) aksiyon tipi izinli mi (execute policy)
    if exec_like:
        pol = perm["execute_policy"]
        if pol == "none":
            return out("DENY", "Bu yetenek yürütme yapamaz; yalnız analiz/öneri.")
        if pol == "sandbox" and not in_sandbox:
            return out("ALLOW_SANDBOX_ONLY", "Yalnız izole sandbox'ta çalıştırılabilir.")
    # 6) environment
    if environment != perm["environment"]:
        return out("DENY", f"Ortam izinli değil (yalnız {perm['environment']}).")
    # 7) risk kabul edilebilir mi
    if risk and RISK_RANK.get(risk, 1) > RISK_RANK.get(perm["risk_level"], 1):
        return out("REQUIRE_APPROVAL", f"Risk ({risk}) yetenek sınırını ({perm['risk_level']}) aşıyor — onay gerekli.")
    # 8/9/10) onay gerekli mi / mevcut mu / geçerli mi
    if exec_like and (perm["approval_required"] or perm["execute_policy"] == "approval"):
        if not has_approval:
            return out("REQUIRE_APPROVAL", "Bu işlem kullanıcı onayı gerektirir.")
        if not approval_valid:
            return out("DENY", "Onay geçersiz (payload değişmiş veya iptal).")
    # 11) budget
    if exec_like and initiator == "autonomous" and state["resource_budget"] <= 0:
        return out("BUDGET_EXCEEDED", "Kaynak bütçesi tükendi.")
    return out("ALLOW", "İzin verildi (policy geçti).")


def gate_execution(action_row: dict, actor: str = "user", initiator: str = "user") -> dict:
    """Action Engine.execute() önünde çağrılır. action_execution yeteneği üzerinden policy kontrolü.
    Mevcut approval/payload doğrulaması Action Engine'de; burada kill-switch + enabled + policy eklenir."""
    meta_risk = (action_row.get("payload") or {}).get("risk")
    appr = action_row.get("approval") or {}
    has_appr = bool(appr.get("payload_hash"))
    appr_valid = appr.get("payload_hash") == action_row.get("payload_hash")
    return evaluate("action_execution", action="execute", risk=meta_risk, has_approval=has_appr,
                    approval_valid=appr_valid, initiator=initiator, actor=actor,
                    execution_id=action_row.get("id"))


# ================= SETTINGS (kullanıcı) =================
_FLAGS = {"autonomous_execution", "ai_development", "sandbox_enabled", "scheduled_enabled"}


def update_settings(changes: dict, actor: str = "user") -> dict:
    """Kullanıcı autonomy ayarlarını değiştirir. A3/A4'e geçiş yalnız açık istekle."""
    _ensure_seeded()
    allowed = {}
    if "global_level" in changes:
        lvl = int(changes["global_level"])
        if lvl not in LEVELS:
            raise ValueError("Geçersiz autonomy seviyesi (0-4).")
        allowed["global_level"] = lvl
    for f in _FLAGS:
        if f in changes:
            allowed[f] = 1 if changes[f] else 0
    if "resource_budget" in changes:
        allowed["resource_budget"] = max(0, int(changes["resource_budget"]))
    if not allowed:
        raise ValueError("Değiştirilecek geçerli ayar yok.")
    conn = db.connect()
    try:
        sets = ", ".join(f"{k}=?" for k in allowed) + ", updated_at=?, updated_by=?"
        conn.execute(f"UPDATE autonomy_state SET {sets} WHERE id=1",
                     (*allowed.values(), _now(), actor))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "autonomy_settings_update", "autonomy", None, actor,
              ", ".join(f"{k}={v}" for k, v in allowed.items()))
    return get_state()


def set_permission(capability_id: str, changes: dict, actor: str = "user") -> dict:
    if not get_permission(capability_id):
        raise ValueError("Yetenek bulunamadı.")
    fields = {}
    if "max_level" in changes:
        lvl = int(changes["max_level"])
        if lvl not in LEVELS:
            raise ValueError("Geçersiz seviye.")
        fields["max_level"] = lvl
    if "execute_policy" in changes and changes["execute_policy"] in ("none", "allowed", "approval", "sandbox"):
        fields["execute_policy"] = changes["execute_policy"]
    if "approval_required" in changes:
        fields["approval_required"] = 1 if changes["approval_required"] else 0
    if "enabled" in changes:
        fields["enabled"] = 1 if changes["enabled"] else 0
    if "risk_level" in changes and changes["risk_level"] in RISK_RANK:
        fields["risk_level"] = changes["risk_level"]
    if not fields:
        raise ValueError("Geçerli izin alanı yok.")
    conn = db.connect()
    try:
        sets = ", ".join(f"{k}=?" for k in fields) + ", last_modified=?, modified_by=?"
        conn.execute(f"UPDATE capability_permissions SET {sets} WHERE capability_id=?",
                     (*fields.values(), _now(), actor, capability_id))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "autonomy_permission_update", "capability", capability_id, actor,
              ", ".join(f"{k}={v}" for k, v in fields.items()))
    return get_permission(capability_id)


# ================= KILL-SWITCH =================
def emergency_stop(actor: str = "user") -> dict:
    _ensure_seeded()
    conn = db.connect()
    try:
        conn.execute("UPDATE autonomy_state SET emergency_stop=1, autonomous_execution=0, ai_development=0, "
                     "sandbox_enabled=0, updated_at=?, updated_by=? WHERE id=1", (_now(), actor))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "autonomy_emergency_stop", "autonomy", None, actor, "ACİL DURDURMA aktif")
    _audit(None, "emergency_stop", "user", None, None, "PAUSED", "Kill-switch etkinleştirildi", None, None, "local", None, actor)
    return get_state()


def pause(actor: str = "user") -> dict:
    return update_settings({}, actor) if False else _set_flag("paused", 1, actor, "autonomy_pause")


def resume(actor: str = "user") -> dict:
    """Kill-switch ve pause'u kaldırır (yalnız kullanıcı). Otonom execution KAPALI kalır — açıkça açılmalı."""
    _ensure_seeded()
    conn = db.connect()
    try:
        conn.execute("UPDATE autonomy_state SET emergency_stop=0, paused=0, updated_at=?, updated_by=? WHERE id=1",
                     (_now(), actor))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "autonomy_resume", "autonomy", None, actor, "autonomy devam")
    return get_state()


def _set_flag(flag: str, val: int, actor: str, action: str) -> dict:
    _ensure_seeded()
    conn = db.connect()
    try:
        conn.execute(f"UPDATE autonomy_state SET {flag}=?, updated_at=?, updated_by=? WHERE id=1", (val, _now(), actor))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", action, "autonomy", None, actor, f"{flag}={val}")
    return get_state()


# ================= AUDIT =================
def _audit(cid, action_type, initiator, req, cur, decision, reason, appr_status, risk, env, exec_id, actor) -> None:
    try:
        conn = db.connect()
        try:
            conn.execute("INSERT INTO autonomy_audit(capability_id,action_type,initiator,requested_level,"
                         "current_level,decision,reason,approval_status,risk_level,environment,execution_id,"
                         "actor,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (cid, action_type, initiator, req, cur, decision, reason, appr_status, risk, env,
                          exec_id, actor, _now()))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def audit_log(limit: int = 100) -> list[dict]:
    _ensure_seeded()
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM autonomy_audit ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()


# ================= OVERVIEW =================
def overview() -> dict:
    state = get_state()
    perms = permissions()
    by_policy: dict[str, int] = {}
    for p in perms:
        by_policy[p["execute_policy"]] = by_policy.get(p["execute_policy"], 0) + 1
    recent = audit_log(10)
    return {
        "global_level": state["global_level"], "global_level_name": LEVELS.get(state["global_level"], "?"),
        "emergency_stop": bool(state["emergency_stop"]), "paused": bool(state["paused"]),
        "autonomous_execution": bool(state["autonomous_execution"]),
        "ai_development": bool(state["ai_development"]), "sandbox_enabled": bool(state["sandbox_enabled"]),
        "scheduled_enabled": bool(state["scheduled_enabled"]), "resource_budget": state["resource_budget"],
        "capabilities": len(perms), "policy_distribution": by_policy,
        "executable_now": sum(1 for p in perms if p["enabled"] and p["execute_policy"] in ("allowed", "approval")),
        "recent_decisions": [{"capability": r["capability_id"], "action": r["action_type"],
                              "decision": r["decision"], "reason": r["reason"], "at": r["created_at"]} for r in recent],
        "levels": LEVELS,
        "note": ("Kararlar deterministik policy engine'inden; AI değiştiremez. Güvenli varsayılan: A1, "
                 "otonom execution kapalı. Kill-switch restart sonrası korunur. Level 3 TAMAMLANMADI — "
                 "kod üretimi/sandbox/benchmark henüz yok, bu yetenekler kapalı."),
    }


def status() -> dict:
    s = get_state()
    return {"global_level": s["global_level"], "global_level_name": LEVELS.get(s["global_level"], "?"),
            "emergency_stop": bool(s["emergency_stop"]), "paused": bool(s["paused"]),
            "autonomous_execution": bool(s["autonomous_execution"]), "ai_development": bool(s["ai_development"]),
            "sandbox_enabled": bool(s["sandbox_enabled"])}
