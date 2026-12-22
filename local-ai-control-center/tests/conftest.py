import pytest


@pytest.fixture(autouse=True)
def _authenticated_local_client(monkeypatch):
    """Mevcut testler Mac'teki yetkili kullaniciyi temsil eder: yerel anahtari gonderir.
    Kontrol KAPATILMAZ; kimliksiz durum test_security_guard.py icinde ayrica sinanir."""
    from starlette.testclient import TestClient
    from app import net_security
    original = TestClient.__init__

    def init(self, *args, **kwargs):
        headers = dict(kwargs.get("headers") or {})
        headers.setdefault("X-Local-Token", net_security.local_token())
        kwargs["headers"] = headers
        original(self, *args, **kwargs)

    monkeypatch.setattr(TestClient, "__init__", init)
