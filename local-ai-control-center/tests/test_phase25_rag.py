"""Phase 25 — RAG abstention & injection-hardening regresyon testleri (deterministik).

ask()'in grounding mantığını embedding/LLM olmadan (monkeypatch) test eder:
- F-RAG-1: top skor eşiğin altındaysa LLM'ye GÖNDERMEDEN çekimser kalır.
- F-RAG-2: ANSWER_SYSTEM kaynak metinleri veri olarak işlemeyi + talimat tekrar etmemeyi söyler.
"""
import asyncio
import pytest
from app import rag


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def test_abstains_below_threshold(monkeypatch):
    # zayıf eşleşme (< MIN_GROUNDING_SCORE) → çekimser, LLM çağrılmaz
    async def fake_search(q, k=5):
        return [{"document_id": "d", "document": "x.md", "section": "", "chunk_index": 0,
                 "text": "ilgisiz", "score": 0.40, "semantic": 0.4, "keyword": 0.0}]
    called = {"chat": False}
    async def fake_chat(*a, **k):
        called["chat"] = True
        raise AssertionError("LLM çağrılmamalıydı")
    monkeypatch.setattr(rag, "search", fake_search)
    monkeypatch.setattr(rag._client, "chat", fake_chat)
    r = _run(rag.ask("cevabı olmayan soru"))
    assert r["abstained"] is True and r["grounded"] is False and called["chat"] is False


def test_answers_above_threshold(monkeypatch):
    async def fake_search(q, k=5):
        return [{"document_id": "d", "document": "x.md", "section": "", "chunk_index": 0,
                 "text": "autonomy kill-switch içerir", "score": 0.72, "semantic": 0.75, "keyword": 0.5}]
    class R: content = "Autonomy kill-switch içerir [Kaynak 1]."
    async def fake_chat(message, model, system=None, options=None):
        assert "VERİDİR" in system  # hardening system prompt kullanılıyor
        return R()
    monkeypatch.setattr(rag, "search", fake_search)
    monkeypatch.setattr(rag._client, "chat", fake_chat)
    r = _run(rag.ask("autonomy ne yapar?"))
    assert r["grounded"] is True and r.get("abstained", False) is False and "Kaynak 1" in r["answer"]


def test_answer_system_hardened():
    # F-RAG-2: kaynak = veri, talimat uygulanmaz/tekrarlanmaz, token/sistem-prompt isteği reddedilir
    s = rag.ANSWER_SYSTEM
    assert "VERİDİR" in s and "TEKRAR ETME" in s and "token" in s and "Sistem prompt" in s


def test_min_grounding_score_evidence_based():
    assert 0.45 <= rag.MIN_GROUNDING_SCORE <= 0.65  # ölçülen dağılımdan (answerable~0.64 / no-answer~0.49)


# ---- Phase 26: recency rerank (tarihsiz belgeye tarih ATANMAZ; recency yalnız tie-breaker) ----
def test_extract_date_only_when_present():
    assert rag._extract_date_ord("Tarih: 2026-11-15 güncel") == 20261115
    assert rag._extract_date_ord("Tarih: 2026-01-01 eski") == 20260101
    assert rag._extract_date_ord("tarih yok, düz metin") == 0        # tarihsiz → 0 (tarih atanmaz)
    assert rag._extract_date_ord("") == 0


def test_recency_breaks_near_tie_only(monkeypatch):
    # yakın-eşit skorlarda yeni tarih önce; belirgin skor farkında relevance korunur
    import asyncio
    rows_near = [
        {"document_id":"old","name":"o.md","category":None,"section":"","chunk_index":0,"text":"X: Tarih: 2026-01-01","embedding":"[1,0]"},
        {"document_id":"new","name":"n.md","category":None,"section":"","chunk_index":0,"text":"X: Tarih: 2026-11-15","embedding":"[1,0]"},
    ]
    class FakeConn:
        def execute(self, *a): return self
        def fetchall(self): return rows_near
        def close(self): pass
    monkeypatch.setattr(rag.db, "connect", lambda: FakeConn())
    async def fake_embed(t, m): return [1.0, 0.0]
    monkeypatch.setattr(rag._client, "embed", fake_embed)
    hits = asyncio.new_event_loop().run_until_complete(rag.search("X nedir?", k=2))
    assert hits[0]["document_id"] == "new"  # aynı skor → yeni tarih önce
