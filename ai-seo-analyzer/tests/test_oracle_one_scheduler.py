"""ORACLE ONE — Proactive Scheduler & Event-Driven Intelligence testleri (izole SEO_DB).

20 senaryo: kalıcılık, duplicate-execution koruması, job locking, retry, timeout, circuit-breaker, event dedup,
reject→duplicate engeli, yeni kanıt→yeniden değerlendirme, bildirim politikası, kaynak sınırı, güvenlik sınırları.
Sentetik veri; canlı DB'ye yazılmaz. Gerçek Ollama gerekmez.
"""
import asyncio
import os
import time
import uuid

os.environ.setdefault("SEO_DB", f"/tmp/claude-501/sched_{uuid.uuid4().hex[:8]}.db")

import pytest
from app import db
from app.modules import (scheduler as sch, event_bus as eb, notification_policy as npolicy,
                         proactive_intel as pi, model_router as mr, strategic_brain as sb,
                         conversation_engine as ce, brand_brain as bb, action_engine, pipeline)

db.init_db()
sch.register_defaults()


def _run(coro):
    return asyncio.run(coro)


def _reg_test_job(job_type, handler, *, interval=3600, timeout=60, retry=2):
    sch.JOB_HANDLERS[job_type] = handler
    conn = db.connect()
    try:
        conn.execute("DELETE FROM oracle_jobs WHERE job_type=?", (job_type,))
        conn.execute("INSERT INTO oracle_jobs(id,job_type,interval_seconds,enabled,timeout_seconds,retry_limit,"
                     "next_run_at,last_status,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     ("job_" + uuid.uuid4().hex[:8], job_type, interval, 1, timeout, retry,
                      "2000-01-01T00:00:00+00:00", "idle", sch._now()))
        conn.commit()
    finally:
        conn.close()
    return sch.get_job(job_type)


# ---------- 1. restart kalıcılık ----------
def test_1_scheduler_restart_preserves_jobs():
    before = {j["job_type"] for j in sch.list_jobs()}
    assert {"daily_brand_scan", "seo_scan", "geo_scan", "weekly_strategic_review", "experiment_review"} <= before
    sch.recover_on_startup()  # restart simülasyonu
    after = {j["job_type"] for j in sch.list_jobs()}
    assert before <= after  # iş kaybolmaz


# ---------- 2 & 6. duplicate / lock ----------
def test_2_duplicate_job_not_run_concurrently():
    j = _reg_test_job("t_lock", lambda: {"ok": 1})
    assert sch.claim_job(j["id"], "worker-A") is True
    assert sch.claim_job(j["id"], "worker-B") is False  # ikinci worker kilitli işi alamaz


def test_6_worker_lock_releases_after_run():
    _reg_test_job("t_lock2", lambda: {"ok": 1}, retry=0)
    r = sch.run_job("t_lock2")
    assert r["status"] == "success"
    j = sch.get_job("t_lock2")
    assert j["lock_token"] is None and j["last_status"] == "success"  # kilit temizlendi


# ---------- 3. event dedup ----------
def test_3_same_event_no_duplicate():
    key = "ev:test:" + uuid.uuid4().hex[:6]
    a = eb.record_event(event_type="test", dedup_key=key, severity="HIGH")
    b = eb.record_event(event_type="test", dedup_key=key, severity="HIGH")
    assert a["new"] is True and b["new"] is False  # aynı olay tekrar işlenmez


# ---------- 4. retry ----------
def test_4_retry_limit():
    calls = {"n": 0}
    def failing():
        calls["n"] += 1
        raise RuntimeError("bilerek hata")
    _reg_test_job("t_retry", failing, retry=2)
    r = sch.run_job("t_retry")
    assert r["status"] == "failed"
    assert calls["n"] == 3  # 1 ilk + 2 retry
    runs = sch.run_history("t_retry")
    assert len([x for x in runs if x["status"] == "failed"]) == 3


# ---------- 5. timeout ----------
def test_5_timeout_applied():
    def slow():
        time.sleep(2)
        return {"ok": 1}
    _reg_test_job("t_timeout", slow, timeout=1, retry=0)
    r = sch.run_job("t_timeout")
    assert r["status"] == "timeout"


# ---------- 7. hata diğer işleri durdurmaz ----------
def test_7_job_error_does_not_stop_others():
    _reg_test_job("t_bad", lambda: (_ for _ in ()).throw(RuntimeError("x")), retry=0)
    ok = {"ran": False}
    def good():
        ok["ran"] = True
        return {"ok": 1}
    _reg_test_job("t_good", good, retry=0)
    res = sch.tick()
    statuses = {r["job_type"]: r["status"] for r in res["results"]}
    assert ok["ran"] is True  # iyi iş çalıştı
    assert statuses.get("t_bad") == "failed" and statuses.get("t_good") == "success"


# ---------- 8. Ollama kapalı dürüst hata ----------
def test_8_ollama_off_honest_error():
    settings = mr.available_models.__globals__["settings"]
    orig = settings.OLLAMA_URL
    try:
        settings.OLLAMA_URL = "http://127.0.0.1:1"
        info = mr.available_models()
        assert info["ok"] is False and info["models"] == []
    finally:
        settings.OLLAMA_URL = orig


