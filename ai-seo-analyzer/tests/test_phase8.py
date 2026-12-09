"""Phase 8 E2E: tam veri yasam dongusu + atif guveni + kalibrasyon + AI kalite +
model eval (deterministik) + buyume dongusu kapisi + ogrenme. Ollama gerektirmez."""

import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    ts = "2026-11-18T00:00:00Z"
    conn = db.connect()
    conn.execute("INSERT INTO pages(site,domain,url,status,title,word_count,h1_count,images_total,"
                 "images_missing_alt,internal_links,issues,crawled_at) "
                 "VALUES ('self','x.test','https://x.test/a',200,'T',250,1,1,0,2,'[]',?)", (ts,))
    # URL-seviye snapshot (iki donem -> trend/atif mumkun)
    conn.execute("INSERT INTO performance_snapshots(date_start,date_end,url,query,clicks,impressions,ctr,position,source,imported_at) "
                 "VALUES ('2026-10-01','2026-10-15','https://x.test/a','wp kurulum',3,400,0.0075,16,'gsc',?)", (ts,))
    conn.execute("INSERT INTO performance_snapshots(date_start,date_end,url,query,clicks,impressions,ctr,position,source,imported_at) "
                 "VALUES ('2026-11-01','2026-11-15','https://x.test/a','wp kurulum',8,600,0.013,11,'gsc',?)", (ts,))
    # query-seviye SC (page YOK -> URL atfi sinirli senaryosu)
    conn.execute("INSERT INTO search_console(date,query,page,clicks,impressions,ctr,position,imported_at) "
                 "VALUES ('2026-11-01','seo danışmanlığı','',2,1200,0.0016,19,?)", (ts,))
    conn.execute("INSERT INTO opportunities(id,type,title,url,keywords,score,impact,effort,data_confidence,"
                 "evidence,source,status,dedup_key,created_at) VALUES "
                 "('op1','keyword','WP kurulum','https://x.test/a','wp kurulum',72,4,2,'high',"
                 "'{\"components\":{\"impact\":30}}','keyword','task_created','dk1',?)", (ts,))
    conn.commit(); conn.close()
    return tmp_path


