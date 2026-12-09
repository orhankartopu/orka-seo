"""Data Quality & Intelligence: veri guvenilirligini degerlendiren ortak katman.

Gercek veriyi tahminden, deterministik metrikleri AI yorumundan ayirir.
Eksik/eski/duplicate veriyi acikca gosterir; yetersiz ornekte kesin sonuc uretmez.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .. import db


def _age_days(iso: str | None) -> int | None:
    if not iso:
        return None
    try:
        d = datetime.fromisoformat(iso)
        return (datetime.now(timezone.utc) - d).days
    except ValueError:
        return None


def report() -> dict:
    conn = db.connect()
    try:
        sc_rows = conn.execute("SELECT COUNT(*) FROM search_console").fetchone()[0]
        sc_with_page = conn.execute("SELECT COUNT(*) FROM search_console WHERE page IS NOT NULL AND page<>''").fetchone()[0]
        pages = conn.execute("SELECT COUNT(*) FROM pages WHERE site='self'").fetchone()[0]
        last_crawl = conn.execute("SELECT MAX(crawled_at) FROM pages").fetchone()[0]
        last_import = conn.execute("SELECT MAX(created_at) FROM import_log").fetchone()[0]
        snapshots = conn.execute("SELECT COUNT(DISTINCT date_start) FROM performance_snapshots").fetchone()[0]
        dup_titles = conn.execute(
            "SELECT COUNT(*) FROM (SELECT title FROM pages WHERE site='self' AND title<>'' GROUP BY title HAVING COUNT(*)>1)").fetchone()[0]
        imports = [dict(r) for r in conn.execute(
            "SELECT kind, filename, rows, created_at FROM import_log ORDER BY id DESC LIMIT 5").fetchall()]
    finally:
        conn.close()

    url_match = round(100 * sc_with_page / sc_rows, 1) if sc_rows else 0
    checks = []
    checks.append({"check": "Search Console verisi", "status": "ok" if sc_rows else "missing",
                   "detail": f"{sc_rows} satır" + (f", yaş {_age_days(last_import)} gün" if last_import else "")})
    checks.append({"check": "URL eşleşme güveni", "status": "high" if url_match > 50 else "low",
                   "detail": f"SC satırlarının %{url_match}'inde page sütunu var — URL bazlı eşleşme güveni"})
    checks.append({"check": "Crawl tazeliği", "status": "ok" if last_crawl else "missing",
                   "detail": f"Son tarama {_age_days(last_crawl)} gün önce" if last_crawl else "Tarama yok"})
    checks.append({"check": "Zaman serisi (snapshot)", "status": "ok" if snapshots >= 2 else "insufficient",
                   "detail": f"{snapshots} dönem — trend için ≥2 gerekli"})
    checks.append({"check": "Duplicate title", "status": "ok" if dup_titles == 0 else "warning",
                   "detail": f"{dup_titles} yinelenen başlık"})
    return {
        "checks": checks,
        "data_layers": {"observed": "Search Console + crawler (gerçek, ölçülen)",
                        "deterministic": "Skorlar/sayımlar kod tarafında",
                        "ai_interpretation": "Yalnızca yorum/öneri metni (yerel model)"},
        "recent_imports": imports,
        "url_match_confidence_pct": url_match,
    }
