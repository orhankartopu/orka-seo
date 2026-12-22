"""Log guvenligi: maskeleme, satir enjeksiyonu, 0600, dondurme."""

import json
import os
import stat

import pytest

from app import agent_audit, config, db
from app.engine.task_manager import TaskManager
from app.redact import clean, redact


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "t.db")
    db.init_db()


@pytest.mark.parametrize("secret", [
    "password=hunter2hunter", '"refresh_token": "1//0abcdefghijklmnopqrstuv"',
    "Bearer abc.def.ghijklmnop", "ya29.a0AfH6SMBxxxxxxxxxxxx", "X-Device-Token: Zm9vYmFyYmF6cXV4",
    "client_secret=GOCSPX-abcdefghijklmnop", "parola: cokgizli123", "https://user:s3cretpw@host/x",
])
def test_redaction(secret):
    out = redact(secret)
    assert "[GIZLENDI]" in out
    for part in ("hunter2", "abcdefghij", "a0AfH6", "Zm9vYmFy", "cokgizli", "s3cretpw"):
        assert part not in out


def test_redaction_keeps_normal_text():
    text = "ttl=300s tokens=120 sifreleme nasil calisir?"
    assert redact(text) == text


def test_log_injection_single_line():
    agent_audit.record("tool_denied", reason='a\n{"event": "sahte"}\r\x1b[31m')
    lines = agent_audit.log_path().read_text().splitlines()
    assert len(lines) == 1 and "\x1b" not in json.loads(lines[0])["reason"]
    assert "\n" not in clean("a\nb")


def test_log_mode_and_rotation(monkeypatch):
    monkeypatch.setattr(agent_audit, "MAX_BYTES", 200)
    for i in range(30):
        agent_audit.record("tool_run", n=i, pad="x" * 80)
    path = agent_audit.log_path()
    files = sorted(path.parent.glob("agent_audit.log*"))
    assert len(files) == agent_audit.BACKUPS + 1
    assert all(stat.S_IMODE(os.stat(f).st_mode) == 0o600 for f in files)


def test_task_history_is_redacted():
    tasks = TaskManager()
    task = tasks.create("password=hunter2hunter ile gir")
    tasks.fail(task["id"], "token=abcdef123456 reddedildi")
    stored = tasks.get(task["id"])
    assert "hunter2" not in stored["description"] and "abcdef123456" not in stored["error"]
