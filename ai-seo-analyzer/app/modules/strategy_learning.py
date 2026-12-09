"""SEO Strategy Learning Engine: gecmis sonuclardan siteye ozgu bulgular.

ONEMLI: Korelasyon != nedensellik. 'Degisiklikten sonra arttı' => 'degisiklik neden oldu' DENMEZ.
Yetersiz veri acikca belirtilir. Bulgular kaynagiyla saklanir.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .. import db
from .. import repositories as repo


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _confidence(n: int) -> str:
    return "high" if n >= 5 else "medium" if n >= 3 else "low"


def analyze() -> dict:
    learnings: list[dict] = []

    # 1) Deney turlerine gore sonuc oruntusu
    exps = repo.experiments.list()
    by_type: dict[str, dict] = {}
    for e in exps:
        ct = e.get("change_type") or e.get("area") or "diğer"
        b = by_type.setdefault(ct, {"success": 0, "fail": 0, "inconclusive": 0, "total": 0})
        v = e["verdict"]
        if v in b:
            b[v] += 1
        b["total"] += 1
    for ct, b in by_type.items():
        if b["total"] == 0:
            continue
        if b["success"] + b["fail"] == 0:
            learnings.append({"finding": f"'{ct}' değişikliği: {b['total']} deney ama hepsi belirsiz — ölçüm için yeterli veri yok.",
                              "category": "experiment", "confidence": "low",
                              "evidence": f"{b['inconclusive']} belirsiz / {b['total']}"})
        else:
            learnings.append({"finding": f"'{ct}' değişikliği {b['success']} olumlu, {b['fail']} olumsuz sonuçla ilişkilendirildi (nedensellik değil).",
                              "category": "experiment", "confidence": _confidence(b["success"] + b["fail"]),
                              "evidence": f"{b['success']}/{b['total']} olumlu"})

    # 2) Tamamlanan gorevler (hangi kategoriler is goruyor - yalnizca sayim)
    done_tasks = repo.seo_tasks.list(status="completed")
    if done_tasks:
        cats: dict[str, int] = {}
        for t in done_tasks:
            cats[t.get("category") or "diğer"] = cats.get(t.get("category") or "diğer", 0) + 1
        top = max(cats, key=cats.get)
        learnings.append({"finding": f"En çok tamamlanan görev kategorisi: {top} ({cats[top]} görev).",
                          "category": "tasks", "confidence": _confidence(cats[top]),
                          "evidence": str(cats)})

    # 3) Buyuyen URL/sorgular (snapshot varsa)
    ranges = conn_ranges()
    if len(ranges) >= 2:
        from . import growth
        cmp = growth.compare(ranges[0], ranges[-1])
        growing = cmp.get("growing_keywords", [])[:3]
        if growing:
            learnings.append({"finding": "Dönemler arası büyüyen sorgular: " + ", ".join(g["query"] for g in growing) + " (ilişki, nedensellik değil).",
                              "category": "growth", "confidence": "medium",
                              "evidence": f"{ranges[0]} → {ranges[-1]}"})
    else:
        learnings.append({"finding": "Zaman serisi öğrenimi için en az iki tarih bazlı snapshot gerekli (yetersiz veri).",
                          "category": "growth", "confidence": "low", "evidence": "snapshot < 2"})

    # Sakla (son analizi yeniler)
    conn = db.connect()
    try:
        conn.execute("DELETE FROM strategy_learnings")
        for l in learnings:
            conn.execute("INSERT INTO strategy_learnings(finding,category,evidence,confidence,created_at) VALUES (?,?,?,?,?)",
                         (l["finding"], l["category"], l["evidence"], l["confidence"], _now()))
        conn.commit()
    finally:
        conn.close()
    return {"learnings": len(learnings), "note": "Bulgular korelasyondur; nedensellik iddia edilmez."}


def conn_ranges() -> list[str]:
    conn = db.connect()
    try:
        return [r[0] for r in conn.execute(
            "SELECT DISTINCT date_start FROM performance_snapshots ORDER BY date_start").fetchall()]
    finally:
        conn.close()


def list_learnings() -> list[dict]:
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM strategy_learnings ORDER BY id DESC").fetchall()]
    finally:
        conn.close()
