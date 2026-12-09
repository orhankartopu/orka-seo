"""Task Manager: ajan gorevlerini olusturur, durumlarini tutar, gecmisi saklar."""

from __future__ import annotations

from .. import repositories as repo


class TaskManager:
    def __init__(self) -> None:
        self.tasks = repo.tasks

    def create(self, description: str) -> dict:
        return self.tasks.create(description)

    def complete(self, tid: str, tool_used: str | None, result: str) -> None:
        self.tasks.finish(tid, "completed", tool_used=tool_used, result=result)

    def fail(self, tid: str, error: str) -> None:
        self.tasks.finish(tid, "failed", error=error)

    def list(self, status: str | None = None) -> list[dict]:
        return self.tasks.list(status)

    def get(self, tid: str) -> dict | None:
        return self.tasks.get(tid)
