"""Cross-Project Automation: kosullu is akislari.

Kurallar ONERI uretir (backlog gorev / idea icerik); kullanici onayi olmadan YAYINLAMAZ.
Calistirma kullanici tarafindan tetiklenir (otomatik degil). Her calisma kaydedilir.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from .. import db
from .. import repositories as repo
from . import audit, autonomy
from . import content as content_mod
from . import execution as execution_mod
from . import strategy as strategy_mod
from . import technical as technical_mod

DEFAULT_RULES = [
    {"name": "SEO analizi → öncelikli görevler", "trigger": "seo_analysis", "action": "create_task"},
    {"name": "İçerik fırsatı → brief taslağı", "trigger": "content_opportunity", "action": "create_brief"},
    {"name": "Teknik sorun → Execution görevi", "trigger": "technical_issue", "action": "create_task"},
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def seed() -> None:
    conn = db.connect()
    try:
        existing = conn.execute("SELECT COUNT(*) FROM automation_rules").fetchone()[0]
        if existing == 0:
            for r in DEFAULT_RULES:
                conn.execute("INSERT INTO automation_rules(id,name,trigger,action,enabled,created_at) VALUES (?,?,?,?,?,?)",
                             (uuid.uuid4().hex[:12], r["name"], r["trigger"], r["action"], 1, _now()))
            conn.commit()
    finally:
        conn.close()


def list_rules() -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM automation_rules ORDER BY created_at").fetchall()]
    finally:
        conn.close()


def toggle(rule_id: str, enabled: bool) -> None:
    conn = db.connect()
    try:
        conn.execute("UPDATE automation_rules SET enabled=? WHERE id=?", (1 if enabled else 0, rule_id))
        conn.commit()
    finally:
        conn.close()


def runs(limit: int = 30) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM automation_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
    finally:
        conn.close()


def _log(rule: dict, created: int, detail: str) -> None:
    conn = db.connect()
    try:
        conn.execute("INSERT INTO automation_runs(rule_id,rule_name,trigger,created,detail,created_at) VALUES (?,?,?,?,?,?)",
                     (rule["id"], rule["name"], rule["trigger"], created, detail, _now()))
        conn.commit()
    finally:
        conn.close()


def run_rule(rule: dict) -> dict:
    trig = rule["trigger"]
    created = 0
    detail = ""
    if autonomy.kill_switch_engaged():
        detail = "Acil durdurma (kill-switch) aktif; kural çalıştırılmadı."
        audit.log("system", "automation_blocked_killswitch", "automation_rule", rule["id"], "system", detail)
    elif trig == "seo_analysis":
        strategy_mod.build()
        res = execution_mod.from_strategy()
        created = res["created"]
        detail = f"{created} öncelikli görev backlog'a eklendi (öneri)."
    elif trig == "content_opportunity":
        gaps = content_mod.missing_topics(limit=5)
        for g in gaps:
            if not any(d["title"].startswith(g["query"]) for d in repo.content_docs.list()):
                repo.content_docs.create(f"{g['query']} — içerik brief'i", keyword=g["query"], status="idea")
                created += 1
        detail = f"{created} içerik taslağı (idea) oluşturuldu."
    elif trig == "technical_issue":
        issues = [i for i in technical_mod.build_issues() if i["severity"] == "error"]
        for i in issues[:10]:
            title = f"Teknik düzeltme: {i['issue']} — {i['url']}"
            if not repo.seo_tasks.exists_from_source(title):
                t = repo.seo_tasks.create({"title": title, "category": "Technical", "source": "automation",
                                           "url": i["url"], "impact": 3, "effort": 2, "priority": 4, "status": "backlog"})
                repo.seo_tasks.add_evidence(t["id"], "issue", i.get("fix", ""))
                created += 1
        detail = f"{created} teknik görev backlog'a eklendi (öneri)."
    else:
        detail = "Bilinmeyen tetikleyici."
    _log(rule, created, detail)
    audit.log("execution", "automation_run", "automation_rule", rule["id"], "system", f"{trig}: {created}")
    return {"rule": rule["name"], "created": created, "detail": detail}


def run_enabled() -> list[dict]:
    return [run_rule(r) for r in list_rules() if r["enabled"]]
