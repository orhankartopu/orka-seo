"""API istek/yanit modelleri (pydantic)."""

from __future__ import annotations

from pydantic import BaseModel, Field


# --- Sohbet ---
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    conversation_id: str | None = None
    system: str | None = None


class ChatResponse(BaseModel):
    reply: str
    model: str
    conversation_id: str | None = None
    duration_ms: float | None = None
    tokens_prompt: int | None = None
    tokens_completion: int | None = None


class HealthResponse(BaseModel):
    status: str
    ollama: str
    model: str
    model_available: bool


# --- Konusma ---
class ConversationCreate(BaseModel):
    title: str = Field("Yeni konusma", min_length=1)


class ConversationRename(BaseModel):
    title: str = Field(..., min_length=1)


# --- Hafiza ---
class MemoryItem(BaseModel):
    key: str = Field(..., min_length=1)
    value: str


# --- Ajan / Gorev ---
class AgentRequest(BaseModel):
    task: str = Field(..., min_length=1)
    conversation_id: str | None = None


class AgentStep(BaseModel):
    stage: str
    detail: str


class AgentResponse(BaseModel):
    task: str
    tool_used: str | None
    result: str
    steps: list[AgentStep]


# --- Araclar ---
class ToolRunRequest(BaseModel):
    input: str = ""


# --- Model ---
class ModelSelect(BaseModel):
    model: str = Field(..., min_length=1)
