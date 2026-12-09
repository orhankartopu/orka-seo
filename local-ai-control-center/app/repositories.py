"""Repository katmani. SQLite uzerinde calisir; arayuz PostgreSQL'e gecisi kolaylastirir.

Her repository bir baglanti fabrikasi (connect) alir ve islem basina baglanti acar.
Veriler disari JSON'a uygun dict olarak doner.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from . import db


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


class ConversationRepository:
    def create(self, title: str) -> dict:
        cid = _new_id()
        ts = _now()
        conn = db.connect()
        try:
            conn.execute(
                "INSERT INTO conversations(id, title, created_at, updated_at) VALUES (?,?,?,?)",
                (cid, title, ts, ts),
            )
            conn.commit()
        finally:
            conn.close()
        return {"id": cid, "title": title, "created_at": ts, "updated_at": ts}

    def list(self) -> list[dict]:
        conn = db.connect()
        try:
            rows = conn.execute(
                "SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id=c.id) AS message_count "
                "FROM conversations c ORDER BY updated_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get(self, cid: str) -> dict | None:
        conn = db.connect()
        try:
            row = conn.execute("SELECT * FROM conversations WHERE id=?", (cid,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def rename(self, cid: str, title: str) -> bool:
        conn = db.connect()
        try:
            cur = conn.execute(
                "UPDATE conversations SET title=?, updated_at=? WHERE id=?", (title, _now(), cid)
            )
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def delete(self, cid: str) -> bool:
        conn = db.connect()
        try:
            cur = conn.execute("DELETE FROM conversations WHERE id=?", (cid,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def touch(self, cid: str) -> None:
        conn = db.connect()
        try:
            conn.execute("UPDATE conversations SET updated_at=? WHERE id=?", (_now(), cid))
            conn.commit()
        finally:
            conn.close()


class MessageRepository:
    def add(self, conversation_id: str, role: str, content: str) -> dict:
        ts = _now()
        conn = db.connect()
        try:
            cur = conn.execute(
                "INSERT INTO messages(conversation_id, role, content, created_at) VALUES (?,?,?,?)",
                (conversation_id, role, content, ts),
            )
            conn.execute("UPDATE conversations SET updated_at=? WHERE id=?", (ts, conversation_id))
            conn.commit()
            mid = cur.lastrowid
        finally:
            conn.close()
        return {"id": mid, "conversation_id": conversation_id, "role": role,
                "content": content, "created_at": ts}

    def list(self, conversation_id: str, limit: int | None = None) -> list[dict]:
        conn = db.connect()
        try:
            q = "SELECT * FROM messages WHERE conversation_id=? ORDER BY id ASC"
            params: tuple = (conversation_id,)
            if limit:
                q = ("SELECT * FROM (SELECT * FROM messages WHERE conversation_id=? "
                     "ORDER BY id DESC LIMIT ?) ORDER BY id ASC")
                params = (conversation_id, limit)
            rows = conn.execute(q, params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


class MemoryRepository:
    def set(self, key: str, value: str, scope: str = "persistent",
            conversation_id: str | None = None) -> dict:
        ts = _now()
        conn = db.connect()
        try:
            conn.execute(
                "INSERT INTO memory(scope, key, value, conversation_id, created_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(scope, key, conversation_id) DO UPDATE SET value=excluded.value",
                (scope, key, value, conversation_id, ts),
            )
            conn.commit()
        finally:
            conn.close()
        return {"scope": scope, "key": key, "value": value, "conversation_id": conversation_id}

    def list(self, scope: str | None = None, conversation_id: str | None = None) -> list[dict]:
        conn = db.connect()
        try:
            clauses, params = [], []
            if scope:
                clauses.append("scope=?"); params.append(scope)
            if conversation_id is not None:
                clauses.append("conversation_id=?"); params.append(conversation_id)
            where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
            rows = conn.execute("SELECT * FROM memory" + where + " ORDER BY key", params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def delete(self, key: str, scope: str = "persistent",
               conversation_id: str | None = None) -> bool:
        conn = db.connect()
        try:
            cur = conn.execute(
                "DELETE FROM memory WHERE scope=? AND key=? AND (conversation_id IS ?)",
                (scope, key, conversation_id),
            )
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


class TaskRepository:
    def create(self, description: str) -> dict:
        tid = _new_id()
        ts = _now()
        conn = db.connect()
        try:
            conn.execute(
                "INSERT INTO tasks(id, description, status, created_at, updated_at) VALUES (?,?,?,?,?)",
                (tid, description, "running", ts, ts),
            )
            conn.commit()
        finally:
            conn.close()
        return {"id": tid, "description": description, "status": "running",
                "created_at": ts, "updated_at": ts}

    def finish(self, tid: str, status: str, tool_used: str | None = None,
               result: str | None = None, error: str | None = None) -> None:
        conn = db.connect()
        try:
            conn.execute(
                "UPDATE tasks SET status=?, tool_used=?, result=?, error=?, updated_at=? WHERE id=?",
                (status, tool_used, result, error, _now(), tid),
            )
            conn.commit()
        finally:
            conn.close()

    def list(self, status: str | None = None) -> list[dict]:
        conn = db.connect()
        try:
            if status:
                rows = conn.execute(
                    "SELECT * FROM tasks WHERE status=? ORDER BY created_at DESC", (status,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get(self, tid: str) -> dict | None:
        conn = db.connect()
        try:
            row = conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


class HistoryRepository:
    def add(self, kind: str, ref_id: str | None = None, model: str | None = None,
            duration_ms: float | None = None, tokens_prompt: int | None = None,
            tokens_completion: int | None = None, detail: str | None = None) -> None:
        conn = db.connect()
        try:
            conn.execute(
                "INSERT INTO exec_history(kind, ref_id, model, duration_ms, tokens_prompt, "
                "tokens_completion, detail, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (kind, ref_id, model, duration_ms, tokens_prompt, tokens_completion, detail, _now()),
            )
            conn.commit()
        finally:
            conn.close()

    def list(self, limit: int = 100) -> list[dict]:
        conn = db.connect()
        try:
            rows = conn.execute(
                "SELECT * FROM exec_history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


# Tekil ornekler (uygulama genelinde paylasilir).
conversations = ConversationRepository()
messages = MessageRepository()
memory = MemoryRepository()
tasks = TaskRepository()
history = HistoryRepository()