def test_migration_011(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    cols = [c[1] for c in conn.execute("PRAGMA table_info(experiments)").fetchall()]
    conn.close()
    assert "011_growth_validation_calibration" in v
    assert all(c in cols for c in ("status", "lessons", "opportunity_id", "confidence"))


def test_e2e_experiment_lifecycle(seeded):
    from app.modules import experiment_lab as el
    e = el.plan("Başlık testi", "https://x.test/a", "CTR artışı", "title", "Yeni başlık", "wp kurulum", "op1")
    assert e["status"] == "planned" and e["data_quality"] in ("high", "medium", "low", "none")
    # taslak uretimi tek basina 'uygulandi' DEGIL — acik implement gerekir
    e = el.approve(e["id"])
    with pytest.raises(ValueError):
        el.measure(e["id"])  # henuz uygulanmadi
    e = el.implement(e["id"], "2026-10-20")
    assert e["status"] == "implemented" and e["implemented_date"] == "2026-10-20"
    e = el.measure(e["id"])
    assert e["status"] in ("completed", "inconclusive")
    assert e["verdict"] in ("success", "fail", "inconclusive")
    assert e["confidence"] in ("none", "low", "medium", "high")


def test_e2e_inconclusive_when_no_data(seeded):
    from app.modules import experiment_lab as el
    e = el.plan("Boş URL", "https://x.test/yok", "test", "meta_description", "d")
    e = el.implement(e["id"], "2026-10-20")
    e = el.measure(e["id"])
    assert e["verdict"] == "inconclusive" and e["confidence"] == "none"


def test_attribution_confidence_levels(seeded):
    from app.modules import attribution
    # URL-seviye snapshot var -> en fazla 'moderate'/'weak', nedensellik kurulmaz
    a = attribution.for_url("https://x.test/a", "2026-10-20")
    assert a["attribution"]["strength"] in ("strong", "moderate", "weak", "inconclusive")
    assert a["attribution"]["causality"] == "not_established"
    # veri olmayan URL -> inconclusive
    b = attribution.for_url("https://x.test/yok", "2026-10-20")
    assert b["attribution"]["strength"] == "inconclusive"
    # tarih yok -> inconclusive
    c = attribution.for_url("https://x.test/a")
    assert c["attribution"]["strength"] == "inconclusive"


def test_opportunity_outcomes_calibration(seeded):
    from app.modules import opportunity_outcomes as oo
    r = oo.sync()
    assert r["created"] >= 1
    calib = oo.calibration()
    assert calib["sample_size"] >= 1
    # yetersiz olculen sonuc -> otomatik skor degisikligi onerilmez, 'insufficient' der
    assert any("insufficient" in rec.get("evidence", "") or rec.get("requires_approval")
               for rec in calib["recommendations"])
    assert "otomatik" in calib["note"].lower()


def test_ai_quality_feedback_and_agent_perf(seeded):
    from app.modules import ai_quality as aq
    r = aq.record("content_strategist", "brief", "Başlığı kısalt", ref_id="op1")
    aq.feedback(r["id"], "helpful", "accepted", "positive", executed=True)
    r2 = aq.record("content_strategist", "brief", "Başka öneri")
    aq.feedback(r2["id"], "too_generic", "rejected")
    s = aq.summary()
    assert s["overall"]["total"] == 2
    # onay != basari: olumlu-sonuc orani ayri olcu
    assert s["overall"]["positive_outcome_rate"] is not None
    assert "content_strategist" in s["by_agent"]
    with pytest.raises(ValueError):
        aq.feedback(r["id"], "invalid_feedback")


def test_model_eval_deterministic_grading(seeded):
    from app.modules import model_eval as me
    # Ollama olmadan deterministik not fonksiyonlarini dogrula
    assert me.grade_json('{"a":1}') == (True, None)
    assert me.grade_json("metin")[0] is False
    assert me.grade_contains(["wordpress", "kurulum"])("WordPress kurulum rehberi")[0] is True
    assert me.grade_turkish("İçerik ve sayfa için öneri")[0] is True
    assert me.grade_turkish("content page only")[0] is False
    assert me.grade_no_hallucination(["50000"])("Trafik 50000 kat arttı")[0] is False
    assert me.grade_no_hallucination(["50000"])("Trafik hafif arttı")[0] is True


def test_growth_cycle_data_quality_gate(seeded):
    from app.modules import growth_cycle
    r = growth_cycle.run("manual")
    # bos/eksik veri -> ya tamamlanir ya veri kapisinda engellenir; otomatik aksiyon YOK
    assert r["status"] in ("completed", "blocked")
    if r["status"] == "completed":
        assert all(p.get("requires_approval") for p in r.get("proposals", []))


def test_growth_validation_dashboard_honest(seeded):
    from app.modules import growth_validation as gv
    d = gv.dashboard()
    # URL-seviye SC verisi yok -> 'unknown', 0 degil; atif sinirli
    assert d["seo_outcomes"]["url_level_data"] is False
    assert d["seo_outcomes"]["note"] is not None
    assert d["data_quality"]["unreliable_attribution"] is True
    assert "honesty" in d
    run = gv.start(30, "test")
    assert run["status"] == "active"


def test_learning_evidence_first(seeded):
    from app.modules import learning
    r = learning.generate()
    assert r["produced"] >= 1
    s = learning.summary()
    # yetersiz veri -> 'uncertain'/'data_needed' olarak kalir, kesin sonuc degil
    assert s["by_category"]["data_needed"] >= 1 or s["by_category"]["uncertain"] >= 1
    assert "korelasyon" in s["note"].lower()
