"""Google OAuth güvenliği. Sahte değerler; Google'a hiç istek gitmez."""
import json
import stat
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from app import ga4_api, google_oauth, gsc_api
from app import google_oauth, secretbox

FAKE = "sahte-gizli-deger-123"


def client_config(**over):
    app = {"client_id": "sahte-id", "client_secret": FAKE,
           "auth_uri": "https://accounts.google.com/o/oauth2/auth",
           "token_uri": "https://oauth2.googleapis.com/token", "redirect_uris": ["http://localhost"]}
    app.update(over)
    return {"installed": app}


@pytest.fixture
def paths(tmp_path, monkeypatch):
    secret, gsc, ga4 = tmp_path / "secret.json", tmp_path / "gsc.json", tmp_path / "ga4.json"
    secret.write_text(json.dumps(client_config()))
    secret.chmod(0o644)
    for mod, tok in ((gsc_api, gsc), (ga4_api, ga4)):
        monkeypatch.setattr(mod, "CLIENT_SECRET", secret)
        monkeypatch.setattr(mod, "TOKEN_PATH", tok)
        monkeypatch.setattr(mod, "_ORACLE_DIR", tmp_path)
    return SimpleNamespace(secret=secret, gsc=gsc, ga4=ga4)


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def write_token(path, **over):
    data = {"token": FAKE, "refresh_token": FAKE + "-r", "client_id": "id", "client_secret": FAKE,
            "expiry": "2000-01-01T00:00:00Z"}
    data.update(over)
    path.write_text(json.dumps(data))
    path.chmod(0o644)


def test_scopes_are_readonly_only():
    assert gsc_api.SCOPES == ["https://www.googleapis.com/auth/webmasters.readonly"]
    assert ga4_api.SCOPES == ["https://www.googleapis.com/auth/analytics.readonly"]


def test_state_mismatch_rejected_and_pkce_used():
    flow = InstalledAppFlow.from_client_config(client_config(), gsc_api.SCOPES)
    flow.redirect_uri = "http://127.0.0.1:1/"
    url, state = flow.authorization_url()
    query = parse_qs(urlparse(url).query)
    assert query["state"] == [state] and query["code_challenge_method"] == ["S256"]
    with pytest.raises(Exception, match="mismatching_state"):
        flow.fetch_token(authorization_response="https://127.0.0.1:1/?code=x&state=baska")


@pytest.mark.parametrize("mod", [gsc_api, ga4_api])
def test_authorize_loopback_callback_timeout_and_0600(mod, paths, monkeypatch):
    seen = {}

    def run(self, **kw):
        seen.update(kw)
        return SimpleNamespace(to_json=lambda: '{"token": "sahte"}')

    monkeypatch.setattr(InstalledAppFlow, "run_local_server", run)
    out = mod.authorize()
    assert seen["host"] == "127.0.0.1" and seen["timeout_seconds"] > 0
    assert mode(mod.TOKEN_PATH) == 0o600 and mode(paths.secret) == 0o600
    assert "sahte\"" not in str(out)


def test_authorize_error_does_not_echo_code(paths, monkeypatch):
    def run(self, **kw):
        raise ValueError(f"https://127.0.0.1/?code={FAKE}")

    monkeypatch.setattr(InstalledAppFlow, "run_local_server", run)
    with pytest.raises(google_oauth.OAuthError) as e:
        gsc_api.authorize()
    assert FAKE not in str(e.value) and e.value.__suppress_context__
    assert not paths.gsc.exists()


@pytest.mark.parametrize("config", [
    client_config(token_uri="https://evil.test/token"),
    client_config(auth_uri="http://accounts.google.com/o/oauth2/auth"),
    {"web": client_config()["installed"]},
    [],
])
def test_tampered_client_secret_rejected(config, paths):
    paths.secret.write_text(json.dumps(config))
    with pytest.raises(google_oauth.OAuthError) as e:
        gsc_api.authorize()
    assert FAKE not in str(e.value)


def test_refresh_failure_is_sanitized_and_perms_tightened(paths, monkeypatch):
    write_token(paths.gsc)

    def boom(self, request):
        raise RefreshError("invalid_grant", {"refresh_token": FAKE})

    monkeypatch.setattr(Credentials, "refresh", boom)
    with pytest.raises(google_oauth.OAuthError) as e:
        gsc_api._credentials()
    assert FAKE not in str(e.value)
    assert mode(paths.gsc) == 0o600


