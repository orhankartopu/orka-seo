"""Erisim denetimi: her uc, tokensiz / gecersiz / iptal edilmis token ile reddedilmeli."""

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.modules import bridge_auth, net_security as netsec
from app.main import app

LAN = ("192.168.1.50", 50000)
PUBLIC = {("GET", "/net/status"), ("POST", "/net/pair"), ("GET", "/health"), ("GET", "/")}
ENDPOINTS = sorted(
    (method.upper(), path)
    for path, ops in app.openapi()["paths"].items()
    for method in ops
    if (method.upper(), path) not in PUBLIC
)


@pytest.fixture(autouse=True)
def isolated_store(tmp_path, monkeypatch):
    for name in ("_DEVICES", "_PAIRING", "_NET_AUDIT"):
        monkeypatch.setattr(netsec, name, tmp_path / name)
    monkeypatch.setenv("LAN_MODE", "1")


def lan(headers=None):
    return TestClient(app, client=LAN, base_url="http://192.168.1.10", headers=headers or {})


def pair():
    return netsec.pair(netsec.create_pairing_code()["code"], "test", LAN[0])


def call_all(client, expected):
    wrong = []
    for method, path in ENDPOINTS:
        status = client.request(method, re.sub(r"\{[^}]+\}", "x", path)).status_code
        if status != expected:
            wrong.append((method, path, status))
    assert not wrong


def test_no_token_rejected_everywhere():
    call_all(lan(), 401)


def test_invalid_token_rejected_everywhere():
    call_all(lan({"X-Device-Token": "gecersiz"}), 401)


def test_revoked_token_rejected_everywhere():
    device = pair()
    netsec.revoke_device(device["device_id"])
    call_all(lan({"X-Device-Token": device["token"]}), 401)


def test_lan_disabled_blocks_even_valid_token(monkeypatch):
    token = pair()["token"]
    monkeypatch.setenv("LAN_MODE", "0")
    assert lan({"X-Device-Token": token}).get("/net/devices").status_code == 403


def test_device_cannot_revoke_another_device():
    mine, other = pair(), pair()
    client = lan({"X-Device-Token": mine["token"]})
    assert client.post(f"/net/devices/{other['device_id']}/revoke").status_code == 403
    assert client.post(f"/net/devices/{mine['device_id']}/revoke").status_code == 200


def test_device_cannot_create_pairing_code():
    client = lan({"X-Device-Token": pair()["token"]})
    assert client.post("/net/pairing-code").status_code == 403


@pytest.mark.parametrize("method,path", [
    ("POST", "/backups/x/restore"),
    ("POST", "/oracle/rollback/execute"),
    ("PUT", "/oracle/autonomy/settings"),
    ("POST", "/oracle/releases/candidates/x/execute"),
])
def test_dangerous_operations_are_mac_only(method, path):
    assert netsec.mac_only(method, path, "cihaz")


def test_dns_rebinding_host_rejected():
    client = TestClient(app, base_url="http://evil.example")
    assert client.get("/net/devices").status_code == 403


def test_cross_site_post_rejected_on_loopback():
    client = TestClient(app, base_url="http://127.0.0.1")
    evil = client.post("/net/pairing-code", headers={"Origin": "http://evil.example"})
    assert evil.status_code == 403
    own = client.post("/net/pairing-code", headers={"Origin": "http://127.0.0.1"})
    assert own.status_code == 200


def test_pairing_code_burns_after_five_wrong_tries():
    code = netsec.create_pairing_code()["code"]
    wrong = "000000"
    for i in range(5):
        with pytest.raises(PermissionError):
            netsec.pair(wrong, "x", f"192.168.1.{i + 2}")
    with pytest.raises(PermissionError):
        netsec.pair(code, "x", "192.168.1.99")


def test_bridge_endpoints_require_bridge_token():
    client = TestClient(app, base_url="http://127.0.0.1")
    path = next(p for p in ("/bridge/accept", "/bridge/task") if p in app.openapi()["paths"])
    assert client.post(path, json={}).status_code == 401
    assert client.post(path, json={}, headers={"X-Bridge-Token": "yanlis"}).status_code == 401


def test_same_code_used_concurrently_pairs_only_once():
    code = netsec.create_pairing_code()["code"]

    def attempt(i):
        try:
            return netsec.pair(code, "x", f"192.168.1.{i + 2}")
        except PermissionError:
            return None

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(attempt, range(8)))
    assert len([r for r in results if r]) == 1


def test_revocation_not_lost_under_concurrent_requests():
    device = pair()
    with ThreadPoolExecutor(8) as pool:
        jobs = [pool.submit(netsec.verify_token, device["token"]) for _ in range(50)]
        jobs.append(pool.submit(netsec.revoke_device, device["device_id"]))
        jobs += [pool.submit(netsec.verify_token, device["token"]) for _ in range(50)]
        [j.result() for j in jobs]
    assert netsec.verify_token(device["token"]) is None


