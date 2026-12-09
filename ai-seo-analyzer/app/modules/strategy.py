"""SEO Strategy Engine: SC + icerik + teknik bulgulari onceliklendirilmis gorevlere donustur.

Her gorev: baslik, kategori, gerekce, dayandigi veri, etki (1-5), efor (1-5), oncelik.
Oncelik = etki*2 - efor (yuksek = once). Istege bagli yerel model ozeti ayri uctan gelir.
"""

from __future__ import annotations

from .. import repositories as repo
from . import content as content_mod


def build() -> list[dict]:
    tasks: list[dict] = []

    # 1) Hizli kazanim sorgulari (8-30 konum, yuksek gosterim)
    for o in repo.search_console.opportunities(limit=10):
        impact = 5 if o["impressions"] > 2000 else 4 if o["impressions"] > 800 else 3
        tasks.append({
            "title": f"'{o['query']}' icin icerigi guclendir (konum {o['position']})",
            "category": "Keyword", "impact": impact, "effort": 2,
            "rationale": f"{o['impressions']} gosterim, {o['position']}. konum; ilk sayfaya tasima firsati.",
            "data_source": "Search Console",
        })

    # 2) Teknik sorunlar
    tech = repo.pages.technical_summary()
    for issue, count in list(tech["issue_counts"].items())[:8]:
        effort = 2 if "alt" in issue or "meta" in issue or "title" in issue else 3
        tasks.append({
            "title": f"Teknik: {issue} ({count} sayfa)",
            "category": "Technical", "impact": 3, "effort": effort,
            "rationale": f"{count} sayfada '{issue}' sorunu tespit edildi.",
            "data_source": "Crawler",
        })

    # 3) Icerik bosluklari (eslesmeyen yuksek gosterimli sorgular)
    for g in content_mod.missing_topics(limit=8):
        tasks.append({
            "title": f"Yeni icerik: '{g['query']}'",
            "category": "Content", "impact": 4, "effort": 3,
            "rationale": f"{g['impressions']} gosterim ama eslesen sayfa yok; yeni/gelistirilmis icerik gerekli.",
            "data_source": "Search Console + Content",
        })

    for t in tasks:
        t["priority"] = t["impact"] * 2 - t["effort"]
    tasks.sort(key=lambda x: -x["priority"])
    repo.strategy.replace_all(tasks)
    return repo.strategy.list()


def summary_prompt() -> str:
    """Yerel modele verilecek OZET (ham veri degil)."""
    tasks = repo.strategy.list()[:12]
    lines = ["Onceliklendirilmis SEO gorevleri (baslik | etki | efor):"]
    lines += [f"- {t['title']} | etki {t['impact']} | efor {t['effort']}" for t in tasks]
    lines.append("\nBu gorevleri 3 temaya grupla ve haftalik bir uygulama sirasi oner.")
    return "\n".join(lines)
