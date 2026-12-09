"""Dalga 2: Mac'ten bildirim teslimi (ntfy / Telegram).

Mimari: MAC zamanlayicidir, telefon degil (iOS arka plan guvenilmez). Mac uretir ve disari push eder;
uygulama kapali olsa bile ulasir. Kanal YAPILANDIRILMAZSA hicbir sey gonderilmez (varsayilan KAPALI).
Token/secret ASLA loglanmaz veya yanitta doner.

Yapilandirma (env):
  ORACLE_NTFY_TOPIC      ntfy konusu ( or. "oracle-orhan-7f3a"). Bos ise ntfy kapali.
  ORACLE_NTFY_SERVER     varsayilan https://ntfy.sh (self-host edilebilir).
  ORACLE_TELEGRAM_TOKEN  Telegram bot token'i (BotFather). + CHAT ile birlikte gerekli.
  ORACLE_TELEGRAM_CHAT   Telegram chat id.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

import httpx

from .. import repositories as repo


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def _cfg() -> dict:
    return {
        "ntfy_topic": _env("ORACLE_NTFY_TOPIC"),
        "ntfy_server": (_env("ORACLE_NTFY_SERVER") or "https://ntfy.sh").rstrip("/"),
        "tg_token": _env("ORACLE_TELEGRAM_TOKEN"),
        "tg_chat": _env("ORACLE_TELEGRAM_CHAT"),
    }


def channels() -> dict:
    """Hangi kanallar yapilandirildi (SECRET DONMEZ — yalniz etkin mi)."""
    c = _cfg()
    ntfy = bool(c["ntfy_topic"])
    tg = bool(c["tg_token"] and c["tg_chat"])
    return {
        "ntfy": ntfy,
        "telegram": tg,
        "any": ntfy or tg,
        "ntfy_server": c["ntfy_server"] if ntfy else None,
    }


# ntfy oncelik eslemesi (1=min .. 5=max). Oracle severity -> ntfy priority.
_NTFY_PRIORITY = {"low": "2", "default": "3", "high": "4", "urgent": "5"}


def _send_ntfy(c: dict, title: str, message: str, priority: str, tags: list[str] | None) -> None:
    url = f"{c['ntfy_server']}/{c['ntfy_topic']}"
    headers = {
        "Title": title.encode("utf-8"),
        "Priority": _NTFY_PRIORITY.get(priority, "3"),
    }
    if tags:
        headers["Tags"] = ",".join(tags)
    with httpx.Client(timeout=8.0) as cl:
        r = cl.post(url, content=message.encode("utf-8"), headers=headers)
        r.raise_for_status()


def _send_telegram(c: dict, title: str, message: str) -> None:
    url = f"https://api.telegram.org/bot{c['tg_token']}/sendMessage"
    text = f"*{title}*\n{message}" if title else message
    with httpx.Client(timeout=8.0) as cl:
        r = cl.post(url, json={"chat_id": c["tg_chat"], "text": text, "parse_mode": "Markdown"})
        r.raise_for_status()


def deliver(title: str, message: str, *, priority: str = "default", tags: list[str] | None = None) -> dict:
    """Yapilandirilmis TUM kanallara gonderir. Hicbir kanal yoksa 'skipped' doner (hata degil)."""
    c = _cfg()
    sent, errors = [], []
    ntfy_on = bool(c["ntfy_topic"])
    tg_on = bool(c["tg_token"] and c["tg_chat"])
    if not (ntfy_on or tg_on):
        return {"ok": False, "reason": "no_channel_configured", "sent": [], "errors": [],
                "hint": "ORACLE_NTFY_TOPIC veya ORACLE_TELEGRAM_TOKEN+CHAT ayarla."}
    if ntfy_on:
        try:
            _send_ntfy(c, title, message, priority, tags); sent.append("ntfy")
        except Exception as exc:  # secret yok; guvenli
            errors.append(f"ntfy: {type(exc).__name__}")
    if tg_on:
        try:
            _send_telegram(c, title, message); sent.append("telegram")
        except Exception as exc:
            errors.append(f"telegram: {type(exc).__name__}")
    return {"ok": bool(sent), "sent": sent, "errors": errors}


# ---------------------------------------------------------------------------
# Digest: gercek veriden gunluk ozet (uydurma yok).
# ---------------------------------------------------------------------------
def build_digest() -> dict:
    """Gunluk dijest metni — gercek veriye dayali (SC ozeti, tazelik, firsat sayisi)."""
    fr = repo.search_console.freshness()
    summ = repo.search_console.summary()
    prov = repo.search_console.provenance()
    try:
        from . import opportunities as opp_mod
        counts = opp_mod.counts()
        inbox = counts.get("inbox", 0)
    except Exception:
        inbox = None
    lines = [
        f"Veri: {summ.get('rows', 0)} sorgu · {summ.get('impressions', 0)} gosterim · "
        f"poz {summ.get('avg_position', '?')} ({prov.get('status', '?')})",
        f"Tazelik: {fr.get('label', '?')}",
    ]
    if inbox is not None:
        lines.append(f"Acik firsat (inbox): {inbox}")
    if fr.get("status") == "stale":
        lines.append("⚠ Veri eski — yeni GSC export import et.")
    title = f"Oracle ONE — gunluk ozet ({datetime.now(timezone.utc).astimezone().strftime('%d.%m %H:%M')})"
    return {"title": title, "message": "\n".join(lines),
            "priority": "high" if fr.get("status") == "stale" else "default",
            "tags": ["chart_with_upwards_trend"]}


def send_digest() -> dict:
    d = build_digest()
    res = deliver(d["title"], d["message"], priority=d["priority"], tags=d["tags"])
    return {"digest": d, "delivery": res}


def send_test() -> dict:
    return deliver("Oracle ONE — test bildirimi",
                   "Bildirim kanali calisiyor ✅ (Mac'ten gonderildi).",
                   priority="default", tags=["white_check_mark"])
