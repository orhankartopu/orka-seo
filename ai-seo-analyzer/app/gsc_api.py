"""Dalga 2: Google Search Console API ile OTOMATIK veri cekme (manuel CSV import yerine).

Local-first + ucretsiz. OAuth 'Desktop app' akisi; token yerelde (~/.oracle/gsc_token.json, chmod 600).
Veri importer.upsert_rows ile provenance=GSC_API olarak yazilir (idempotent; SEEDED'a dokunmaz).
Google'a YALNIZ OKUMA (webmasters.readonly). Hicbir sey Google'a yazilmaz.

KULLANICININ BIR KEZ YAPACAGI KURULUM (bu kodu guvenle calistirmak icin sart):
  1) Google Cloud Console → yeni proje → OAuth consent screen'i 'Production' yap
     (Testing'de kalirsa refresh token 7 GUNDE OLUR — bilinen tuzak).
  2) Credentials → Create OAuth client ID → tur 'Desktop app' → client_secret.json indir.
  3) Dosyayi ~/.oracle/gsc_client_secret.json olarak kaydet.
  4) cd ai-seo-analyzer && .venv/bin/python -m app.gsc_auth   → tarayicida bir kez onayla.
  5) .venv/bin/python -m app.gsc_sync   → veriyi ceker (veya gunluk launchd job).

Notlar: GSC verisi ~2-3 gun gecikmeli ve son gunler revize olur → her cekimde son ~7 gun yeniden
cekilir (upsert sayesinde guvenli). Google 16 ay saklar; local SQLite birikimi bundan eskisini korur.
"""
from __future__ import annotations

import os
from pathlib import Path

from .config import settings
from . import google_oauth, importer

SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
_ORACLE_DIR = Path(os.getenv("ORACLE_HOME") or (Path.home() / ".oracle"))
CLIENT_SECRET = _ORACLE_DIR / "gsc_client_secret.json"
TOKEN_PATH = _ORACLE_DIR / "gsc_token.json"
MAX_PAGES = 40          # 40 × 25k satır: sonsuz sayfalama engeli
API_RETRIES = 3         # 429/5xx/kota için üstel beklemeli deneme sınırı


class GSCError(RuntimeError):
    pass


def _property() -> str:
    """Hedef property. Domain-property icin env ile 'sc-domain:orhankartopu.com' verilebilir."""
    p = (os.getenv("ORACLE_GSC_PROPERTY") or "").strip()
    if p:
        return p
    return f"https://{settings.TARGET_SITE}/"


def status() -> dict:
    """Kurulum durumu (SECRET DONMEZ)."""
    return {
        "client_secret_present": CLIENT_SECRET.exists(),
        "token_present": TOKEN_PATH.exists(),
        "property": _property(),
        "scopes": SCOPES,
        "ready": CLIENT_SECRET.exists() and TOKEN_PATH.exists(),
        "setup": "Eksikse: 1) ~/.oracle/gsc_client_secret.json (Desktop OAuth client), "
                 "2) python -m app.gsc_auth (bir kez). Sonra python -m app.gsc_sync.",
    }


def authorize() -> dict:
    """Bir kez calisir: tarayicida OAuth onayi alir, refresh token'i yerele yazar (CLI'den cagir)."""
    if not CLIENT_SECRET.exists():
        raise FileNotFoundError(
            f"OAuth client secret yok: {CLIENT_SECRET}. Google Cloud'dan 'Desktop app' client indirip buraya koy.")
    google_oauth.authorize(CLIENT_SECRET, TOKEN_PATH, SCOPES)
    return {"ok": True, "token_saved": str(TOKEN_PATH)}


def disconnect() -> dict:
    """GSC bağlantısını keser: Google'da iptal dener, yerel token'ı siler."""
    return google_oauth.disconnect(TOKEN_PATH)


def _credentials():
    if not TOKEN_PATH.exists():
        raise FileNotFoundError("Token yok; once `python -m app.gsc_auth` calistir.")
    return google_oauth.load_credentials(TOKEN_PATH, SCOPES)


def _service():
    from googleapiclient.discovery import build  # type: ignore
    return build("searchconsole", "v1", credentials=_credentials(), cache_discovery=False)


def fetch(days: int = 7) -> list[dict]:
    """Son `days` gunu (today-2'ye kadar) date×query×page boyutlariyla ceker. Sayfalama (25k/istek)."""
    import datetime as _dt
    svc = _service()
    end = _dt.date.today() - _dt.timedelta(days=2)      # GSC ~2-3 gun gecikmeli
    start = end - _dt.timedelta(days=max(1, days))
    out: list[dict] = []
    start_row = 0
    for _ in range(MAX_PAGES):
        body = {
            "startDate": start.isoformat(), "endDate": end.isoformat(),
            "dimensions": ["date", "query", "page"],
            "rowLimit": 25000, "startRow": start_row,
        }
        try:
            resp = svc.searchanalytics().query(siteUrl=_property(), body=body).execute(num_retries=API_RETRIES)
        except Exception as exc:
            code = getattr(getattr(exc, "resp", None), "status", None)
            if code == 429:
                raise GSCError("GSC API kota sınırı aşıldı; daha sonra tekrar deneyin.") from None
            raise GSCError(f"GSC API hatası ({code or type(exc).__name__}).") from None
        rows = resp.get("rows", [])
        for r in rows:
            k = r.get("keys", [None, None, None])
            out.append({"date": k[0], "query": k[1], "page": k[2],
                        "clicks": r.get("clicks"), "impressions": r.get("impressions"),
                        "ctr": r.get("ctr"), "position": r.get("position")})
        if len(rows) < 25000:
            break
        start_row += len(rows)
    return out


def sync(days: int = 7) -> dict:
    """Ceker + importer.upsert_rows ile GSC_API olarak yazar (idempotent). Donen: satir sayilari."""
    rows = fetch(days=days)
    res = importer.upsert_rows(rows, provenance="GSC_API", source="gsc_api")
    return {"fetched": len(rows), "upserted": res["rows"], "provenance": "GSC_API",
            "property": _property(), "window_days": days}
