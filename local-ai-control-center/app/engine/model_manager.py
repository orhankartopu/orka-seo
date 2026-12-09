"""Model Manager: Ollama modellerini listeler, aktif modeli yonetir, bilgi verir.

7B-8B modellere gecis: aktif model degistirilerek desteklenir (set_active).
"""

from __future__ import annotations

from ..config import settings
from ..ollama_client import OllamaClient


class ModelManager:
    def __init__(self, client: OllamaClient | None = None) -> None:
        self.client = client or OllamaClient()
        self._active = settings.DEFAULT_MODEL

    def get_active(self) -> str:
        return self._active

    async def set_active(self, model: str) -> str:
        if not await self.client.model_available(model):
            raise ValueError(f"Model yerelde yok: {model}. Once 'ollama pull {model}' gerekir.")
        self._active = model
        return self._active

    async def list_models(self) -> list[dict]:
        models = await self.client.list_models()
        out = []
        for m in models:
            details = m.get("details", {})
            out.append({
                "name": m.get("name"),
                "size_mb": round(m.get("size", 0) / 1e6, 1),
                "parameter_size": details.get("parameter_size"),
                "quantization": details.get("quantization_level"),
                "active": m.get("name") == self._active,
            })
        return out

    async def model_info(self, model: str | None = None) -> dict:
        return await self.client.show_model(model or self._active)
