"""Gorev endpoint'leri: listele ve getir."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..engine.core import engine

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("")
async def list_tasks(status: str | None = None) -> list[dict]:
    return engine.tasks.list(status)


@router.get("/{tid}")
async def get_task(tid: str) -> dict:
    task = engine.tasks.get(tid)
    if not task:
        raise HTTPException(status_code=404, detail="Gorev bulunamadi.")
    return task
