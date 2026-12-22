"""GSC ve GA4 için ortak Google OAuth yardımcıları (Desktop app akışı).

- Callback yalnız 127.0.0.1 loopback; state ve PKCE google-auth-oauthlib tarafından doğrulanır.
- client_secret içindeki auth/token uçları yalnız Google adresleri olabilir.
- Token dosyaları 0600 ve atomik yazılır; hata mesajlarında token/secret YER ALMAZ.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import httpx

from . import secretbox

REVOKE_URL = "https://oauth2.googleapis.com/revoke"
_AUTH_URIS = {"https://accounts.google.com/o/oauth2/auth", "https://accounts.google.com/o/oauth2/v2/auth"}
_TOKEN_URIS = {"https://oauth2.googleapis.com/token", "https://accounts.google.com/o/oauth2/token"}
CALLBACK_HOST = "127.0.0.1"
CALLBACK_TIMEOUT = 300
REFRESH_TIMEOUT = 30


class OAuthError(RuntimeError):
    pass


def write_private(path: Path, text: str) -> None:
    """Dosyayı baştan 0600 oluşturup atomik olarak yerine koyar."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tok-")  # mkstemp: 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_token(path: Path, text: str) -> None:
    write_private(path, secretbox.encrypt(text.encode()).decode())


def read_token(path: Path) -> str:
    """Sifreli token'i cozer. Eski duz metin dosya, dogrulanmis bir sifreli kopyayla degistirilir."""
    raw = path.read_bytes()
    if secretbox.is_encrypted(raw):
        return secretbox.decrypt(raw).decode()
    text = raw.decode("utf-8")
    json.loads(text)  # bozuk dosyaya dokunma
    sealed = secretbox.encrypt(raw)
    if secretbox.decrypt(sealed) != raw:  # once geri acilabildigini kanitla
        raise OAuthError("Token şifreleme doğrulaması başarısız; dosya değiştirilmedi.")
    write_private(path, sealed.decode())
    return text


def _tighten(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _client_config(path: Path) -> dict:
    _tighten(path)
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        app = config["installed"]
        ok = app["auth_uri"] in _AUTH_URIS and app["token_uri"] in _TOKEN_URIS
    except (OSError, ValueError, KeyError, TypeError):
        raise OAuthError("OAuth client dosyası geçersiz; 'Desktop app' türünde client indirin.") from None
    if not ok:
        raise OAuthError("OAuth client dosyasında Google dışı auth/token adresi var; reddedildi.")
    return config


def authorize(client_secret: Path, token_path: Path, scopes: list[str]) -> None:
    config = _client_config(client_secret)
    from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore
    try:
        flow = InstalledAppFlow.from_client_config(config, scopes, autogenerate_code_verifier=True)
        creds = flow.run_local_server(host=CALLBACK_HOST, port=0, timeout_seconds=CALLBACK_TIMEOUT)
    except Exception as exc:
        # Ham istisna callback URL'sini (code/state) taşıyabilir → yalnız tür adı.
        raise OAuthError(f"OAuth yetkilendirme başarısız ({type(exc).__name__}).") from None
    write_token(token_path, creds.to_json())


def load_credentials(token_path: Path, scopes: list[str]):
    from google.oauth2.credentials import Credentials  # type: ignore
    from google.auth.transport.requests import Request  # type: ignore
    _tighten(token_path)
    try:
        creds = Credentials.from_authorized_user_info(json.loads(read_token(token_path)), scopes)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, secretbox.KeyError_):
        raise OAuthError("Token dosyası okunamadı; yeniden yetkilendirin.") from None
    if not creds.valid and creds.expired and creds.refresh_token:
        transport = Request()

        def request(*args, **kwargs):
            kwargs.setdefault("timeout", REFRESH_TIMEOUT)
            return transport(*args, **kwargs)

        try:
            creds.refresh(request)
        except Exception as exc:
            raise OAuthError(
                f"Google yetkisi yenilenemedi ({type(exc).__name__}); yeniden yetkilendirin.") from None
        write_token(token_path, creds.to_json())
    return creds


def disconnect(token_path: Path) -> dict:
    """Token'ı Google'da iptal etmeyi dener ve yerel dosyayı HER DURUMDA siler."""
    if not token_path.exists():
        return {"ok": True, "token_removed": False, "revoked_at_google": False}
    revoked = False
    try:
        data = json.loads(read_token(token_path))
        token = data.get("refresh_token") or data.get("token")
        if token:
            r = httpx.post(REVOKE_URL, data={"token": token}, timeout=10.0)
            revoked = r.status_code == 200
    except (OSError, ValueError, AttributeError, httpx.HTTPError, secretbox.KeyError_):
        pass
    token_path.unlink(missing_ok=True)
    return {"ok": True, "token_removed": True, "revoked_at_google": revoked}
