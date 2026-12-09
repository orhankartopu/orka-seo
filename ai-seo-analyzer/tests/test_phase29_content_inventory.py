"""Phase 29 Stage 7.1 — Content Inventory testleri (izole SEO_DB).

Crawler extraction testleri AĞ KULLANMAZ: _Extractor doğrudan HTML string ile beslenir.
Profil/envanter testleri izole DB'ye eklenen sayfalarla çalışır. Gerçek kullanıcı verisi
değiştirilmez. Sentetik test başarısı gerçek SEO başarısı DEĞİLDİR.
"""
import os
import uuid

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/p29_cinv_{uuid.uuid4().hex[:8]}.db")

from app import db
from app import crawler
from app import repositories as repo
from app.modules import content as content_mod

db.init_db()

_TS = "2026-11-21T00:00:00+00:00"


def _insert_page(url, **kw):
    import json
    base = dict(site="self", domain="x.com", url=url, status=200, title="Başlık", meta_description="meta",
                h1="H1", h1_count=1, canonical=url, word_count=500, internal_links=3, issues="[]",
                headings=json.dumps({"h2": ["Alt"], "h3": []}), content_excerpt="gövde", indexable=1,
                data_source="crawler")
    base.update(kw)
    conn = db.connect()
    try:
        cols = ",".join(base.keys())
        ph = ",".join("?" for _ in base)
        conn.execute(f"INSERT INTO pages({cols},crawled_at) VALUES ({ph},?)", (*base.values(), _TS))
        conn.commit()
    finally:
        conn.close()


def _sc(page, query, clicks, impressions, position):
    conn = db.connect()
    try:
        conn.execute("INSERT INTO search_console(date,query,page,clicks,impressions,ctr,position,imported_at) "
                     "VALUES (?,?,?,?,?,?,?,?)",
                     ("2026-11-20", query, page, clicks, impressions,
                      clicks / impressions if impressions else 0, position, _TS))
        conn.commit()
    finally:
        conn.close()


# ---------------- Migration 031 ----------------
def test_1_migration_applied():
    conn = db.connect()
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(pages)").fetchall()}
        assert {"headings", "last_modified", "published_at", "indexable",
                "content_excerpt", "data_source", "profiled_at"} <= cols
        tabs = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert {"content_profiles", "page_topics"} <= tabs
    finally:
        conn.close()


# ---------------- Crawler extraction (ağ yok) ----------------
def test_2_extract_h2_h3():
    ex = crawler._Extractor()
    ex.feed("<h1>Ana</h1><h2>İkincil</h2><h3>Üçüncül</h3><h2>İkinci iki</h2><p>metin</p>")
    assert ex.h1s == ["Ana"] and ex.h2s == ["İkincil", "İkinci iki"] and ex.h3s == ["Üçüncül"]


def test_3_extract_excerpt_capped():
    ex = crawler._Extractor()
    ex.feed("<p>" + ("kelime " * 5000) + "</p>")
    assert len(ex.excerpt(8192)) <= 8192 and ex.excerpt()


def test_4_extract_noindex():
    ex = crawler._Extractor()
    ex.feed('<meta name="robots" content="noindex, nofollow"><title>x</title>')
    assert ex.robots_noindex is True


def test_5_extract_dates():
    ex = crawler._Extractor()
    ex.feed('<meta property="article:published_time" content="2024-01-02T10:00:00Z">'
            '<meta property="article:modified_time" content="2025-06-01T10:00:00Z">')
    assert ex.published_at.startswith("2024-01-02") and ex.modified_at.startswith("2025-06-01")


def test_6_extract_time_tag_fallback():
    ex = crawler._Extractor()
    ex.feed('<time datetime="2023-03-03">March</time>')
    assert ex.modified_at.startswith("2023-03-03")


def test_7_script_style_skipped():
    ex = crawler._Extractor()
    ex.feed("<style>.a{color:red}</style><script>var x=1</script><p>gerçek</p>")
    assert "color" not in ex.excerpt() and "gerçek" in ex.excerpt()


# ---------------- Content Profile ----------------
def test_8_profile_basic():
    _insert_page("https://x.com/hizmet")
    _sc("https://x.com/hizmet", "hizmet fiyat", 5, 100, 4.0)
    p = content_mod.build_profile("https://x.com/hizmet", persist=False)
    assert p.get("found", True) is not False
    assert p["search_intent"] in ("ticari", "bilgilendirici", "karma")
    assert p["sc_performance"]["measured"] is True and p["sc_performance"]["clicks"] == 5
    assert p["primary_keyword"] == "hizmet fiyat"


