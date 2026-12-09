"""Dalga 3+: AI-referral + AI-bot crawl log analizi — GERCEK, ucretsiz GEO sinyali.

Web sunucu erisim logundan (Apache/Nginx "combined" formati) iki sinyal cikarir:
  1) AI-REFERRAL: ChatGPT / Perplexity / Gemini / Copilot / Claude'dan gelen GERCEK ziyaretci trafigi (Referer).
  2) AI-BOT CRAWL: AI botlarinin (GPTBot, PerplexityBot, ClaudeBot...) siteyi GERCEKTE ne siklikta getirdigi (User-Agent).

robots.txt denetimi "erisebilir mi?" der; bu analiz "gercekte eristi mi + trafik getirdi mi?" der — ikisi birlikte
GEO'nun dogrulanabilir yarisidir (dis-motor goruntuleme olcumu ayri; o paid API ister). Log yoksa guvenli no-op
(uydurma YOK). GA4 Data API otomatik bir alternatif kaynaktir (OAuth gerektirir; gelecek).

Kullanim: sunucu erisim logunu `data/raw/` altina koy (or. access.log), sonra:
  GET /geo/ai-referral?filename=access.log   ya da   .venv/bin/python -m app.gsc_sync (benzeri CLI yok; endpoint/analyze).
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

from ..config import settings

# (host alt-dizesi, kaynak adi) — Referer host'unda aranir.
AI_REFERRERS: list[tuple[str, str]] = [
    ("chat.openai.com", "ChatGPT"), ("chatgpt.com", "ChatGPT"),
    ("perplexity.ai", "Perplexity"),
    ("gemini.google.com", "Gemini"), ("bard.google.com", "Gemini"),
    ("copilot.microsoft.com", "Copilot"), ("bing.com/chat", "Copilot"),
    ("claude.ai", "Claude"),
    ("you.com", "You.com"), ("poe.com", "Poe"),
    ("duckduckgo.com", "DuckDuckGo-AI"), ("grok.com", "Grok"), ("x.ai", "Grok"),
]
# User-Agent'ta aranan AI/arama botlari (buyuk/kucuk harf duyarsiz).
AI_BOTS: list[str] = [
    "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-Web",
    "PerplexityBot", "Perplexity-User", "Google-Extended", "CCBot", "Bytespider",
    "Applebot-Extended", "Meta-ExternalAgent", "Amazonbot", "Googlebot", "Bingbot",
]

# Apache/Nginx combined: IP - - [date] "METHOD path PROTO" status size "referer" "ua"
_LOG_RE = re.compile(
    r'^(?P<ip>\S+)\s+\S+\s+\S+\s+\[(?P<date>[^\]]+)\]\s+'
    r'"(?P<method>\S+)\s+(?P<path>\S+)[^"]*"\s+(?P<status>\d{3})\s+(?P<size>\S+)\s+'
    r'"(?P<ref>[^"]*)"\s+"(?P<ua>[^"]*)"'
)


def _referrer_source(ref: str) -> str | None:
    if not ref or ref == "-":
        return None
    host = (urlparse(ref).netloc or ref).lower()
    full = ref.lower()
    for sub, name in AI_REFERRERS:
        if sub in host or sub in full:
            return name
    return None


def _bot(ua: str) -> str | None:
    u = ua.lower()
    for b in AI_BOTS:
        if b.lower() in u:
            return b
    return None


def resolve_log(filename: str | None) -> Path | None:
    """DATA_DIR icinde .log/.txt dosyasi (path traversal yok) ya da verilmezse yaygin adlari dener."""
    data = Path(settings.DATA_DIR)
    if filename:
        name = Path(filename).name  # traversal engelle
        p = data / name
        return p if p.exists() else None
    for cand in ("access.log", "access_log", "nginx-access.log", "orhankartopu-access.log"):
        p = data / cand
        if p.exists():
            return p
    return None


def analyze(filename: str | None = None, *, max_lines: int = 2_000_000) -> dict:
    """Erisim logunu ayristirip AI-referral + AI-bot-crawl ozetini dondurur (gercek sayimlar)."""
    path = resolve_log(filename)
    if not path:
        return {"status": "no_log",
                "hint": f"Sunucu erisim logunu {settings.DATA_DIR}/access.log olarak koy (Apache/Nginx combined), "
                        "sonra ?filename=access.log ile cagir. (Otomatik alternatif: GA4 Data API — OAuth.)",
                "ai_referrals": {}, "ai_bot_crawls": {}}

    ref_counts: Counter = Counter()
    ref_pages: dict[str, Counter] = defaultdict(Counter)
    bot_counts: Counter = Counter()
    bot_status: dict[str, Counter] = defaultdict(Counter)
    dates: list[str] = []
    total = parsed = ai_ref_hits = ai_bot_hits = 0

    with path.open("r", errors="replace") as fh:
        for i, line in enumerate(fh):
            if i >= max_lines:
                break
            total += 1
            m = _LOG_RE.match(line)
            if not m:
                continue
            parsed += 1
            dates.append(m.group("date")[:11])  # gun kismi (dd/Mon/yyyy)
            src = _referrer_source(m.group("ref"))
            if src and m.group("method") == "GET" and m.group("status") in ("200", "304"):
                ref_counts[src] += 1
                ref_pages[src][m.group("path")] += 1
                ai_ref_hits += 1
            bot = _bot(m.group("ua"))
            if bot:
                bot_counts[bot] += 1
                bot_status[bot][m.group("status")] += 1
                ai_bot_hits += 1

    referrals = {src: {"visits": n, "top_pages": [{"path": p, "hits": c} for p, c in ref_pages[src].most_common(5)]}
                 for src, n in ref_counts.most_common()}
    crawls = {b: {"hits": n, "status": dict(bot_status[b])} for b, n in bot_counts.most_common()}
    return {
        "status": "ok",
        "log_file": path.name,
        "lines_total": total, "lines_parsed": parsed,
        "date_range": [min(dates), max(dates)] if dates else None,
        "ai_referrals": referrals,
        "ai_referral_total": ai_ref_hits,
        "ai_bot_crawls": crawls,
        "ai_bot_crawl_total": ai_bot_hits,
        "note": "Gercek erisim-logu sayimlari (uydurma yok). Referer=ziyaretci trafigi, User-Agent=bot taramasi. "
                "Dis AI-motorunda goruntulenme olcumu DEGIL (o ayri + paid API ister).",
    }
