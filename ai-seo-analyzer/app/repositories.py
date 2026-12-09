"""SEO veri erisimi ve ozetler (dashboard, top sorgular, sayfalar, strateji, deneyler)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from . import db
from .config import settings


def _sc_mode_clause() -> str:
    """Aktif veri moduna göre search_console provenance filtresi (SQL parçası).
    real (varsayılan): SEEDED hariç (yalnız gerçek) · demo: yalnız SEEDED · all: hepsi.
    SEEDED kayıtlar DB'de korunur; yalnız aktif metriklerden ayrıştırılır."""
    mode = getattr(settings, "DATA_MODE", "real")
    if mode == "all":
        return "1=1"
    if mode == "demo":
        return "COALESCE(provenance,'')='SEEDED'"
    return "COALESCE(provenance,'')<>'SEEDED'"  # real


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


class SearchConsoleRepository:
    def summary(self) -> dict:
        conn = db.connect()
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS rows, COALESCE(SUM(clicks),0) AS clicks, "
                "COALESCE(SUM(impressions),0) AS impressions, "
                "COALESCE(AVG(NULLIF(position,0)),0) AS avg_position FROM search_console "
                f"WHERE {_sc_mode_clause()}"
            ).fetchone()
            d = dict(row)
            total_imp = d["impressions"] or 0
            d["avg_ctr"] = round((d["clicks"] / total_imp), 4) if total_imp else 0.0
            d["avg_position"] = round(d["avg_position"], 2)
            return d
        finally:
            conn.close()

    def top_queries(self, limit: int = 20, order: str = "clicks") -> list[dict]:
        order = order if order in ("clicks", "impressions", "position") else "clicks"
        direction = "ASC" if order == "position" else "DESC"
        conn = db.connect()
        try:
            rows = conn.execute(
                f"SELECT query, SUM(clicks) AS clicks, SUM(impressions) AS impressions, "
                f"ROUND(AVG(NULLIF(position,0)),2) AS position "
                f"FROM search_console WHERE query IS NOT NULL AND query<>'' AND {_sc_mode_clause()} "
                f"GROUP BY query ORDER BY {order} {direction} LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def opportunities(self, limit: int = 20) -> list[dict]:
        """Yuksek gosterim, dusuk tiklama, 2.-3. sayfa konumu: hizli kazanim adaylari."""
        conn = db.connect()
        try:
            rows = conn.execute(
                "SELECT query, SUM(clicks) AS clicks, SUM(impressions) AS impressions, "
                "ROUND(AVG(NULLIF(position,0)),2) AS position "
                "FROM search_console WHERE query IS NOT NULL AND query<>'' AND " + _sc_mode_clause() + " "
                "GROUP BY query HAVING position BETWEEN 8 AND 30 AND impressions > 0 "
                "ORDER BY impressions DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def query_evidence(self, query: str) -> dict:
        """Phase 30 S1 — bir sorgunun fırsatını üreten GERÇEK SC kayıtlarının provenance'ı (izlenebilirlik).
        dedup_key'ler (migration 032) kaynak kayıtları işaret eder. Boyut yoksa uydurulmaz (has_*_dimension)."""
        conn = db.connect()
        try:
            rows = conn.execute(
                "SELECT dedup_key, date, page, clicks, impressions, position FROM search_console "
                "WHERE query=?", (query,)).fetchall()
        finally:
            conn.close()
        dates = [r["date"] for r in rows if r["date"]]
        pages = sorted({r["page"] for r in rows if r["page"]})
        return {
            "source_table": "search_console", "source_query": query,
            "sc_row_count": len(rows),
            "sc_dedup_keys": [r["dedup_key"] for r in rows if r["dedup_key"]],
            "date_range": [min(dates), max(dates)] if dates else None,
            "pages": pages,
            "has_page_dimension": len(pages) > 0,
            "has_date_dimension": len(dates) > 0,
        }

    def page_performance(self, limit: int = 50) -> list[dict]:
        """Phase 30 S1 — SAYFA bazlı performans (page boyutu OLAN kayıtlar; eksik page HARİÇ, uydurulmaz).
        Content Inventory ile ilişkilendirme ve page-level CTR fırsatları için."""
        conn = db.connect()
        try:
            rows = conn.execute(
                "SELECT page, SUM(clicks) AS clicks, SUM(impressions) AS impressions, "
                "ROUND(AVG(NULLIF(position,0)),2) AS position, COUNT(DISTINCT query) AS queries "
                "FROM search_console WHERE page IS NOT NULL AND page<>'' "
                "GROUP BY page ORDER BY impressions DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def dimension_coverage(self) -> dict:
        """Phase 30 S1 — veri kapsamı: hangi boyutlar GERÇEKTEN var (page/date). Eksik ≠ sıfır."""
        conn = db.connect()
        try:
            r = conn.execute(
                "SELECT COUNT(*) AS rows, "
                "SUM(CASE WHEN page IS NOT NULL AND page<>'' THEN 1 ELSE 0 END) AS with_page, "
                "SUM(CASE WHEN date IS NOT NULL AND date<>'' THEN 1 ELSE 0 END) AS with_date, "
                "COUNT(DISTINCT query) AS queries FROM search_console WHERE " + _sc_mode_clause()).fetchone()
            return {"rows": r["rows"] or 0, "with_page": r["with_page"] or 0,
                    "with_date": r["with_date"] or 0, "distinct_queries": r["queries"] or 0,
                    "has_page_dimension": (r["with_page"] or 0) > 0,
                    "has_date_dimension": (r["with_date"] or 0) > 0}
        finally:
            conn.close()

    def provenance(self) -> dict:
        """Veri dürüstlüğü — SC verisinin GERÇEK kaynak durumu (provenance kolonundan türetilir, TAHMİN YOK).
        Durum: SEEDED (tohum/örnek) · VERIFIED (gerçek import) · MIXED · NOT_VERIFIED (veri yok).
        Gerçek GSC importu geldiğinde provenance kolonu değişir → status otomatik güncellenir."""
        conn = db.connect()
        try:
            rows = conn.execute(
                "SELECT COALESCE(NULLIF(provenance,''),'UNKNOWN') AS prov, COALESCE(source,'') AS src, "
                "COUNT(*) AS n, MIN(NULLIF(date,'')) AS mind, MAX(NULLIF(date,'')) AS maxd, "
                "MAX(imported_at) AS last_import "
                "FROM search_console GROUP BY provenance, source").fetchall()
        finally:
            conn.close()
        groups = [dict(r) for r in rows]
        total = sum(g["n"] for g in groups)
        all_provs = {g["prov"] for g in groups}
        seeded_rows = sum(g["n"] for g in groups if g["prov"] == "SEEDED")
        # Aktif veri modu: real modda SEEDED aktif metriklere dahil DEĞİL → durum yalnız gerçek kayıtlardan.
        mode = getattr(settings, "DATA_MODE", "real")
        if mode == "demo":
            active = {g["prov"] for g in groups if g["prov"] == "SEEDED"}
        elif mode == "all":
            active = all_provs
        else:  # real
            active = {p for p in all_provs if p != "SEEDED"}
        if mode == "all":
            active_rows = total
        elif mode == "demo":
            active_rows = seeded_rows
        else:  # real
            active_rows = total - seeded_rows
        # Gerçek GSC importu (importer.py): GSC_CSV = gerçek export, GSC_API → VERIFIED. MANUAL → OBSERVED.
        verified_provs = {"GSC_CSV", "GSC_API", "IMPORT", "IMPORTED", "GSC", "VERIFIED"}
        if total == 0 or not active:
            status = "NOT_VERIFIED"
        elif active == {"SEEDED"}:
            status = "SEEDED"
        elif "SEEDED" in active:
            status = "MIXED"  # yalnız 'all' modunda olur
        elif active <= verified_provs:
            status = "VERIFIED"
        else:
            status = "OBSERVED"  # MANUAL vb.
        dates = [g["maxd"] for g in groups if g["maxd"]] + [g["mind"] for g in groups if g["mind"]]
        date_range = [min(dates), max(dates)] if dates else None
        notes = {
            "SEEDED": "Tohum/örnek veri — gerçek Google Search Console importu DEĞİL. Metrikler yön vericidir, ölçülmüş gerçek performans değildir.",
            "VERIFIED": "Gerçek GSC importu; kaynağı ve importu doğrulanmış veri.",
            "MIXED": "Kısmen gerçek, kısmen tohum veri — dikkatli yorumlayın.",
            "OBSERVED": "Gerçek sistemden gözlemlenmiş; doğrulama kapsamı sınırlı.",
            "NOT_VERIFIED": "Search Console verisi yok.",
        }
        return {
            "status": status,
            "mode": mode,
            "active_rows": active_rows,
            "seeded_rows_preserved": seeded_rows,
            "total_rows": total,
            "provenances": sorted(active),
            "all_provenances": sorted(all_provs),
            "groups": groups,
            "date_range": date_range,
            "last_import": max((g["last_import"] for g in groups if g["last_import"]), default=None),
            "note": notes.get(status, ""),
        }

    def freshness(self) -> dict:
        """Dalga 1: veri tazeligi. GSC Sorgular CSV tarihsiz (toplulastirilmis) oldugundan tazelik,
        satir tarihinden DEGIL son import zaman damgasindan hesaplanir (durust). status: fresh/aging/stale."""
        import datetime as _dt
        last = self.provenance().get("last_import")
        if not last:
            return {"last_import": None, "age_days": None, "status": "unknown",
                    "label": "Henuz veri yok", "note": "Hic gercek veri import edilmedi."}
        try:
            ts = _dt.datetime.fromisoformat(str(last).replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=_dt.timezone.utc)
            age = (_dt.datetime.now(_dt.timezone.utc) - ts).total_seconds() / 86400.0
        except (ValueError, TypeError):
            return {"last_import": last, "age_days": None, "status": "unknown",
                    "label": "Tarih okunamadi", "note": ""}
        days = round(age, 1)
        if age <= 7:
            status, label = "fresh", f"Guncel ({days:.0f} gun once)"
        elif age <= 14:
            status, label = "aging", f"{days:.0f} gun once"
        else:
            status, label = "stale", f"Eski — {days:.0f} gun once"
        return {"last_import": last, "age_days": days, "status": status, "label": label,
                "note": "Tazelik son import zamanindan (Sorgular CSV tarihsiz)."}


class AnalyticsRepository:
    def summary(self) -> dict:
        conn = db.connect()
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS rows, COALESCE(SUM(sessions),0) AS sessions, "
                "COALESCE(SUM(users),0) AS users FROM analytics"
            ).fetchone()
            return dict(row)
        finally:
            conn.close()

    def by_channel(self) -> list[dict]:
        conn = db.connect()
        try:
            rows = conn.execute(
                "SELECT COALESCE(channel,'(bilinmiyor)') AS channel, SUM(sessions) AS sessions, "
                "SUM(users) AS users FROM analytics GROUP BY channel ORDER BY sessions DESC"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


class ImportLogRepository:
    def list(self) -> list[dict]:
        conn = db.connect()
        try:
            rows = conn.execute("SELECT * FROM import_log ORDER BY id DESC LIMIT 50").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


class PagesRepository:
    def list(self, site: str | None = None, with_issues: bool = False) -> list[dict]:
        conn = db.connect()
        try:
            q = "SELECT * FROM pages"
            params: list = []
            clauses = []
            if site:
                clauses.append("site=?"); params.append(site)
            if with_issues:
                clauses.append("issues IS NOT NULL AND issues<>'[]'")
            if clauses:
                q += " WHERE " + " AND ".join(clauses)
            q += " ORDER BY url"
            rows = conn.execute(q, params).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["issues"] = json.loads(d.get("issues") or "[]")
                if "headings" in d:
                    d["headings"] = json.loads(d.get("headings") or "{}") if d.get("headings") else {}
                out.append(d)
            return out
        finally:
            conn.close()

    def get(self, url: str) -> dict | None:
        conn = db.connect()
        try:
            row = conn.execute("SELECT * FROM pages WHERE url=?", (url,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["issues"] = json.loads(d.get("issues") or "[]")
            if "headings" in d:
                d["headings"] = json.loads(d.get("headings") or "{}") if d.get("headings") else {}
            return d
        finally:
            conn.close()

    def technical_summary(self, site: str = "self") -> dict:
        pages = self.list(site=site)
        total = len(pages)
        counts: dict[str, int] = {}
        for p in pages:
            for iss in p["issues"]:
                key = iss.split(":")[0].split("(")[0].strip()
                counts[key] = counts.get(key, 0) + 1
        return {
            "pages": total,
            "pages_with_issues": sum(1 for p in pages if p["issues"]),
            "issue_counts": dict(sorted(counts.items(), key=lambda x: -x[1])),
        }

    def broken_links(self, limit: int = 100) -> list[dict]:
        conn = db.connect()
        try:
            rows = conn.execute(
                "SELECT l.from_url, l.to_url, p.status FROM crawl_links l "
                "JOIN pages p ON p.url=l.to_url WHERE l.is_internal=1 AND p.status>=400 "
                "LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def duplicates(self) -> dict:
        conn = db.connect()
        try:
            dup_title = conn.execute(
                "SELECT title, COUNT(*) c FROM pages WHERE site='self' AND title<>'' "
                "GROUP BY title HAVING c>1"
            ).fetchall()
            dup_meta = conn.execute(
                "SELECT meta_description, COUNT(*) c FROM pages WHERE site='self' AND meta_description<>'' "
                "GROUP BY meta_description HAVING c>1"
            ).fetchall()
            return {"duplicate_titles": [dict(r) for r in dup_title],
                    "duplicate_meta": [dict(r) for r in dup_meta]}
        finally:
            conn.close()


class CompetitorRepository:
    def add(self, domain: str, label: str | None = None) -> dict:
        domain = domain.lower().replace("https://", "").replace("http://", "").replace("www.", "").strip("/")
        conn = db.connect()
        try:
            conn.execute("INSERT OR IGNORE INTO competitors(domain,label,added_at) VALUES (?,?,?)",
                         (domain, label, _now()))
            conn.commit()
        finally:
            conn.close()
        return {"domain": domain, "label": label}

    def list(self) -> list[dict]:
        conn = db.connect()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM competitors ORDER BY added_at").fetchall()]
        finally:
            conn.close()

    def delete(self, domain: str) -> bool:
        conn = db.connect()
        try:
            cur = conn.execute("DELETE FROM competitors WHERE domain=?", (domain,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


class ContentRepository:
    def upsert(self, url: str, intent: str, matched: list, score: float, suggestions: str) -> None:
        conn = db.connect()
        try:
            conn.execute(
                "INSERT INTO content_analysis(url,intent,matched_queries,score,suggestions,analyzed_at) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET intent=excluded.intent,"
                "matched_queries=excluded.matched_queries,score=excluded.score,"
                "suggestions=excluded.suggestions,analyzed_at=excluded.analyzed_at",
                (url, intent, json.dumps(matched, ensure_ascii=False), score, suggestions, _now()),
            )
            conn.commit()
        finally:
            conn.close()

    def list(self) -> list[dict]:
        conn = db.connect()
        try:
            rows = conn.execute("SELECT * FROM content_analysis ORDER BY score DESC").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["matched_queries"] = json.loads(d.get("matched_queries") or "[]")
                out.append(d)
            return out
        finally:
            conn.close()


_PROFILE_JSON = ("secondary_topics", "secondary_keywords", "semantic_entities", "quality",
                 "sc_performance", "freshness")


class ContentProfileRepository:
    """Phase 29 Stage 7.1 — türetilmiş içerik profili (content_profiles).
    Additive; crawl+SC'den üretilir. Eksik alanlar NULL = 'ölçülmedi'."""

    def upsert(self, url: str, profile: dict) -> None:
        cols = ["primary_topic", "secondary_topics", "search_intent", "primary_keyword",
                "secondary_keywords", "semantic_entities", "content_format", "content_depth",
                "freshness", "quality", "sc_performance", "data_completeness", "confidence",
                "is_seeded", "source"]
        vals = []
        for c in cols:
            v = profile.get(c)
            if c in _PROFILE_JSON and v is not None and not isinstance(v, str):
                v = json.dumps(v, ensure_ascii=False)
            vals.append(v)
        conn = db.connect()
        try:
            conn.execute(
                f"INSERT INTO content_profiles(url,{','.join(cols)},updated_at) "
                f"VALUES (?,{','.join('?' for _ in cols)},?) "
                f"ON CONFLICT(url) DO UPDATE SET " +
                ",".join(f"{c}=excluded.{c}" for c in cols) + ",updated_at=excluded.updated_at",
                (url, *vals, _now()),
            )
            conn.commit()
        finally:
            conn.close()

    def _decode(self, d: dict) -> dict:
        for c in _PROFILE_JSON:
            if d.get(c):
                try:
                    d[c] = json.loads(d[c])
                except (ValueError, TypeError):
                    pass
        return d

    def get(self, url: str) -> dict | None:
        conn = db.connect()
        try:
            row = conn.execute("SELECT * FROM content_profiles WHERE url=?", (url,)).fetchone()
            return self._decode(dict(row)) if row else None
        finally:
            conn.close()

    def list(self) -> list[dict]:
        conn = db.connect()
        try:
            rows = conn.execute("SELECT * FROM content_profiles ORDER BY url").fetchall()
            return [self._decode(dict(r)) for r in rows]
        finally:
            conn.close()


class PageTopicRepository:
    """Phase 29 Stage 7.1 — sayfa↔konu (7.2'de doldurulur). Idempotent (UNIQUE url,topic)."""

    def replace_for_url(self, url: str, topics: list[dict]) -> None:
        conn = db.connect()
        try:
            conn.execute("DELETE FROM page_topics WHERE url=?", (url,))
            for t in topics:
                conn.execute(
                    "INSERT OR IGNORE INTO page_topics(url,topic,weight,source,confidence,created_at) "
                    "VALUES (?,?,?,?,?,?)",
                    (url, t["topic"], t.get("weight", 0.0), t.get("source"),
                     t.get("confidence", 0.0), _now()),
                )
            conn.commit()
        finally:
            conn.close()

    def by_topic(self, topic: str) -> list[dict]:
        conn = db.connect()
        try:
            rows = conn.execute("SELECT * FROM page_topics WHERE topic=? ORDER BY weight DESC",
                                (topic,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def for_url(self, url: str) -> list[dict]:
        conn = db.connect()
        try:
            rows = conn.execute("SELECT * FROM page_topics WHERE url=? ORDER BY weight DESC",
                                (url,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


class StrategyRepository:
    def replace_all(self, tasks: list[dict]) -> None:
        conn = db.connect()
        try:
            conn.execute("DELETE FROM strategy_tasks")
            for t in tasks:
                conn.execute(
                    "INSERT INTO strategy_tasks(id,title,category,rationale,data_source,impact,effort,"
                    "priority,status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (_new_id(), t["title"], t.get("category"), t.get("rationale"), t.get("data_source"),
                     t["impact"], t["effort"], t["priority"], "open", _now()),
                )
            conn.commit()
        finally:
            conn.close()

    def list(self) -> list[dict]:
        conn = db.connect()
        try:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM strategy_tasks ORDER BY priority DESC").fetchall()]
        finally:
            conn.close()


class ExperimentRepository:
    def create(self, url: str, area: str, hypothesis: str, change_date: str, baseline: dict,
               name: str | None = None, keyword: str | None = None, change_type: str | None = None) -> dict:
        eid = _new_id()
        ts = _now()
        conn = db.connect()
        try:
            conn.execute(
                "INSERT INTO experiments(id,url,area,hypothesis,change_date,baseline,name,keyword,change_type,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (eid, url, area, hypothesis, change_date, json.dumps(baseline, ensure_ascii=False),
                 name, keyword, change_type, ts, ts),
            )
            conn.commit()
        finally:
            conn.close()
        return self.get(eid)

    def get(self, eid: str) -> dict | None:
        conn = db.connect()
        try:
            row = conn.execute("SELECT * FROM experiments WHERE id=?", (eid,)).fetchone()
            if not row:
                return None
            return self._hydrate(row)
        finally:
            conn.close()

    def list(self) -> list[dict]:
        conn = db.connect()
        try:
            return [self._hydrate(r) for r in conn.execute(
                "SELECT * FROM experiments ORDER BY created_at DESC").fetchall()]
        finally:
            conn.close()

    def set_result(self, eid: str, result: dict, verdict: str) -> None:
        conn = db.connect()
        try:
            conn.execute("UPDATE experiments SET result=?, verdict=?, updated_at=? WHERE id=?",
                         (json.dumps(result, ensure_ascii=False), verdict, _now(), eid))
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _hydrate(row) -> dict:
        d = dict(row)
        d["baseline"] = json.loads(d.get("baseline") or "{}")
        d["result"] = json.loads(d.get("result") or "null")
        return d


STATUSES = ["backlog", "planned", "in_progress", "review", "completed", "rejected"]


class SeoTaskRepository:
    def create(self, t: dict) -> dict:
        tid = _new_id()
        conn = db.connect()
        try:
            conn.execute(
                "INSERT INTO seo_tasks(id,title,description,url,keyword,source,category,impact,effort,"
                "priority,status,agent,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (tid, t["title"], t.get("description"), t.get("url"), t.get("keyword"), t.get("source"),
                 t.get("category"), t.get("impact", 0), t.get("effort", 0), t.get("priority", 0),
                 t.get("status", "backlog"), t.get("agent"), _now()),
            )
            conn.commit()
        finally:
            conn.close()
        return self.get(tid)

    def get(self, tid: str) -> dict | None:
        conn = db.connect()
        try:
            row = conn.execute("SELECT * FROM seo_tasks WHERE id=?", (tid,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["evidence"] = [dict(e) for e in conn.execute(
                "SELECT kind,detail,created_at FROM task_evidence WHERE task_id=? ORDER BY id", (tid,)).fetchall()]
            return d
        finally:
            conn.close()

    def list(self, status: str | None = None) -> list[dict]:
        conn = db.connect()
        try:
            q = "SELECT * FROM seo_tasks"
            p: tuple = ()
            if status:
                q += " WHERE status=?"; p = (status,)
            q += " ORDER BY priority DESC, created_at DESC"
            return [dict(r) for r in conn.execute(q, p).fetchall()]
        finally:
            conn.close()

    def set_status(self, tid: str, status: str) -> bool:
        if status not in STATUSES:
            raise ValueError("Gecersiz durum.")
        conn = db.connect()
        try:
            done = _now() if status == "completed" else None
            cur = conn.execute("UPDATE seo_tasks SET status=?, completed_at=? WHERE id=?",
                               (status, done, tid))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def add_evidence(self, tid: str, kind: str, detail: str) -> None:
        conn = db.connect()
        try:
            conn.execute("INSERT INTO task_evidence(task_id,kind,detail,created_at) VALUES (?,?,?,?)",
                         (tid, kind, detail, _now()))
            conn.commit()
        finally:
            conn.close()

    def exists_from_source(self, title: str) -> bool:
        conn = db.connect()
        try:
            return conn.execute("SELECT 1 FROM seo_tasks WHERE title=? LIMIT 1", (title,)).fetchone() is not None
        finally:
            conn.close()

    def board(self) -> dict:
        tasks = self.list()
        return {s: [t for t in tasks if t["status"] == s] for s in STATUSES}


class AgentRepository:
    def upsert_def(self, key: str, name: str, role: str, description: str,
                   tools: list, system_prompt: str) -> None:
        conn = db.connect()
        try:
            conn.execute(
                "INSERT INTO agent_definitions(key,name,role,description,tools,system_prompt,created_at) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET name=excluded.name,role=excluded.role,"
                "description=excluded.description,tools=excluded.tools,system_prompt=excluded.system_prompt",
                (key, name, role, description, json.dumps(tools, ensure_ascii=False), system_prompt, _now()),
            )
            conn.commit()
        finally:
            conn.close()

    def list_defs(self) -> list[dict]:
        conn = db.connect()
        try:
            rows = conn.execute("SELECT * FROM agent_definitions ORDER BY key").fetchall()
            out = []
            for r in rows:
                d = dict(r); d["tools"] = json.loads(d.get("tools") or "[]"); out.append(d)
            return out
        finally:
            conn.close()

    def get_def(self, key: str) -> dict | None:
        conn = db.connect()
        try:
            r = conn.execute("SELECT * FROM agent_definitions WHERE key=?", (key,)).fetchone()
            if not r:
                return None
            d = dict(r); d["tools"] = json.loads(d.get("tools") or "[]"); return d
        finally:
            conn.close()

    def start_run(self, agent_key: str, task: str, model: str) -> str:
        rid = _new_id()
        conn = db.connect()
        try:
            conn.execute("INSERT INTO agent_runs(id,agent_key,task,status,model,created_at) VALUES (?,?,?,?,?,?)",
                         (rid, agent_key, task, "running", model, _now()))
            conn.commit()
        finally:
            conn.close()
        return rid

    def finish_run(self, rid: str, output: str, duration_ms: float, tokens: int,
                   status: str = "done", error: str | None = None) -> None:
        conn = db.connect()
        try:
            conn.execute("UPDATE agent_runs SET output=?,status=?,duration_ms=?,tokens=?,error=? WHERE id=?",
                         (output, status, duration_ms, tokens, error, rid))
            conn.commit()
        finally:
            conn.close()

    def runs(self, limit: int = 50) -> list[dict]:
        conn = db.connect()
        try:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM agent_runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
        finally:
            conn.close()


CONTENT_STATUSES = ["idea", "brief", "draft", "in_review", "approved", "published", "archived"]


class ContentDocRepository:
    def create(self, title: str, keyword: str | None = None, cluster_id: str | None = None,
               url: str | None = None, body: str = "", status: str = "idea") -> dict:
        did = _new_id()
        ts = _now()
        conn = db.connect()
        try:
            conn.execute(
                "INSERT INTO content_documents(id,title,keyword,cluster_id,url,status,body,seo_score,version,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (did, title, keyword, cluster_id, url, status, body, 0, 1, ts, ts),
            )
            conn.commit()
        finally:
            conn.close()
        return self.get(did)

    def get(self, did: str) -> dict | None:
        conn = db.connect()
        try:
            r = conn.execute("SELECT * FROM content_documents WHERE id=?", (did,)).fetchone()
            return dict(r) if r else None
        finally:
            conn.close()

    def list(self, status: str | None = None) -> list[dict]:
        conn = db.connect()
        try:
            q = "SELECT id,title,keyword,url,status,seo_score,version,updated_at FROM content_documents"
            p: tuple = ()
            if status:
                q += " WHERE status=?"; p = (status,)
            q += " ORDER BY updated_at DESC"
            return [dict(r) for r in conn.execute(q, p).fetchall()]
        finally:
            conn.close()

    def update(self, did: str, fields: dict, snapshot_note: str | None = None) -> dict | None:
        doc = self.get(did)
        if not doc:
            return None
        conn = db.connect()
        try:
            # eski sürümü sakla (body degisiyorsa)
            if snapshot_note is not None or ("body" in fields and fields["body"] != doc["body"]):
                conn.execute(
                    "INSERT INTO content_versions(document_id,version,title,body,seo_score,note,created_at) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (did, doc["version"], doc["title"], doc["body"], doc["seo_score"],
                     snapshot_note or "otomatik", _now()),
                )
            allowed = {"title", "keyword", "cluster_id", "url", "status", "body", "seo_score"}
            sets = {k: v for k, v in fields.items() if k in allowed}
            new_version = doc["version"] + (1 if "body" in sets and sets["body"] != doc["body"] else 0)
            cols = ", ".join(f"{k}=?" for k in sets)
            params = list(sets.values()) + [new_version, _now(), did]
            conn.execute(f"UPDATE content_documents SET {cols}, version=?, updated_at=? WHERE id=?", params)
            conn.commit()
        finally:
            conn.close()
        return self.get(did)

    def delete(self, did: str) -> bool:
        conn = db.connect()
        try:
            cur = conn.execute("DELETE FROM content_documents WHERE id=?", (did,))
            conn.execute("DELETE FROM content_versions WHERE document_id=?", (did,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def versions(self, did: str) -> list[dict]:
        conn = db.connect()
        try:
            return [dict(r) for r in conn.execute(
                "SELECT id,version,title,seo_score,note,created_at FROM content_versions "
                "WHERE document_id=? ORDER BY version DESC", (did,)).fetchall()]
        finally:
            conn.close()

    def version_body(self, did: str, version: int) -> dict | None:
        conn = db.connect()
        try:
            r = conn.execute("SELECT * FROM content_versions WHERE document_id=? AND version=?",
                             (did, version)).fetchone()
            return dict(r) if r else None
        finally:
            conn.close()


class CrawlJobRepository:
    def create(self, domain: str, total: int) -> dict:
        jid = _new_id()
        ts = _now()
        conn = db.connect()
        try:
            conn.execute("INSERT INTO crawl_jobs(id,domain,total,status,started_at,created_at) VALUES (?,?,?,?,?,?)",
                         (jid, domain, total, "running", ts, ts))
            conn.commit()
        finally:
            conn.close()
        return self.get(jid)

    def get(self, jid: str) -> dict | None:
        conn = db.connect()
        try:
            r = conn.execute("SELECT * FROM crawl_jobs WHERE id=?", (jid,)).fetchone()
            return dict(r) if r else None
        finally:
            conn.close()

    def list(self, limit: int = 20) -> list[dict]:
        conn = db.connect()
        try:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM crawl_jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
        finally:
            conn.close()

    def progress(self, jid: str, done: int, failed: int, status: str | None = None) -> None:
        conn = db.connect()
        try:
            if status:
                conn.execute("UPDATE crawl_jobs SET done=?, failed=?, status=? WHERE id=?",
                             (done, failed, status, jid))
            else:
                conn.execute("UPDATE crawl_jobs SET done=?, failed=? WHERE id=?", (done, failed, jid))
            conn.commit()
        finally:
            conn.close()

    def set_status(self, jid: str, status: str) -> None:
        conn = db.connect()
        try:
            fin = _now() if status in ("done", "canceled", "error") else None
            conn.execute("UPDATE crawl_jobs SET status=?, finished_at=COALESCE(?,finished_at) WHERE id=?",
                         (status, fin, jid))
            conn.commit()
        finally:
            conn.close()

    def status_of(self, jid: str) -> str | None:
        conn = db.connect()
        try:
            r = conn.execute("SELECT status FROM crawl_jobs WHERE id=?", (jid,)).fetchone()
            return r[0] if r else None
        finally:
            conn.close()


search_console = SearchConsoleRepository()
analytics = AnalyticsRepository()
imports = ImportLogRepository()
pages = PagesRepository()
competitors = CompetitorRepository()
content = ContentRepository()
content_profiles = ContentProfileRepository()
page_topics = PageTopicRepository()
strategy = StrategyRepository()
experiments = ExperimentRepository()
seo_tasks = SeoTaskRepository()
agents = AgentRepository()
content_docs = ContentDocRepository()
crawl_jobs = CrawlJobRepository()
