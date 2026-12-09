"""Yeni SEO modullerinin saf (ag gerektirmeyen) testleri."""

import pytest


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    return tmp_path


HTML = """
<html><head><title>WordPress Site Kurulumu</title>
<meta name="description" content="Profesyonel wordpress kurulumu hizmeti">
<link rel="canonical" href="https://x.test/wp"></head>
<body><h1>WordPress Kurulumu</h1>
<p>Bu sayfa wordpress site kurulumu hakkinda bilgi verir ve hizmet sunar.</p>
<a href="/iletisim">iletisim</a><a href="https://baska.test/x">dis</a>
<img src="a.png" alt="resim"><img src="b.png">
<script>var x=1;</script></body></html>
"""


def test_extractor():
    from app.crawler import _Extractor
    ex = _Extractor()
    ex.feed(HTML)
    assert ex.title == "WordPress Site Kurulumu"
    assert "profesyonel" in ex.meta_description.lower()
    assert ex.canonical.endswith("/wp")
    assert ex.h1s == ["WordPress Kurulumu"]
    assert len(ex.links) == 2
    assert len(ex.images) == 2
    assert ex.word_count > 5
    missing = sum(1 for _, alt in ex.images if not (alt or "").strip())
    assert missing == 1  # b.png alt yok


def test_issues_detection():
    from app.crawler import _issues
    page = {"status": 200, "redirect_to": None, "title": "", "meta_description": "",
            "h1_count": 0, "images_missing_alt": 2, "word_count": 50, "canonical": ""}
    iss = _issues(page)
    assert "title yok" in iss and "H1 yok" in iss and "canonical yok" in iss
    assert any("alt yok" in i for i in iss)


def test_text_overlap():
    from app.modules import text
    assert text.overlap("wordpress kurulumu", "wordpress site kurulumu") > 0.3
    assert text.overlap("elma armut", "bilgisayar") == 0.0


def test_content_and_strategy(tmp_db):
    from app import db, repositories as repo
    from app.modules import content, strategy
    ts = "2026-11-18T00:00:00Z"
    conn = db.connect()
    conn.execute(
        "INSERT INTO pages(site,domain,url,status,title,meta_description,h1,h1_count,canonical,"
        "word_count,images_total,images_missing_alt,internal_links,issues,crawled_at) "
        "VALUES ('self','x.test','https://x.test/wp',200,'WordPress Kurulumu','',' ',0,'',400,1,1,2,'[\"H1 yok\"]',?)",
        (ts,))
    conn.commit(); conn.close()
    # SC verisi
    repo_conn = db.connect()
    for q, cl, im, pos in [("wordpress kurulumu", 30, 2000, 11.0), ("seo danismanligi", 2, 1500, 20.0)]:
        repo_conn.execute("INSERT INTO search_console(query,clicks,impressions,ctr,position,imported_at) "
                          "VALUES (?,?,?,?,?,?)", (q, cl, im, 0.01, pos, ts))
    repo_conn.commit(); repo_conn.close()

    res = content.analyze_all()
    assert res["analyzed"] == 1
    analyses = repo.content.list()
    assert analyses and analyses[0]["intent"] in ("ticari", "bilgilendirici", "karma")
    # strateji gorevleri uretilsin
    tasks = strategy.build()
    assert len(tasks) >= 1
    assert all("priority" in t for t in tasks)


def test_experiment_flow(tmp_db):
    from app import db, repositories as repo
    from app.modules import experiments
    ts = "2026-11-18T00:00:00Z"
    conn = db.connect()
    conn.execute("INSERT INTO search_console(query,page,clicks,impressions,ctr,position,imported_at) "
                 "VALUES ('x','https://x.test/wp',10,500,0.02,8.0,?)", (ts,))
    conn.commit(); conn.close()
    exp = experiments.create("https://x.test/wp", "title", "yeni title", "2026-11-10")
    assert exp["baseline"]["clicks"] == 10
    done = experiments.evaluate(exp["id"])
    assert done["verdict"] in ("success", "fail", "inconclusive")
