"""Importer ve repository testleri (Ollama gerekmez)."""

import pytest


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    return tmp_path


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def test_import_search_console_english(tmp_db):
    from app import importer
    csv = _write(tmp_db / "sc.csv",
                 "Top queries,Clicks,Impressions,CTR,Position\n"
                 "orhan kartopu,120,2000,6%,3.2\n"
                 "wordpress uzmani,30,1500,2%,12.5\n")
    n = importer.import_search_console(csv)
    assert n == 2
    from app import repositories as repo
    s = repo.search_console.summary()
    assert s["clicks"] == 150 and s["impressions"] == 3500


def test_import_search_console_turkish_headers(tmp_db):
    from app import importer
    csv = _write(tmp_db / "sc_tr.csv",
                 "Sorgu,Tıklamalar,Gösterimler,TO,Pozisyon\n"
                 "seo danışmanlığı,10,900,1,18\n")
    assert importer.import_search_console(csv) == 1
    from app import repositories as repo
    assert repo.search_console.summary()["clicks"] == 10


def test_opportunities_filter(tmp_db):
    from app import importer, repositories as repo
    csv = _write(tmp_db / "sc.csv",
                 "query,clicks,impressions,position\n"
                 "firsat,5,5000,15\n"      # 8-30 arasi, yuksek gosterim -> firsat
                 "zirve,900,9000,1\n")     # konum 1 -> firsat degil
    importer.import_search_console(csv)
    opp = repo.search_console.opportunities()
    names = [o["query"] for o in opp]
    assert "firsat" in names and "zirve" not in names


def test_import_analytics(tmp_db):
    from app import importer, repositories as repo
    csv = _write(tmp_db / "ga.csv",
                 "Date,Channel,Sessions,Users\n"
                 "2026-11-01,Organic Search,120,90\n"
                 "2026-11-01,Direct,40,35\n")
    assert importer.import_analytics(csv) == 2
    assert repo.analytics.summary()["sessions"] == 160
    assert len(repo.analytics.by_channel()) == 2


def test_ctr_parsing(tmp_db):
    from app.importer import _ctr
    assert _ctr("6%") == 0.06
    assert _ctr("0.05") == 0.05
    assert _ctr("%5,2") == 0.052
