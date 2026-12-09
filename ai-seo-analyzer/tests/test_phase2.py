"""Phase 2: site intelligence, keyword 2.0, growth 2.0 (ag gerektirmeyen kisimlar)."""

import pytest


@pytest.fixture
def db_seeded(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    ts = "2026-11-18T00:00:00Z"
    conn = db.connect()
    for url, title in [("https://x.test/a", "WordPress Kurulumu"), ("https://x.test/b", "SEO Danismanligi")]:
        conn.execute("INSERT INTO pages(site,domain,url,status,title,meta_description,h1,h1_count,canonical,"
                     "word_count,images_total,images_missing_alt,internal_links,issues,crawled_at) "
                     "VALUES ('self','x.test',?,200,?,'','H',1,?,400,1,0,2,'[]',?)", (url, title, url, ts))
    for q, cl, im, pos in [("wordpress kurulumu", 30, 2000, 11.0), ("wordpress site kurulumu", 20, 1500, 9.0),
                           ("seo danismanligi", 5, 900, 20.0)]:
        conn.execute("INSERT INTO search_console(query,clicks,impressions,ctr,position,imported_at) "
                     "VALUES (?,?,?,?,?,?)", (q, cl, im, 0.01, pos, ts))
    conn.commit(); conn.close()
    return tmp_path


def test_migrations_phase2(db_seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    conn.close()
    assert {"004_site_intelligence", "005_growth_keyword"} <= v


def test_robots_parse():
    from app.modules.siteintel import _parse_robots
    r = _parse_robots("User-agent: *\nDisallow: /wp-admin/\nSitemap: https://x.test/sitemap.xml")
    assert r["sitemaps"] == ["https://x.test/sitemap.xml"]
    assert "/wp-admin/" in r["disallow"]


def test_sitemap_parse():
    from app.modules.siteintel import _parse_sitemap
    xml = '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' \
          '<url><loc>https://x.test/a</loc></url><url><loc>https://x.test/b</loc></url></urlset>'
    out = _parse_sitemap(xml)
    assert len(out["urls"]) == 2 and out["children"] == []
    idx = '<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' \
          '<sitemap><loc>https://x.test/sm1.xml</loc></sitemap></sitemapindex>'
    out2 = _parse_sitemap(idx)
    assert out2["children"] == ["https://x.test/sm1.xml"]


def test_keyword_clustering(db_seeded):
    from app.modules import keywords2
    res = keywords2.build()
    assert res["clusters"] >= 1
    cl = keywords2.clusters()
    # "wordpress kurulumu" ve "wordpress site kurulumu" ayni cluster'da olmali
    wp = [c for c in cl if any("wordpress" in m["query"] for m in c["members"])]
    assert wp and any(len(c["members"]) >= 2 for c in wp)


def test_intent_classification():
    from app.modules.keywords2 import classify_intent
    assert classify_intent("wordpress site kurulumu") == "ticari"
    assert classify_intent("seo nedir") == "bilgilendirici"


def test_growth_snapshots_and_compare(db_seeded, tmp_path):
    from app.modules import growth
    (tmp_path / "a.csv").write_text("Top queries,Clicks,Impressions,CTR,Position\nx,10,100,5%,5\ny,5,80,2%,8\n", encoding="utf-8")
    (tmp_path / "b.csv").write_text("Top queries,Clicks,Impressions,CTR,Position\nx,20,120,7%,4\nz,8,90,3%,6\n", encoding="utf-8")
    assert growth.import_snapshot(tmp_path / "a.csv", "2026-10-01", "2026-10-31") == 2
    assert growth.import_snapshot(tmp_path / "b.csv", "2026-11-01", "2026-11-30") == 2
    assert growth.trend()["has_data"] is True
    cmp = growth.compare("2026-10-01", "2026-11-01")
    growing = {g["query"] for g in cmp["growing_keywords"]}
    assert "x" in growing  # 10 -> 20
    assert any(q["query"] == "z" for q in cmp["new_keywords"])
    assert any(q["query"] == "y" for q in cmp["lost_keywords"])