def test_9_profile_missing_metadata_flagged():
    _insert_page("https://x.com/eksik", meta_description="", canonical="", word_count=0,
                 headings='{"h2":[],"h3":[]}', indexable=None, internal_links=0)
    p = content_mod.build_profile("https://x.com/eksik", persist=False)
    for f in ("meta_description", "canonical", "word_count", "headings", "indexable", "internal_links"):
        assert f in p["missing_fields"]
    assert p["data_completeness"] < 1.0


def test_10_profile_no_sc_not_measured():
    _insert_page("https://x.com/nosc")
    p = content_mod.build_profile("https://x.com/nosc", persist=False)
    assert p["sc_performance"]["measured"] is False and p["sc_performance"]["clicks"] == 0
    assert p["primary_keyword"] is None


def test_11_profile_not_found():
    p = content_mod.build_profile("https://x.com/yok", persist=False)
    assert p["found"] is False


def test_12_depth_buckets():
    assert content_mod._depth(0) == "unknown"
    assert content_mod._depth(100) == "thin"
    assert content_mod._depth(500) == "standard"
    assert content_mod._depth(1500) == "deep"


def test_13_freshness_unknown_when_no_date():
    f = content_mod._freshness(None, None)
    assert f["label"] == "unknown" and f["age_days"] is None


def test_14_freshness_stale_old_date():
    f = content_mod._freshness("2000-01-01T00:00:00Z", None)
    assert f["label"] == "stale" and f["age_days"] > 365


def test_15_content_format_article():
    _insert_page("https://x.com/blog/seo-rehberi")
    p = content_mod.build_profile("https://x.com/blog/seo-rehberi", persist=False)
    assert p["content_format"] == "article"


# ---------------- Persistence + idempotency ----------------
def test_16_profile_persist_and_get():
    _insert_page("https://x.com/kalici")
    content_mod.build_profile("https://x.com/kalici", persist=True)
    got = repo.content_profiles.get("https://x.com/kalici")
    assert got and got["search_intent"] and isinstance(got["freshness"], dict)
    assert isinstance(got["sc_performance"], dict)


def test_17_profile_idempotent():
    _insert_page("https://x.com/idem")
    content_mod.build_profile("https://x.com/idem", persist=True)
    content_mod.build_profile("https://x.com/idem", persist=True)
    rows = [r for r in repo.content_profiles.list() if r["url"] == "https://x.com/idem"]
    assert len(rows) == 1


def test_18_build_all_profiles():
    res = content_mod.build_all_profiles(site="self")
    assert res["profiles_built"] >= 1


# ---------------- Inventory ----------------
def test_19_inventory_pagination():
    inv = content_mod.inventory(site="self", limit=2, offset=0)
    assert inv["returned"] <= 2 and inv["total"] >= inv["returned"]
    assert all("missing_fields" in it for it in inv["items"])


def test_20_inventory_reports_profiled_flag():
    _insert_page("https://x.com/invflag")
    content_mod.build_profile("https://x.com/invflag", persist=True)
    inv = content_mod.inventory(site="self", limit=200, offset=0)
    match = [it for it in inv["items"] if it["url"] == "https://x.com/invflag"]
    assert match and match[0]["profiled"] is True


def test_21_duplicate_pages_single_row():
    _insert_page("https://x.com/dup")
    # ikinci kez eklenemez (UNIQUE url); upsert yolu crawler'da. Burada tek satır doğrula.
    conn = db.connect()
    try:
        n = conn.execute("SELECT COUNT(*) FROM pages WHERE url=?", ("https://x.com/dup",)).fetchone()[0]
    finally:
        conn.close()
    assert n == 1


# ---------------- page_topics repo (7.2 hazır tablo) ----------------
def test_22_page_topics_idempotent_replace():
    repo.page_topics.replace_for_url("https://x.com/t", [{"topic": "seo", "weight": 1.0, "source": "det"}])
    repo.page_topics.replace_for_url("https://x.com/t", [{"topic": "seo", "weight": 0.5, "source": "det"},
                                                         {"topic": "wordpress", "weight": 0.3}])
    rows = repo.page_topics.for_url("https://x.com/t")
    assert len(rows) == 2 and {r["topic"] for r in rows} == {"seo", "wordpress"}
