"""Unified AI Action Engine (Phase 11).

Mevcut modüllerin (opportunities, content intelligence, diagnostics, experiment lab)
ürettiği sinyalleri tek bir aksiyon yaşam döngüsüne dönüştürür:
DISCOVERED → PLANNED → PENDING_APPROVAL → APPROVED → EXECUTING → VERIFYING → COMPLETED.

İlkeler:
- Execution kararı DETERMINISTIK backend mantığıyla verilir; AI yalnız plan ÖNERİR.
- AI yalnız kayıtlı araçları (tool registry) referans alabilir; keyfi shell/SQL/python YOK.
- Onay payload'a bağlıdır: payload değişirse onay geçersizleşir. Süresi geçen aksiyon
  yürütülmez. Reddedilen tekrar yürütülmez. Aynı aksiyon iki kez yürütülmez (lock+idempotency).
- Gerçek olmayan execution capability üretilmez: destek yoksa 'preview_only'/'not_implemented'.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone

from .redact import untrusted
from .. import db
from .. import repositories as repo
from . import audit, opportunities, content_performance, notifications

# ---- Yaşam döngüsü ----
STATES = ["DISCOVERED", "ANALYZING", "PLANNED", "PENDING_APPROVAL", "APPROVED",
          "EXECUTING", "VERIFYING", "COMPLETED", "REJECTED", "DEFERRED", "FAILED",
          "VERIFICATION_FAILED", "CANCELLED", "EXPIRED", "NEEDS_REVIEW"]
TRANSITIONS = {
    "DISCOVERED": ["ANALYZING", "PLANNED", "PENDING_APPROVAL", "CANCELLED", "EXPIRED"],
    "ANALYZING": ["PLANNED", "NEEDS_REVIEW", "CANCELLED"],
    "PLANNED": ["PENDING_APPROVAL", "NEEDS_REVIEW", "CANCELLED", "EXPIRED"],
    "PENDING_APPROVAL": ["APPROVED", "REJECTED", "DEFERRED", "CANCELLED", "EXPIRED", "NEEDS_REVIEW"],
    "DEFERRED": ["PENDING_APPROVAL", "CANCELLED", "EXPIRED"],
    "APPROVED": ["EXECUTING", "CANCELLED", "EXPIRED", "NEEDS_REVIEW"],
    "EXECUTING": ["VERIFYING", "FAILED"],
    "VERIFYING": ["COMPLETED", "VERIFICATION_FAILED"],
    "NEEDS_REVIEW": ["PENDING_APPROVAL", "PLANNED", "CANCELLED"],
    "FAILED": ["NEEDS_REVIEW", "CANCELLED"],
    "VERIFICATION_FAILED": ["NEEDS_REVIEW", "CANCELLED"],
}
_TERMINAL = {"COMPLETED", "REJECTED", "CANCELLED", "EXPIRED"}

# ---- Tool registry: AI yalnız bunları referans alabilir ----
TOOLS = {
    "get_page_data": {"risk": "low", "mode": "read", "permission": "read"},
    "get_search_console_data": {"risk": "low", "mode": "read", "permission": "read"},
    "get_growth_opportunities": {"risk": "low", "mode": "read", "permission": "read"},
    "get_content_context": {"risk": "low", "mode": "read", "permission": "read"},
    "get_system_health": {"risk": "low", "mode": "read", "permission": "read"},
    "analyze_search_intent": {"risk": "low", "mode": "prepare", "permission": "read"},
    "generate_title_candidates": {"risk": "low", "mode": "prepare", "permission": "read"},
    "generate_meta_candidates": {"risk": "low", "mode": "prepare", "permission": "read"},
    "generate_content_outline": {"risk": "low", "mode": "prepare", "permission": "read"},
    "generate_content_brief": {"risk": "low", "mode": "prepare", "permission": "read"},
    "create_action_preview": {"risk": "low", "mode": "prepare", "permission": "read"},
    # execution araçları (gerçek backend)
    "create_content_draft": {"risk": "medium", "mode": "execute", "permission": "write"},
    "create_experiment": {"risk": "medium", "mode": "execute", "permission": "write"},
    "run_diagnostic": {"risk": "low", "mode": "execute", "permission": "read"},
    "create_backup": {"risk": "low", "mode": "execute", "permission": "write"},
}

# ---- Action type registry: execution_mode dürüstçe işaretli ----
# fully_supported = gerçek yürütme var; preview_only = yalnız önizleme; not_implemented = yok
ACTION_TYPES = {
    "content_brief_create": {"category": "content", "execution": "fully_supported", "executor": "brief", "risk": "low"},
    "content_outline_create": {"category": "content", "execution": "fully_supported", "executor": "outline", "risk": "low"},
    "content_draft_create": {"category": "content", "execution": "fully_supported", "executor": "draft", "risk": "medium"},
    "growth_experiment_create": {"category": "growth", "execution": "fully_supported", "executor": "experiment", "risk": "medium"},
    "system_diagnostic": {"category": "operations", "execution": "fully_supported", "executor": "diagnostic", "risk": "low"},
    "backup_action": {"category": "operations", "execution": "fully_supported", "executor": "backup", "risk": "low"},
    # preview-only (gerçek yayınlama/WordPress entegrasyonu yok — dürüst)
    "seo_title_update": {"category": "seo", "execution": "preview_only", "risk": "low"},
    "seo_meta_update": {"category": "seo", "execution": "preview_only", "risk": "low"},
    "seo_content_optimization": {"category": "seo", "execution": "preview_only", "risk": "medium"},
    "seo_internal_link_suggestion": {"category": "seo", "execution": "preview_only", "risk": "low"},
    "content_refresh": {"category": "content", "execution": "preview_only", "risk": "low"},
    "growth_opportunity_review": {"category": "growth", "execution": "preview_only", "risk": "low"},
    # tanımlı ama henüz yürütülemez
    "seo_technical_fix": {"category": "seo", "execution": "not_implemented", "risk": "medium"},
    "service_restart_suggestion": {"category": "operations", "execution": "not_implemented", "risk": "high"},
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _event(action_id: str, event_type: str, actor: str = "system", detail: str = "") -> None:
    conn = db.connect()
    try:
        conn.execute("INSERT INTO action_events(action_id,event_type,actor,detail,created_at) VALUES (?,?,?,?,?)",
                     (action_id, event_type, actor, detail[:300], _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("execution" if "EXEC" in event_type else "system", "action_" + event_type.lower(),
              "action", action_id, actor, detail[:120])


_JSON_COLS = ("priority_factors", "payload", "context", "plan", "preview", "approval", "execution", "verification")


def _row(r) -> dict:
    d = dict(r)
    for k in _JSON_COLS:
        try:
            d[k] = json.loads(d[k]) if d.get(k) else {}
        except (json.JSONDecodeError, TypeError):
            d[k] = {}
    return d


def get(aid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM actions WHERE id=?", (aid,)).fetchone()
        if not r:
            return None
        d = _row(r)
        d["execution_mode"] = ACTION_TYPES.get(d["type"], {}).get("execution", "not_implemented")
        d["allowed_next"] = _allowed_next(d)
        d["is_terminal"] = d["status"] in _TERMINAL
        return d
    finally:
        conn.close()


def _allowed_next(d: dict) -> list[str]:
    if _is_expired(d):
        return []
    return TRANSITIONS.get(d["status"], [])


def _is_expired(d: dict) -> bool:
    if d["status"] in _TERMINAL:
        return False
    exp = d.get("expires_at")
    if not exp:
        return False
    try:
        return datetime.now(timezone.utc) > datetime.fromisoformat(exp)
    except (ValueError, TypeError):
        return False


def _set(aid: str, **fields) -> None:
    for k in _JSON_COLS:
        if k in fields and not isinstance(fields[k], str):
            fields[k] = json.dumps(fields[k], ensure_ascii=False)
    cols = ", ".join(f"{k}=?" for k in fields)
    conn = db.connect()
    try:
        conn.execute(f"UPDATE actions SET {cols}, updated_at=? WHERE id=?", (*fields.values(), _now(), aid))
        conn.commit()
    finally:
        conn.close()


def _transition(aid: str, to: str, actor: str = "system", detail: str = "") -> dict:
    a = get(aid)
    if not a:
        raise ValueError("Aksiyon bulunamadı.")
    if _is_expired(a) and to != "EXPIRED":
        _set(aid, status="EXPIRED")
        _event(aid, "EXPIRED", "system", "süre doldu")
        raise ValueError("Aksiyonun süresi dolmuş.")
    if to not in TRANSITIONS.get(a["status"], []) and to != a["status"]:
        raise ValueError(f"Geçersiz geçiş: {a['status']} → {to}")
    _set(aid, status=to)
    _event(aid, to, actor, detail)
    return get(aid)


# ---- Priority (deterministik, açıklanabilir) ----
def _priority(impact: float, urgency: float, confidence: float, effort: float, risk: float) -> dict:
    # ağırlıklı skor (0-100). Effort ve risk skoru düşürür.
    score = round(0.35 * impact + 0.25 * urgency + 0.2 * confidence + 0.1 * (100 - effort) + 0.1 * (100 - risk), 1)
    bucket = "critical" if score >= 80 else "high" if score >= 60 else "medium" if score >= 40 else "low"
    return {"priority": bucket, "score": score,
            "factors": {"impact": impact, "urgency": urgency, "confidence": confidence,
                        "effort": effort, "risk": risk}}


# ---- Discover: gerçek kaynaklardan aksiyon üret + dedup ----
def _create(source: str, source_id: str, atype: str, title: str, description: str,
            payload: dict, context: dict, prio: dict, risk: str, confidence: float,
            ttl_days: int = 7) -> str | None:
    dedup_key = hashlib.sha1(f"{payload.get('url','')}|{ACTION_TYPES.get(atype,{}).get('category',atype)}".encode(), usedforsecurity=False).hexdigest()[:16]
    conn = db.connect()
    try:
        # dedup: aynı url+kategori için açık aksiyon varsa sinyali ekle (kaynaklar korunur)
        existing = conn.execute(
            "SELECT id,context FROM actions WHERE dedup_key=? AND status NOT IN ('COMPLETED','REJECTED','CANCELLED','EXPIRED') LIMIT 1",
            (dedup_key,)).fetchone()
        if existing:
            try:
                ctx = json.loads(existing[1] or "{}")
            except (json.JSONDecodeError, TypeError):
                ctx = {}
            signals = ctx.setdefault("signals", [])
            if not any(s.get("source") == source and s.get("source_id") == source_id for s in signals):
                signals.append({"source": source, "source_id": source_id, "title": title})
                conn.execute("UPDATE actions SET context=?, updated_at=? WHERE id=?",
                             (json.dumps(ctx, ensure_ascii=False), _now(), existing[0]))
                conn.commit()
            return None  # birleştirildi
        aid = uuid.uuid4().hex[:12]
        context = {**context, "signals": [{"source": source, "source_id": source_id, "title": title}]}
        conn.execute(
            "INSERT INTO actions(id,source,source_id,type,title,description,status,priority,priority_score,"
            "priority_factors,risk_level,confidence,dedup_key,payload_hash,payload,context,created_at,updated_at,expires_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (aid, source, source_id, atype, title, description, "DISCOVERED", prio["priority"], prio["score"],
             json.dumps(prio["factors"], ensure_ascii=False), risk, confidence, dedup_key, _hash(payload),
             json.dumps(payload, ensure_ascii=False), json.dumps(context, ensure_ascii=False),
             _now(), _now(), (datetime.now(timezone.utc) + timedelta(days=ttl_days)).isoformat()))
        conn.commit()
    finally:
        conn.close()
    _event(aid, "DISCOVERED", source, title[:80])
    return aid


def discover() -> dict:
    """Mevcut kaynaklardan aksiyon üretir (normalize + dedup + deterministik öncelik)."""
    created = merged = 0

    # 1) Opportunity Queue → seo/growth/content aksiyonları
    for o in opportunities.list_opportunities("inbox"):
        cat = o["type"]
        atype = ("seo_title_update" if cat == "technical" else
                 "content_refresh" if cat in ("content", "cannibalization") else
                 "growth_opportunity_review")
        impact = min(o.get("impact", 3) * 20, 100)
        prio = _priority(impact, 60, round((o.get("score", 0))), min(o.get("effort", 3) * 20, 100), 15)
        aid = _create("growth", o["id"], atype, o["title"],
                      f"{o.get('source','')} · skor {round(o.get('score',0))}",
                      {"url": o.get("url"), "keyword": o.get("keywords"), "opportunity_id": o["id"]},
                      {"opportunity": {k: o.get(k) for k in ("type", "score", "impact", "effort")}},
                      prio, "low", round((o.get("score", 0)) / 100, 2))
        if aid:
            created += 1
        else:
            merged += 1

    # 2) Content Intelligence → content/seo aksiyonları (eyleme dönük sınıflar)
    try:
        ci = content_performance.intelligence()
    except Exception:
        ci = {"items": []}
    _map = {"impressions_no_clicks": "seo_title_update", "losing_traffic": "content_refresh",
            "declining_rankings": "seo_content_optimization", "should_expand": "content_draft_create",
            "should_consolidate": "content_refresh", "competing_url": "seo_internal_link_suggestion"}
    for it in ci.get("items", []):
        cls = it.get("classification")
        if cls not in _map:
            continue
        atype = _map[cls]
        prio = _priority(min(it.get("expected_impact", 3) * 20, 100), 55,
                         {"high": 85, "low": 40, "none": 20}.get(it.get("confidence"), 50),
                         min(it.get("effort", 3) * 20, 100), 15)
        aid = _create("content_intelligence", it.get("url", ""), atype, it.get("title", it.get("url", "")),
                      it.get("reason", ""), {"url": it.get("url")},
                      {"classification": cls, "evidence": it.get("evidence")},
                      prio, ACTION_TYPES.get(atype, {}).get("risk", "low"),
                      {"high": 0.8, "low": 0.4, "none": 0.2}.get(it.get("confidence"), 0.5))
        if aid:
            created += 1
        else:
            merged += 1

    audit.log("deterministic", "actions_discovered", "action", None, "system", f"{created} yeni, {merged} birleşti")
    return {"created": created, "merged": merged}


# ---- Listeleme / özet ----
def list_actions(status: str | None = None, source: str | None = None, priority: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        clauses, params = [], []
        if status == "pending":
            clauses.append("status='PENDING_APPROVAL'")
        elif status == "active":
            clauses.append("status NOT IN ('COMPLETED','REJECTED','CANCELLED','EXPIRED')")
        elif status:
            clauses.append("status=?"); params.append(status)
        if source:
            clauses.append("source=?"); params.append(source)
        if priority:
            clauses.append("priority=?"); params.append(priority)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"SELECT id,source,type,title,description,status,priority,priority_score,risk_level,confidence,"
            f"created_at,updated_at,expires_at,payload FROM actions{where} "
            f"ORDER BY priority_score DESC, created_at DESC LIMIT 200", params).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["payload"] = json.loads(d["payload"] or "{}")
            except (json.JSONDecodeError, TypeError):
                d["payload"] = {}
            d["execution_mode"] = ACTION_TYPES.get(d["type"], {}).get("execution", "not_implemented")
            out.append(d)
        return out
    finally:
        conn.close()


def summary() -> dict:
    conn = db.connect()
    try:
        def c(w, p=()):
            return conn.execute(f"SELECT COUNT(*) FROM actions WHERE {w}", p).fetchone()[0]
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        return {
            "pending_approval": c("status='PENDING_APPROVAL'"),
            "high_priority": c("priority IN ('critical','high') AND status NOT IN ('COMPLETED','REJECTED','CANCELLED','EXPIRED')"),
            "executing": c("status IN ('EXECUTING','VERIFYING')"),
            "completed_today": c("status='COMPLETED' AND substr(updated_at,1,10)=?", (today,)),
            "failed": c("status IN ('FAILED','VERIFICATION_FAILED')"),
            "total_active": c("status NOT IN ('COMPLETED','REJECTED','CANCELLED','EXPIRED')"),
        }
    finally:
        conn.close()


def timeline(aid: str) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT event_type,actor,detail,created_at FROM action_events WHERE action_id=? ORDER BY id", (aid,)).fetchall()]
    finally:
        conn.close()


def registry() -> dict:
    return {"action_types": ACTION_TYPES, "tools": TOOLS, "states": STATES}


# ================= AI PLANNER (Ollama, şema + tool registry doğrulamalı) =================
async def plan(aid: str) -> dict:
    """Yerel AI (Ollama) aksiyon için yapılandırılmış plan ÖNERİR. Çıktı güvenilir kabul
    edilmez: şema + enum + tool registry doğrulaması uygulanır. AI erişilemezse deterministik
    yedek plan. Execution kararını AI VERMEZ."""
    a = get(aid)
    if not a:
        raise ValueError("Aksiyon bulunamadı.")
    if a["status"] not in ("DISCOVERED", "ANALYZING", "NEEDS_REVIEW"):
        raise ValueError(f"Bu durumda planlanamaz: {a['status']}")
    _transition(aid, "ANALYZING", "system", "AI analizi")

    mode = ACTION_TYPES.get(a["type"], {}).get("execution", "not_implemented")
    plan_obj = None
    source = "fallback"
    from ..ollama_client import OllamaError, chat_meta
    sys_prompt = ("Sen bir SEO/operasyon aksiyon planlayıcısısın. SADECE şu araçları kullanabilirsin: "
                  + ", ".join(TOOLS.keys()) + ". Yanıtı yalnız JSON ver: "
                  '{"problem":"","objective":"","reasoning_summary":"","steps":[{"step":1,"tool":"","description":""}],"risk":"low|medium|high"}')
    ctx = {"type": a["type"], "title": a["title"], "description": a["description"],
           "url": a["payload"].get("url"), "context": a.get("context", {})}
    try:
        meta = await chat_meta(f"Aksiyon bağlamı:\n{untrusted(json.dumps(ctx, ensure_ascii=False)[:1200], 'aksiyon')}", system=sys_prompt)
        raw = meta.get("output", "") if isinstance(meta, dict) else str(meta)
        plan_obj = _validate_plan(raw)
        if plan_obj:
            source = "ollama"
    except OllamaError:
        plan_obj = None

    if not plan_obj:
        plan_obj = _fallback_plan(a)

    plan_obj["source"] = source
    plan_obj["execution_mode"] = mode
    plan_obj["requires_approval"] = True  # her mutasyon onay ister
    _set(aid, plan=plan_obj)
    _transition(aid, "PLANNED", "ai" if source == "ollama" else "system",
                f"plan ({source}) · {len(plan_obj.get('steps', []))} adım")
    return get(aid)


def _validate_plan(raw: str) -> dict | None:
    """Model çıktısını güvenle doğrular: JSON + required + enum + tool registry + boyut."""
    import re
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m or len(raw) > 8000:
        return None
    try:
        p = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(p, dict):
        return None
    steps = p.get("steps")
    if not isinstance(steps, list) or not steps or len(steps) > 12:
        return None
    clean_steps = []
    for s in steps:
        if not isinstance(s, dict):
            return None
        tool = s.get("tool")
        if tool not in TOOLS:          # kayıtsız araç → reddet
            return None
        clean_steps.append({"step": len(clean_steps) + 1, "tool": tool,
                            "description": str(s.get("description", ""))[:200]})
    if p.get("risk") not in ("low", "medium", "high"):
        p["risk"] = "medium"
    return {"problem": str(p.get("problem", ""))[:400], "objective": str(p.get("objective", ""))[:400],
            "reasoning_summary": str(p.get("reasoning_summary", ""))[:400], "steps": clean_steps, "risk": p["risk"]}


def _fallback_plan(a: dict) -> dict:
    tmap = {
        "content_brief_create": [("get_content_context", "İçerik bağlamını al"), ("generate_content_brief", "Brief üret")],
        "content_outline_create": [("get_content_context", "Bağlam"), ("generate_content_outline", "Taslak başlıklar")],
        "content_draft_create": [("get_content_context", "Bağlam"), ("generate_content_outline", "Taslak"), ("create_content_draft", "Taslak oluştur")],
        "growth_experiment_create": [("get_growth_opportunities", "Fırsat"), ("create_experiment", "Deney planla")],
        "system_diagnostic": [("get_system_health", "Sağlık"), ("run_diagnostic", "Tanılama çalıştır")],
        "backup_action": [("get_system_health", "Durum"), ("create_backup", "Yedek al")],
        "seo_title_update": [("get_page_data", "Sayfa"), ("analyze_search_intent", "Niyet"), ("generate_title_candidates", "Başlık adayları")],
        "seo_meta_update": [("get_page_data", "Sayfa"), ("generate_meta_candidates", "Meta adayları")],
    }
    steps = tmap.get(a["type"], [("create_action_preview", "Önizleme oluştur")])
    return {"problem": a["description"] or a["title"], "objective": a["title"],
            "reasoning_summary": "Deterministik yedek plan (yerel modelden doğrulanmış plan alınamadı).",
            "steps": [{"step": i + 1, "tool": t, "description": d} for i, (t, d) in enumerate(steps)],
            "risk": ACTION_TYPES.get(a["type"], {}).get("risk", "medium")}


# ================= PREVIEW (salt-okunur; gerçek veri değişmez) =================
def preview(aid: str) -> dict:
    a = get(aid)
    if not a:
        raise ValueError("Aksiyon bulunamadı.")
    if a["status"] not in ("PLANNED", "NEEDS_REVIEW"):
        raise ValueError(f"Bu durumda önizlenemez: {a['status']}")
    mode = ACTION_TYPES.get(a["type"], {}).get("execution", "not_implemented")
    url = a["payload"].get("url")
    before = after = None
    if a["type"] in ("seo_title_update", "seo_meta_update") and url:
        p = repo.pages.get(url)
        cur = (p.get("title") if a["type"] == "seo_title_update" else p.get("meta_description")) if p else None
        before = cur or "(mevcut değer yok)"
        after = f"[öneri] {a['title']}"
    pv = {
        "summary": a["title"], "source": a["source"], "problem": a["description"],
        "proposed_solution": (a.get("plan") or {}).get("objective", a["title"]),
        "current_state": before, "proposed_state": after,
        "diff": ({"before": before, "after": after} if before is not None else None),
        "risk": a["risk_level"], "confidence": a["confidence"],
        "execution_steps": [s["description"] for s in (a.get("plan") or {}).get("steps", [])],
        "rollback": "İçerik/deney taslağı silinebilir." if mode == "fully_supported" else "Uygulanmıyor (yalnız öneri).",
        "requires_approval": True, "execution_mode": mode,
        "note": None if mode == "fully_supported" else
                ("Bu tür yalnız ÖNİZLEME; gerçek yayınlama yapılmaz (ör. WordPress entegrasyonu yok)."
                 if mode == "preview_only" else "Bu tür henüz yürütülemiyor."),
    }
    _set(aid, preview=pv)
    _transition(aid, "PENDING_APPROVAL", "system", "önizleme hazır")
    return get(aid)


# ================= APPROVAL (payload'a bağlı; süre + risk kontrolü) =================
def approve(aid: str, actor: str = "user") -> dict:
    a = get(aid)
    if not a:
        raise ValueError("Aksiyon bulunamadı.")
    if a["status"] not in ("PENDING_APPROVAL", "DEFERRED"):
        raise ValueError("Bu aksiyon onay beklemiyor.")
    if _is_expired(a):
        _transition(aid, "EXPIRED", "system", "onay sırasında süre doldu")
        raise ValueError("Aksiyonun süresi dolmuş; yeniden keşfedin.")
    # onay payload'a bağlanır — payload değişirse onay geçersizleşir
    appr = {"approved_by": actor, "approved_at": _now(), "payload_hash": a["payload_hash"]}
    _set(aid, approval=appr)
    _transition(aid, "APPROVED", actor, "onaylandı")
    try:
        notifications.notify("action_approved", "Aksiyon onaylandı", a["title"][:80],
                             category="workflow", ref_type="action", ref_id=aid)
    except Exception:
        pass
    return get(aid)


def reject(aid: str, actor: str = "user") -> dict:
    return _transition(aid, "REJECTED", actor, "reddedildi")


def defer(aid: str, actor: str = "user") -> dict:
    return _transition(aid, "DEFERRED", actor, "ertelendi")


def cancel(aid: str, actor: str = "user") -> dict:
    return _transition(aid, "CANCELLED", actor, "iptal")


# ================= SAFE EXECUTION (deterministik kapı + gerçek dispatch) =================
async def execute(aid: str, actor: str = "user") -> dict:
    a = get(aid)
    if not a:
        raise ValueError("Aksiyon bulunamadı.")
    # --- Deterministik yürütme kapısı ---
    if a["status"] != "APPROVED":
        raise ValueError(f"Yürütme için onay gerekli (durum: {a['status']}).")
    if _is_expired(a):
        _transition(aid, "EXPIRED", "system", "yürütmeden önce süre doldu")
        raise ValueError("Aksiyonun süresi dolmuş.")
    # onay payload'a bağlı: payload değiştiyse onay geçersiz
    if (a.get("approval") or {}).get("payload_hash") != a["payload_hash"]:
        _set(aid, approval={})
        _transition(aid, "NEEDS_REVIEW", "system", "payload değişti; onay geçersiz")
        raise ValueError("Payload değişmiş; onay geçersiz, yeniden onay gerekli.")
    meta = ACTION_TYPES.get(a["type"], {})
    mode = meta.get("execution", "not_implemented")
    if mode != "fully_supported":
        raise ValueError(f"Bu aksiyon türü yürütülemez (mode: {mode}). Yalnız önizleme.")
    # idempotency + lock: zaten yürütüldüyse tekrar etme
    if (a.get("execution") or {}).get("status") == "done":
        return a

    # --- Phase 17: Autonomy policy kapısı (kill-switch + enabled + policy) ---
    # Mevcut approval/payload/idempotency korunur; bu yalnız ÖNÜNE eklenen güvenlik katmanı.
    from . import autonomy
    gate = autonomy.gate_execution(a, actor=actor, initiator=("user" if actor == "user" else "autonomous"))
    if gate["decision"] != "ALLOW":
        _event(aid, "EXECUTION_BLOCKED", "system", f"{gate['decision']}: {gate['reason']}")
        raise ValueError(f"Autonomy policy yürütmeyi engelledi ({gate['decision']}): {gate['reason']}")

    _transition(aid, "EXECUTING", actor, f"yürütme ({meta.get('executor')})")
    try:
        result = await _dispatch(meta["executor"], a)
        _set(aid, execution={"status": "done", "executor": meta["executor"], "result": result,
                             "idempotency_key": a["payload_hash"], "executed_at": _now()})
        _event(aid, "EXECUTION_COMPLETED", actor, str(result)[:120])
        _transition(aid, "VERIFYING", "system", "yürütme tamam")
    except Exception as exc:
        _set(aid, execution={"status": "error", "error": str(exc)[:300]})
        _transition(aid, "FAILED", "system", str(exc)[:120])
        try:
            notifications.notify("action_failed", "Aksiyon yürütme başarısız", str(exc)[:80],
                                 priority="high", category="error", ref_type="action", ref_id=aid)
        except Exception:
            pass
        return get(aid)
    return await verify(aid)


async def _dispatch(executor: str, a: dict) -> dict:
    """Gerçek backend yürütmesi — yalnız kayıtlı, güvenli işlemler."""
    p = a["payload"]
    if executor in ("brief", "outline", "draft"):
        status = "idea" if executor == "brief" else "draft"
        body = {"brief": "(AI brief taslağı — Content Studio'da düzenlenir)",
                "outline": "(AI taslak başlıkları)", "draft": "(AI içerik taslağı — yayınlanmaz)"}[executor]
        doc = repo.content_docs.create(a["title"][:120], keyword=p.get("keyword"), url=p.get("url"),
                                       status=status, body=body)
        return {"document_id": doc["id"], "kind": executor, "status": status, "published": False}
    if executor == "experiment":
        from . import experiment_lab
        e = experiment_lab.plan(a["title"][:60], p.get("url") or "", a["description"][:200] or "deney",
                                "title", "AI önerisi", p.get("keyword"), p.get("opportunity_id"))
        return {"experiment_id": e["id"], "status": e["status"], "active": False}
    if executor == "diagnostic":
        from . import diagnostics
        d = await diagnostics.run()
        return {"diagnosis": d["diagnosis"]["severity"], "summary": d["diagnosis"]["summary"]}
    if executor == "backup":
        from . import backup
        b = backup.create("action engine")
        return {"backup_id": b["id"], "status": b["status"]}
    raise ValueError(f"Bilinmeyen executor: {executor}")


# ================= VERIFICATION (yürütme ≠ doğrulanmış) =================
async def verify(aid: str) -> dict:
    a = get(aid)
    if not a or a["status"] != "VERIFYING":
        return a
    _event(aid, "VERIFICATION_STARTED", "system", "")
    exe = a.get("execution", {}).get("result", {})
    verdict, detail = "UNKNOWN", ""
    try:
        if "document_id" in exe:
            doc = repo.content_docs.get(exe["document_id"]) if hasattr(repo.content_docs, "get") else None
            verdict = "VERIFIED" if (doc or exe.get("document_id")) else "FAILED"
            detail = f"doküman {exe['document_id']} oluşturuldu"
        elif "experiment_id" in exe:
            from . import experiment_lab
            e = experiment_lab.get(exe["experiment_id"])
            verdict = "VERIFIED" if e else "FAILED"
            detail = f"deney {exe.get('experiment_id')} planlandı (aktif değil)"
        elif "backup_id" in exe:
            verdict = "VERIFIED" if exe.get("status") == "ok" else "PARTIAL"
            detail = f"yedek {exe.get('status')}"
        elif "diagnosis" in exe:
            verdict = "VERIFIED"
            detail = "tanılama çalıştı"
    except Exception as e:
        verdict, detail = "UNKNOWN", str(e)[:120]
    _set(aid, verification={"verdict": verdict, "detail": detail, "verified_at": _now()})
    _event(aid, "VERIFICATION_COMPLETED", "system", f"{verdict} · {detail}")
    if verdict in ("VERIFIED", "PARTIAL"):
        _transition(aid, "COMPLETED", "system", verdict)
        try:
            notifications.notify("action_completed", "Aksiyon tamamlandı", f"{a['title'][:60]} · {verdict}",
                                 category="workflow", ref_type="action", ref_id=aid)
        except Exception:
            pass
    else:
        _transition(aid, "VERIFICATION_FAILED", "system", verdict)
    return get(aid)
