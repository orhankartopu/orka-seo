"""Yapilandirma. Ortam degiskenleriyle gecersiz kilinabilir; guvenli varsayilanlar yerel calisma icindir."""

import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent


class Settings:
    # Servis yalnizca yerel arabirime baglanir (SECURITY_PLAN: internete acilmaz).
    HOST: str = os.getenv("LACC_HOST", "127.0.0.1")
    PORT: int = int(os.getenv("LACC_PORT", "8000"))

    # Ollama yerel sunucu adresi ve varsayilan model.
    OLLAMA_URL: str = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
    # Dalga 2: qwen2.5:3b -> qwen3:4b Instruct-2507 (non-thinking). LACC_MODEL ile gecilebilir.
    DEFAULT_MODEL: str = os.getenv("LACC_MODEL", "qwen3:4b-instruct-2507-q4_K_M")

    # Model istek zaman asimi (saniye).
    REQUEST_TIMEOUT: float = float(os.getenv("LACC_TIMEOUT", "120"))

    # SQLite veritabani yolu.
    DB_PATH: Path = Path(os.getenv("LACC_DB") or (APP_DIR / "data" / "lacc.db"))

    # Dosya araclarinin erisebilecegi kok klasor (guvenlik siniri).
    WORKSPACE: Path = Path(os.getenv("LACC_WORKSPACE") or (PROJECT_DIR / "workspace"))

    def ensure_dirs(self) -> None:
        self.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.WORKSPACE.mkdir(parents=True, exist_ok=True)


settings = Settings()
