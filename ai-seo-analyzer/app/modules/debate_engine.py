"""ORACLE ONE — Debate Engine. Oracle kendi önerisini SORGULAR.

Altı rol SIRAYLA çalışır (M3 16GB — eşzamanlı inference yok). Deterministik muhakeme VARSAYILAN:
roller brief'in GERÇEK skorlanmış hipotezlerinden, güven seviyelerinden ve risklerinden analiz üretir —
sahte multi-agent tiyatrosu değil. Opsiyonel yerel model (use_model) yalnız anlatı zenginleştirir;
yapısal hüküm deterministik kalır. Model başarısız olursa sahte başarı üretilmez.

Sonsuz döngü engellenir (max_rounds + rol başına tek geçiş). Her rolün girdisi/çıktısı kaydedilir.
"""
from __future__ import annotations

import json
import uuid

from . import strategic_brain, model_router, audit
from .. import db

ROLES = ["STRATEGIST", "CRITIC", "EVIDENCE_REVIEWER", "RISK_ANALYST", "ALTERNATIVE_ARCHITECT", "SYNTHESIZER"]
_ROLE_TASK = {"STRATEGIST": "strategic_reasoning", "CRITIC": "debate",
              "EVIDENCE_REVIEWER": "evidence_analysis", "RISK_ANALYST": "debate",
              "ALTERNATIVE_ARCHITECT": "strategic_reasoning", "SYNTHESIZER": "final_synthesis"}
MAX_ROUNDS_CAP = 3


def _now() -> str:
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _j(v):
    return json.dumps(v, ensure_ascii=False) if v is not None else None


# --------------------------------------------------------- deterministic role analyses
def _strategist(brief: dict) -> dict:
    rec = next((h for h in brief["hypotheses"] if h.get("is_recommended")), None) or \
        (brief["hypotheses"][0] if brief["hypotheses"] else None)
    if not rec:
        return {"output": "Önerilebilir hipotez yok (veri yetersiz).", "confidence": 0.2, "claims": []}
    return {
        "output": f"Önerilen strateji: {rec['label']} — {rec['description']} "
                  f"(skor {rec.get('score')}, güven {rec.get('confidence')}).",
        "confidence": rec.get("confidence", 0.5),
        "claims": [rec["label"]],
    }


def _critic(brief: dict) -> dict:
    issues = []
    for h in brief["hypotheses"]:
        bd = h.get("score_breakdown") or {}
        if (h.get("evidence_confidence") if "evidence_confidence" in h else None) is None:
            # dims evidence_confidence brief'te score_breakdown içinde değil; ham dims get_brief'te yok → kullan confidence
            pass
        if (h.get("confidence") or 0) < 0.45:
            issues.append(f"{h['label']}: düşük güven ({h.get('confidence')}) — kanıt zayıf.")
        if not h.get("evidence"):
            issues.append(f"{h['label']}: doğrudan kanıt referansı yok (varsayıma dayalı).")
    for u in (brief.get("unknowns") or [])[:4]:
        issues.append(f"Bilinmeyen: {u}")
    if not issues:
        issues.append("Belirgin zayıflık bulunamadı; yine de gerçek sonuç verisi sınırlı.")
    return {"output": "Eleştiri: " + " | ".join(issues[:6]), "confidence": 0.6, "claims": issues[:6]}


def _evidence_reviewer(brief: dict) -> dict:
    ev = brief.get("evidence") or []
    by_tier: dict[str, int] = {}
    weak = 0
    for e in ev:
        t = e.get("tier", "UNKNOWN")
        by_tier[t] = by_tier.get(t, 0) + 1
        if t in ("INFERRED", "PROPOSED", "UNKNOWN") or not e.get("source_ref"):
            weak += 1
    verified = by_tier.get("VERIFIED", 0) + by_tier.get("USER_CONFIRMED", 0)
    out = (f"Kanıt dağılımı {by_tier or '{}'}: doğrulanmış={verified}, zayıf/çıkarım={weak}. "
           + ("VERIFIED kanıt YOK — iddialar çıkarım/gözlem düzeyinde, kesin sunulmamalı."
              if verified == 0 else "Doğrulanmış kanıt mevcut."))
    return {"output": out, "confidence": 0.5 if verified == 0 else 0.7,
            "claims": [f"verified={verified}", f"weak={weak}"]}


def _risk_analyst(brief: dict) -> dict:
    risks = sorted(brief["hypotheses"], key=lambda h: h.get("risk", 0), reverse=True)
    top = risks[0] if risks else None
    lines = [f"{h['label']} risk={h.get('risk')} ({h.get('failure_condition') or '—'})"
             for h in risks[:3]]
    note = ""
    if top and top.get("is_recommended") and top.get("risk", 0) >= 0.5:
        note = " UYARI: önerilen strateji en yüksek risklilerden biri."
    return {"output": "Risk analizi: " + " | ".join(lines) + note, "confidence": 0.6,
            "claims": lines}


def _alternative_architect(brief: dict) -> dict:
    rec_label = next((h["label"] for h in brief["hypotheses"] if h.get("is_recommended")), None)
    alts = [h for h in brief["hypotheses"] if h["label"] != rec_label]
    alts.sort(key=lambda h: h.get("score", 0), reverse=True)
    if not alts:
        return {"output": "Değerlendirilecek alternatif yok.", "confidence": 0.3, "claims": []}
    a = alts[0]
    return {"output": f"Alternatif: {a['label']} — {a['description']} "
                      f"(skor {a.get('score')}, risk {a.get('risk')}). "
                      f"Önerilenden daha düşük riskliyse hızlı kazanç için düşünülebilir.",
            "confidence": a.get("confidence", 0.5), "claims": [a["label"]]}


