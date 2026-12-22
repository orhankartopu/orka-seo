"""Multi-Agent Orchestration: ana orkestrator alt gorevlere ayirir, uzmanlara SIRALI dagitir,
sonuclari degerlendirip birlestirir.

- Bounded: en fazla MAX_STEPS adim (sonsuz dongu engeli).
- Hata durumunda SINIRLI yeniden deneme (MAX_RETRY).
- Ajanlar sirali calisir (16 GB; ayni anda birden fazla buyuk model yuklenmez).
- Her adim ve calisma kaydedilir.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import datetime, timezone

from .. import db
from ..ollama_client import OllamaError, chat_meta
from . import agents as agents_mod
from . import audit, autonomy
from .redact import redact, untrusted

MAX_STEPS = 3
MAX_RETRY = 1
MAX_ACTIVE = 3          # ayni anda en fazla is akisi
MAX_DURATION_S = 600    # bir is akisinin azami suresi
VALID = {a["key"] for a in agents_mod.SPECIALISTS}
_tasks: dict[str, asyncio.Task] = {}

DECOMPOSE_SYSTEM = (
    "Sen bir SEO orkestratör ajanısın. Verilen hedefi en fazla 3 alt göreve böl ve her birini uygun uzmana ata.\n"
    "Uzmanlar: technical_seo, keyword_research, content_strategist, competitor_analyst, internal_linking, seo_auditor, growth_strategist.\n"
    'SADECE şu JSON dizisini döndür: [{"agent":"<uzman>","task":"<alt görev>"}]. Başka metin yok.'
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_json_array(text: str) -> list | None:
    m = re.search(r"\[.*\]", text, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


async def decompose(goal: str) -> list[dict]:
    try:
        res = await chat_meta(f"Hedef: {goal}", system=DECOMPOSE_SYSTEM)
        arr = _extract_json_array(res["text"])
    except OllamaError:
        arr = None
    steps = []
    if isinstance(arr, list):
        for item in arr[:MAX_STEPS]:
            if not isinstance(item, dict):
                continue
            agent = item.get("agent")
            task = item.get("task")
            if agent in VALID and task:
                steps.append({"agent": agent, "task": task})
    if not steps:  # guvenli fallback: heuristik tek uzman
        key = agents_mod.route(goal)
        steps = [{"agent": key, "task": goal}]
    return steps


def start_workflow(goal: str) -> dict:
    """Workflow'u arka planda baslatir; hemen workflow_id doner (uzun is -> gorev altyapisi)."""
    reason = None
    if autonomy.kill_switch_engaged():
        reason = "Acil durdurma (kill-switch) aktif."
    elif sum(1 for t in _tasks.values() if not t.done()) >= MAX_ACTIVE:
        reason = "Aynı anda çalışan iş akışı sınırı dolu."
    if reason:
        audit.log("system", "orchestration_rejected", "agent_workflow", None, "system", reason)
        return {"workflow_id": None, "status": "rejected", "error": reason}
    wid = uuid.uuid4().hex[:12]
    audit.log("execution", "orchestration_started", "agent_workflow", wid, "user", goal[:200])
    conn = db.connect()
    conn.execute("INSERT INTO agent_workflows(id,goal,status,created_at) VALUES (?,?,?,?)",
                 (wid, redact(goal), "running", _now()))
    conn.commit()
    conn.close()
    _tasks[wid] = asyncio.create_task(_bounded(wid, goal))
    return {"workflow_id": wid, "status": "running"}


async def _bounded(wid: str, goal: str) -> dict:
    try:
        return await asyncio.wait_for(_execute(wid, goal), MAX_DURATION_S)
    except asyncio.TimeoutError:
        conn = db.connect()
        try:
            conn.execute("UPDATE agent_workflows SET status=?, result=? WHERE id=?",
                         ("timeout", "Süre sınırı aşıldı.", wid))
            conn.commit()
        finally:
            conn.close()
        audit.log("system", "orchestration_timeout", "agent_workflow", wid, "system", "")
        return {"workflow_id": wid, "status": "timeout"}


async def _execute(wid: str, goal: str) -> dict:
    plan = await decompose(goal)
    step_records = []
    outputs = []
    for idx, step in enumerate(plan[:MAX_STEPS]):
        if autonomy.kill_switch_engaged():
            audit.log("system", "orchestration_halted_killswitch", "agent_workflow", wid, "system", "")
            break
        attempt, ok, out = 0, False, ""
        while attempt <= MAX_RETRY and not ok:
            attempt += 1
            try:
                r = await agents_mod.run_agent(step["agent"], step["task"])
                out = r["output"]
                ok = True
            except OllamaError as exc:
                out = f"HATA: {exc}"
        status = "done" if ok else "error"
        step_records.append({"step_index": idx, "agent_key": step["agent"], "task": step["task"],
                             "output": out, "status": status, "attempts": attempt})
        outputs.append(f"[{step['agent']}] {out}")

    # Birlestirme (synthesis)
    combined = ""
    halted = autonomy.kill_switch_engaged()
    try:
        if halted:
            raise OllamaError("kill-switch aktif")
        synth = await chat_meta(
            "Alt görev çıktıları:\n" + untrusted("\n\n".join(outputs), "ajan") +
            f"\n\nHedef: {goal}\n\nBu çıktıları çelişkileri belirterek birleştir ve 5 maddelik nihai öneri ver.",
            system="Sen bir SEO orkestratörüsün. Kısa, net, Türkçe birleştirilmiş sonuç ver.")
        combined = redact(synth["text"])
    except OllamaError as exc:
        combined = f"Birleştirme yapılamadı: {exc}"

    conn = db.connect()
    try:
        for s in step_records:
            conn.execute(
                "INSERT INTO agent_workflow_steps(workflow_id,step_index,agent_key,task,output,status,attempts,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (wid, s["step_index"], s["agent_key"], s["task"], s["output"], s["status"], s["attempts"], _now()))
        conn.execute("UPDATE agent_workflows SET status=?, steps=?, result=? WHERE id=?",
                     ("halted" if halted else "done", len(step_records), combined, wid))
        conn.commit()
    finally:
        conn.close()
    try:
        from . import activity, notifications
        activity.log("seo", "workflow_done", f"İş akışı tamamlandı: {goal[:50]}", "done", wid)
        notifications.notify("workflow_done", "İş akışı tamamlandı", goal[:80],
                             category="orchestration", ref_type="workflow", ref_id=wid)
    except Exception:
        pass
    return {"workflow_id": wid, "goal": goal, "steps": step_records, "result": combined}


def list_workflows(limit: int = 20) -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT id,goal,status,steps,created_at FROM agent_workflows ORDER BY created_at DESC LIMIT ?",
            (limit,)).fetchall()]
    finally:
        conn.close()


def get_workflow(wid: str) -> dict | None:
    conn = db.connect()
    try:
        w = conn.execute("SELECT * FROM agent_workflows WHERE id=?", (wid,)).fetchone()
        if not w:
            return None
        d = dict(w)
        d["step_list"] = [dict(s) for s in conn.execute(
            "SELECT step_index,agent_key,task,output,status,attempts FROM agent_workflow_steps "
            "WHERE workflow_id=? ORDER BY step_index", (wid,)).fetchall()]
        return d
    finally:
        conn.close()
