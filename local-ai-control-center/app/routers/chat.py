"""Sohbet endpoint'i. Konusma id'si verilirse gecmis ve hafiza baglama katilir."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import repositories as repo
from ..engine.core import engine
from ..ollama_client import OllamaError
from ..schemas import ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    model = engine.models.get_active()
    system = req.system or engine.prompts.get("chat_system")

    if req.conversation_id and not repo.conversations.get(req.conversation_id):
        raise HTTPException(status_code=404, detail="Konusma bulunamadi.")

    messages = engine.memory.build_messages(req.conversation_id, req.message, system=system)
    try:
        res = await engine.client.chat_messages(messages, model=model)
    except OllamaError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if req.conversation_id:
        repo.messages.add(req.conversation_id, "user", req.message)
        repo.messages.add(req.conversation_id, "assistant", res.content)
    repo.history.add("chat", ref_id=req.conversation_id, model=model,
                     duration_ms=res.duration_ms, tokens_prompt=res.tokens_prompt,
                     tokens_completion=res.tokens_completion)

    return ChatResponse(
        reply=res.content, model=model, conversation_id=req.conversation_id,
        duration_ms=res.duration_ms, tokens_prompt=res.tokens_prompt,
        tokens_completion=res.tokens_completion,
    )
