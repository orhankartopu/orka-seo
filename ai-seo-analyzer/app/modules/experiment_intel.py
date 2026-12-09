"""Phase 29 Stage 6 — Experimentation Intelligence.

Mevcut experiments tablosu + experiment_lab/experiments modülleri KORUNUR; bu modül üzerine lifecycle
state machine, control/treatment grupları, SC-tabanlı ölçüm, istatistiksel değerlendirme, RCT vs
gözlemsel ayrımı ve Stage 5 öğrenme entegrasyonu ekler. İkinci engine değil.

Dürüstlük: deney TASARLAMAK ≠ gerçek sitede UYGULAMAK (SEO mutasyonu preview-only + approval).
Randomizasyon yoksa RCT denmez; kontrol yoksa nedensellik sınırlı; yetersiz veri → INSUFFICIENT_DATA.
SENTETİK (is_seeded) deneyler gerçek sayılmaz. Deterministik; istatistik LLM'e yaptırılmaz.
"""
from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timezone, date

from .. import db
from . import audit

TRANSITIONS = {
    "DRAFT": ["HYPOTHESIS_DEFINED", "CANCELLED"],
    "HYPOTHESIS_DEFINED": ["DESIGNED", "CANCELLED"],
    "DESIGNED": ["AWAITING_APPROVAL", "CANCELLED"],
    "AWAITING_APPROVAL": ["APPROVED", "CANCELLED"],
    "APPROVED": ["BASELINE_COLLECTING", "CANCELLED"],
    "BASELINE_COLLECTING": ["READY_TO_START", "CANCELLED"],
    "READY_TO_START": ["RUNNING", "CANCELLED"],
    "RUNNING": ["PAUSED", "MEASURING", "CANCELLED"],
    "PAUSED": ["RUNNING", "CANCELLED"],
    "MEASURING": ["EVALUATING", "CANCELLED"],
    "EVALUATING": ["COMPLETED", "INCONCLUSIVE", "INSUFFICIENT_DATA", "CANCELLED"],
    "COMPLETED": ["ARCHIVED"],
    "INCONCLUSIVE": ["ARCHIVED"],
    "INSUFFICIENT_DATA": ["ARCHIVED"],
    "CANCELLED": ["ARCHIVED"],
}
ALL_STATES = set(TRANSITIONS) | {"ARCHIVED"}
STUDY_TYPES = {"RANDOMIZED_CONTROLLED", "MATCHED_CONTROL", "OBSERVATIONAL_BEFORE_AFTER"}
EXPERIMENT_TYPES = {"SEO_TITLE", "SEO_META_DESCRIPTION", "CONTENT_UPDATE", "INTERNAL_LINKING",
                    "CONTENT_REFRESH", "KEYWORD_TARGETING", "TECHNICAL_SEO", "OBSERVATIONAL_STUDY"}
_VAGUE = ("seo performansını artır", "daha iyi olacak", "iyileştirecek", "performans artacak")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _j(v):
    return None if v is None else json.dumps(v, ensure_ascii=False)


def _loads(v):
    try:
        return json.loads(v) if v is not None else None
    except (json.JSONDecodeError, TypeError):
        return v


# ---------- hypothesis ----------
def validate_hypothesis(hypothesis: str, primary_metric: str | None) -> dict:
    """Ölçülebilir mi? Belirsiz hipotez reddedilir (metrik yok / belirsiz ifade)."""
    issues = []
    h = (hypothesis or "").lower()
    if len(h) < 15:
        issues.append("hipotez çok kısa/belirsiz")
    if not primary_metric:
        issues.append("primary_metric zorunlu (ölçülebilir olmalı)")
    if any(v in h for v in _VAGUE) and primary_metric is None:
        issues.append("belirsiz ifade; ölçülebilir metrik yok")
    return {"measurable": len(issues) == 0, "issues": issues}


