"""Dalga 3+: AI-Crawler / GEO hazirlik denetimi — UCRETSIZ GERCEK GEO sinyali.

GEO'da (AI aramada gorunurluk) temel on-kosul: AI motorunun botu siteyi FETCH edebilmeli. Bu modul
sitenin robots.txt + llms.txt dosyasini (yalniz-okuma, public) cekip hangi AI botlarinin erisebildigini
raporlar. Yerel LLM simulasyonu DEGIL — gercek, birinci-taraf, API gerektirmeyen bir sinyal.

Not: WP guvenlik eklentileri sik sik AI botlarini yanlislikla engeller; bu denetim onu yakalar.
"""
from __future__ import annotations

import httpx

from ..config import settings
from ..net_guard import safe_client, safe_get, SSRFBlocked

# Izlenen AI/arama botlari + amaci. (UA, aciklama, kategori)
AI_BOTS = [
    ("GPTBot", "OpenAI egitim tarayicisi", "training"),
    ("OAI-SearchBot", "ChatGPT arama tarayicisi", "search"),
    ("ChatGPT-User", "ChatGPT kullanici-tetikli getirme", "fetch"),
    ("ClaudeBot", "Anthropic Claude tarayicisi", "training/search"),
    ("Claude-Web", "Claude web getirme", "fetch"),
    ("PerplexityBot", "Perplexity arama tarayicisi", "search"),
    ("Perplexity-User", "Perplexity kullanici-tetikli", "fetch"),
    ("Google-Extended", "Gemini/Vertex egitim (AI Overviews'u ETKILEMEZ — onu Googlebot yapar)", "training"),
    ("Googlebot", "Google arama + AI Overviews (KRITIK)", "search"),
    ("Bingbot", "Bing + Copilot", "search"),
    ("CCBot", "Common Crawl (bircok LLM'in veri kaynagi)", "training"),
    ("Applebot-Extended", "Apple AI egitim", "training"),
    ("Bytespider", "ByteDance/TikTok AI", "training"),
    ("Meta-ExternalAgent", "Meta AI tarayicisi", "training"),
]
# GEO/AI-arama gorunurlugu icin EN kritik olanlar (engellenirse puani dusurur).
_CRITICAL = {"googlebot", "oai-searchbot", "perplexitybot", "chatgpt-user", "bingbot", "claudebot"}


def _parse_robots(text: str) -> dict[str, list[tuple[str, str]]]:
    """robots.txt'yi user-agent gruplarina ayristirir. groups[ua_lower] = [(disallow|allow, path), ...].
    Ardisik User-agent satirlari ayni kurallari paylasir (standart davranis)."""
    groups: dict[str, list[tuple[str, str]]] = {}
    pending: list[str] = []
    saw_rule = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip().lower()
        val = val.strip()
        if key == "user-agent":
            if saw_rule:        # yeni grup basliyor
                pending = []
                saw_rule = False
            ua = val.lower()
            pending.append(ua)
            groups.setdefault(ua, [])
        elif key in ("disallow", "allow") and pending:
            for ua in pending:
                groups[ua].append((key, val))
            saw_rule = True
    return groups


def _blocked_root(groups: dict, ua: str) -> tuple[bool, str]:
    """Bot kokten (/) engelli mi? Dondur: (blocked, effective_group)."""
    ua = ua.lower()
    rules = groups.get(ua)
    grp = "specific"
    if rules is None:
        rules = groups.get("*")
        grp = "wildcard"
    if rules is None:
        return (False, "none")   # kural yok = serbest
    # Disallow: /  → kok engelli; Allow: / onu ezer.
    disallow_root = any(k == "disallow" and v == "/" for k, v in rules)
    allow_root = any(k == "allow" and v == "/" for k, v in rules)
    blocked = disallow_root and not allow_root
    return (blocked, grp)


def _get(client: httpx.Client, url: str) -> tuple[int | None, str]:
    try:
        # her yönlendirme adımı SSRF denetiminden geçer
        r = safe_get(client, url, follow_redirects=True, max_bytes=1024 * 1024)
        return (r.status_code, r.text if r.status_code == 200 else "")
    except (httpx.HTTPError, SSRFBlocked):
        return (None, "")


def audit(site: str | None = None) -> dict:
    """Sitenin robots.txt + llms.txt'sini cekip AI-bot erisimini raporlar (gercek, ucretsiz GEO sinyali).
    Senkron: hem FastAPI endpoint (threadpool) hem opportunity scan() icinden guvenle cagrilabilir."""
    site = (site or settings.TARGET_SITE).strip().replace("https://", "").replace("http://", "").strip("/")
    base = f"https://{site}"
    with safe_client(timeout=8.0, headers={"User-Agent": "OracleONE-AICrawlerAudit/1.0"}) as client:
        rc, robots = _get(client, f"{base}/robots.txt")
        lc, _llms = _get(client, f"{base}/llms.txt")

    robots_present = rc == 200 and bool(robots.strip())
    groups = _parse_robots(robots) if robots_present else {}
    bots = []
    blocked_critical = 0
    for ua, desc, cat in AI_BOTS:
        if not robots_present:
            blocked, grp = (False, "no-robots")
        else:
            blocked, grp = _blocked_root(groups, ua)
        is_critical = ua.lower() in _CRITICAL
        if blocked and is_critical:
            blocked_critical += 1
        bots.append({"bot": ua, "purpose": desc, "category": cat, "critical": is_critical,
                     "blocked": blocked, "rule_source": grp})

    total_crit = len(_CRITICAL)
    allowed_crit = total_crit - blocked_critical
    # 0-100 hazirlik: kritik botlarin erisebilme orani (llms.txt opsiyonel bonus degil — kanitsiz).
    readiness = round(100 * allowed_crit / total_crit) if total_crit else 100

    notes = []
    if not robots_present:
        notes.append("robots.txt yok/bos → tum botlar serbest (AI erisimi acik).")
    if blocked_critical:
        notes.append(f"{blocked_critical} KRITIK AI botu kokten engelli — AI aramada gorunurlugu dusurur. "
                     "WP guvenlik eklentisi engelliyor olabilir; robots.txt'yi kontrol et.")
    if lc == 200:
        notes.append("llms.txt mevcut (opsiyonel; kanitlanmis etki yok, zarar da yok).")
    else:
        notes.append("llms.txt yok (opsiyonel — Google gereksiz diyor; dusuk oncelik).")

    return {
        "site": site,
        "robots_txt": {"present": robots_present, "status": rc},
        "llms_txt": {"present": lc == 200, "status": lc},
        "ai_readiness_score": readiness,
        "critical_bots_allowed": f"{allowed_crit}/{total_crit}",
        "bots": bots,
        "notes": notes,
        "method": "robots.txt birinci-taraf fetch (yalniz-okuma). Gercek sinyal; yerel LLM simulasyonu DEGIL.",
    }