def _synthesizer(brief: dict, turns: list[dict]) -> dict:
    ev_turn = next((t for t in turns if t["role"] == "EVIDENCE_REVIEWER"), {})
    risk_turn = next((t for t in turns if t["role"] == "RISK_ANALYST"), {})
    verified_zero = "VERIFIED kanıt YOK" in (ev_turn.get("output", ""))
    unresolved = []
    if verified_zero:
        unresolved.append("Doğrulanmış kanıt yok — öneri çıkarım düzeyinde kalıyor.")
    if "UYARI" in (risk_turn.get("output", "")):
        unresolved.append("Önerilen strateji yüksek riskli; düşük riskli alternatif değerlendirilmeli.")
    base_conf = brief.get("confidence", 0.5)
    final_conf = round(max(0.2, base_conf - 0.1 * len(unresolved)), 2)
    rec = next((h for h in brief["hypotheses"] if h.get("is_recommended")), None)
    opinion = (f"Nihai görüş: {rec['label'] if rec else '—'} önerilir, ancak güven {final_conf}. "
               + ("Çözülmemiş itirazlar var; kullanıcı kararı gerekli."
                  if unresolved else "Büyük itiraz kalmadı; yine de sonuç ölçülmeli."))
    return {"output": opinion, "confidence": final_conf, "unresolved": unresolved,
            "claims": [rec["label"] if rec else None]}


# --------------------------------------------------------- orchestration
async def run_debate(brief_id: str, *, use_model: bool = False, max_rounds: int = 1) -> dict:
    """Altı rolü sırayla çalıştırır. Deterministik hüküm + opsiyonel model anlatısı."""
    brief = strategic_brain.get_brief(brief_id)
    if not brief:
        raise ValueError("brief bulunamadı")
    max_rounds = max(1, min(int(max_rounds), MAX_ROUNDS_CAP))
    session_id = "db_" + uuid.uuid4().hex[:12]
    installed = model_router.available_models().get("models", []) if use_model else []
    model_used = None
    turns: list[dict] = []

    det_fns = {"STRATEGIST": lambda b, t: _strategist(b), "CRITIC": lambda b, t: _critic(b),
               "EVIDENCE_REVIEWER": lambda b, t: _evidence_reviewer(b),
               "RISK_ANALYST": lambda b, t: _risk_analyst(b),
               "ALTERNATIVE_ARCHITECT": lambda b, t: _alternative_architect(b),
               "SYNTHESIZER": lambda b, t: _synthesizer(b, t)}

    error = None
    for role in ROLES:
        det = det_fns[role](brief, turns)
        source = "deterministic"
        output = det["output"]
        duration = None
        if use_model and role != "SYNTHESIZER":  # sentez deterministik birleştirme kalır
            system = (f"Sen bir SEO stratejisi {role} rolüsün. Türkçe, kısa, kanıta dayalı yorum yap. "
                      "Bilinmeyeni kabul et; uydurma.")
            prompt = f"Strateji özeti: {det['output']}\nKanıt sayısı: {len(brief.get('evidence') or [])}."
            mr = await model_router.reason(prompt, system=system, task=_ROLE_TASK[role], installed=installed)
            if mr.get("ok"):
                output = det["output"] + "\n[model] " + mr["text"][:600]
                source = "local_model"
                model_used = mr["model"]
                duration = mr.get("duration_ms")
            else:
                error = error or mr.get("error")
                output = det["output"] + f"\n[model başarısız: {mr.get('error')}]"
        turns.append({"role": role, "output": output, "confidence": det.get("confidence"),
                      "source": source, "duration_ms": duration, "claims": det.get("claims"),
                      "unresolved": det.get("unresolved", [])})

    synth = turns[-1]
    _persist(session_id, brief_id, brief, turns, synth, max_rounds, model_used, error, use_model)
    return {
        "session_id": session_id, "brief_id": brief_id,
        "reasoning_mode": "local_model" if model_used else "deterministic",
        "model": model_used, "rounds_used": 1, "max_rounds": max_rounds,
        "turns": turns, "final_opinion": synth["output"],
        "final_confidence": synth.get("confidence"),
        "unresolved_objections": synth.get("unresolved", []),
        "status": "complete", "model_error": error,
    }


def _persist(session_id, brief_id, brief, turns, synth, max_rounds, model_used, error, use_model):
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO debate_sessions(id,brief_id,topic,status,max_rounds,rounds_used,model,"
            "reasoning_mode,final_opinion,unresolved_objections,error,created_at,completed_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (session_id, brief_id, brief.get("strategic_question"),
             "failed" if (use_model and error and not model_used) else "complete",
             max_rounds, 1, model_used, "local_model" if model_used else "deterministic",
             synth["output"], _j(synth.get("unresolved", [])), error, _now(), _now()))
        for i, t in enumerate(turns):
            conn.execute(
                "INSERT INTO debate_turns(id,session_id,round,role,input_summary,output,confidence,"
                "duration_ms,source,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("dt_" + uuid.uuid4().hex[:12], session_id, 1, t["role"],
                 _j(t.get("claims")), t["output"], t.get("confidence"), t.get("duration_ms"),
                 t.get("source"), _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "debate_run", "debate_session", session_id, "oracle",
              f"brief={brief_id} mode={'model' if model_used else 'deterministic'}")


def get_session(session_id: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM debate_sessions WHERE id=?", (session_id,)).fetchone()
        if not r:
            return None
        out = dict(r)
        out["unresolved_objections"] = json.loads(out["unresolved_objections"]) if out.get("unresolved_objections") else []
        out["turns"] = [dict(t) for t in conn.execute(
            "SELECT round,role,output,confidence,duration_ms,source FROM debate_turns "
            "WHERE session_id=? ORDER BY rowid", (session_id,)).fetchall()]
        return out
    finally:
        conn.close()