def create_experiment(*, name: str, hypothesis: str, experiment_type: str, primary_metric: str,
                      url: str | None = None, keyword: str | None = None, area: str = "seo",
                      secondary_metrics: list | None = None, measurement_window: str = "28d",
                      confounding_factors: list | None = None, evidence_sources: list | None = None,
                      opportunity_id: str | None = None, is_seeded: bool = False) -> dict:
    if experiment_type not in EXPERIMENT_TYPES:
        raise ValueError(f"geçersiz experiment_type: {experiment_type}")
    v = validate_hypothesis(hypothesis, primary_metric)
    if not v["measurable"]:
        raise ValueError("ölçülemez hipotez: " + "; ".join(v["issues"]))
    eid = "exp_" + uuid.uuid4().hex[:12]
    ts = _now()
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO experiments(id,url,area,hypothesis,name,keyword,change_type,status,created_at,"
            "updated_at,lifecycle_status,primary_metric,secondary_metrics,measurement_window,"
            "confounding_factors,evidence_sources,opportunity_id,is_seeded,lifecycle_version) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)",
            (eid, url, area, hypothesis, name, keyword, experiment_type, "draft", ts, ts, "DRAFT",
             primary_metric, _j(secondary_metrics), measurement_window, _j(confounding_factors),
             _j(evidence_sources), opportunity_id, 1 if is_seeded else 0))
        conn.execute("INSERT INTO experiment_transitions(id,experiment_id,previous_status,new_status,"
                     "actor_type,reason,created_at) VALUES (?,?,?,?,?,?,?)",
                     ("et_" + uuid.uuid4().hex[:12], eid, None, "DRAFT", "system", "created", ts))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "experiment_created", "experiment", eid, "system", experiment_type)
    return get(eid)


def list_experiments(status: str | None = None, limit: int = 100) -> list[dict]:
    conn = db.connect()
    try:
        q = ("SELECT id,name,hypothesis,change_type,lifecycle_status,study_type,primary_metric,"
             "has_control,is_seeded,created_at FROM experiments WHERE lifecycle_status IS NOT NULL")
        p = []
        if status:
            q += " AND lifecycle_status=?"; p.append(status)
        q += " ORDER BY created_at DESC LIMIT ?"; p.append(limit)
        rows = conn.execute(q, p).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            ev = conn.execute("SELECT outcome,confidence,causality_class FROM experiment_evaluations "
                              "WHERE experiment_id=? ORDER BY created_at DESC LIMIT 1", (r["id"],)).fetchone()
            d["latest_evaluation"] = dict(ev) if ev else None
            out.append(d)
        return out
    finally:
        conn.close()


def get(eid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM experiments WHERE id=?", (eid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        for f in ("secondary_metrics", "confounding_factors", "evidence_sources", "baseline"):
            if f in d:
                d[f] = _loads(d[f])
        d["groups"] = [dict(g) for g in conn.execute(
            "SELECT group_role,unit_type,unit_ref FROM experiment_groups WHERE experiment_id=?", (eid,)).fetchall()]
        return d
    finally:
        conn.close()


# ---------- transitions ----------
def transition(eid: str, new_status: str, *, actor_type="user", actor_id=None, reason="",
               correlation_id=None) -> dict:
    if new_status not in ALL_STATES:
        raise ValueError(f"bilinmeyen status: {new_status}")
    conn = db.connect()
    try:
        r = conn.execute("SELECT lifecycle_status, lifecycle_version FROM experiments WHERE id=?", (eid,)).fetchone()
        if not r:
            raise ValueError("experiment bulunamadı")
        cur, ver = r["lifecycle_status"], r["lifecycle_version"]
        if correlation_id:
            dup = conn.execute("SELECT 1 FROM experiment_transitions WHERE experiment_id=? AND correlation_id=?",
                               (eid, correlation_id)).fetchone()
            if dup:
                return get(eid)
        if new_status not in TRANSITIONS.get(cur, []):
            raise ValueError(f"{cur} → {new_status} geçersiz")
        ts = _now()
        upd = conn.execute("UPDATE experiments SET lifecycle_status=?, lifecycle_version=lifecycle_version+1, "
                           "updated_at=? WHERE id=? AND lifecycle_version=?", (new_status, ts, eid, ver))
        if upd.rowcount == 0:
            raise RuntimeError("eşzamanlı güncelleme (version değişti)")
        conn.execute("INSERT INTO experiment_transitions(id,experiment_id,previous_status,new_status,"
                     "actor_type,actor_id,reason,correlation_id,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     ("et_" + uuid.uuid4().hex[:12], eid, cur, new_status, actor_type, actor_id, reason,
                      correlation_id, ts))
        conn.commit()
    finally:
        conn.close()
    audit.log("user_decision", "experiment_transition", "experiment", eid, actor_type, f"{cur}→{new_status}")
    return get(eid)


def history(eid: str) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT previous_status,new_status,actor_type,reason,correlation_id,created_at "
            "FROM experiment_transitions WHERE experiment_id=? ORDER BY created_at", (eid,)).fetchall()]
    finally:
        conn.close()


