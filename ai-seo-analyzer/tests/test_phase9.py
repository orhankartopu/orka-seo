"""Phase 9 E2E: güvenli mobil bağlantı — LAN mode, pairing, cihaz token, revoke,
rate limit, subnet kontrolü + /net uçları. Ağ gerektirmez (fonksiyon + TestClient)."""

import time
import pytest


@pytest.fixture
def netsec(tmp_path, monkeypatch):
    from app.modules import net_security as ns
    # paylaşımlı dosyaları izole et
    monkeypatch.setattr(ns, "_DEVICES", tmp_path / "devices.json")
    monkeypatch.setattr(ns, "_PAIRING", tmp_path / "pairing.json")
    monkeypatch.setattr(ns, "_NET_AUDIT", tmp_path / "net_audit.log")
    ns._PAIR_ATTEMPTS.clear()
    return ns


def test_ip_classification(netsec):
    assert netsec.is_loopback("127.0.0.1")
    assert netsec.is_loopback("testclient")  # in-process ASGI
    assert not netsec.is_loopback("192.168.1.5")
    assert netsec.is_private("192.168.1.5")
    assert netsec.is_private("10.0.0.3")
    assert not netsec.is_private("8.8.8.8")  # public → reddedilir


def test_pairing_lifecycle(netsec):
    code = netsec.create_pairing_code()["code"]
    assert len(code) == 6
    res = netsec.pair(code, "Test iPhone", "192.168.1.10")
    assert res["token"] and res["device_id"]
    # token doğrulanır
    d = netsec.verify_token(res["token"])
    assert d and d["name"] == "Test iPhone"
    # yanlış token reddedilir
    assert netsec.verify_token("wrong") is None
    # tek kullanımlık: aynı kod ikinci kez çalışmaz
    with pytest.raises(PermissionError):
        netsec.pair(code, "Başka", "192.168.1.10")


def test_wrong_and_expired_code(netsec):
    netsec.create_pairing_code()
    with pytest.raises(PermissionError):
        netsec.pair("000000", "X", "192.168.1.10")
    # süresi dolmuş kod
    import json
    netsec._PAIRING.write_text(json.dumps({"code_sha256": netsec._hash("123456"),
                                           "expires_at": time.time() - 1, "used": False}))
    with pytest.raises(PermissionError):
        netsec.pair("123456", "X", "192.168.1.10")


def test_revoke(netsec):
    code = netsec.create_pairing_code()["code"]
    res = netsec.pair(code, "iPhone", "192.168.1.10")
    assert netsec.verify_token(res["token"])
    assert len(netsec.list_devices()) == 1
    assert netsec.revoke_device(res["device_id"]) is True
    # revoke sonrası token geçersiz
    assert netsec.verify_token(res["token"]) is None


def test_rate_limit(netsec):
    netsec.create_pairing_code()
    hits = 0
    for _ in range(netsec._PAIR_MAX_PER_MIN + 3):
        try:
            netsec.pair("000000", "X", "192.168.1.99")
        except PermissionError as e:
            if "Çok fazla" in str(e):
                hits += 1
    assert hits >= 1  # rate limit devreye girdi


def test_net_endpoints_loopback(netsec, tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:  # TestClient = loopback kabul
        s = client.get("/net/status")
        assert s.status_code == 200 and s.json()["lan_mode"] is False
        # loopback pairing-code üretebilir
        pc = client.post("/net/pairing-code")
        assert pc.status_code == 200 and len(pc.json()["code"]) == 6
        code = pc.json()["code"]
        pr = client.post("/net/pair", json={"code": code, "device_name": "CI iPhone"})
        assert pr.status_code == 200 and pr.json()["token"]
        dv = client.get("/net/devices")
        assert dv.status_code == 200 and len(dv.json()["devices"]) == 1
        did = dv.json()["devices"][0]["id"]
        rv = client.post(f"/net/devices/{did}/revoke")
        assert rv.status_code == 200 and rv.json()["ok"]
