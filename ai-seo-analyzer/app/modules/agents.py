"""AI Agent Workforce: Master SEO Agent + 7 uzman ajan.

16 GB RAM / tek yerel model: ajanlar SIRALI calisir (ayni anda birden fazla buyuk model yuklenmez).
Her ajana yalnizca OZETLENMIS SEO verisi verilir (gercek ham veri disari gitmez).
Her calisma agent_runs'a kaydedilir (model, sure, token, cikti).
"""

from __future__ import annotations

from .. import repositories as repo
from ..ollama_client import OllamaError, chat_meta
from . import audit, autonomy
from . import content as content_mod
from . import technical as technical_mod
from .redact import redact, untrusted

# key -> tanim
SPECIALISTS = [
    {"key": "technical_seo", "name": "Technical SEO Agent", "role": "Teknik SEO uzmani",
     "description": "Crawler bulgularini (title/meta/H1/canonical/kirik baglanti/alt) degerlendirir.",
     "tools": ["technical_issues", "pages"],
     "system_prompt": "Sen bir teknik SEO uzmanisin. Verilen teknik bulgulara gore en kritik 3-5 duzeltmeyi onceliklendir. Kisa, somut, Turkce."},
    {"key": "keyword_research", "name": "Keyword Research Agent", "role": "Anahtar kelime uzmani",
     "description": "Search Console sorgularindan firsat ve hizli kazanimlari bulur.",
     "tools": ["search_console", "opportunities"],
     "system_prompt": "Sen bir anahtar kelime uzmanisin. Firsat sorgularini ve hedeflenecek kelimeleri oner. Kisa, Turkce."},
    {"key": "content_strategist", "name": "Content Strategist Agent", "role": "Icerik stratejisti",
     "description": "Icerik bosluklarini ve sayfa iyilestirmelerini oner.",
     "tools": ["content", "missing_topics"],
     "system_prompt": "Sen bir icerik stratejistisin. Icerik bosluklari ve sayfa iyilestirmeleri oner. Kisa, Turkce."},
    {"key": "competitor_analyst", "name": "Competitor Analyst Agent", "role": "Rakip analisti",
     "description": "Rakip icerik bosluklarini ve ortak kelimeleri degerlendirir.",
     "tools": ["competitors"],
     "system_prompt": "Sen bir rakip analistisin. Rakip bosluklarindan yararlanilacak firsatlari oner. Kisa, Turkce."},
    {"key": "internal_linking", "name": "Internal Linking Agent", "role": "Ic baglanti uzmani",
     "description": "Ic baglanti yapisini ve kirik baglantilari degerlendirir.",
     "tools": ["pages", "broken_links"],
     "system_prompt": "Sen bir ic baglanti uzmanisin. Ic baglanti onerileri ve kirik baglanti duzeltmeleri oner. Kisa, Turkce."},
    {"key": "seo_auditor", "name": "SEO Auditor Agent", "role": "SEO denetcisi",
     "description": "Genel SEO saglik durumunu ozetler ve risk alanlarini belirtir.",
     "tools": ["health", "technical_issues"],
     "system_prompt": "Sen bir SEO denetcisisin. Saglik skoru ve sorunlara gore genel bir denetim ozeti ve riskler yaz. Kisa, Turkce."},
    {"key": "growth_strategist", "name": "Growth Strategist Agent", "role": "Buyume stratejisti",
     "description": "Butun sinyalleri birlestirip buyume onceliklerini belirler.",
     "tools": ["strategy", "opportunities", "missing_topics"],
     "system_prompt": "Sen bir buyume stratejistisin. Tum sinyalleri birlestirip 30 gunluk buyume oncelikleri oner. Kisa, Turkce."},
]
MASTER = {"key": "master", "name": "Master SEO Agent", "role": "Orkestrasyon",
          "description": "Kullanici istegini anlar, uygun uzman ajana yonlendirir, sonucu birlestirir."}

ANALYSIS_VERSION = "1.0"


def seed() -> None:
    for a in SPECIALISTS:
        repo.agents.upsert_def(a["key"], a["name"], a["role"], a["description"], a["tools"], a["system_prompt"])
    repo.agents.upsert_def(MASTER["key"], MASTER["name"], MASTER["role"], MASTER["description"], [], "")


