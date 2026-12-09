"""L4 Future Radar — gerçek veriye dayalı tahminler + zamanı gelince doğrulama.

prediction ≠ observation. Tahmin oluşturmak başarı değildir. Zamanı geldiğinde (due_at)
sistem YENİ gerçek veriyi okuyup tahmini doğrular. Veri yoksa başarı/başarısızlık DEĞİL
'insufficient_data'. Accuracy yalnız VALIDATED tahminlerden; örneklem azsa insufficient_sample.
Tahminler sonradan gerçek sonuca göre DEĞİŞTİRİLMEZ.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from .. import db
from . import audit, content_performance, experiment_lab

HORIZON_DAYS = {"short": 7, "medium": 30, "long": 90}
_MIN_SAMPLE = 5


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _metric_series(metric: str, limit: int = 5) -> list[float]:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT value FROM oracle_metric_snapshots WHERE metric=? ORDER BY id DESC LIMIT ?",
                            (metric, limit)).fetchall()
        return [r[0] for r in rows]  # en yeni önce
    finally:
        conn.close()


def _has_active(ptype: str, target: str) -> bool:
    conn = db.connect()
    try:
        return conn.execute("SELECT 1 FROM oracle_predictions WHERE type=? AND target=? AND status IN ('CREATED','ACTIVE','DUE') LIMIT 1",
                            (ptype, target)).fetchone() is not None
    finally:
        conn.close()


def _create(ptype: str, target: str, statement: str, horizon: str, method: str,
            confidence: float, evidence: dict, baseline: dict, direction: str, assumptions: list) -> str | None:
    if _has_active(ptype, target):
        return None
    pid = uuid.uuid4().hex[:12]
    due = (datetime.now(timezone.utc) + timedelta(days=HORIZON_DAYS.get(horizon, 7))).isoformat()
    ev = {**evidence, "_predicted_direction": direction}
    conn = db.connect()
    try:
        conn.execute("INSERT INTO oracle_predictions(id,type,target,statement,horizon,method,confidence,evidence,"
                     "observed_baseline,assumptions,status,due_at,created_at) VALUES (?,?,?,?,?,?,?,?,?,?, 'ACTIVE', ?, ?)",
                     (pid, ptype, target, statement, horizon, method, confidence,
                      json.dumps(ev, ensure_ascii=False), json.dumps(baseline, ensure_ascii=False),
                      json.dumps(assumptions, ensure_ascii=False), due, _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("predicted", "prediction_created", "prediction", pid, "system", f"{ptype}:{target}")
    return pid


def generate() -> dict:
    """Mevcut gerçek veriden tahmin üretir. Veri desteklemiyorsa tahmin ÜRETMEZ."""
    created = 0

    # TRAFFIC_TREND: metrik zaman serisi ≥2 ise yön tahmini
    for metric in ("sc_clicks", "sc_impressions"):
        s = _metric_series(metric, 4)
        if len(s) >= 2 and s[0] != s[1]:
            direction = "up" if s[0] > s[1] else "down"
            strength = min(abs(s[0] - s[1]) / max(s[1], 1), 1.0)
            conf = round(0.4 + 0.3 * strength, 2)  # trend gücüyle; max ~0.7
            if _create("TRAFFIC_TREND", metric,
                       f"{metric} önümüzdeki dönemde {'artış' if direction=='up' else 'düşüş'} eğiliminde",
                       "short", "metric_trend_continuation", conf,
                       {"series": s[:3]}, {"value": s[0]}, direction,
                       ["mevcut trend devam eder", "mevsimsellik dışlanamaz"]):
                created += 1

    # CONTENT_DECAY: içerik zekâsı 'losing_traffic'/'declining_rankings'
    try:
        ci = content_performance.intelligence()
    except Exception:
        ci = {"items": []}
    for it in ci.get("items", []):
        if it.get("classification") in ("losing_traffic", "declining_rankings") and it.get("confidence") in ("high", "medium"):
            if _create("CONTENT_DECAY", it.get("url", ""),
                       f"{it.get('title','sayfa')} performans düşüşü sürebilir",
                       "medium", "content_trend", 0.5 if it["confidence"] == "high" else 0.35,
                       {"classification": it["classification"]}, {"impressions": it["evidence"].get("impressions")},
                       "down", ["müdahale edilmezse"]):
                created += 1

    # EXPERIMENT_OUTCOME: ölçülen deney için erken sinyal tahmini
    for e in experiment_lab.list_experiments("measuring"):
        base = e.get("baseline", {})
        if base.get("impressions", 0) > 0:
            if _create("EXPERIMENT_OUTCOME", e["id"],
                       f"Deney '{e.get('name','')}' olumlu sonuç verebilir",
                       "short", "experiment_early_signal", 0.4,
                       {"url": e.get("url")}, {"verdict": None}, "success",
                       ["ölçüm penceresi yeterli olur"]):
                created += 1

    return {"created": created}


def validate_due() -> dict:
    """Zamanı gelen tahminleri gerçek veriyle doğrular (deterministik)."""
    conn = db.connect()
    try:
        due = conn.execute("SELECT id,type,target,evidence,observed_baseline FROM oracle_predictions "
                           "WHERE status IN ('ACTIVE','DUE') AND due_at <= ?", (_now(),)).fetchall()
    finally:
        conn.close()
    validated = insufficient = 0
    for p in due:
        pid, ptype, target = p[0], p[1], p[2]
        try:
            ev = json.loads(p[3] or "{}"); base = json.loads(p[4] or "{}")
        except (json.JSONDecodeError, TypeError):
            ev, base = {}, {}
        direction = ev.get("_predicted_direction")
        result, accuracy, err = "insufficient_data", None, None

        if ptype in ("TRAFFIC_TREND",):
            s = _metric_series(target, 1)
            if s and base.get("value") is not None and s[0] != base["value"]:
                actual = "up" if s[0] > base["value"] else "down"
                confirmed = (actual == direction)
                result, accuracy = ("confirmed" if confirmed else "not_confirmed"), (1.0 if confirmed else 0.0)
            else:
                err = "yeni metrik verisi yok"
        elif ptype == "EXPERIMENT_OUTCOME":
            e = experiment_lab.get(target)
            if e and e.get("verdict") in ("success", "fail"):
                confirmed = (e["verdict"] == "success")
                result, accuracy = ("confirmed" if confirmed else "not_confirmed"), (1.0 if confirmed else 0.0)
            else:
                err = "deney henüz ölçülmedi"
        elif ptype == "CONTENT_DECAY":
            # içerik hâlâ düşüşte mi (basit yeniden-gözlem)
            try:
                ci = content_performance.intelligence()
                still = any(i.get("url") == target and i.get("classification") in ("losing_traffic", "declining_rankings")
                            for i in ci.get("items", []))
                result, accuracy = ("confirmed" if still else "not_confirmed"), (1.0 if still else 0.0)
            except Exception:
                err = "yeniden gözlem yapılamadı"

        status = "VALIDATED" if result in ("confirmed", "not_confirmed") else "INSUFFICIENT_DATA"
        conn = db.connect()
        try:
            conn.execute("UPDATE oracle_predictions SET status=?, validation_result=?, accuracy_score=?, "
                         "validated_at=?, error=? WHERE id=?", (status, result, accuracy, _now(), err, pid))
            conn.commit()
        finally:
            conn.close()
        if status == "VALIDATED":
            validated += 1
            audit.log("result", "prediction_validated", "prediction", pid, "system", result)
        else:
            insufficient += 1
    return {"validated": validated, "insufficient": insufficient, "checked": len(due)}


def accuracy() -> dict:
    """Yalnız VALIDATED tahminlerden doğruluk; örneklem azsa insufficient_sample."""
    conn = db.connect()
    try:
        rows = conn.execute("SELECT validation_result,accuracy_score,confidence FROM oracle_predictions WHERE status='VALIDATED'").fetchall()
    finally:
        conn.close()
    n = len(rows)
    if n < _MIN_SAMPLE:
        return {"status": "insufficient_sample", "validated_count": n, "needed": _MIN_SAMPLE}
    confirmed = sum(1 for r in rows if r[0] == "confirmed")
    return {"status": "ok", "validated_count": n, "confirmed": confirmed,
            "accuracy": round(confirmed / n, 2),
            "note": "Yalnız doğrulanmış tahminler; gözlenemeyen 'insufficient_data' sayılmadı."}


def list_predictions(status: str | None = None) -> list[dict]:
    conn = db.connect()
    try:
        if status:
            rows = conn.execute("SELECT * FROM oracle_predictions WHERE status=? ORDER BY created_at DESC LIMIT 200", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM oracle_predictions ORDER BY created_at DESC LIMIT 200").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            for k in ("evidence", "observed_baseline", "assumptions"):
                try:
                    d[k] = json.loads(d[k]) if d.get(k) else {}
                except (json.JSONDecodeError, TypeError):
                    d[k] = {}
            out.append(d)
        return out
    finally:
        conn.close()


def summary() -> dict:
    conn = db.connect()
    try:
        total = conn.execute("SELECT COUNT(*) FROM oracle_predictions").fetchone()[0]
        active = conn.execute("SELECT COUNT(*) FROM oracle_predictions WHERE status IN ('ACTIVE','DUE')").fetchone()[0]
        validated = conn.execute("SELECT COUNT(*) FROM oracle_predictions WHERE status='VALIDATED'").fetchone()[0]
    finally:
        conn.close()
    return {"total": total, "active": active, "validated": validated, "accuracy": accuracy()}