# ---------- control/treatment assignment ----------
def assign_group(eid: str, group_role: str, unit_type: str, unit_ref: str,
                 baseline_metrics: dict | None = None) -> dict:
    if group_role not in ("control", "treatment"):
        raise ValueError("group_role control|treatment olmalı")
    if unit_type not in ("url", "page_group", "keyword", "topic"):
        raise ValueError("geçersiz unit_type")
    conn = db.connect()
    try:
        if not conn.execute("SELECT 1 FROM experiments WHERE id=?", (eid,)).fetchone():
            raise ValueError("experiment bulunamadı")
        # aynı birim başka grupta mı (çakışma/veri sızıntısı önleme)
        ex = conn.execute("SELECT group_role FROM experiment_groups WHERE experiment_id=? AND unit_ref=?",
                          (eid, unit_ref)).fetchone()
        if ex:
            raise ValueError(f"birim zaten '{ex['group_role']}' grubunda — aynı birim iki grupta olamaz")
        conn.execute("INSERT INTO experiment_groups(id,experiment_id,group_role,unit_type,unit_ref,"
                     "baseline_metrics,created_at) VALUES (?,?,?,?,?,?,?)",
                     ("eg_" + uuid.uuid4().hex[:12], eid, group_role, unit_type, unit_ref,
                      _j(baseline_metrics), _now()))
        has_control = conn.execute("SELECT count(*) FROM experiment_groups WHERE experiment_id=? AND group_role='control'",
                                   (eid,)).fetchone()[0] > 0
        conn.execute("UPDATE experiments SET has_control=? WHERE id=?", (1 if has_control else 0, eid))
        conn.commit()
    finally:
        conn.close()
    return get(eid)


def group_balance(eid: str) -> dict:
    """Grupların başlangıç performansı ve denge raporu."""
    conn = db.connect()
    try:
        rows = conn.execute("SELECT group_role,unit_ref,baseline_metrics FROM experiment_groups WHERE experiment_id=?",
                            (eid,)).fetchall()
    finally:
        conn.close()
    ctrl = [r for r in rows if r["group_role"] == "control"]
    treat = [r for r in rows if r["group_role"] == "treatment"]
    balanced = abs(len(ctrl) - len(treat)) <= max(1, int(0.3 * max(len(ctrl), len(treat), 1)))
    return {"control_units": len(ctrl), "treatment_units": len(treat), "balanced": balanced,
            "note": None if balanced else "Gruplar dengesiz — sonuç güvenilirliği sınırlı."}


# ---------- SC measurement ----------
def _sc_metrics(conn, unit_type: str, unit_ref: str, start: str, end: str) -> dict:
    col = "page" if unit_type in ("url", "page_group") else "query"
    rows = conn.execute(
        f"SELECT date, clicks, impressions, position FROM search_console WHERE {col}=? AND date>=? AND date<=?",
        (unit_ref, start, end)).fetchall()
    clicks = sum(r["clicks"] or 0 for r in rows)
    impr = sum(r["impressions"] or 0 for r in rows)
    days = len({r["date"] for r in rows})
    try:
        expected = (date.fromisoformat(end[:10]) - date.fromisoformat(start[:10])).days + 1
    except ValueError:
        expected = days
    positions = [r["position"] for r in rows if r["position"] is not None]
    return {"clicks": clicks, "impressions": impr,
            "ctr": round(clicks / impr, 4) if impr else None,
            "position": round(sum(positions) / len(positions), 2) if positions else None,
            "days": days, "expected_days": expected,
            "missing_days": max(0, expected - days),
            "data_completeness": round(days / expected, 2) if expected else 0.0}


