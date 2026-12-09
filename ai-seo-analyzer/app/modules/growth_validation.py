"""30-Day Real-World Growth Validation + Growth Validation Dashboard.

Sahte geri sayim/dekoratif pano DEGIL: gercek aktiviteyi zaman icinde izler.
Yalnizca gercek veri gosterilir. Bilinmeyen deger 0 gibi gosterilmez ('unknown').
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from .. import db
from . import audit, opportunity_outcomes, ai_quality, experiment_lab


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _totals() -> dict:
    conn = db.connect()
    try:
        r = conn.execute("SELECT COALESCE(SUM(clicks),0) clicks, COALESCE(SUM(impressions),0) impressions, "
                         "ROUND(AVG(NULLIF(position,0)),2) position, COUNT(*) rows FROM search_console").fetchone()
        return dict(r)
    finally:
        conn.close()


def start(days: int = 30, note: str = "") -> dict:
    gid = uuid.uuid4().hex[:12]
    start_d = _today()
    end_d = (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%d")
    baseline = {"captured_at": _now(), "search_console_totals": _totals(),
                "opportunities": _count("opportunities"), "tasks": _count("seo_tasks"),
                "experiments": _count("experiments")}
    conn = db.connect()
    try:
        conn.execute("INSERT INTO growth_runs(id,start_date,end_date,baseline,status,note,created_at,updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?)",
                     (gid, start_d, end_d, json.dumps(baseline, ensure_ascii=False), "active", note, _now(), _now()))
        conn.commit()
    finally:
        conn.close()
    audit.log("system", "growth_validation_started", "growth_run", gid, "user", f"{start_d} → {end_d}")
    return get(gid)


def extend(gid: str, days: int = 30) -> dict:
    g = get(gid)
    if not g:
        raise ValueError("Doğrulama dönemi bulunamadı.")
    new_end = (datetime.fromisoformat(g["end_date"]) + timedelta(days=days)).strftime("%Y-%m-%d")
    conn = db.connect()
    try:
        conn.execute("UPDATE growth_runs SET end_date=?, status='extended', updated_at=? WHERE id=?",
                     (new_end, _now(), gid))
        conn.commit()
    finally:
        conn.close()
    audit.log("user_decision", "growth_validation_extended", "growth_run", gid, "user", f"→ {new_end}")
    return get(gid)


def get(gid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM growth_runs WHERE id=?", (gid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        try:
            d["baseline"] = json.loads(d["baseline"] or "{}")
        except (json.JSONDecodeError, TypeError):
            d["baseline"] = {}
        return d
    finally:
        conn.close()


def active() -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT id FROM growth_runs WHERE status IN ('active','extended') ORDER BY created_at DESC LIMIT 1").fetchone()
        return get(r[0]) if r else None
    finally:
        conn.close()


def _count(table: str, where: str = "", params: tuple = ()) -> int:
    conn = db.connect()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}{(' WHERE ' + where) if where else ''}", params).fetchone()[0]
    finally:
        conn.close()


def dashboard() -> dict:
    """Growth Validation panosu — yalnizca gercek veri. Olculemeyen 'unknown'."""
    opportunity_outcomes.sync()  # outcome kayitlarini tazele
    run = active()
    totals = _totals()
    base_totals = (run["baseline"]["search_console_totals"] if run else None)

    # Ecosystem aktivite
    activity = {
        "opportunities_discovered": _count("opportunities"),
        "opportunities_accepted": _count("opportunities", "status IN ('task_created','brief_created')"),
        "opportunities_rejected": _count("opportunities", "status='dismissed'"),
        "tasks_created": _count("seo_tasks"),
        "tasks_completed": _count("seo_tasks", "status='completed'"),
        "experiments": _count("experiments"),
        "active_workflows": _count("workflows", "state NOT IN ('completed','cancelled') AND paused=0"),
        "automation_executions": _count("rule_runs", "status='executed'"),
    }

    # SEO sonuclari — URL-seviye veri yoksa acikca belirt
    url_rows = _count("search_console", "page IS NOT NULL AND page!=''")
    seo = {
        "baseline_clicks": base_totals["clicks"] if base_totals else "unknown",
        "latest_clicks": totals["clicks"],
        "baseline_impressions": base_totals["impressions"] if base_totals else "unknown",
        "latest_impressions": totals["impressions"],
        "urls_measured": url_rows if url_rows else "unknown",
        "url_level_data": bool(url_rows),
        "note": None if url_rows else "URL-seviye Search Console verisi yok (page sütunu boş); URL bazlı sonuç atfı sınırlı.",
    }
    if base_totals:
        seo["clicks_change"] = totals["clicks"] - base_totals["clicks"]
        seo["impressions_change"] = totals["impressions"] - base_totals["impressions"]

    calib = opportunity_outcomes.calibration()
    aiq = ai_quality.summary()
    exps = experiment_lab.summary()

    data_quality = {
        "search_console_rows": totals["rows"],
        "url_level_rows": url_rows,
        "snapshot_periods": _count("performance_snapshots"),
        "matching_confidence": "high" if url_rows else "low",
        "unreliable_attribution": not bool(url_rows),
    }

    return {
        "validation_run": {k: run[k] for k in ("id", "start_date", "end_date", "status")} if run else None,
        "ecosystem_activity": activity,
        "seo_outcomes": seo,
        "opportunity_quality": {
            "sample_size": calib["sample_size"], "measured": calib["measured_outcomes"],
            "data_confidence": calib["data_confidence"], "score_distribution": calib["score_distribution"],
            "acceptance_rate": calib["acceptance"]["acceptance_rate"],
        },
        "ai_quality": aiq["overall"],
        "experiments": exps,
        "data_quality": data_quality,
        "generated_at": _now(),
        "honesty": "Boş metrikler 'unknown' olarak gösterilir, 0 değil. SEO büyümesi kanıtsız iddia edilmez.",
    }


def weekly_report(gid: str | None = None) -> dict:
    """Hafta bazli rapor iskeleti — gercek aktiviteye gore doldurulur."""
    run = get(gid) if gid else active()
    if not run:
        return {"error": "Aktif doğrulama dönemi yok. Önce başlatın."}
    start = datetime.fromisoformat(run["start_date"])
    week = min(max((datetime.now(timezone.utc).replace(tzinfo=None) - start).days // 7 + 1, 1), 5)
    dash = dashboard()
    sections = {
        1: {"title": "Hafta 1 — Taban ve veri kalitesi",
            "data_sources_verified": dash["data_quality"],
            "baseline": run["baseline"], "limitations": dash["seo_outcomes"].get("note"),
            "initial_opportunities": dash["ecosystem_activity"]["opportunities_discovered"]},
        2: {"title": "Hafta 2 — Uygulama",
            "opportunities_accepted": dash["ecosystem_activity"]["opportunities_accepted"],
            "tasks_completed": dash["ecosystem_activity"]["tasks_completed"],
            "experiments": dash["experiments"]["by_status"]},
        3: {"title": "Hafta 3 — Erken gözlemler",
            "experiments_measuring": dash["experiments"]["by_status"].get("measuring", 0),
            "note": "Erken sinyaller; kesin sonuç çıkarılmaz."},
        4: {"title": "Hafta 4 — Değerlendirme",
            "experiments_completed": dash["experiments"]["by_status"].get("completed", 0),
            "inconclusive": dash["experiments"]["inconclusive"],
            "opportunity_accuracy": dash["opportunity_quality"], "ai_quality": dash["ai_quality"]},
    }
    return {"run": {k: run[k] for k in ("id", "start_date", "end_date", "status")},
            "current_week": week, "week_focus": sections.get(min(week, 4)),
            "all_sections": sections,
            "note": "Her SEO değişikliği 30 günde güvenilir sonuç vermeyebilir; dönem uzatılabilir."}