def test_refresh_success_rewrites_0600(paths, monkeypatch):
    write_token(paths.ga4)

    def ok(self, request):
        self.token, self.expiry = "yeni-sahte", None

    monkeypatch.setattr(Credentials, "refresh", ok)
    assert ga4_api._token() == "yeni-sahte"
    assert mode(paths.ga4) == 0o600
    assert not list(paths.ga4.parent.glob(".tok-*"))


def test_corrupt_token_file_is_clean_error(paths):
    paths.gsc.write_text(f'"{FAKE}"')
    with pytest.raises(google_oauth.OAuthError) as e:
        gsc_api._credentials()
    assert FAKE not in str(e.value)


@pytest.mark.parametrize("mod", [gsc_api, ga4_api])
@pytest.mark.parametrize("outcome", [200, 400, "offline"])
def test_disconnect_always_removes_token(mod, outcome, paths, monkeypatch):
    write_token(mod.TOKEN_PATH)
    sent = {}

    def post(url, data, timeout):
        sent.update(url=url, data=data)
        if outcome == "offline":
            raise httpx.ConnectError("yok")
        return httpx.Response(outcome)

    monkeypatch.setattr(google_oauth.httpx, "post", post)
    out = mod.disconnect()
    assert sent["url"] == google_oauth.REVOKE_URL and sent["data"]["token"] == FAKE + "-r"
    assert not mod.TOKEN_PATH.exists() and out["token_removed"]
    assert out["revoked_at_google"] is (outcome == 200)
    assert FAKE not in str(out)
    assert mod.disconnect()["token_removed"] is False


def fake_service(execute):
    query = lambda **kw: SimpleNamespace(execute=execute)
    return lambda: SimpleNamespace(searchanalytics=lambda: SimpleNamespace(query=query))


def test_gsc_quota_error_and_retry_limit(monkeypatch):
    seen = {}

    class Quota(Exception):
        resp = SimpleNamespace(status=429)

    def execute(num_retries=0):
        seen["retries"] = num_retries
        raise Quota(f"url?token={FAKE}")

    monkeypatch.setattr(gsc_api, "_service", fake_service(execute))
    with pytest.raises(gsc_api.GSCError, match="kota") as e:
        gsc_api.fetch()
    assert FAKE not in str(e.value) and 0 < seen["retries"] <= 5


def test_gsc_pagination_is_bounded(monkeypatch):
    calls = []
    page = {"rows": [{"keys": ["d", "q", "p"]}] * 25000}

    def execute(num_retries=0):
        calls.append(1)
        return page

    monkeypatch.setattr(gsc_api, "MAX_PAGES", 3)
    monkeypatch.setattr(gsc_api, "_service", fake_service(execute))
    gsc_api.fetch()
    assert len(calls) == 3


def test_ga4_quota_retries_then_clean_error(monkeypatch):
    calls, real = [], httpx.Client

    def handler(request):
        calls.append(1)
        return httpx.Response(429, text=f"yankilanan {FAKE}")

    monkeypatch.setenv("ORACLE_GA4_PROPERTY", "123456")
    monkeypatch.setattr(ga4_api, "_token", lambda: FAKE)
    monkeypatch.setattr(ga4_api.time, "sleep", lambda s: None)
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    out = ga4_api.fetch_ai_referrals()
    assert out == {"status": "error", "http": 429, "detail": "quota_exceeded"}
    assert len(calls) == ga4_api.API_ATTEMPTS


def test_ga4_property_must_be_numeric(monkeypatch):
    monkeypatch.setenv("ORACLE_GA4_PROPERTY", "1/../../x")
    monkeypatch.setattr(ga4_api, "_token", lambda: pytest.fail("token istenmemeli"))
    assert ga4_api.fetch_ai_referrals()["status"] == "error"


def test_plaintext_token_is_migrated_without_loss(tmp_path):
    path = tmp_path / "token.json"
    text = json.dumps({"refresh_token": "SAHTE-yenileme", "token": "SAHTE"})
    path.write_text(text)
    assert google_oauth.read_token(path) == text
    assert secretbox.is_encrypted(path.read_bytes()) and b"SAHTE" not in path.read_bytes()
    assert google_oauth.read_token(path) == text


def test_new_token_is_stored_encrypted(tmp_path):
    path = tmp_path / "token.json"
    google_oauth.write_token(path, '{"token": "SAHTE"}')
    assert b"SAHTE" not in path.read_bytes() and mode(path) == 0o600
