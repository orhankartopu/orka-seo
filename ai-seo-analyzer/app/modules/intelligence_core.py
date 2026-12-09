"""Phase 29 Stage 1 — Intelligence Core.

Oracle'daki parçalı karar kayıtlarını (behavioral_decisions, cognitive_sessions, ai_recommendations,
oracle_episodes/lessons) KORUYARAK ortak bir Decision Object altında birleştiren ADDITIVE katman.
İkinci bir karar sistemi DEĞİL: mevcut kayıtlara SOFT LINK ile bağlanır.

İlkeler:
- Deterministik ve hafif: karar oluşturmak LLM/embedding çağırmaz.
- Kaynaksız kesin iddia yok: veri yoksa INSUFFICIENT_DATA / NULL / açık belirsizlik.
- Provenance ayrımı: gerçek kaynak / model çıkarımı / kullanıcı girdisi / seeded ayrı tutulur.
- Idempotency: aynı (site, task, analiz tipi, snapshot) için duplicate karar üretilmez.
- Güvenlik: karar oluşturmak MUTASYON DEĞİLDİR; approval/kill-switch/audit korunur.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from .. import db
from . import audit

PROVENANCE = {"USER_PROVIDED", "CONNECTED_SOURCE", "SYSTEM_OBSERVATION", "MODEL_INFERENCE",
              "SEEDED_TEST", "VERIFIED_OUTCOME", "UNVERIFIED_OUTCOME"}
STATUSES = {"DRAFT", "PROPOSED", "REVIEWED", "ACCEPTED", "REJECTED", "MODIFIED", "APPROVED",
            "EXECUTING", "COMPLETED", "VERIFIED", "FAILED", "CANCELLED", "OUTCOME_PENDING"}
APPROVAL_REQ = {"none", "user_approval", "elevated_approval"}
_JSON_FIELDS = ("observations", "assumptions", "opportunities", "risks", "proposed_actions",
                "confidence_basis", "verification_plan")
LINK_TABLES = {"behavioral_decisions", "cognitive_sessions", "ai_recommendations",
               "oracle_episodes", "oracle_lessons", "opportunities", "experiments",
               "strategic_briefs"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _j(v) -> str | None:
    return None if v is None else json.dumps(v, ensure_ascii=False)


def _loads(v):
    if v is None:
        return None
    try:
        return json.loads(v)
    except (json.JSONDecodeError, TypeError):
        return v


def _idem_key(site_id, task_id, analysis_type, data_snapshot_id) -> str:
    raw = f"{site_id or ''}|{task_id or ''}|{analysis_type or ''}|{data_snapshot_id or ''}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def _row(r) -> dict:
    d = dict(r)
    for f in _JSON_FIELDS:
        if f in d:
            d[f] = _loads(d[f])
    return d


def create_decision(*, analysis_type: str, site_id: str | None = None, task_id: str | None = None,
                    data_snapshot_id: str | None = None, observations=None, assumptions=None,
                    uncertainty: str | None = None, opportunities=None, risks=None,
                    proposed_actions=None, priority: float | None = None, expected_impact=None,
                    confidence: float | None = None, confidence_basis=None,
                    approval_requirement: str = "none", verification_plan=None,
                    status: str = "DRAFT", idempotency_key: str | None = None) -> dict:
    """Deterministik karar oluşturur. Aynı idempotency_key varsa MEVCUT kararı döndürür (duplicate yok)."""
    if not analysis_type:
        raise ValueError("analysis_type zorunlu")
    if approval_requirement not in APPROVAL_REQ:
        raise ValueError(f"geçersiz approval_requirement: {approval_requirement}")
    if status not in STATUSES:
        raise ValueError(f"geçersiz status: {status}")
    if confidence is not None and not (0.0 <= float(confidence) <= 1.0):
        raise ValueError("confidence 0..1 aralığında olmalı")
    key = idempotency_key or _idem_key(site_id, task_id, analysis_type, data_snapshot_id)
    conn = db.connect()
    try:
        existing = conn.execute("SELECT decision_id FROM oracle_decisions WHERE idempotency_key=?",
                                (key,)).fetchone()
        if existing:
            did = existing["decision_id"]
            audit.log("system", "decision_idempotent_hit", "decision", did, "system", f"key={key}")
            return get_decision(did)
        did = "dec_" + uuid.uuid4().hex[:12]
        ts = _now()
        conn.execute(
            "INSERT INTO oracle_decisions(decision_id,site_id,task_id,created_at,updated_at,"
            "data_snapshot_id,analysis_type,observations,assumptions,uncertainty,opportunities,risks,"
            "proposed_actions,priority,expected_impact,confidence,confidence_basis,approval_requirement,"
            "verification_plan,status,idempotency_key) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (did, site_id, task_id, ts, ts, data_snapshot_id, analysis_type, _j(observations),
             _j(assumptions), uncertainty, _j(opportunities), _j(risks), _j(proposed_actions),
             priority, expected_impact if isinstance(expected_impact, str) else _j(expected_impact),
             confidence, _j(confidence_basis), approval_requirement, _j(verification_plan), status, key))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "decision_created", "decision", did, "system", f"type={analysis_type}")
    return get_decision(did)


def get_decision(decision_id: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM oracle_decisions WHERE decision_id=?", (decision_id,)).fetchone()
        if not r:
            return None
        out = _row(r)
        out["evidence"] = [_ev_row(e) for e in conn.execute(
            "SELECT * FROM oracle_decision_evidence WHERE decision_id=? ORDER BY created_at", (decision_id,)).fetchall()]
        out["source_links"] = [dict(l) for l in conn.execute(
            "SELECT source_table, source_ref, relation, created_at FROM oracle_decision_links "
            "WHERE decision_id=?", (decision_id,)).fetchall()]
        # kaynaksız kesin iddia uyarısı (dürüstlük)
        if not out["evidence"] and not out["source_links"]:
            out["grounding_warning"] = "Bu kararın kayıtlı kaynağı/kanıtı yok."
        return out
    finally:
        conn.close()


def _ev_row(r) -> dict:
    d = dict(r)
    d["evidence_data"] = _loads(d.get("evidence_data"))
    return d


def update_decision(decision_id: str, **fields) -> dict | None:
    allowed = {"site_id", "task_id", "data_snapshot_id", "observations", "assumptions", "uncertainty",
               "opportunities", "risks", "proposed_actions", "priority", "expected_impact", "confidence",
               "confidence_basis", "approval_requirement", "verification_plan", "status"}
    sets, params = [], []
    for k, v in fields.items():
        if k not in allowed:
            continue
        if k == "status" and v not in STATUSES:
            raise ValueError(f"geçersiz status: {v}")
        if k == "approval_requirement" and v not in APPROVAL_REQ:
            raise ValueError(f"geçersiz approval_requirement: {v}")
        sets.append(f"{k}=?")
        params.append(_j(v) if k in _JSON_FIELDS else v)
    if not sets:
        return get_decision(decision_id)
    sets.append("updated_at=?"); params.append(_now()); params.append(decision_id)
    conn = db.connect()
    try:
        cur = conn.execute(f"UPDATE oracle_decisions SET {','.join(sets)} WHERE decision_id=?", params)
        conn.commit()
        if cur.rowcount == 0:
            return None
    finally:
        conn.close()
    audit.log("system", "decision_updated", "decision", decision_id, "system", f"fields={list(fields)}")
    return get_decision(decision_id)


def add_evidence(decision_id: str, *, source_type: str, provenance: str, source_id: str | None = None,
                 source_timestamp: str | None = None, source_reference: str | None = None,
                 evidence_text: str | None = None, evidence_data=None,
                 confidence: float | None = None) -> dict:
    if provenance not in PROVENANCE:
        raise ValueError(f"geçersiz provenance: {provenance} (izin: {sorted(PROVENANCE)})")
    conn = db.connect()
    try:
        if not conn.execute("SELECT 1 FROM oracle_decisions WHERE decision_id=?", (decision_id,)).fetchone():
            raise ValueError("decision bulunamadı")
        eid = "ev_" + uuid.uuid4().hex[:12]
        conn.execute("INSERT INTO oracle_decision_evidence(id,decision_id,source_type,source_id,"
                     "source_timestamp,source_reference,evidence_text,evidence_data,provenance,confidence,"
                     "created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (eid, decision_id, source_type, source_id, source_timestamp, source_reference,
                      evidence_text, _j(evidence_data), provenance, confidence, _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "decision_evidence_added", "decision", decision_id, "system",
              f"provenance={provenance}")
    return get_decision(decision_id)


def link_source(decision_id: str, source_table: str, source_ref: str,
                relation: str = "derived_from") -> dict:
    if source_table not in LINK_TABLES:
        raise ValueError(f"geçersiz source_table: {source_table}")
    conn = db.connect()
    try:
        if not conn.execute("SELECT 1 FROM oracle_decisions WHERE decision_id=?", (decision_id,)).fetchone():
            raise ValueError("decision bulunamadı")
        conn.execute("INSERT OR IGNORE INTO oracle_decision_links(id,decision_id,source_table,source_ref,"
                     "relation,created_at) VALUES (?,?,?,?,?,?)",
                     ("lk_" + uuid.uuid4().hex[:12], decision_id, source_table, source_ref, relation, _now()))
        conn.commit()
    finally:
        conn.close()
    return get_decision(decision_id)


def list_decisions(site_id: str | None = None, task_id: str | None = None,
                   analysis_type: str | None = None, status: str | None = None,
                   limit: int = 50) -> list[dict]:
    q = "SELECT decision_id, site_id, task_id, analysis_type, priority, confidence, status, created_at " \
        "FROM oracle_decisions WHERE 1=1"
    params = []
    for col, val in (("site_id", site_id), ("task_id", task_id), ("analysis_type", analysis_type),
                     ("status", status)):
        if val is not None:
            q += f" AND {col}=?"; params.append(val)
    q += " ORDER BY created_at DESC LIMIT ?"; params.append(int(limit))
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(q, params).fetchall()]
    finally:
        conn.close()


def from_behavioral(behavioral_decision_id: str) -> dict | None:
    """Mevcut bir behavioral_decisions kaydından Decision Object türetir (SOFT LINK + evidence)."""
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM behavioral_decisions WHERE id=?", (behavioral_decision_id,)).fetchone()
    finally:
        conn.close()
    if not r:
        return None
    b = dict(r)
    dec = create_decision(
        analysis_type=f"behavioral:{b.get('category')}", task_id=b.get("task_ref"),
        observations=[b.get("problem")] if b.get("problem") else None,
        uncertainty=b.get("uncertainty"),
        proposed_actions=[{"strategy": b.get("selected_strategy"), "reason": b.get("reason")}],
        confidence=b.get("confidence"),
        confidence_basis={"selection_source": b.get("selection_source"), "sample_size": b.get("sample_size")},
        approval_requirement="none",
        idempotency_key=f"behav:{behavioral_decision_id}")
    link_source(dec["decision_id"], "behavioral_decisions", behavioral_decision_id)
    if b.get("evidence"):
        add_evidence(dec["decision_id"], source_type="behavioral_decision", provenance="SYSTEM_OBSERVATION",
                     source_id=behavioral_decision_id, source_reference="behavioral_decisions",
                     evidence_text=str(b.get("evidence"))[:2000])
    return get_decision(dec["decision_id"])


def from_recommendation(recommendation_id: str) -> dict | None:
    """Mevcut bir ai_recommendations kaydından Decision Object türetir."""
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM ai_recommendations WHERE id=?", (recommendation_id,)).fetchone()
    finally:
        conn.close()
    if not r:
        return None
    a = dict(r)
    # P0-2: rec zaten bir Decision'a bağlıysa onu yeniden kullan (ikinci Decision üretme).
    if a.get("decision_id"):
        existing = get_decision(a["decision_id"])
        if existing:
            return existing
    # Kanonik anahtar `rec:{rid}` — link_decision ile AYNI → duplicate oluşmaz.
    dec = create_decision(
        analysis_type=f"recommendation:{a.get('task_type')}", task_id=recommendation_id,
        observations=[a.get("input_summary")] if a.get("input_summary") else None,
        proposed_actions=[{"recommendation": a.get("recommendation")}],
        approval_requirement="none",
        idempotency_key=f"rec:{recommendation_id}")
    link_source(dec["decision_id"], "ai_recommendations", recommendation_id)
    # model çıktısı provenance=MODEL_INFERENCE (kullanıcı girdisinden AYRI)
    add_evidence(dec["decision_id"], source_type="ai_recommendation", provenance="MODEL_INFERENCE",
                 source_id=recommendation_id, source_reference=f"{a.get('agent')}/{a.get('model')}",
                 evidence_text=str(a.get("recommendation"))[:2000])
    # P0-2: kanonik bağı rec kaydına geri yaz (link_decision ile tutarlı tek kaynak).
    conn = db.connect()
    try:
        conn.execute("UPDATE ai_recommendations SET decision_id=?, updated_at=? WHERE id=? AND "
                     "(decision_id IS NULL OR decision_id='')",
                     (dec["decision_id"], _now(), recommendation_id))
        conn.commit()
    finally:
        conn.close()
    return get_decision(dec["decision_id"])
