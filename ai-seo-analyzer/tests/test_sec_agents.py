"""SEO ajan/otomasyon guvenligi: kill-switch, sinirlar, veri sinirlama, yetki yukseltme.

Model taklit edilir; Ollama ve ag cagrisi yapilmaz.
"""

import ast
import asyncio
import time
from pathlib import Path

import httpx
import pytest

from app import db, ollama_client
from app.modules import agents, audit, automation, autonomy, net_security as netsec, orchestration
from app.modules import scheduler as sch

APP = Path(__file__).resolve().parent.parent / "app"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    agents.seed()
    orchestration._tasks.clear()
    yield
    orchestration._tasks.clear()


@pytest.fixture
def model(monkeypatch):
    calls = []

    async def fake(prompt, system=None):
        calls.append(prompt)
        return {"text": "tamam token=abcdef123456", "duration_ms": 1, "tokens": 1, "model": "fake"}

    monkeypatch.setattr(agents, "chat_meta", fake)
    monkeypatch.setattr(orchestration, "chat_meta", fake)
    return calls


def test_agent_output_masked_audited_and_data_delimited(model):
    res = asyncio.run(agents.run_agent("seo_auditor", "denetle"))
    assert "abcdef123456" not in res["output"]
    assert "<<<VERI kaynak=seo>>>" in model[0]
    assert any(r["action"] == "agent_run" for r in audit.recent(ref_type="agent"))


def test_kill_switch_blocks_agents_automation_and_manual_jobs(model, monkeypatch):
    ran = []
    _job("t_sec_kill", lambda: ran.append(1), monkeypatch)
    autonomy.emergency_stop()
    with pytest.raises(ollama_client.OllamaError):
        asyncio.run(agents.run_agent("seo_auditor", "denetle"))

    async def start():
        return orchestration.start_workflow("hedef")

    assert asyncio.run(start())["status"] == "rejected"
    rule = automation.list_rules() or (automation.seed() or automation.list_rules())
    assert automation.run_rule(rule[0])["created"] == 0
    assert sch.run_job("t_sec_kill", force=True)["reason"] == "kill_switch"
    assert sch.tick()["halted"] == "kill_switch"
    assert not model and not ran
    autonomy.resume()
    assert not autonomy.kill_switch_engaged()


def test_kill_switch_fails_closed(monkeypatch):
    def broken():
        raise RuntimeError("db")

    monkeypatch.setattr(autonomy, "get_state", broken)
    assert autonomy.kill_switch_engaged() and sch._kill_switch_engaged()


def test_orchestration_concurrency_and_duration_limit(monkeypatch):
    async def slow(prompt, system=None):
        await asyncio.sleep(5)

    monkeypatch.setattr(orchestration, "chat_meta", slow)
    monkeypatch.setattr(orchestration, "MAX_DURATION_S", 0.2)

    async def scenario():
        started = [orchestration.start_workflow("hedef") for _ in range(orchestration.MAX_ACTIVE + 1)]
        await asyncio.gather(*orchestration._tasks.values())
        return started

    started = asyncio.run(scenario())
    assert started[-1]["status"] == "rejected"
    assert orchestration.get_workflow(started[0]["workflow_id"])["status"] == "timeout"


def _job(name, handler, monkeypatch):
    monkeypatch.setitem(sch.JOB_HANDLERS, name, handler)
    conn = db.connect()
    conn.execute("INSERT INTO oracle_jobs(id,job_type,interval_seconds,enabled,timeout_seconds,retry_limit,"
                 "next_run_at,created_at,updated_at) VALUES (?,?,?,1,1,99,?,?,?)",
                 (name, name, 3600, "2000-01-01", "2000-01-01", "2000-01-01"))
    conn.commit()
    conn.close()


def test_scheduler_retry_capped_and_timeout_not_retried(monkeypatch):
    calls = {"fail": 0, "slow": 0}

    def failing():
        calls["fail"] += 1
        raise RuntimeError("password=hunter2hunter")

    def slow():
        calls["slow"] += 1
        time.sleep(1.5)

    _job("t_sec_fail", failing, monkeypatch)
    _job("t_sec_slow", slow, monkeypatch)
    res = sch.run_job("t_sec_fail")
    assert calls["fail"] == sch.MAX_RETRY_LIMIT + 1 and "hunter2" not in res["error"]
    assert sch.run_job("t_sec_slow")["status"] == "timeout" and calls["slow"] == 1


def test_model_system_prompt_carries_untrusted_rule(monkeypatch):
    seen = {}

    async def post(self, url, json=None):
        seen.update(json)
        return httpx.Response(200, json={"message": {"content": "ok"}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    asyncio.run(ollama_client.chat_meta("soru", system="rol"))
    assert "GÜVENLİK KURALI" in seen["messages"][0]["content"]


def _calls():
    for path in APP.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                yield path, node


def test_only_http_layer_can_change_permissions():
    """Ajan/otomasyon modulleri kendi yetkisini yukseltemez: bu cagrilar yalniz main.py'de."""
    forbidden = {"update_settings", "set_permission", "resume"}
    found = [(p.name, n.func.attr) for p, n in _calls()
             if p.name not in ("main.py", "autonomy.py") and isinstance(n.func, ast.Attribute)
             and n.func.attr in forbidden and getattr(n.func.value, "id", "").startswith("autonomy")]
    assert not found


def test_lan_device_cannot_raise_autonomy():
    assert netsec.mac_only("PUT", "/oracle/autonomy/settings", "d")
    assert netsec.mac_only("PUT", "/oracle/autonomy/permissions/code_generation", "d")
    assert netsec.mac_only("POST", "/oracle/autonomy/resume", "d")


def test_no_shell_execution_in_app():
    for path, node in _calls():
        assert not any(k.arg == "shell" for k in node.keywords), path
        assert getattr(node.func, "attr", "") not in ("system", "popen", "create_subprocess_shell"), path