def test_ip_blocked_after_repeated_failures_even_with_right_code():
    for _ in range(5):
        with pytest.raises(PermissionError):
            netsec.pair("000000", "x", LAN[0])
    code = netsec.create_pairing_code()["code"]
    with pytest.raises(PermissionError):
        netsec.pair(code, "x", LAN[0])


def test_device_name_cannot_forge_log_lines():
    netsec.pair(netsec.create_pairing_code()["code"], "a\nSAHTE\tkayit", LAN[0])
    assert "\nSAHTE" not in netsec._NET_AUDIT.read_text()


def test_leaked_bridge_token_is_replaced(tmp_path, monkeypatch):
    old = "eski-sizan-anahtar"
    monkeypatch.setattr(bridge_auth, "_LEAKED_SHA256", hashlib.sha256(old.encode()).hexdigest())
    monkeypatch.setattr(bridge_auth, "_TOKEN_FILE", tmp_path / "token")
    monkeypatch.setattr(bridge_auth, "_cached", None)
    monkeypatch.delenv("BRIDGE_TOKEN", raising=False)
    (tmp_path / "token").write_text(old)
    assert bridge_auth.get_token() != old
    assert (tmp_path / "token").read_text() == bridge_auth.get_token()


@pytest.mark.parametrize("origin,allowed", [
    ("http://127.0.0.1:8100", True), ("http://192.168.1.77", False), ("http://evil.example", False),
])
def test_cors_preflight(origin, allowed):
    client = TestClient(app, base_url="http://127.0.0.1")
    r = client.options("/net/pairing-code", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
    assert (r.headers.get("access-control-allow-origin") == origin) is allowed
    assert "access-control-allow-credentials" not in r.headers


@pytest.mark.parametrize("headers", [
    {"Referer": "http://evil.example/x"}, {"Sec-Fetch-Site": "cross-site"}, {"Origin": "null"},
])
def test_cross_site_mutation_without_origin_rejected(headers):
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.post("/net/pairing-code", headers=headers).status_code == 403


def test_security_headers_present_even_on_rejection():
    r = lan().get("/net/devices")
    assert r.status_code == 401
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"


def test_oversized_body_rejected(monkeypatch):
    monkeypatch.setattr(netsec, "MAX_BODY_BYTES", 10)
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.post("/net/pair", content=b"x" * 11).status_code == 413


def test_anonymous_lan_root_leaks_nothing():
    assert set(lan().get("/").json()) <= {"service"}


@pytest.mark.parametrize("path", ["/bridge/send", "/bridge/to-seo"])
def test_bridge_relay_is_mac_only(path):
    assert netsec.mac_only("POST", path, "cihaz")


def anonymous():
    return TestClient(app, base_url="http://127.0.0.1", headers={"X-Local-Token": ""})


def test_loopback_without_credentials_rejected_everywhere():
    call_all(anonymous(), 401)


def test_loopback_wrong_local_token_rejected():
    client = TestClient(app, base_url="http://127.0.0.1", headers={"X-Local-Token": "yanlis" * 8})
    assert client.get("/net/devices").status_code == 401


def test_lan_client_cannot_use_local_token():
    assert lan({"X-Local-Token": netsec.local_token()}).get("/net/devices").status_code == 401


def test_leaked_device_token_rejected(monkeypatch):
    token = pair()["token"]
    monkeypatch.setattr(netsec, "_LEAKED_DEVICE_HASHES", frozenset({netsec._hash(token)}))
    assert netsec.verify_token(token) is None


def test_browser_login_cookie_flow():
    client = anonymous()
    assert client.get("/ui").status_code == 401
    assert client.post("/local/login", content="token=yanlis").status_code == 401
    ok = client.post("/local/login", content="token=" + netsec.local_token(), follow_redirects=False)
    cookie = ok.headers["set-cookie"].lower()
    assert ok.status_code == 303 and "httponly" in cookie and "samesite=strict" in cookie
    assert client.get("/net/devices").status_code == 200
    # ayni makinede baska porttaki sayfa cerezle degisiklik yapamaz
    other = client.post("/net/pairing-code", headers={"Origin": "http://127.0.0.1:3000"})
    assert other.status_code == 401
    own = client.post("/net/pairing-code", headers={"Origin": "http://127.0.0.1"})
    assert own.status_code == 200


def test_referrer_policy_keeps_origin_on_login_form():
    # "no-referrer" altinda tarayici form POST'unda Origin: null gonderir ve giris reddedilir
    assert anonymous().get("/ui").headers["referrer-policy"] == "same-origin"
