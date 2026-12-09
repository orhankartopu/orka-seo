"""RAG endpoint'leri: dokuman yukleme/listeleme/silme, arama, kaynakli cevap."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import rag
from ..ollama_client import OllamaError

router = APIRouter(prefix="/rag", tags=["rag"])

ALLOWED = {"txt", "md", "markdown", "csv", "json", "pdf"}


class TextDoc(BaseModel):
    name: str = Field(..., min_length=1)
    kind: str = "md"
    text: str = Field(..., min_length=1)
    category: str | None = None
    tags: str | None = None


class Query(BaseModel):
    query: str = Field(..., min_length=1)
    k: int = Field(5, ge=1, le=15)


@router.get("/documents")
async def documents() -> list[dict]:
    return rag.list_documents()


@router.post("/documents/text")
async def add_text(doc: TextDoc) -> dict:
    try:
        return await rag.ingest_sync(doc.name, doc.kind, doc.text, doc.category, doc.tags, "text")
    except OllamaError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/documents/upload")
async def upload(file: UploadFile = File(...), category: str = Form(None),
                 tags: str = Form(None)) -> dict:
    kind = (file.filename or "").rsplit(".", 1)[-1].lower()
    if kind not in ALLOWED:
        raise HTTPException(400, f"Desteklenmeyen tür: .{kind} (izinli: {', '.join(sorted(ALLOWED))})")
    raw = await file.read()
    if len(raw) > 8_000_000:
        raise HTTPException(400, "Dosya çok büyük (>8 MB).")
    try:
        text = rag.extract_text(kind, raw)
        if not text.strip():
            raise HTTPException(400, "Dosyadan metin çıkarılamadı.")
        return await rag.ingest_sync(file.filename, kind, text, category, tags, "upload")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except OllamaError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.delete("/documents/{did}")
async def delete(did: str) -> dict:
    if not rag.delete_document(did):
        raise HTTPException(404, "Doküman bulunamadı.")
    return {"ok": True, "id": did}


@router.post("/search")
async def search(q: Query) -> list[dict]:
    try:
        return await rag.search(q.query, q.k)
    except OllamaError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/ask")
async def ask(q: Query) -> dict:
    try:
        return await rag.ask(q.query, q.k)
    except OllamaError as exc:
        raise HTTPException(503, str(exc)) from exc
