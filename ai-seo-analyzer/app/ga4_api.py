"""Dalga 4: GA4 (Google Analytics Data API) ile AI-referral trafigini OTOMATIK cekme.

ai_referral.py erisim-logu gerektirir; bu, GA4'ten ayni sinyali (ChatGPT/Perplexity/Gemini/Copilot/Claude
yonlendirmesi) OAuth ile otomatik ceker — log indirmeye gerek yok. Yalniz-okuma (analytics.readonly).
Google'a hicbir sey yazilmaz. Token yerelde (~/.oracle/ga4_token.json, chmod 600). Inert: kullanici kurulumu
olmadan calismaz (asagi), ama kod hazir.

KULLANICININ BIR KEZ YAPACAGI KURULUM:
  1) Google Cloud Console → OAuth consent screen 'Production' (yoksa refresh token 7 gunde olur).
  2) 'Desktop app' OAuth client → ~/.oracle/gsc_client_secret.json (GSC ile ayni client kullanilabilir;
     consent'e analytics.readonly scope'u eklenir).
  3) GA4 property id: ~/.oracle/ga4.env icinde ORACLE_GA4_PROPERTY=123456789 (GA4 Admin → Property Settings).
  4) cd ai-seo-analyzer && .venv/bin/python -m app.ga4_auth   (tarayicida bir kez onayla).
  5) GET /geo/ga4-referral   (veya .venv/bin/python -m app.ga4_auth --test).
"""
from __future__ import annotations

import os
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/analytics.readonly"]
_ORACLE_DIR = Path(os.getenv("ORACLE_HOME") or (Path.home() / ".oracle"))
CLIENT_SECRET = _ORACLE_DIR / "gsc_client_secret.json"   # GSC ile paylasilabilir
TOKEN_PATH = _ORACLE_DIR / "ga4_token.json"

# Referer host alt-dizesi → AI kaynagi (GA4 sessionSource degerlerinde aranir).
AI_SOURCES = [
    ("chatgpt.com", "ChatGPT"), ("chat.openai.com", "ChatGPT"), ("openai.com", "ChatGPT"),
    ("perplexity.ai", "Perplexity"),
    ("gemini.google.com", "Gemini"), ("bard.google.com", "Gemini"),
    ("copilot.microsoft.com", "Copilot"), ("bing.com", "Copilot/Bing"),
    ("claude.ai", "Claude"),
    ("you.com", "You.com"), ("poe.com", "Poe"),
]


def _property() -> str:
    return (os.getenv("ORACLE_GA4_PROPERTY") or "").strip()


def status() -> dict:
    """Kurulum durumu (SECRET DONMEZ)."""
    return {
        "client_secret_present": CLIENT_SECRET.exists(),
        "token_present": TOKEN_PATH.exists(),
        "property_set": bool(_property()),
        "scopes": SCOPES,
        "ready": CLIENT_SECRET.exists() and TOKEN_PATH.exists() and bool(_property()),
        "setup": "Eksikse: ~/.oracle/gsc_client_secret.json + ORACLE_GA4_PROPERTY (~/.oracle/ga4.env) + "
                 "python -m app.ga4_auth. Sonra /geo/ga4-referral.",
    }


def authorize() -> dict:
    """Bir kez: tarayicida OAuth onayi (analytics.readonly), refresh token'i yerele yazar (CLI'den cagir)."""
    if not CLIENT_SECRET.exists():
        raise FileNotFoundError(f"OAuth client secret yok: {CLIENT_SECRET}")
    from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore
    _ORACLE_DIR.mkdir(parents=True, exist_ok=True)
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
    creds = flow.run_local_server(port=0)
    TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    try:
        os.chmod(TOKEN_PATH, 0o600)
    except OSError:
        pass
    return {"ok": True, "token_saved": str(TOKEN_PATH)}


def _token() -> str:
    from google.oauth2.credentials import Credentials  # type: ignore
    from google.auth.transport.requests import Request  # type: ignore
    if not TOKEN_PATH.exists():
        raise FileNotFoundError("Token yok; once `python -m app.ga4_auth`.")
    creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
    if not creds.valid and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    return creds.token


def fetch_ai_referrals(days: int = 28) -> dict:
    """GA4 Data API runReport (REST + OAuth token, yeni bagimlilik yok): sessionSource×sessionMedium → sessions.
    AI kaynaklarini filtreler. Kurulum eksikse status no-op doner."""
    prop = _property()
    if not prop:
        return {"status": "not_configured", "hint": status()["setup"]}
    try:
        tok = _token()
    except FileNotFoundError as exc:
        return {"status": "not_configured", "hint": str(exc)}
    import httpx
    url = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop}:runReport"
    body = {
        "dateRanges": [{"startDate": f"{max(1, days)}daysAgo", "endDate": "today"}],
        "dimensions": [{"name": "sessionSource"}, {"name": "sessionMedium"}],
        "metrics": [{"name": "sessions"}, {"name": "conversions"}],
        "limit": 2000,
    }
    try:
        with httpx.Client(timeout=15.0) as c:
            r = c.post(url, json=body, headers={"Authorization": f"Bearer {tok}"})
    except httpx.HTTPError as exc:
        return {"status": "error", "detail": f"{type(exc).__name__}"}
    if r.status_code != 200:
        return {"status": "error", "http": r.status_code, "detail": r.text[:200]}
    data = r.json()
    ref: dict[str, dict] = {}
    total_sessions = 0
    for row in data.get("rows", []):
        dims = [d.get("value", "") for d in row.get("dimensionValues", [])]
        src = (dims[0] if dims else "").lower()
        sessions = int(row.get("metricValues", [{}])[0].get("value", 0) or 0)
        name = next((n for sub, n in AI_SOURCES if sub in src), None)
        if not name:
            continue
        total_sessions += sessions
        e = ref.setdefault(name, {"sessions": 0, "raw_sources": set()})
        e["sessions"] += sessions
        e["raw_sources"].add(src)
    out = {k: {"sessions": v["sessions"], "raw_sources": sorted(v["raw_sources"])}
           for k, v in sorted(ref.items(), key=lambda x: -x[1]["sessions"])}
    return {"status": "ok", "property": prop, "window_days": days,
            "ai_referral_sessions_total": total_sessions, "ai_referrals": out,
            "note": "GA4 gercek oturum sayilari (yalniz-okuma). Dis-motor goruntulenme olcumu DEGIL — "
                    "bu, AI'dan siteye GELEN trafik (downstream sonuc)."}
