"""SQLite baglanti ve sema. Repository deseni ileride PostgreSQL'e gecisi kolaylastirir.

Tek kullanicili yerel kullanim icin her islem kendi baglantisini acar (basit ve guvenli).
"""

from __future__ import annotations

import os
import sqlite3
import stat
from pathlib import Path

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,
    content         TEXT NOT NULL,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id);

-- Hafiza: scope 'session' (konusmaya bagli) veya 'persistent' (kullanici tanimli kalici).
CREATE TABLE IF NOT EXISTS memory (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    scope           TEXT NOT NULL,
    key             TEXT NOT NULL,
    value           TEXT NOT NULL,
    conversation_id TEXT,
    created_at      TEXT NOT NULL,
    UNIQUE(scope, key, conversation_id)
);

CREATE TABLE IF NOT EXISTS tasks (
    id          TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    status      TEXT NOT NULL,           -- running | completed | failed
    tool_used   TEXT,
    result      TEXT,
    error       TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

-- Calistirma gecmisi / ajan loglari / model zamanlama bilgisi.
CREATE TABLE IF NOT EXISTS exec_history (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    kind              TEXT NOT NULL,     -- chat | agent | tool
    ref_id            TEXT,
    model             TEXT,
    duration_ms       REAL,
    tokens_prompt     INTEGER,
    tokens_completion INTEGER,
    detail            TEXT,
    created_at        TEXT NOT NULL
);

-- RAG: yuklenen dokumanlar ve parcalari (embedding'ler yerel modelden).
CREATE TABLE IF NOT EXISTS documents (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    category    TEXT,
    tags        TEXT,
    kind        TEXT,                    -- txt | md | csv | json | pdf
    source      TEXT,
    chars       INTEGER DEFAULT 0,
    chunks      INTEGER DEFAULT 0,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS doc_chunks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id  TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index  INTEGER,
    section      TEXT,
    text         TEXT NOT NULL,
    embedding    TEXT,                   -- JSON float dizisi
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON doc_chunks(document_id);
"""


_DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"


def _restrict(path: Path) -> None:
    """DB yalniz sahibine acik olsun. Yeni dosya 0600 ile olusur; SQLite WAL/SHM'e ayni modu verir."""
    if str(path) == ":memory:":
        return
    try:
        if path.parent.resolve() == _DEFAULT_DATA_DIR:
            os.chmod(path.parent, 0o700)
        # Yalniz YOKSA ac: var olan DB'ye fd acip kapatmak sureç icindeki SQLite kilitlerini dusurur.
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except OSError:
        pass
    for name in (str(path), f"{path}-wal", f"{path}-shm"):
        try:
            if stat.S_IMODE(os.stat(name).st_mode) & 0o077:
                os.chmod(name, 0o600)
        except OSError:
            pass


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or settings.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    _restrict(Path(path))
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, decl: str) -> None:
    """Additive, idempotent: sütun yoksa ekler. Mevcut veriyi KORUR (yeniden yazmaz)."""
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def init_db(db_path: Path | None = None) -> None:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        # Phase 27: embedding modeli provenansı (farklı modellerin vektörlerini karıştırmamak için).
        _ensure_column(conn, "documents", "embed_model", "TEXT")
        # Dalga 4: içerik hash'i — artımlı ingest (değişmeyen dokümanı yeniden gömme).
        _ensure_column(conn, "documents", "content_hash", "TEXT")
        conn.commit()
    finally:
        conn.close()