def measure(eid: str, *, phase: str, window_start: str, window_end: str, group_role: str | None = None,
            is_seeded: bool = False, idempotency_key: str | None = None) -> dict:
    """SC'den faz ölçümü. Eksik/gecikmeli veri sıfır sayılmaz; completeness raporlanır. Idempotent."""
    if phase not in ("baseline", "treatment"):
        raise ValueError("phase baseline|treatment olmalı")
    key = idempotency_key or f"{eid}:{phase}:{group_role or 'all'}:{window_start}:{window_end}"
    conn = db.connect()
    try:
        ex = conn.execute("SELECT id FROM experiment_measurements WHERE idempotency_key=?", (key,)).fetchone()
        if ex:
            return _get_measurement(ex["id"])
        groups = conn.execute("SELECT group_role,unit_type,unit_ref FROM experiment_groups WHERE experiment_id=?"
                              + (" AND group_role=?" if group_role else ""),
                              (eid, group_role) if group_role else (eid,)).fetchall()
        if not groups:
            # grup yoksa experiment.url/keyword üzerinden (observational before/after)
            exp = conn.execute("SELECT url, keyword FROM experiments WHERE id=?", (eid,)).fetchone()
            agg = _sc_metrics(conn, "url" if exp["url"] else "keyword", exp["url"] or exp["keyword"],
                              window_start, window_end)
        else:
            parts = [_sc_metrics(conn, g["unit_type"], g["unit_ref"], window_start, window_end) for g in groups]
            agg = {"clicks": sum(p["clicks"] for p in parts), "impressions": sum(p["impressions"] for p in parts),
                   "days": max((p["days"] for p in parts), default=0),
                   "expected_days": max((p["expected_days"] for p in parts), default=0),
                   "missing_days": max((p["missing_days"] for p in parts), default=0)}
            agg["ctr"] = round(agg["clicks"] / agg["impressions"], 4) if agg["impressions"] else None
            poss = [p["position"] for p in parts if p["position"] is not None]
            agg["position"] = round(sum(poss) / len(poss), 2) if poss else None
            agg["data_completeness"] = round(agg["days"] / agg["expected_days"], 2) if agg["expected_days"] else 0.0
        dq = "high" if agg["data_completeness"] >= 0.9 else "medium" if agg["data_completeness"] >= 0.6 else "low"
        mid = "em_" + uuid.uuid4().hex[:12]
        conn.execute("INSERT INTO experiment_measurements(id,experiment_id,phase,group_role,window_start,"
                     "window_end,metrics,data_source,data_quality,missing_days,is_seeded,idempotency_key,"
                     "created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (mid, eid, phase, group_role, window_start, window_end, _j(agg), "search_console", dq,
                      agg["missing_days"], 1 if is_seeded else 0, key, _now()))
        conn.commit()
    finally:
        conn.close()
    return _get_measurement(mid)


def _get_measurement(mid: str) -> dict:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM experiment_measurements WHERE id=?", (mid,)).fetchone()
        d = dict(r)
        d["metrics"] = _loads(d["metrics"])
        return d
    finally:
        conn.close()


# ---------- statistics + evaluation ----------
def _two_prop_z(c1, n1, c2, n2):
    """İki oran (CTR) z-testi (normal yaklaşım). (z, p_pooled, ci_low, ci_high) diff=p2-p1."""
    if not n1 or not n2:
        return None
    p1, p2 = c1 / n1, c2 / n2
    pp = (c1 + c2) / (n1 + n2)
    se = math.sqrt(pp * (1 - pp) * (1 / n1 + 1 / n2)) or 1e-9
    z = (p2 - p1) / se
    se_diff = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    diff = p2 - p1
    return {"z": round(z, 3), "diff": round(diff, 5), "ci_low": round(diff - 1.96 * se_diff, 5),
            "ci_high": round(diff + 1.96 * se_diff, 5), "significant": abs(z) > 1.96}


def _classify_study(exp) -> str:
    if exp.get("assignment_method") == "randomized" and exp.get("has_control"):
        return "RANDOMIZED_CONTROLLED"
    if exp.get("has_control"):
        return "MATCHED_CONTROL"
    return "OBSERVATIONAL_BEFORE_AFTER"


def evaluate(eid: str, is_seeded: bool = False) -> dict:
    """Baseline vs treatment istatistiksel değerlendirme. Yetersiz veri → INSUFFICIENT_DATA.
    Nedensellik study_type'a göre sınırlandırılır; RCT yalnız gerçek randomizasyonda."""
    exp = get(eid)
    if not exp:
        raise ValueError("experiment bulunamadı")
    conn = db.connect()
    try:
        ms = conn.execute("SELECT phase,metrics FROM experiment_measurements WHERE experiment_id=? "
                          "AND group_role IS NULL OR (experiment_id=? AND group_role='treatment')",
                          (eid, eid)).fetchall()
        base = conn.execute("SELECT metrics FROM experiment_measurements WHERE experiment_id=? AND phase='baseline' "
                            "ORDER BY created_at DESC LIMIT 1", (eid,)).fetchone()
        treat = conn.execute("SELECT metrics FROM experiment_measurements WHERE experiment_id=? AND phase='treatment' "
                             "ORDER BY created_at DESC LIMIT 1", (eid,)).fetchone()
    finally:
        conn.close()
    study = _classify_study(exp)
    if not base or not treat:
        return _save_eval(eid, "INSUFFICIENT_DATA", study, None, None, "baseline/treatment ölçümü eksik",
                          0.2, is_seeded)
    b, t = _loads(base["metrics"]), _loads(treat["metrics"])
    n1, n2 = b.get("impressions") or 0, t.get("impressions") or 0
    suff = "sufficient" if (n1 >= 100 and n2 >= 100 and min(b.get("data_completeness", 0),
                                                            t.get("data_completeness", 0)) >= 0.6) else "insufficient"
    if suff == "insufficient":
        return _save_eval(eid, "INSUFFICIENT_DATA", study, None, n1 + n2,
                          f"örneklem/kapsam yetersiz (impr {n1}/{n2})", 0.3, is_seeded)
    stat = _two_prop_z(b.get("clicks") or 0, n1, t.get("clicks") or 0, n2)
    diff = stat["diff"]
    if not stat["significant"]:
        outcome = "INCONCLUSIVE"
    elif diff > 0:
        outcome = "POSITIVE"
    elif diff < 0:
        outcome = "NEGATIVE"
    else:
        outcome = "NEUTRAL"
    causality = {"RANDOMIZED_CONTROLLED": "RANDOMIZED", "MATCHED_CONTROL": "MATCHED_CONTROL",
                 "OBSERVATIONAL_BEFORE_AFTER": "OBSERVED_ASSOCIATION"}[study]
    expl = (f"CTR {b.get('ctr')}→{t.get('ctr')} (fark {diff:+.5f}, %95 CI [{stat['ci_low']},{stat['ci_high']}], "
            f"z={stat['z']}, {'anlamlı' if stat['significant'] else 'anlamsız'}). Çalışma: {study}. "
            f"Nedensellik: {causality}" + ("" if study == "RANDOMIZED_CONTROLLED"
            else " — kesin nedensellik iddia EDİLEMEZ."))
    conf = round(min(0.8, 0.4 + (0.2 if stat["significant"] else 0) + (0.2 if study != "OBSERVATIONAL_BEFORE_AFTER" else 0)), 2)
    return _save_eval(eid, outcome, study, stat, n1 + n2, expl, conf, is_seeded, causality)


