"""SEO Analyzer yapilandirmasi. LACC'den bagimsiz; kendi portu ve veritabani."""

import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent


class Settings:
    HOST: str = os.getenv("SEO_HOST", "127.0.0.1")
    PORT: int = int(os.getenv("SEO_PORT", "8100"))

    OLLAMA_URL: str = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
    # Dalga 2: qwen2.5:3b (2 nesil eski) -> qwen3:4b Instruct-2507 (non-thinking, temiz JSON). SEO_MODEL ile gecilebilir.
    MODEL: str = os.getenv("SEO_MODEL", "qwen3:4b-instruct-2507-q4_K_M")
    REQUEST_TIMEOUT: float = float(os.getenv("SEO_TIMEOUT", "120"))

    DB_PATH: Path = Path(os.getenv("SEO_DB") or (PROJECT_DIR / "data" / "seo.db"))
    # Yuklenecek CSV'lerin arandigi klasor (gercek SEO verisi; depoya girmez).
    DATA_DIR: Path = Path(os.getenv("SEO_DATA") or (PROJECT_DIR / "data" / "raw"))

    # Ilk hedef site.
    TARGET_SITE: str = os.getenv("SEO_TARGET", "orhankartopu.com")

    # Veri modu: real (varsayilan uretim — SEEDED haric, yalniz gercek) | demo (yalniz SEEDED) | all (hepsi).
    # SEEDED kayitlar SILINMEZ; sadece aktif SEO metriklerinden ayristirilir.
    DATA_MODE: str = (os.getenv("ORACLE_DATA_MODE", "real") or "real").strip().lower()

    def ensure_dirs(self) -> None:
        self.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.DATA_DIR.mkdir(parents=True, exist_ok=True)


settings = Settings()
