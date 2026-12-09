"""ORACLE ONE — Collaborative Conversation Engine.

Modlar (GENERAL/STRATEGIC/DEBATE/RESEARCH/DECISION/REVIEW/DISCOVERY), yapılandırılmış Opinion sistemi,
kullanıcı itirazı işleme ve karar hafızası. Oracle kendi görüşünü oluşturur; kullanıcı görüşüne
gerektiğinde KATILMAZ, ama sırf memnun etmek için her itirazda görüş değiştirmez. Görüş değişiminin
GEREKÇESİ kaydedilir. Kullanıcı görüşü ile sistem çıkarımı KARIŞTIRILMAZ (ayrı kayıt).

Gerçek karar MEVCUT oracle_decisions üstünde tutulur; konuşmadaki her cümle kalıcı hafızaya yazılmaz —
yalnız memory_candidate üretilir (asla otomatik USER_CONFIRMED).
"""
from __future__ import annotations

import json
import uuid

from . import strategic_brain, strategic_context, intelligence_core, audit
from .. import db

MODES = ["GENERAL", "STRATEGIC", "DEBATE", "RESEARCH", "DECISION", "REVIEW", "DISCOVERY"]
# kanıt sinyali: kullanıcı itirazı veri/kaynak içeriyor mu (heuristik; API explicit flag de kabul eder)
_EVIDENCE_HINTS = ["veri", "kanıt", "rakam", "ölçüm", "gösteriyor", "search console", "analytics",
                   "test", "sonuç", "data", "evidence"]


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


def start_conversation(*, mode: str = "GENERAL", title: str | None = None,
                       brief_id: str | None = None) -> dict:
    if mode not in MODES:
        raise ValueError(f"geçersiz mod: {mode}")
    cid = "cv_" + uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO oracle_conversations(id,title,mode,brief_id,status,created_at,updated_at) "
                     "VALUES (?,?,?,?,?,?,?)", (cid, title or f"{mode} konuşma", mode, brief_id, "active", _now(), _now()))
        conn.commit()
    finally:
        conn.close()
    return {"conversation_id": cid, "mode": mode, "title": title or f"{mode} konuşma", "brief_id": brief_id}


