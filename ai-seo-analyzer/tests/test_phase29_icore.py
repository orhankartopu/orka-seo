"""Phase 29 Stage 1 — Intelligence Core unit testleri (izole SEO_DB)."""
import os, uuid
os.environ.setdefault("SEO_DB", f"/tmp/claude-501/p29_icore_{uuid.uuid4().hex[:8]}.db")
import pytest
from app import db
from app.modules import intelligence_core as ic

db.init_db()


def test_create_and_read():
    d = ic.create_decision(analysis_type="test:ctr", site_id="s1", task_id="t1",
                           observations=["düşük CTR"], uncertainty="veri az",
                           risks=[{"risk": "mevsimsellik"}], confidence=0.7,
                           confidence_basis={"coverage": "low", "freshness": "recent"})
    assert d["decision_id"].startswith("dec_")
    got = ic.get_decision(d["decision_id"])
    assert got["analysis_type"] == "test:ctr"
    assert got["observations"] == ["düşük CTR"]           # JSON roundtrip
    assert got["risks"] == [{"risk": "mevsimsellik"}]
    assert got["confidence"] == 0.7
    assert got["confidence_basis"]["coverage"] == "low"


def test_grounding_warning_when_no_evidence():
    d = ic.create_decision(analysis_type="test:nogrounding", task_id="tg")
    got = ic.get_decision(d["decision_id"])
    assert "grounding_warning" in got           # kaynaksız kesin iddia uyarısı


def test_idempotency_no_duplicate():
    k = "idem-" + uuid.uuid4().hex[:6]
    a = ic.create_decision(analysis_type="test:idem", task_id="ti", idempotency_key=k)
    b = ic.create_decision(analysis_type="test:idem", task_id="ti", idempotency_key=k,
                           observations=["ikinci çağrı"])
    assert a["decision_id"] == b["decision_id"]  # duplicate üretilmedi
    rows = [x for x in ic.list_decisions(limit=200) if x["decision_id"] == a["decision_id"]]
    assert len(rows) == 1


def test_null_and_uncertainty_supported():
    d = ic.create_decision(analysis_type="test:null", task_id="tn", confidence=None,
                           uncertainty="INSUFFICIENT_DATA")
    got = ic.get_decision(d["decision_id"])
    assert got["confidence"] is None             # uydurma yok
    assert got["uncertainty"] == "INSUFFICIENT_DATA"


def test_evidence_provenance_validation():
    d = ic.create_decision(analysis_type="test:ev", task_id="te")
    ic.add_evidence(d["decision_id"], source_type="search_console", provenance="CONNECTED_SOURCE",
                    source_reference="search_console", evidence_text="6200 gösterim", confidence=0.9)
    got = ic.get_decision(d["decision_id"])
    assert got["evidence"][0]["provenance"] == "CONNECTED_SOURCE"
    assert "grounding_warning" not in got        # artık kanıtı var
    with pytest.raises(ValueError):
        ic.add_evidence(d["decision_id"], source_type="x", provenance="GECERSIZ")


def test_confidence_range_validation():
    with pytest.raises(ValueError):
        ic.create_decision(analysis_type="test:bad", confidence=1.5)


def test_fk_cascade_and_integrity():
    d = ic.create_decision(analysis_type="test:cascade", task_id="tc")
    ic.add_evidence(d["decision_id"], source_type="s", provenance="SYSTEM_OBSERVATION", evidence_text="x")
    ic.link_source(d["decision_id"], "behavioral_decisions", "bref1")
    conn = db.connect()
    try:
        conn.execute("DELETE FROM oracle_decisions WHERE decision_id=?", (d["decision_id"],))
        conn.commit()
        ev = conn.execute("SELECT count(*) FROM oracle_decision_evidence WHERE decision_id=?",
                          (d["decision_id"],)).fetchone()[0]
        lk = conn.execute("SELECT count(*) FROM oracle_decision_links WHERE decision_id=?",
                          (d["decision_id"],)).fetchone()[0]
        assert ev == 0 and lk == 0               # ON DELETE CASCADE (foreign_keys=ON)
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
    finally:
        conn.close()


def test_provenance_separation_model_vs_connected():
    """Model çıkarımı ile gerçek kaynak AYRI provenance ile kaydedilir."""
    d = ic.create_decision(analysis_type="test:prov", task_id="tp")
    ic.add_evidence(d["decision_id"], source_type="sc", provenance="CONNECTED_SOURCE", evidence_text="gerçek")
    ic.add_evidence(d["decision_id"], source_type="llm", provenance="MODEL_INFERENCE", evidence_text="çıkarım")
    provs = {e["provenance"] for e in ic.get_decision(d["decision_id"])["evidence"]}
    assert provs == {"CONNECTED_SOURCE", "MODEL_INFERENCE"}