def _context_for(key: str) -> str:
    """Ajana ozetlenmis veri (ham degil)."""
    parts = []
    if key in ("technical_seo", "seo_auditor", "internal_linking"):
        h = technical_mod.health_score()
        parts.append(f"Saglik skoru: {h.get('score')}, {h.get('errors',0)} hata / {h.get('warnings',0)} uyari.")
        top = technical_mod.build_issues()[:8]
        parts += [f"- {i['severity']}: {i['issue']} ({i['category']})" for i in top]
    if key in ("keyword_research", "growth_strategist"):
        for o in repo.search_console.opportunities(limit=8):
            parts.append(f"Firsat: {o['query']} | {o['impressions']} gosterim | {o['position']}. konum")
    if key in ("content_strategist", "growth_strategist"):
        for m in content_mod.missing_topics(limit=6):
            parts.append(f"Icerik boslugu: {m['query']} ({m['impressions']} gosterim)")
    if key == "competitor_analyst":
        from . import competitor as comp
        cmp = comp.compare()
        for g in cmp.get("content_gaps", [])[:8]:
            parts.append(f"Rakip boslugu: {g['keyword']} ({g['competitor_pages']} rakip sayfa)")
    if key == "growth_strategist":
        for t in repo.strategy.list()[:6]:
            parts.append(f"Strateji: {t['title']} (oncelik {t['priority']})")
    return "\n".join(parts) if parts else "Yeterli veri yok."


def route(task: str) -> str:
    """Master'in heuristik yonlendirmesi."""
    t = task.lower()
    if any(w in t for w in ["teknik", "title", "meta", "h1", "canonical", "hata", "crawl"]):
        return "technical_seo"
    if any(w in t for w in ["kelime", "sorgu", "keyword", "firsat"]):
        return "keyword_research"
    if any(w in t for w in ["icerik", "content", "yazi", "blog"]):
        return "content_strategist"
    if any(w in t for w in ["rakip", "competitor"]):
        return "competitor_analyst"
    if any(w in t for w in ["baglanti", "link", "internal"]):
        return "internal_linking"
    if any(w in t for w in ["denetim", "audit", "saglik", "genel"]):
        return "seo_auditor"
    return "growth_strategist"


async def run_agent(key: str, task: str) -> dict:
    defn = repo.agents.get_def(key)
    if not defn:
        raise ValueError(f"Ajan yok: {key}")
    if autonomy.kill_switch_engaged():
        audit.log("ai", "agent_blocked_killswitch", "agent", key, "system", "emergency_stop aktif")
        raise OllamaError("Acil durdurma (kill-switch) aktif; ajan çalıştırılmadı.")
    rid = repo.agents.start_run(key, redact(task), "qwen2.5:3b")
    audit.log("ai", "agent_run", "agent", key, "system", f"run={rid}")
    prompt = f"Gorev: {task}\n\nİlgili veriler:\n{untrusted(_context_for(key), 'seo')}"
    try:
        res = await chat_meta(prompt, system=defn["system_prompt"])
    except OllamaError as exc:
        repo.agents.finish_run(rid, "", 0, 0, status="error", error=redact(exc))
        raise
    res["text"] = redact(res["text"])
    repo.agents.finish_run(rid, res["text"], res["duration_ms"], res["tokens"])
    _log(key, res["model"], task)
    return {"run_id": rid, "agent": key, "agent_name": defn["name"],
            "output": res["text"], "duration_ms": res["duration_ms"], "tokens": res["tokens"]}


async def master_run(task: str) -> dict:
    """Master: uygun uzmani sec, SIRALI calistir, sonucu dondur (provenance ile)."""
    key = route(task)
    defn = repo.agents.get_def(key)
    result = await run_agent(key, task)
    result["routed_to"] = key
    result["routing_reason"] = f"Master, görevi '{defn['name']}' ajanına yönlendirdi."
    return result


def _log(source: str, model: str, task: str) -> None:
    import json
    from .. import db
    conn = db.connect()
    try:
        from datetime import datetime, timezone
        conn.execute("INSERT INTO analysis_log(source,model,analysis_version,evidence,created_at) VALUES (?,?,?,?,?)",
                     (f"agent:{source}", model, ANALYSIS_VERSION, json.dumps({"task": redact(task)}, ensure_ascii=False),
                      datetime.now(timezone.utc).isoformat()))
        conn.commit()
    finally:
        conn.close()