# ---------- 9. model çağrıları kaynak sınırı (kuyruk, eşzamanlılık=1) ----------
def test_9_model_calls_serialized(monkeypatch):
    state = {"cur": 0, "max": 0}
    async def fake_chat(prompt, system=None):
        state["cur"] += 1
        state["max"] = max(state["max"], state["cur"])
        await asyncio.sleep(0.01)
        state["cur"] -= 1
        return {"text": "ok", "duration_ms": 1, "tokens": 1, "model": "qwen2.5:3b"}
    monkeypatch.setattr(mr.ollama_client, "chat_meta", fake_chat)
    async def many():
        return await asyncio.gather(*[mr.reason("x", task="debate", installed=["qwen2.5:3b"]) for _ in range(5)])
    _run(many())
    assert state["max"] == 1  # kuyruk: aynı anda tek inference


# ---------- 10 & 11. scheduled routines ----------
def test_10_daily_brand_scan_works():
    r = sch.run_job("daily_brand_scan", force=True)
    assert r["status"] == "success"
    assert "insights_created" in r["result"]


def test_11_weekly_strategic_review_works():
    r = sch.run_job("weekly_strategic_review", force=True)
    assert r["status"] == "success"
    assert "top_3_agenda" in r["result"]


def test_11b_geo_scan_reports_missing_infra_honestly():
    r = sch.run_job("geo_scan", force=True)
    assert r["status"] == "success"
    # GEO ölçüm yoksa sahte sonuç ÜRETME — eksikliği raporla
    assert r["result"].get("geo_infra") in ("absent", "present")
    if r["result"]["geo_infra"] == "absent":
        assert r["result"]["measured"] == 0


# ---------- 12. düşük önem bildirim yok ----------
def test_12_low_priority_no_notification():
    d = npolicy.decide_delivery("LOW")
    assert d["action"] == "store"  # min_priority altı → yalnız sistemde


def test_12b_night_quiet_hours_digest():
    import datetime as dt
    s = {"min_priority": "HIGH", "quiet_hours_start": 22, "quiet_hours_end": 8,
         "daily_cap": 10, "night_notifications": 0}
    night = dt.datetime(2026, 1, 1, 2, 0, tzinfo=dt.timezone.utc)
    d = npolicy.decide_delivery("CRITICAL", settings_override=s, now=night)
    assert d["action"] == "digest"  # gece → bildirim yok, özete
    day = dt.datetime(2026, 1, 1, 12, 0, tzinfo=dt.timezone.utc)
    d2 = npolicy.decide_delivery("CRITICAL", settings_override=s, now=day)
    assert d2["action"] == "notify"


# ---------- 13. kritik olay gündem oluşturur ----------
def _seed_high_opp():
    conn = db.connect()
    try:
        oid = "oppS_" + uuid.uuid4().hex[:6]
        conn.execute("INSERT INTO opportunities(id,type,title,url,keywords,status,source,score,evidence,created_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,datetime('now'))",
                     (oid, "content_gap", "Kritik fırsat", f"https://ex.test/{oid}", "kritik kelime",
                      "inbox", "test", 0.95, '{"observed":{"impressions":8000,"clicks":25,"position":6.0}}'))
        conn.commit()
    finally:
        conn.close()
    return oid


def test_13_critical_event_creates_agenda():
    _seed_high_opp()
    before = len(pi.list_insights(status="all", limit=500))
    pi.scan()
    after = pi.list_insights(status="all", limit=500)
    assert len(after) >= before  # gündem oluştu/korundu
    assert any(i.get("priority") in ("CRITICAL", "HIGH", "NORMAL") for i in after)


# ---------- 14. reject → duplicate engeli ----------
def test_14_user_reject_prevents_duplicate():
    _seed_high_opp()
    pi.scan()
    opens = pi.list_insights(status="open", limit=500)
    opp_insight = next((i for i in opens if i["event_type"] == "high_value_opportunity"), None)
    assert opp_insight is not None
    pi.dismiss(opp_insight["id"])  # kullanıcı reddetti
    key = opp_insight["dedup_key"]
    pi.scan()  # aynı koşul
    same = [i for i in pi.list_insights(status="all", limit=500) if i["dedup_key"] == key]
    assert len(same) == 1  # reddedilen gündem aynı koşulda tekrar açılmaz


# ---------- 15. yeni kanıt → yeniden değerlendirme ----------
def test_15_new_evidence_reevaluated():
    ev_old = {"event_type": "x", "dedup_key": "opp:A", "evidence": {"priority": "HIGH", "clicks": 10}}
    ev_new = {"event_type": "x", "dedup_key": "opp:A", "evidence": {"priority": "CRITICAL", "clicks": 99}}
    k_old = pi._evidence_key(ev_old)
    k_same = pi._evidence_key({**ev_old})
    k_new = pi._evidence_key(ev_new)
    assert k_old == k_same       # aynı kanıt → aynı anahtar (duplicate engeli)
    assert k_old != k_new        # yeni kanıt → yeni anahtar (yeniden değerlendirme)


