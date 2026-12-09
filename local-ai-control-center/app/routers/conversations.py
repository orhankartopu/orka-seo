"""Konusma yonetimi: olustur, listele, getir, yeniden adlandir, sil, mesajlar."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import repositories as repo
from ..schemas import ConversationCreate, ConversationRename

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("")
async def list_conversations() -> list[dict]:
    return repo.conversations.list()


@router.post("")
async def create_conversation(req: ConversationCreate) -> dict:
    return repo.conversations.create(req.title)


@router.get("/{cid}")
async def get_conversation(cid: str) -> dict:
    conv = repo.conversations.get(cid)
    if not conv:
        raise HTTPException(status_code=404, detail="Konusma bulunamadi.")
    return conv


@router.patch("/{cid}")
async def rename_conversation(cid: str, req: ConversationRename) -> dict:
    if not repo.conversations.rename(cid, req.title):
        raise HTTPException(status_code=404, detail="Konusma bulunamadi.")
    return {"ok": True, "id": cid, "title": req.title}


@router.delete("/{cid}")
async def delete_conversation(cid: str) -> dict:
    if not repo.conversations.delete(cid):
        raise HTTPException(status_code=404, detail="Konusma bulunamadi.")
    return {"ok": True, "id": cid}


@router.get("/{cid}/messages")
async def list_messages(cid: str) -> list[dict]:
    if not repo.conversations.get(cid):
        raise HTTPException(status_code=404, detail="Konusma bulunamadi.")
    return repo.messages.list(cid)
