"""Opportunity Outcome Tracking + Skor Kalibrasyonu.

Deterministik skorlama KORUNUR. Bu katman yalnizca kanit toplar ve analiz eder;
skor formullerini OTOMATIK degistirmez. Oneri ancak yeterli gozlem olunca verilir ve
kullanici onayi gerektirir.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from .. import db
from . import audit

_DECISION = {"task_created": "accepted", "brief_created": "accepted",
             "dismissed": "dismissed", "inbox": "pending", "new": "pending"}
_MIN_SAMPLE = 5  # kalibrasyon onerisi icin asgari gozlem


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sync() -> dict:
    """Mevcut firsatlari tarar, outcome kayitlarini olusturur/gunceller.
    Firsatin kullanici karari (status), bagli deney ve olculen sonucu baglanir."""
    conn = db.connect()
    created = updated = 0
    try:
        opps = [dict(r) for r in conn.execute("SELECT * FROM opportunities").fetchall()]
        for o in opps:
            decision = _DECISION.get(o["status"], o["status"])
            # ayni URL icin bir deney var mi (sonuc kaynagi)
            exp = conn.execute(
                "SELECT id,verdict,status,implemented_date FROM experiments WHERE opportunity_id=? "
                "OR (url=? AND url IS NOT NULL AND url!='') ORDER BY updated_at DESC LIMIT 1",
                (o["id"], o.get("url") or "")).fetchone()
            outcome, oconf, tto, impl_verified, exp_id = "unknown", "none", None, 0, None
            if exp:
                exp_id = exp["id"]
                impl_verified = 1 if exp["implemented_date"] else 0
                if exp["verdict"] == "success":
                    outcome, oconf = "positive", "medium"
                elif exp["verdict"] == "fail":
                    outcome, oconf = "negative", "medium"
                elif exp["verdict"] == "inconclusive":
                    outcome, oconf = "inconclusive", "low"
                if exp["implemented_date"]:
                    try:
                        d0 = datetime.fromisoformat(o["created_at"][:10])
                        d1 = datetime.fromisoformat(exp["implemented_date"][:10])
                        tto = max((d1 - d0).days, 0)
                    except (ValueError, TypeError):
                        tto = None
            try:
                comps = json.loads(o.get("evidence") or "{}").get("components", {})
            except (json.JSONDecodeError, TypeError, AttributeError):
                comps = {}
            existing = conn.execute("SELECT id FROM opportunity_outcomes WHERE opportunity_id=?", (o["id"],)).fetchone()
            if existing:
                conn.execute(
                    "UPDATE opportunity_outcomes SET user_decision=?, experiment_id=?, implementation_verified=?, "
                    "outcome=?, outcome_confidence=?, time_to_outcome_days=?, updated_at=? WHERE opportunity_id=?",
                    (decision, exp_id, impl_verified, outcome, oconf, tto, _now(), o["id"]))
                updated += 1
            else:
                conn.execute(
                    "INSERT INTO opportunity_outcomes(id,opportunity_id,original_score,components,type,source,url,"
                    "keyword,user_decision,experiment_id,implementation_verified,outcome,outcome_confidence,"
                    "time_to_outcome_days,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (uuid.uuid4().hex[:12], o["id"], o["score"], json.dumps(comps, ensure_ascii=False),
                     o["type"], o["source"], o.get("url"), o.get("keywords"), decision, exp_id,
                     impl_verified, outcome, oconf, tto, _now(), _now()))
                created += 1
        conn.commit()
    finally:
        conn.close()
    audit.log("deterministic", "opportunity_outcomes_sync", "opportunity", None, "system",
              f"{created} yeni, {updated} güncel")
    return {"created": created, "updated": updated}


def list_outcomes() -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT * FROM opportunity_outcomes ORDER BY original_score DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["components"] = json.loads(d["components"] or "{}")
            except (json.JSONDecodeError, TypeError):
                d["components"] = {}
            out.append(d)
        return out
    finally:
        conn.close()


def calibration() -> dict:
    """Skor araligi / tur / karar ile sonuc iliskisini DETERMINISTIK analiz eder.
    Yeterli gozlem yoksa 'insufficient' der. Skoru DEGISTIRMEZ; yalnizca kanit sunar."""
    rows = list_outcomes()
    n = len(rows)
    measured = [r for r in rows if r["outcome"] in ("positive", "negative")]

    def bucket(s):
        return "70+" if s >= 70 else "50-69" if s >= 50 else "30-49" if s >= 30 else "<30"

    by_range = {}
    for r in rows:
        b = bucket(r["original_score"])
        g = by_range.setdefault(b, {"count": 0, "accepted": 0, "measured": 0, "positive": 0, "negative": 0})
        g["count"] += 1
        if r["user_decision"] == "accepted":
            g["accepted"] += 1
        if r["outcome"] in ("positive", "negative"):
            g["measured"] += 1
            g[r["outcome"]] += 1

    by_type = {}
    for r in rows:
        g = by_type.setdefault(r["type"], {"count": 0, "measured": 0, "positive": 0})
        g["count"] += 1
        if r["outcome"] in ("positive", "negative"):
            g["measured"] += 1
        if r["outcome"] == "positive":
            g["positive"] += 1

    accepted = [r for r in rows if r["user_decision"] == "accepted"]
    dismissed = [r for r in rows if r["user_decision"] == "dismissed"]

    # Oneri yalnizca yeterli OLCULEN sonuc varsa
    recommendations = []
    enough = len(measured) >= _MIN_SAMPLE
    if enough:
        hi = [r for r in measured if r["original_score"] >= 50]
        lo = [r for r in measured if r["original_score"] < 50]
        hi_pos = sum(1 for r in hi if r["outcome"] == "positive")
        lo_pos = sum(1 for r in lo if r["outcome"] == "positive")
        if hi and lo and (hi_pos / len(hi)) <= (lo_pos / max(len(lo), 1)):
            recommendations.append({
                "text": "Yüksek skorlu fırsatlar düşük skorlulardan daha iyi sonuç vermiyor; skor bileşen ağırlıkları gözden geçirilebilir.",
                "requires_approval": True, "evidence": f"yüksek {hi_pos}/{len(hi)} vs düşük {lo_pos}/{len(lo)}"})
    else:
        recommendations.append({
            "text": f"Kalibrasyon önerisi için yetersiz ölçülen sonuç ({len(measured)}/{_MIN_SAMPLE}). Önce deney uygulayıp ölçün.",
            "requires_approval": False, "evidence": "insufficient_data"})

    return {
        "sample_size": n,
        "measured_outcomes": len(measured),
        "missing_outcomes": n - len(measured),
        "data_confidence": "high" if len(measured) >= 20 else "medium" if len(measured) >= _MIN_SAMPLE else "low",
        "score_distribution": by_range,
        "by_type": by_type,
        "acceptance": {"accepted": len(accepted), "dismissed": len(dismissed), "total": n,
                       "acceptance_rate": round(len(accepted) / n, 2) if n else None},
        "recommendations": recommendations,
        "note": "Deterministik skorlama korunur; hiçbir değişiklik otomatik uygulanmaz. Öneriler kullanıcı onayı ister.",
    }
