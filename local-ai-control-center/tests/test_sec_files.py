"""Workspace dosya araclari ve RAG yukleme guvenligi (yalniz tmp verisi)."""

import os
import stat

import pytest
from fastapi.testclient import TestClient

from app import db, rag
from app.config import settings
from app.main import app
from app.ollama_client import OllamaError
from app.routers import rag as rag_router
from app.tools import data, files


@pytest.fixture
def ws(tmp_path, monkeypatch):
    root = tmp_path / "ws"
    root.mkdir()
    (tmp_path / "secret.txt").write_text("gizli")
    monkeypatch.setattr(settings, "WORKSPACE", root)
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "lacc.db")
    db.init_db()
    return root


@pytest.mark.parametrize("path", ["../secret.txt", "a/../../secret.txt", "/etc/hosts", "link.txt", "dir/secret.txt"])
def test_escape_rejected(ws, path):
    (ws / "link.txt").symlink_to(ws.parent / "secret.txt")
    (ws / "dir").symlink_to(ws.parent)
    for fn in (files._read_file, files._read_json, files._read_csv, data._csv_analyze):
        with pytest.raises(ValueError, match="workspace"):
            fn(path)


def test_url_encoded_traversal_stays_literal(ws):
    with pytest.raises(ValueError, match="Dosya yok"):
        files._read_file("%2e%2e%2fsecret.txt")


def test_create_outside_and_through_symlink_rejected(ws):
    (ws / "dangling").symlink_to(ws.parent / "new.txt")
    for path in ("../new.txt", str(ws.parent / "new.txt"), "dangling"):
        with pytest.raises(ValueError):
            files._create_file('{"path": "%s", "content": "x"}' % path)
    assert not (ws.parent / "new.txt").exists()


def test_create_is_private_bounded_and_no_overwrite(ws, monkeypatch):
    files._create_file('{"path": "n.txt", "content": "abc"}')
    assert stat.S_IMODE((ws / "n.txt").stat().st_mode) == 0o600
    with pytest.raises(ValueError):
        files._create_file('{"path": "n.txt", "content": "z"}')
    monkeypatch.setattr(files, "MAX_WRITE_CHARS", 2)
    with pytest.raises(ValueError):
        files._create_file('{"path": "m.txt", "content": "abc"}')


def test_read_limits_and_binary(ws, monkeypatch):
    (ws / "bin.txt").write_bytes(b"a\x00b")
    with pytest.raises(ValueError, match="Ikili"):
        files._read_file("bin.txt")
    (ws / "big.csv").write_text("a,b\n" + "1,2\n" * 100)
    monkeypatch.setattr(data, "MAX_ROWS", 10)
    with pytest.raises(ValueError, match="satir"):
        data._csv_analyze("big.csv")
    monkeypatch.setattr(files, "MAX_FILE_BYTES", 10)
    with pytest.raises(ValueError, match="buyuk"):
        files._read_file("big.csv")


def test_db_is_owner_only(ws):
    old = os.umask(0o022)
    try:
        path = ws.parent / "p.db"
        db.init_db(path)
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    finally:
        os.umask(old)


def test_upload_content_and_type_checks(ws, monkeypatch):
    client = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))
    seen = []

    async def fake(name, *a, **k):
        seen.append(name)
        return {"name": name}

    monkeypatch.setattr(rag, "ingest_sync", fake)
    monkeypatch.setattr(rag_router, "MAX_UPLOAD_BYTES", 1000)

    def up(name, body):
        return client.post("/rag/documents/upload", files={"file": (name, body)}).status_code

    assert up("a.exe", b"x") == 400
    assert up("txt", b"x") == 400  # uzantisiz
    assert up("a.pdf", b"duz metin") == 400
    assert up("a.txt", b"MZ\x00\x01") == 400
    assert up("a.txt", b"x" * 1001) == 400
    assert not seen
    assert up("../../etc/a.txt", b"merhaba") == 200
    assert seen == ["a.txt"]
    bad = {"name": "n", "kind": "exe", "text": "t"}
    assert client.post("/rag/documents/text", json=bad).status_code == 422


def test_failed_reingest_keeps_old_document(ws, monkeypatch):
    import asyncio

    async def ok(*a, **k):
        return [0.1, 0.2]

    async def down(*a, **k):
        raise OllamaError("kapali")

    monkeypatch.setattr(rag._client, "embed", ok)
    first = asyncio.run(rag.ingest_sync("d.md", "md", "bir", source="upload"))
    monkeypatch.setattr(rag._client, "embed", down)
    with pytest.raises(OllamaError):
        asyncio.run(rag.ingest_sync("d.md", "md", "iki", source="upload"))
    assert [d["id"] for d in rag.list_documents()] == [first["id"]]
