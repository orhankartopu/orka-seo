"""Duman testleri. Araclar + repository + (istege bagli) canli model."""

import os
import tempfile
from pathlib import Path

import pytest

from app.tools import registry


def test_calculator():
    assert registry.get("calculator").run("12 * (3 + 4)") == "84"


def test_calculator_rejects_code():
    with pytest.raises(Exception):
        registry.get("calculator").run("__import__('os').system('ls')")


def test_text_stats():
    assert "kelime=2" in registry.get("text_stats").run("merhaba dunya")


def test_registry_has_expected_tools():
    names = {t.name for t in registry.all()}
    for n in ("calculator", "current_time", "text_stats", "read_file",
              "create_file", "read_json", "read_csv", "csv_analyze", "web_search"):
        assert n in names


def test_file_tool_sandbox_blocks_escape():
    # workspace disina cikma reddedilmeli
    with pytest.raises(Exception):
        registry.get("read_file").run("../../../etc/hosts")


def test_file_create_and_read(tmp_path, monkeypatch):
    from app import config
    monkeypatch.setattr(config.settings, "WORKSPACE", tmp_path)
    registry.get("create_file").run('{"path": "a/not.txt", "content": "merhaba"}')
    assert "merhaba" in registry.get("read_file").run("a/not.txt")


def test_csv_tools(tmp_path, monkeypatch):
    from app import config
    monkeypatch.setattr(config.settings, "WORKSPACE", tmp_path)
    (tmp_path / "d.csv").write_text("ad,deger\nx,10\ny,30\n", encoding="utf-8")
    out = registry.get("csv_analyze").run("d.csv")
    assert "satir sayisi: 2" in out and "deger" in out


def test_repositories_crud(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "t.db")
    db.init_db()
    from app import repositories as repo
    c = repo.conversations.create("test")
    repo.messages.add(c["id"], "user", "selam")
    assert len(repo.messages.list(c["id"])) == 1
    repo.memory.set("isim", "Orhan")
    assert any(m["key"] == "isim" for m in repo.memory.list(scope="persistent"))
    t = repo.tasks.create("gorev")
    repo.tasks.finish(t["id"], "completed", tool_used="calculator", result="84")
    assert repo.tasks.get(t["id"])["status"] == "completed"


# --- Canli test: RUN_LIVE=1 ---
@pytest.mark.skipif(os.getenv("RUN_LIVE") != "1", reason="canli test icin RUN_LIVE=1")
@pytest.mark.anyio
async def test_live_chat_pipeline():
    # Modelin BILGISINI degil, boru hattini dogrular: bos olmayan yanit + token/sure metasi.
    from app.ollama_client import OllamaClient
    client = OllamaClient()
    res = await client.chat("Merhaba de.", model="qwen2.5:3b")
    assert res.content.strip()
    assert res.tokens_completion > 0
    assert res.duration_ms > 0
