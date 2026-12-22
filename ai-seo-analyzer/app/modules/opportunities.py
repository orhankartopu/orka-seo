"""SEO Opportunity Queue: tum firsat kaynaklarini TEK onceliklendirme sisteminde birlestirir.

Puanlama DETERMINISTIK koddan (acikca gosterilir). AI yalnizca aciklama/yorum icin.
Ayni firsat tekrar uretilmez (dedup_key). Yetersiz veride data_confidence='low'.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from .. import db
from .. import repositories as repo
from . import technical as technical_mod
from . import content as content_mod
from . import keywords2 as kw2
from . import audit


# Phase 30 S1 — pozisyona göre beklenen CTR (kaba yaygın eğri; TAHMİN, kesin değil).
# opportunity_intel._expected_ctr ile aynı eğri; circular import önlemek için yerel kopya.
_EXPECTED_CTR = [(1, 0.28), (2, 0.15), (3, 0.10), (5, 0.07), (8, 0.04), (10, 0.03), (20, 0.015), (99, 0.005)]


def _expected_ctr(position) -> float | None:
    if position is None:
        return None
    for pos, ctr in _EXPECTED_CTR:
        if position <= pos:
            return ctr
    return 0.005


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dedup(*parts: str) -> str:
    return hashlib.sha1("|".join(p.lower() for p in parts if p).encode(), usedforsecurity=False).hexdigest()[:16]


def _impact_from_impr(impr: int) -> int:
    return 5 if impr > 2000 else 4 if impr > 800 else 3 if impr > 200 else 2


def _confidence(impr: int) -> str:
    return "high" if impr > 2000 else "medium" if impr > 400 else "low"


def _score(impact: int, effort: int, impressions: int, position: float, ctr_gap: float) -> dict:
    """Deterministik 0-100 skor + bilesenler (kullaniciya acik)."""
    c = {
        "impact": impact * 12,                                   # 0-60
        "traffic_potential": min(20, impressions / 100),         # 0-20
        "position_bonus": 10 if 8 <= (position or 99) <= 20 else (5 if position and position <= 30 else 0),
        "ctr_gap": min(10, ctr_gap * 100),                       # 0-10
        "effort_penalty": -(effort * 4),                         # 0..-20
    }
    score = max(0, min(100, round(sum(c.values()))))
    return {"score": score, "components": c}


def scan() -> dict:
    created, skipped = 0, 0
    found: list[dict] = []

    # 1) Keyword firsatlari (8-30 konum, yuksek gosterim) -> quick_win / keyword_targeting
    # Phase 30 S1: clicks + ctr + page EVIDENCE'a taşınır; gerçek ctr_gap hesaplanır; SC kaynak kayıtları
    # (dedup_key) provenance olarak eklenir → fırsat hangi SC kayıtlarından üretildi İZLENEBİLİR.
    for o in repo.search_console.opportunities(limit=25):
        impact = _impact_from_impr(o["impressions"])
        impr, clicks, pos = o["impressions"], o.get("clicks"), o["position"]
        cur_ctr = (clicks or 0) / impr if impr else 0.0
        exp_ctr = _expected_ctr(pos) or 0.0
        ctr_gap = max(0.0, exp_ctr - cur_ctr)
        sc = _score(impact, 2, impr, pos, ctr_gap)
        prov = repo.search_console.query_evidence(o["query"])
        found.append({
            "type": "quick_win", "title": f"'{o['query']}' hızlı kazanım (konum {pos})",
            "url": (prov["pages"][0] if len(prov["pages"]) == 1 else None),
            "keywords": o["query"], "impact": impact, "effort": 2,
            "score": sc["score"], "data_confidence": _confidence(impr),
            "evidence": {"observed": {"impressions": impr, "clicks": clicks,
                                      "ctr": round(cur_ctr, 4), "position": pos,
                                      "page": (prov["pages"][0] if len(prov["pages"]) == 1 else None)},
                         "source_records": prov, **sc},
            "source": "Keyword Intelligence", "dedup": _dedup("quick_win", o["query"]),
        })

    # 1b) Phase 30 S1 — SAYFA bazlı CTR fırsatları (yalnız page boyutu OLAN kayıtlar; eksik page HARİÇ).
    for p in repo.search_console.page_performance(limit=25):
        impr, clicks, pos = p["impressions"], p.get("clicks"), p.get("position")
        if not impr or impr < 50:
            continue
        cur_ctr = (clicks or 0) / impr if impr else 0.0
        exp_ctr = _expected_ctr(pos) or 0.0
        ctr_gap = max(0.0, exp_ctr - cur_ctr)
        if ctr_gap < 0.01:
            continue
        impact = _impact_from_impr(impr)
        sc = _score(impact, 2, impr, pos, ctr_gap)
        found.append({
            "type": "ctr_improvement", "title": f"Sayfa CTR fırsatı: {p['page']}",
            "url": p["page"], "keywords": None, "impact": impact, "effort": 2,
            "score": sc["score"], "data_confidence": _confidence(impr),
            "evidence": {"observed": {"impressions": impr, "clicks": clicks, "ctr": round(cur_ctr, 4),
                                      "position": pos, "page": p["page"], "queries": p.get("queries")},
                         "source_records": {"source_table": "search_console", "page": p["page"],
                                            "dimension": "page", "note": "page-level (missing page excluded)"},
                         **sc},
            "source": "Search Console (page-level)", "dedup": _dedup("ctr_page", p["page"]),
        })

    # 2) Teknik sorunlar -> technical_fix
    tech = technical_mod.build_issues()
    by_issue: dict[str, list] = {}
    for i in tech:
        by_issue.setdefault(i["issue"], []).append(i["url"])
    for issue, urls in by_issue.items():
        sev = next((x["severity"] for x in tech if x["issue"] == issue), "notice")
        impact = 4 if sev == "error" else 3 if sev == "warning" else 2
        sc = _score(impact, 2, 0, 0, 0)
        found.append({
            "type": "technical_fix", "title": f"Teknik: {issue} ({len(urls)} sayfa)",
            "url": urls[0] if len(urls) == 1 else None, "keywords": None, "impact": impact, "effort": 2,
            "score": sc["score"], "data_confidence": "high",
            "evidence": {"observed": {"pages": len(urls), "severity": sev}, **sc},
            "source": "Technical SEO", "dedup": _dedup("technical", issue),
        })

    # 3) Cannibalization -> cannibalization resolution
    for c in kw2.cannibalization()[:10]:
        sc = _score(3, 3, 0, 0, 0)
        found.append({
            "type": "cannibalization", "title": f"Yamyamlaşma: '{c['query']}' ({len(c['urls'])} URL)",
            "url": None, "keywords": c["query"], "impact": 3, "effort": 3, "score": sc["score"],
            "data_confidence": "medium",
            "evidence": {"observed": {"urls": [u["url"] for u in c["urls"]]}, **sc},
            "source": "Cannibalization", "dedup": _dedup("cannibal", c["query"]),
        })

    # 4) Icerik bosluklari -> new_content
    for g in content_mod.missing_topics(limit=10):
        impact = _impact_from_impr(g["impressions"])
        sc = _score(impact, 3, g["impressions"], g["position"], 0)
        found.append({
            "type": "new_content", "title": f"Yeni içerik: '{g['query']}'",
            "url": None, "keywords": g["query"], "impact": impact, "effort": 3, "score": sc["score"],
            "data_confidence": _confidence(g["impressions"]),
            "evidence": {"observed": {"impressions": g["impressions"]}, **sc},
            "source": "Content Intelligence", "dedup": _dedup("new_content", g["query"]),
        })

    # 5) Content refresh firsatlari (content_performance modulunden)
    try:
        from . import content_performance
        for r in content_performance.refresh_opportunities():
            sc = _score(r["impact"], 3, r.get("impressions", 0), r.get("position", 0), 0)
            found.append({
                "type": "content_update", "title": f"İçerik güncelle: {r['title']}",
                "url": r["url"], "keywords": r.get("keyword"), "impact": r["impact"], "effort": 3,
                "score": sc["score"], "data_confidence": r.get("confidence", "low"),
                "evidence": {"observed": r.get("observed", {}), "reason": r.get("reason"), **sc},
                "source": "Content Performance", "dedup": _dedup("refresh", r["url"]),
            })
    except Exception:
        pass

    # 6) GEO / AI-Crawler erisimi — kritik AI botu robots.txt'de engelliyse firsat uret.
    # GERCEK sinyal (robots.txt fetch). orhankartopu gibi tamamen acik sitede 0 firsat (dogru).
    try:
        from . import ai_crawler_audit as _aicrawl
        ac = _aicrawl.audit()
        for b in ac.get("bots", []):
            if b.get("blocked") and b.get("critical"):
                sc = _score(4, 1, 0, 0, 0)
                found.append({
                    "type": "technical_fix",
                    "title": f"GEO: '{b['bot']}' AI botu robots.txt'de engelli",
                    "url": f"https://{ac.get('site','')}/robots.txt", "keywords": None,
                    "impact": 4, "effort": 1, "score": sc["score"], "data_confidence": "high",
                    "evidence": {"observed": {"bot": b["bot"], "purpose": b.get("purpose"),
                                              "ai_readiness_score": ac.get("ai_readiness_score")}, **sc},
                    "source": "GEO / AI-Crawler", "dedup": _dedup("geo_block", b["bot"]),
                })
    except Exception:
        pass

    # Kaydet (dedup ile; inbox/task_created olan tekrar uretilmez)
    conn = db.connect()
    try:
        existing = {r[0] for r in conn.execute(
            "SELECT dedup_key FROM opportunities WHERE status IN ('inbox','task_created','brief_created')").fetchall()}
        for f in found:
            if f["dedup"] in existing:
                skipped += 1
                continue
            conn.execute(
                "INSERT INTO opportunities(id,type,title,url,keywords,score,impact,effort,data_confidence,evidence,source,status,dedup_key,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (uuid.uuid4().hex[:12], f["type"], f["title"], f["url"], f["keywords"], f["score"],
                 f["impact"], f["effort"], f["data_confidence"], json.dumps(f["evidence"], ensure_ascii=False),
                 f["source"], "inbox", f["dedup"], _now()))
            existing.add(f["dedup"])
            created += 1
        conn.commit()
    finally:
        conn.close()
    return {"scanned": len(found), "created": created, "skipped_duplicate": skipped}


def list_opportunities(status: str = "inbox") -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT * FROM opportunities WHERE status=? ORDER BY score DESC",
                            (status,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["evidence"] = json.loads(d.get("evidence") or "{}")
            except json.JSONDecodeError:
                d["evidence"] = {}
            out.append(d)
        return out
    finally:
        conn.close()


def get(oid: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM opportunities WHERE id=?", (oid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        try:
            d["evidence"] = json.loads(d.get("evidence") or "{}")
        except json.JSONDecodeError:
            d["evidence"] = {}
        return d
    finally:
        conn.close()


def _set_status(oid: str, status: str) -> None:
    conn = db.connect()
    try:
        conn.execute("UPDATE opportunities SET status=? WHERE id=?", (status, oid))
        conn.commit()
    finally:
        conn.close()


def act(oid: str, action: str) -> dict:
    opp = get(oid)
    if not opp:
        raise ValueError("Fırsat bulunamadı.")
    audit.log("user_decision", "opportunity_act", "opportunity", oid, "user",
              f"{action} · {opp['title'][:50]} (skor {opp['score']})")
    if action == "dismiss":
        _set_status(oid, "dismissed")
        return {"ok": True, "action": "dismissed"}
    if action == "create_task":
        t = repo.seo_tasks.create({
            "title": opp["title"], "category": opp["type"], "source": "opportunity",
            "url": opp["url"], "keyword": opp["keywords"], "impact": opp["impact"],
            "effort": opp["effort"], "priority": opp["impact"] * 2 - opp["effort"], "status": "backlog"})
        repo.seo_tasks.add_evidence(t["id"], "opportunity", f"Skor {opp['score']} · {opp['source']}")
        _set_status(oid, "task_created")
        audit.log("execution", "task_created_from_opportunity", "seo_task", t["id"], "user", opp["title"][:50])
        return {"ok": True, "task_id": t["id"]}
    if action == "create_brief":
        d = repo.content_docs.create(f"{opp['title']}", keyword=opp["keywords"], url=opp["url"], status="idea")
        _set_status(oid, "brief_created")
        audit.log("execution", "brief_created_from_opportunity", "content_doc", d["id"], "user", opp["title"][:50])
        return {"ok": True, "document_id": d["id"]}
    raise ValueError("Geçersiz aksiyon.")


def counts() -> dict:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT status, COUNT(*) FROM opportunities GROUP BY status").fetchall()
        return {r[0]: r[1] for r in rows}
    finally:
        conn.close()
