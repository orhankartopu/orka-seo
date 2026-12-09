"""Calistirma gecmisi endpoint'i."""

from __future__ import annotations

from fastapi import APIRouter

from ..engine.core import engine

router = APIRouter(prefix="/history", tags=["history"])


@router.get("")
async def list_history(limit: int = 100) -> list[dict]:
    return engine.agent.history.list(limit)
