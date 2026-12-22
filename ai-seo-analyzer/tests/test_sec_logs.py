"""Denetim/bildirim kayitlarinda maskeleme, satir enjeksiyonu ve IP saklama suresi."""

import pytest

from app import db
from app.modules import activity, audit, notifications
from app.modules.redact import redact


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()


def test_audit_redacts_and_stays_single_line():
    audit.log("system", "x\nsahte", "t", "1", "user\r\n",
              "refresh_token=1//abcdefghijklmnopqrstuv\nsahte satir")
    row = audit.recent(ref_type="t")[0]
    assert "abcdefghij" not in row["detail"]
    assert not any(c in row["detail"] + row["action"] + row["actor"] for c in "\r\n")


def test_activity_and_notifications_redacted():
    activity.log("seo", "e", "password=hunter2hunter")
    notifications.notify("k", "baslik", "Authorization: Bearer abcdefgh12345678")
    assert "hunter2" not in activity.feed()[0]["title"]
    assert "abcdefgh12345678" not in notifications.list()[0]["detail"]


def test_jwt_and_private_key_masked():
    text = ("eyJhbGciOiJI.eyJzdWIiOiIx.c2lnbmF0dXJl\n"
            "-----BEGIN PRIVATE KEY-----\nMIIabc\n-----END PRIVATE KEY-----")
    out = redact(text)
    assert "eyJ" not in out and "MIIabc" not in out


def test_old_ip_addresses_are_anonymised_records_kept():
    audit.log("system", "net_auth_failed", "device", None, "system", "192.168.1.50 /x")
    audit.log("system", "net_auth_failed", "device", None, "system", "fe80::1c2a:3bff:fe4d:5e6f /y")
    audit.log("system", "other", "device", None, "system", "192.168.1.51")
    conn = db.connect()
    conn.execute("UPDATE audit_log SET created_at='2000-01-01T00:00:00+00:00'")
    conn.commit()
    conn.close()
    audit.log("system", "net_auth_failed", "device", None, "system", "192.168.1.99 /new")
    audit.prune_ips(90)
    details = [r["detail"] for r in audit.recent(limit=10)]
    assert "[ip] /x" in details and "[ip] /y" in details
    assert "192.168.1.51" in details and "192.168.1.99 /new" in details
    assert len(details) == 4 and audit.prune_ips(0) == 0
