"""Evidence-First Learning — gercek sonuc verisinden ogrenme kayitlari uretir.

Kurallar: korelasyon != nedensellik; yetersiz veri yetersiz kalir; tek ornekten sonuc
cikarilmaz; her kaydin kaynagi saklanir; genel gozlem ile eyleme donuk oneri ayrilir;
kayitlar surumlu ve gozden gecirilebilir; AI uretimi ogrenme gozlenen veriyi EZMEZ.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from .. import db
from . import audit, opportunity_outcomes

CATEGORIES = ["what_worked", "what_didnt", "uncertain", "data_needed", "next_experiment"]
_MIN_SAMPLE = 3


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _add(category: str, statement: str, evidence: dict, source_type: str,
         confidence: str, actionable: bool = False) -> None:
    conn = db.connect()
    try:
        # ayni ifade varsa surumu artir (versioned)
        prev = conn.execute("SELECT version FROM learning_records WHERE statement=? ORDER BY version DESC LIMIT 1",
                            (statement,)).fetchone()
        version = (prev[0] + 1) if prev else 1
        conn.execute(
            "INSERT INTO learning_records(id,version,category,statement,evidence,source_type,confidence,"
            "actionable,reviewed,created_at) VALUES (?,?,?,?,?,?,?,?,0,?)",
            (uuid.uuid4().hex[:12], version, category, statement, json.dumps(evidence, ensure_ascii=False),
             source_type, confidence, 1 if actionable else 0, _now()))
        conn.commit()
    finally:
        conn.close()


def generate() -> dict:
    """Gercek sonuclardan aday ogrenme kayitlari uretir (otomatik uygulanmaz)."""
    produced = 0
    conn = db.connect()
    try:
        exps = [dict(r) for r in conn.execute(
            "SELECT verdict, change_type, confidence, COUNT(*) n FROM experiments "
            "WHERE status IN ('completed','inconclusive') AND verdict IS NOT NULL "
            "GROUP BY verdict, change_type").fetchall()]
    finally:
        conn.close()

    # Deney turu bazinda: yeterli ornek + guven varsa ogrenme
    by_type: dict[str, dict] = {}
    for e in exps:
        t = e["change_type"] or "genel"
        g = by_type.setdefault(t, {"success": 0, "fail": 0, "inconclusive": 0})
        g[e["verdict"]] = g.get(e["verdict"], 0) + e["n"]
    for t, g in by_type.items():
        n = g["success"] + g["fail"] + g["inconclusive"]
        if n < _MIN_SAMPLE:
            _add("uncertain", f"'{t}' değişiklik türü için sonuç belirsiz: yetersiz örneklem.",
                 {"samples": n, "breakdown": g}, "experiment", "insufficient", actionable=False)
        elif g["success"] > g["fail"] and g["success"] >= _MIN_SAMPLE:
            _add("what_worked", f"'{t}' değişiklikleri çoğunlukla olumlu sinyal verdi (korelasyon).",
                 {"samples": n, "breakdown": g}, "experiment", "medium", actionable=True)
        elif g["fail"] > g["success"]:
            _add("what_didnt", f"'{t}' değişiklikleri beklenen olumlu sinyali vermedi (korelasyon).",
                 {"samples": n, "breakdown": g}, "experiment", "medium", actionable=True)
        produced += 1

    # Firsat kalibrasyonundan: veri yetersizse 'data_needed'
    calib = opportunity_outcomes.calibration()
    if calib["measured_outcomes"] < 5:
        _add("data_needed",
             "Skor kalibrasyonu için yeterli ölçülen fırsat sonucu yok; deneyleri uygulayıp ölçün.",
             {"measured": calib["measured_outcomes"], "needed": 5}, "opportunity_outcome", "insufficient")
        produced += 1
    if not by_type:
        _add("next_experiment",
             "Henüz tamamlanmış deney yok. İlk kontrollü deneyi (başlık/meta) uygulayıp 2-4 hafta ölçün.",
             {"completed_experiments": 0}, "observed", "insufficient", actionable=True)
        produced += 1

    audit.log("learning", "learning_generated", "learning", None, "system", f"{produced} kayıt")
    return {"produced": produced}


def list_records(category: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        if category:
            rows = conn.execute("SELECT * FROM learning_records WHERE category=? ORDER BY created_at DESC", (category,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM learning_records ORDER BY created_at DESC LIMIT 200").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["evidence"] = json.loads(d["evidence"] or "{}")
            except (json.JSONDecodeError, TypeError):
                d["evidence"] = {}
            out.append(d)
        return out
    finally:
        conn.close()


def review(rid: str, actionable: bool | None = None) -> dict:
    conn = db.connect()
    try:
        if actionable is None:
            conn.execute("UPDATE learning_records SET reviewed=1 WHERE id=?", (rid,))
        else:
            conn.execute("UPDATE learning_records SET reviewed=1, actionable=? WHERE id=?",
                         (1 if actionable else 0, rid))
        conn.commit()
    finally:
        conn.close()
    audit.log("user_decision", "learning_reviewed", "learning", rid, "user", "")
    return {"ok": True}


def summary() -> dict:
    recs = list_records()
    by_cat = {c: 0 for c in CATEGORIES}
    for r in recs:
        by_cat[r["category"]] = by_cat.get(r["category"], 0) + 1
    return {
        "total": len(recs),
        "by_category": by_cat,
        "reviewed": sum(1 for r in recs if r["reviewed"]),
        "actionable": sum(1 for r in recs if r["actionable"]),
        "what_worked": [r["statement"] for r in recs if r["category"] == "what_worked"][:5],
        "what_didnt": [r["statement"] for r in recs if r["category"] == "what_didnt"][:5],
        "uncertain": [r["statement"] for r in recs if r["category"] in ("uncertain", "data_needed")][:5],
        "next_experiment": [r["statement"] for r in recs if r["category"] == "next_experiment"][:3],
        "note": "Korelasyon nedensellik değildir; yetersiz veri yetersiz kalır. Kayıtlar sürümlü ve gözden geçirilebilir.",
    }