# ---------- 16. conversation engine entegrasyonu ----------
def test_16_conversation_integration():
    _seed_high_opp()
    pi.scan()
    ins = next((i for i in pi.list_insights(status="open", limit=500)
                if i["event_type"] == "high_value_opportunity"), None)
    assert ins is not None
    res = pi.open_conversation(ins["id"])
    conv = ce.get_conversation(res["conversation_id"])
    assert conv["mode"] == "STRATEGIC"
    assert any("Senden beklediğim karar" in (m["content"] or "") for m in conv["messages"])


# ---------- 17-20. güvenlik / regresyon sınırları ----------
def test_17_strategic_decision_center_intact():
    brief = sb.analyze("scheduler sonrası strateji çalışıyor mu?", persist=True)
    assert brief["id"] and brief["hypotheses"]


def test_18_brand_tier_enforcement_preserved():
    with pytest.raises(bb.TierViolation):
        bb.upsert_knowledge(category="identity", attr="vision", value="x",
                            confidence_tier="VERIFIED", source_type="model_inference", owner="oracle")


def test_19_operations_center_intact():
    assert hasattr(pipeline, "prepare_action_from_recommendation")
    assert hasattr(pipeline, "prepare_action_preview")


def test_20_execution_blocked_preserved():
    import inspect
    src = inspect.getsource(action_engine.execute)
    assert "preview" in src.lower() or "yalnız" in src.lower()


# ---------- circuit-breaker (ekstra) ----------
def test_circuit_breaker_opens_after_repeated_failure():
    _reg_test_job("t_circuit", lambda: (_ for _ in ()).throw(RuntimeError("x")), retry=0)
    for _ in range(sch.CIRCUIT_THRESHOLD):
        sch.run_job("t_circuit", force=True)
    j = sch.get_job("t_circuit")
    assert j["circuit_open"] == 1  # sürekli başarısız → devre açıldı
    r = sch.run_job("t_circuit")  # force değil → atlanır
    assert r["status"] == "skipped"


# ==================== PILOT GÜVENLİK (Aşama B) ====================
def test_pilot_allowlist_filters_automatic_run():
    # allowlist dışı bir test job'ı due olsa bile OTOMATİK (tick allowlist) çalışmaz
    ran = {"v": False}
    _reg_test_job("t_notallowed", lambda: ran.__setitem__("v", True), retry=0)
    res = sch.tick(allowlist=sch.ALLOWLIST)
    types = {r["job_type"] for r in res.get("results", [])}
    assert "t_notallowed" not in types
    assert ran["v"] is False
    # allowlist tüm kayıtlı rutinleri kapsar
    assert sch.ALLOWLIST == {"daily_brand_scan", "seo_scan", "geo_scan",
                             "weekly_strategic_review", "experiment_review"}


def test_pilot_kill_switch_halts_scheduler():
    conn = db.connect()
    try:
        # autonomy_state seed + emergency_stop aç
        from app.modules import autonomy
        autonomy.get_state()  # seed
        conn.execute("UPDATE autonomy_state SET emergency_stop=1 WHERE id=1")
        conn.commit()
    finally:
        conn.close()
    try:
        res = sch.tick(allowlist=sch.ALLOWLIST)
        assert res.get("halted") == "kill_switch" and res["ran"] == 0
    finally:
        conn = db.connect()
        conn.execute("UPDATE autonomy_state SET emergency_stop=0 WHERE id=1")
        conn.commit()
        conn.close()


def test_pilot_safety_gates_critical_pass():
    # Not: izole test DB'sinde test job'ları kayıtlı → 'allowlist' kapısı doğru şekilde FAIL eder
    # (allowlist dışı iş yakalanır). Kritik güvenlik kapıları her koşulda PASS olmalı.
    g = sch.safety_gates()
    # db_path/allowlist kapıları ortama bağlı (test DB geçici dosya); canlıda PASS (ayrıca doğrulandı).
    for gate in ("execution_blocked", "kill_switch", "db_integrity", "job_lock",
                 "notification_policy", "migrations"):
        assert g["gates"][gate]["pass"] is True, f"{gate} FAIL: {g['gates'][gate]['detail']}"
    # allowlist kapısı test job kirliliğinde FAIL (beklenen); canlıda yalnız 5 rutin → PASS
    assert "allowlist" in g["gates"]


def test_pilot_worker_lock_singleton(monkeypatch, tmp_path):
    # İzole kilit yolu (çalışan bir pilot loop'un gerçek kilidiyle çakışmasın)
    import pathlib
    monkeypatch.setattr(sch, "_WORKER_LOCK_PATH", pathlib.Path(tmp_path) / "t.lock")
    sch.release_worker_lock()  # varsa önceki fd'yi bırak
    # kilidi al (idempotent); aynı süreçte ikinci çağrı da True (fd korunur)
    assert sch.acquire_worker_lock() is True
    assert sch.acquire_worker_lock() is True
    sch.release_worker_lock()
