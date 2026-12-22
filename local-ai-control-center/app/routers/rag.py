"""RAG endpoint'leri: dokuman yukleme/listeleme/silme, arama, kaynakli cevap."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import rag
from ..ollama_client import OllamaError

router = APIRouter(prefix="/rag", tags=["rag"])

ALLOWED = {"txt", "md", "markdown", "csv", "json", "pdf"}
MAX_UPLOAD_BYTES = 8_000_000


def _safe_name(filename: str) -> str:
    """Yalniz dosya adi (yol bilesenleri ve kontrol karakterleri atilir)."""
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(c for c in name if c.isprintable()).strip()[:200]


class TextDoc(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    kind: str = Field("md", pattern="^(txt|md|markdown|csv|json|pdf)$")
    text: str = Field(..., min_length=1, max_length=rag.MAX_TEXT_CHARS)
    category: str | None = Field(None, max_length=100)
    tags: str | None = Field(None, max_length=500)


class Query(BaseModel):
    query: str = Field(..., min_length=1, max_length=4000)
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
    name = _safe_name(file.filename)
    kind = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if kind not in ALLOWED:
        raise HTTPException(400, f"Desteklenmeyen tür: .{kind} (izinli: {', '.join(sorted(ALLOWED))})")
    if len(category or "") > 100 or len(tags or "") > 500:
        raise HTTPException(400, "Kategori/etiket çok uzun.")
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "Dosya çok büyük (>8 MB).")
    try:
        text = rag.extract_text(kind, raw)
        if not text.strip():
            raise HTTPException(400, "Dosyadan metin çıkarılamadı.")
        return await rag.ingest_sync(name, kind, text, category, tags, "upload")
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
