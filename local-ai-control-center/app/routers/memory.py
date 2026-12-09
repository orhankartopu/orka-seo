"""Hafiza endpoint'leri: kalici hafiza listele, ekle/guncelle, sil."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..engine.core import engine
from ..schemas import MemoryItem

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("")
async def list_memory() -> list[dict]:
    return engine.memory.persistent()


@router.post("")
async def set_memory(item: MemoryItem) -> dict:
    return engine.memory.remember(item.key, item.value)


@router.delete("/{key}")
async def delete_memory(key: str) -> dict:
    if not engine.memory.forget(key):
        raise HTTPException(status_code=404, detail="Kayit bulunamadi.")
    return {"ok": True, "key": key}