def _add_message(cid: str, role: str, content: str, *, msg_type: str = "message",
                 opinion: dict | None = None, stance: str | None = None,
                 evidence_refs=None) -> dict:
    mid = "ms_" + uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        if not conn.execute("SELECT 1 FROM oracle_conversations WHERE id=?", (cid,)).fetchone():
            raise ValueError("konuşma bulunamadı")
        conn.execute("INSERT INTO oracle_messages(id,conversation_id,role,msg_type,content,opinion,stance,"
                     "evidence_refs,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (mid, cid, role, msg_type, content, _j(opinion), stance, _j(evidence_refs), _now()))
        conn.execute("UPDATE oracle_conversations SET updated_at=? WHERE id=?", (_now(), cid))
        conn.commit()
    finally:
        conn.close()
    return {"message_id": mid, "role": role, "msg_type": msg_type, "stance": stance,
            "content": content, "opinion": opinion}


def form_opinion(topic: str, *, brief_id: str | None = None, focus: str | None = None) -> dict:
    """Oracle'ın yapılandırılmış görüşü. Kanıt/güven/varsayım/karşı-argüman/sınırlar AYRI taşınır."""
    if brief_id:
        brief = strategic_brain.get_brief(brief_id)
        if brief:
            rec = next((h for h in brief["hypotheses"] if h.get("is_recommended")), None)
            return {
                "opinion": brief.get("recommended_strategy"),
                "evidence": brief.get("evidence") or [],
                "confidence": brief.get("confidence"),
                "assumptions": brief.get("assumptions") or [],
                "counterarguments": [f"{h['label']} (skor {h.get('score')})"
                                     for h in brief["hypotheses"] if not h.get("is_recommended")][:3],
                "limitations": brief.get("unknowns") or [],
                "basis": "strategic_brief", "brief_id": brief_id,
            }
    # brief yoksa: bağlamdan hafif görüş (kesinlik düşük, dürüst)
    ctx = strategic_context.assemble(topic, focus=focus)
    return {
        "opinion": f"'{topic}' için yeterli yapılandırılmış brief yok; önce stratejik analiz önerilir.",
        "evidence": strategic_context.evidence_from_context(ctx)[:5],
        "confidence": round(0.4 * ctx.get("data_sufficiency", 0.5), 2),
        "assumptions": ["Mevcut veri sınırlı"],
        "counterarguments": [], "limitations": ctx.get("missing_sections", []),
        "basis": "context_only",
    }


def post_message(cid: str, content: str, *, brief_id: str | None = None) -> dict:
    """Kullanıcı mesajı → Oracle yapılandırılmış görüşle yanıtlar."""
    _add_message(cid, "user", content, msg_type="message")
    conv = get_conversation(cid)
    bid = brief_id or conv.get("brief_id")
    op = form_opinion(content, brief_id=bid)
    oracle_msg = _add_message(cid, "oracle", op["opinion"], msg_type="opinion", opinion=op,
                              stance="neutral", evidence_refs=op.get("evidence"))
    return {"conversation_id": cid, "oracle": oracle_msg, "opinion": op}


def challenge(cid: str, user_argument: str, *, provides_evidence: bool | None = None,
              brief_id: str | None = None) -> dict:
    """Kullanıcı itirazını işler: anla → yeniden değerlendir → koru veya değiştir (GEREKÇELİ).

    Oracle sırf memnun etmek için görüş değiştirmez. Değişim yalnız kullanıcı yeni KANIT sunduğunda
    ve Oracle'ın mevcut güveni yüksek değilse olur. Her iki durumda gerekçe kaydedilir.
    """
    _add_message(cid, "user", user_argument, msg_type="challenge")
    conv = get_conversation(cid)
    bid = brief_id or conv.get("brief_id")
    prior = form_opinion(user_argument, brief_id=bid)
    prior_conf = prior.get("confidence") or 0.0

    # kanıt sinyali: explicit flag > heuristik
    if provides_evidence is None:
        provides_evidence = any(h in user_argument.lower() for h in _EVIDENCE_HINTS)

    changed = False
    if provides_evidence and prior_conf < 0.7:
        # yeni kanıt + yüksek olmayan güven → görüşü revize et (gerekçeli)
        changed = True
        stance = "revised"
        new_conf = round(min(0.75, prior_conf + 0.15), 2)
        reason = ("Kullanıcı yeni kanıt/veri sundu ve mevcut güven yüksek değildi; "
                  "bağlama ekleyip görüşü revize ettim.")
        opinion_text = (f"Görüşümü revize ediyorum: itirazındaki kanıtı dikkate alıyorum. "
                        f"Güncel güven {new_conf}. Gerekçe: {reason}")
        new_op = {**prior, "confidence": new_conf, "revised": True}
    elif provides_evidence and prior_conf >= 0.7:
        stance = "partially_agree"
        reason = "Kanıt sunuldu ancak mevcut görüş zaten güçlü kanıta dayanıyor; kısmen dikkate alıyorum."
        opinion_text = f"İtirazındaki noktayı not ettim ama mevcut görüşü koruyorum. Gerekçe: {reason}"
        new_op = prior
    else:
        stance = "disagree"
        reason = ("İtiraz yeni kanıt içermiyor; yalnız tercih farkı sırf memnun etmek için görüş "
                  "değiştirmemi gerektirmez. Görüşümü KANITLA koruyorum.")
        opinion_text = f"Bu noktada katılmıyorum. Gerekçe: {reason} Kanıt sunarsan yeniden değerlendiririm."
        new_op = prior

    oracle_msg = _add_message(cid, "oracle", opinion_text, msg_type="opinion",
                              opinion={**new_op, "change_reason": reason, "changed": changed},
                              stance=stance, evidence_refs=new_op.get("evidence"))
    audit.log("system", "conversation_challenge", "conversation", cid, "user",
              f"stance={stance} changed={changed}")
    return {"conversation_id": cid, "stance": stance, "opinion_changed": changed,
            "change_reason": reason, "oracle": oracle_msg, "opinion": new_op}


def record_decision_memory(cid: str, *, topic: str, initial_opinion: str, final_decision: str,
                           decided_by: str = "user", rationale: str = "",
                           brief_id: str | None = None, site_id: str | None = None) -> dict:
    """Önemli konuşma sonucunu MEVCUT oracle_decisions'a yazar + memory_candidate üretir (otomatik confirm YOK)."""
    dec = intelligence_core.create_decision(
        analysis_type="conversational", site_id=site_id,
        observations=[topic], proposed_actions=[final_decision],
        assumptions=[f"başlangıç görüşü: {initial_opinion}"],
        approval_requirement="user_approval", status="PROPOSED",
        idempotency_key=f"conv:{cid}:{topic[:40]}")
    did = dec["decision_id"]
    intelligence_core.add_evidence(did, source_type="conversation", provenance="USER_PROVIDED",
                                   source_reference=cid,
                                   evidence_text=f"Karar sahibi: {decided_by}. Gerekçe: {rationale}")
    if brief_id:
        intelligence_core.link_source(did, "strategic_briefs", brief_id, relation="discussed_in")
    # konuşmasal hafıza adayı (asla otomatik USER_CONFIRMED)
    cand_id = "mc_" + uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO memory_candidates(id,scope,content,proposed_tier,source_type,"
                     "source_reference,conversation_id,status,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (cand_id, "conversational", f"{topic}: {final_decision}", "PROPOSED",
                      "conversation", cid, cid, "pending", _now()))
        conn.commit()
    finally:
        conn.close()
    _add_message(cid, "system", f"Karar kaydedildi: {final_decision}", msg_type="decision")
    audit.log("system", "decision_memory", "decision", did, decided_by, f"conv={cid}")
    return {"conversation_id": cid, "decision_id": did, "memory_candidate_id": cand_id}


def get_conversation(cid: str) -> dict:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM oracle_conversations WHERE id=?", (cid,)).fetchone()
        if not r:
            raise ValueError("konuşma bulunamadı")
        out = dict(r)
        out["messages"] = [_msg_row(m) for m in conn.execute(
            "SELECT * FROM oracle_messages WHERE conversation_id=? ORDER BY rowid", (cid,)).fetchall()]
        return out
    finally:
        conn.close()


def _msg_row(r) -> dict:
    d = dict(r)
    d["opinion"] = _loads(d.get("opinion"))
    d["evidence_refs"] = _loads(d.get("evidence_refs"))
    return d


def list_conversations(limit: int = 50) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT id,title,mode,status,brief_id,created_at,updated_at FROM oracle_conversations "
            "ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()
