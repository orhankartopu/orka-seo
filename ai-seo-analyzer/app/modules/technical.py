"""Technical SEO: ham crawler sorunlarini severity + kategoriye siniflar; saglik skoru.

Yalnizca GERCEKTEN olctugumuz veriyi kullanir. Olcmedigimiz alanlar (Core Web Vitals,
guvenlik baslikleri, yapisal veri) 'olculmedi' olarak isaretlenir, uydurulmaz.
"""

from __future__ import annotations

from .. import repositories as repo

# Olctugumuz kategoriler
MEASURED = ["Indexability", "On-Page Content", "Internal Links", "Images", "URL Structure"]
# Henuz olcmedigimiz kategoriler (empty state gosterilir)
NOT_MEASURED = ["External Links", "Structured Data", "Security & Headers", "Performance"]


def classify(issue: str) -> dict:
    """Bir sorun metnini {category, severity, fix, impact} olarak siniflar."""
    s = issue.lower()
    if s.startswith("http "):
        return {"category": "Indexability", "severity": "error",
                "fix": "Sayfanin erisilebilir (2xx) donmesini sagla.",
                "impact": "Erisilemeyen sayfa indekslenmez."}
    if "canonical" in s:
        return {"category": "Indexability", "severity": "notice",
                "fix": "rel=canonical etiketi ekle.",
                "impact": "Yinelenen icerik riskini azaltir."}
    if "yönlendirme" in s or "yonlendirme" in s:
        return {"category": "URL Structure", "severity": "notice",
                "fix": "Gereksiz yonlendirmeleri azalt, dogrudan hedef URL kullan.",
                "impact": "Tarama butcesi ve hiz."}
    if "title yok" in s:
        return {"category": "On-Page Content", "severity": "error",
                "fix": "Benzersiz bir <title> ekle (~60 karakter).",
                "impact": "Title siralama ve tiklama icin kritik."}
    if "title çok uzun" in s or "title cok uzun" in s:
        return {"category": "On-Page Content", "severity": "warning",
                "fix": "Title'i ~60 karaktere indir.",
                "impact": "Uzun title aramada kesilir."}
    if "meta description yok" in s:
        return {"category": "On-Page Content", "severity": "warning",
                "fix": "150-160 karakter meta description ekle.",
                "impact": "CTR'yi etkiler."}
    if "meta description çok uzun" in s or "meta description cok uzun" in s:
        return {"category": "On-Page Content", "severity": "notice",
                "fix": "Meta description'i ~160 karaktere indir.",
                "impact": "Aramada kesilir."}
    if "h1 yok" in s:
        return {"category": "On-Page Content", "severity": "error",
                "fix": "Tek ve net bir H1 ekle.",
                "impact": "H1 sayfa konusunu belirtir."}
    if "birden fazla h1" in s:
        return {"category": "On-Page Content", "severity": "warning",
                "fix": "Tek H1'e indir.",
                "impact": "Belirsiz sayfa konusu."}
    if "alt yok" in s:
        return {"category": "Images", "severity": "warning",
                "fix": "Gorsellere aciklayici alt metni ekle.",
                "impact": "Erisilebilirlik ve gorsel aramasi."}
    if "içerik az" in s or "icerik az" in s:
        return {"category": "On-Page Content", "severity": "warning",
                "fix": "Icerigi kapsamli hale getir (300+ kelime).",
                "impact": "Zayif icerik siralamada geride kalir."}
    return {"category": "On-Page Content", "severity": "notice", "fix": "", "impact": ""}


def build_issues() -> list[dict]:
    out = []
    for p in repo.pages.list(site="self"):
        for iss in p["issues"]:
            c = classify(iss)
            out.append({"severity": c["severity"], "category": c["category"], "issue": iss,
                        "url": p["url"], "detected": (p.get("crawled_at") or "")[:10],
                        "fix": c["fix"], "impact": c["impact"]})
    # kirik ic baglantilar
    for b in repo.pages.broken_links():
        out.append({"severity": "error", "category": "Internal Links",
                    "issue": f"Kirik ic baglanti (HTTP {b['status']})", "url": b["to_url"],
                    "detected": "", "fix": "Baglantiyi duzelt veya kaldir.",
                    "impact": "Kullanici ve tarama kaybi."})
    order = {"error": 0, "warning": 1, "notice": 2}
    out.sort(key=lambda x: order.get(x["severity"], 3))
    return out


def category_summary() -> dict:
    issues = build_issues()
    cats = {}
    for c in MEASURED:
        cats[c] = {"error": 0, "warning": 0, "notice": 0, "total": 0, "measured": True}
    for it in issues:
        c = cats.setdefault(it["category"], {"error": 0, "warning": 0, "notice": 0, "total": 0, "measured": True})
        c[it["severity"]] += 1
        c["total"] += 1
    for c in NOT_MEASURED:
        cats[c] = {"error": 0, "warning": 0, "notice": 0, "total": 0, "measured": False}
    return cats


def severity_counts() -> dict:
    issues = build_issues()
    return {
        "errors": sum(1 for i in issues if i["severity"] == "error"),
        "warnings": sum(1 for i in issues if i["severity"] == "warning"),
        "notices": sum(1 for i in issues if i["severity"] == "notice"),
    }


def health_score() -> dict:
    """Gercek sinyallerden turetilmis saglik skoru (0-100). Uydurma degil."""
    pages = [p for p in repo.pages.list(site="self") if p["status"] and p["status"] < 400]
    sc = repo.search_console.summary()
    sev = severity_counts()

    if not pages and sc["rows"] == 0:
        return {"score": None, "components": {}, **sev, "pages": 0}

    ok_ratio = (sum(1 for p in pages if not p["issues"]) / len(pages)) if pages else 0.0
    avg_pos = sc.get("avg_position") or 0
    pos_score = max(0.0, min(1.0, (20 - avg_pos) / 20)) if avg_pos else 0.0
    content = repo.content.list()
    content_avg = (sum(c["score"] for c in content) / len(content) / 100) if content else 0.0

    # Agirliklar: sayfa sagligi %45, konum %30, icerik %25
    parts = {"pages_ok": ok_ratio, "position": pos_score, "content": content_avg}
    score = round(100 * (0.45 * ok_ratio + 0.30 * pos_score + 0.25 * content_avg))
    return {"score": score, "components": {k: round(v * 100) for k, v in parts.items()},
            **sev, "pages": len(pages)}