def _save_eval(eid, outcome, study, stat, sample, expl, conf, is_seeded, causality=None):
    evid = "ev_" + uuid.uuid4().hex[:12]
    conn = db.connect()
    try:
        conn.execute("INSERT INTO experiment_evaluations(id,experiment_id,outcome,method,effect_size,"
                     "confidence_interval,significance,sample_size,data_sufficiency,causality_class,"
                     "confidence,explanation,is_seeded,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (evid, eid, outcome, "two_proportion_z_normal_approx",
                      _j({"ctr_diff": stat["diff"]}) if stat else None,
                      _j({"low": stat["ci_low"], "high": stat["ci_high"]}) if stat else None,
                      ("significant" if stat and stat["significant"] else "not_significant") if stat else None,
                      sample, "sufficient" if outcome not in ("INSUFFICIENT_DATA",) else "insufficient",
                      causality, conf, expl, 1 if is_seeded else 0, _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("learning", "experiment_evaluated", "experiment", eid, "system", f"{outcome}/{study}")
    return {"experiment_id": eid, "outcome": outcome, "study_type": study, "causality_class": causality,
            "statistics": stat, "sample_size": sample, "confidence": conf, "explanation": expl,
            "is_seeded": bool(is_seeded)}


# ---------- Stage 5 learning integration ----------
def complete_and_learn(eid: str, is_seeded: bool = False) -> dict:
    """Deney sonucunu Stage 5'e bağlar: episode + outcome_measurement + (yeterliyse) lesson önerisi.
    Otomatik uygulama YOK. Negatif sonuç saklanır. SENTETİK gerçek sayılmaz."""
    from . import experience_outcome as eo
    ev = evaluate(eid, is_seeded=is_seeded)
    exp = get(eid)
    exp_type = {"POSITIVE": "OUTCOME_POSITIVE", "NEGATIVE": "OUTCOME_NEGATIVE", "NEUTRAL": "OUTCOME_NEUTRAL",
                "INCONCLUSIVE": "INSUFFICIENT_DATA", "INSUFFICIENT_DATA": "INSUFFICIENT_DATA"}[ev["outcome"]]
    epid = eo.record_episode(experience_type=exp_type, source_ref=f"experiment:{eid}",
                             task=f"experiment:{exp.get('change_type')}", recommendation_id=None,
                             opportunity_id=exp.get("opportunity_id"), outcome_status=exp_type,
                             context_signals={"page_type": exp.get("area"), "intent": None,
                                              "opportunity_type": exp.get("change_type")},
                             confidence=ev["confidence"], is_seeded=is_seeded,
                             confounding_factors=exp.get("confounding_factors"))
    conn = db.connect()
    try:
        conn.execute("UPDATE experiments SET episode_id=? WHERE id=?", (epid, eid))
        conn.commit()
    finally:
        conn.close()
    return {"experiment_id": eid, "evaluation": ev, "episode_id": epid,
            "note": "Deney sonucu Stage 5 experience'a bağlandı; lesson/adaptation yalnız approval ile."}
