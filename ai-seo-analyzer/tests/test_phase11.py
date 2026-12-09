"""Phase 11 E2E: AI Action Engine — lifecycle, dedup, priority, tool-registry validation,
approval (payload-bound), safe execution (preview-only gate, idempotency), verification.
Ollama gerektirmez (plan fallback'e düşer)."""

import asyncio
import pytest


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    from app import config, db
    from app import ollama_client
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")

    # Testler yerel modele BAĞIMLI OLMASIN: planner deterministik fallback'e düşsün.
    async def _no_ollama(*a, **k):
        raise ollama_client.OllamaError("test: ollama devre dışı")
    monkeypatch.setattr(ollama_client, "chat_meta", _no_ollama)

    db.init_db()
    ts = "2026-11-18T00:00:00Z"
    conn = db.connect()
    conn.execute("INSERT INTO pages(site,domain,url,status,title,word_count,h1_count,images_total,"
                 "images_missing_alt,internal_links,issues,crawled_at) "
                 "VALUES ('self','x.test','https://x.test/a',200,'Eski Başlık',250,1,1,0,2,'[]',?)", (ts,))
    conn.execute("INSERT INTO opportunities(id,type,title,url,keywords,score,impact,effort,data_confidence,"
                 "evidence,source,status,dedup_key,created_at) VALUES "
                 "('op1','technical','Title çok uzun','https://x.test/a','wp',72,4,2,'high','{}','technical','inbox','dk1',?)", (ts,))
    conn.commit(); conn.close()
    return tmp_path


def test_migration_013(seeded):
    from app import db
    conn = db.connect()
    v = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    assert "013_action_engine" in v and {"actions", "action_events"} <= tbls


def test_discover_and_priority(seeded):
    from app.modules import action_engine as ae
    r = ae.discover()
    assert r["created"] >= 1
    acts = ae.list_actions()
    assert acts and acts[0]["priority"] in ("critical", "high", "medium", "low")
    assert acts[0]["priority_score"] > 0  # deterministik skor


def test_dedup_merges_same_url_category(seeded):
    from app.modules import action_engine as ae
    ae.discover()
    n1 = len(ae.list_actions())
    ae.discover()  # tekrar: aynı url+kategori → birleşir, yeni oluşmaz
    n2 = len(ae.list_actions())
    assert n2 == n1


def test_plan_tool_registry_validation(seeded):
    from app.modules import action_engine as ae
    # kayıtsız araç içeren plan reddedilir
    assert ae._validate_plan('{"steps":[{"tool":"rm_rf","description":"x"}],"risk":"low"}') is None
    assert ae._validate_plan('not json') is None
    # kayıtlı araç kabul
    ok = ae._validate_plan('{"problem":"p","objective":"o","steps":[{"tool":"get_page_data","description":"d"}],"risk":"low"}')
    assert ok and ok["steps"][0]["tool"] == "get_page_data"


def test_invalid_state_transition_rejected(seeded):
    from app.modules import action_engine as ae
    ae.discover()
    aid = ae.list_actions()[0]["id"]
    with pytest.raises(ValueError):
        ae._transition(aid, "COMPLETED")  # DISCOVERED → COMPLETED geçersiz


def test_execute_requires_approval_and_preview_only_gate(seeded):
    from app.modules import action_engine as ae
    ae.discover()
    aid = ae.list_actions()[0]["id"]  # seo_title_update = preview_only
    asyncio.run(ae.plan(aid)); ae.preview(aid)
    with pytest.raises(ValueError):          # onaysız yürütme
        asyncio.run(ae.execute(aid))
    ae.approve(aid)
    with pytest.raises(ValueError):          # preview_only yürütülemez
        asyncio.run(ae.execute(aid))


def test_full_lifecycle_content_draft(seeded):
    from app.modules import action_engine as ae
    aid = ae._create("content_intelligence", "https://uniq.test/z", "content_draft_create",
                     "Yeni taslak", "genişlet", {"url": "https://uniq.test/z", "keyword": "wp"}, {},
                     ae._priority(80, 60, 80, 20, 10), "medium", 0.8)
    asyncio.run(ae.plan(aid)); ae.preview(aid); ae.approve(aid)
    res = asyncio.run(ae.execute(aid))
    assert res["status"] == "COMPLETED"
    assert res["verification"]["verdict"] == "VERIFIED"
    # yürütme ≠ yayınlama: taslak yayınlanmadı
    assert res["execution"]["result"]["published"] is False
    # idempotency: tekrar yürütme engellenir (terminal)
    with pytest.raises(ValueError):
        asyncio.run(ae.execute(aid))
    # append-only timeline
    evs = [e["event_type"] for e in ae.timeline(aid)]
    assert "EXECUTION_COMPLETED" in evs and "VERIFICATION_COMPLETED" in evs and "COMPLETED" in evs


def test_payload_tamper_invalidates_approval(seeded):
    from app.modules import action_engine as ae
    aid = ae._create("content_intelligence", "https://uniq.test/y", "backup_action",
                     "Yedek", "rutin", {}, {}, ae._priority(50, 50, 90, 10, 5), "low", 0.9)
    asyncio.run(ae.plan(aid)); ae.preview(aid); ae.approve(aid)
    ae._set(aid, payload_hash="TAMPERED")   # payload değişimi simülasyonu
    with pytest.raises(ValueError):
        asyncio.run(ae.execute(aid))
    assert ae.get(aid)["status"] == "NEEDS_REVIEW"  # onay geçersiz


def test_rejected_not_executed(seeded):
    from app.modules import action_engine as ae
    ae.discover()
    aid = ae.list_actions()[0]["id"]
    asyncio.run(ae.plan(aid)); ae.preview(aid); ae.reject(aid)
    assert ae.get(aid)["status"] == "REJECTED"
    with pytest.raises(ValueError):
        asyncio.run(ae.execute(aid))


def test_registry_declares_honest_execution_modes(seeded):
    from app.modules import action_engine as ae
    reg = ae.registry()
    modes = {t: v["execution"] for t, v in reg["action_types"].items()}
    assert modes["content_draft_create"] == "fully_supported"
    assert modes["seo_title_update"] == "preview_only"  # WordPress yayını yok — dürüst
    assert all(tool in reg["tools"] for tool in ("get_page_data", "create_content_draft"))


def test_actions_endpoints(seeded):
    from app import config, db
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        assert client.post("/actions/discover").status_code == 200
        assert client.get("/actions").status_code == 200
        assert client.get("/actions/summary").status_code == 200
        reg = client.get("/actions/registry")
        assert reg.status_code == 200 and "action_types" in reg.json()
