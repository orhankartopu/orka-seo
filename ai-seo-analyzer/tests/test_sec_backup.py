"""Yedek/geri yukleme guvenligi: WAL tutarliligi, butunluk, atomiklik, izinler, denetim izi (tmp verisi)."""

import json
import sqlite3
import stat
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app import config, db
from app import secretbox
from app.modules import backup


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    monkeypatch.setattr(backup, "BACKUP_ROOT", tmp_path / "backups")
    monkeypatch.setattr(backup, "LACC_DB", tmp_path / "lacc.db")
    db.init_db()
    _sql("CREATE TABLE marker(v TEXT)")
    _sql("INSERT INTO marker VALUES ('eski')")
    return tmp_path


def _sql(q, *args, path=None):
    conn = db.connect(path)
    try:
        rows = conn.execute(q, args).fetchall()
        conn.commit()
        return rows
    finally:
        conn.close()


def _values(path=None):
    return sorted(r[0] for r in _sql("SELECT v FROM marker", path=path))


def _mode(p):
    return stat.S_IMODE(Path(p).stat().st_mode)


def test_backup_permissions_hash_and_no_overwrite(env):
    a, b = backup.create("a"), backup.create("b")  # ayni saniye
    assert a["dir"] != b["dir"]
    for r in (a, b):
        assert _mode(r["dir"]) == 0o700
        f = r["files"][0]
        assert _mode(f["path"]) == 0o600 and len(f["sha256"]) == 64
    assert _mode(backup.BACKUP_ROOT) == 0o700


def test_restore_with_live_wal_keeps_pre_restore_copy(env):
    bk = backup.create()
    live = db.connect()  # acik baglanti: yeni veri yalniz WAL'da
    live.execute("PRAGMA wal_autocheckpoint=0")
    live.execute("INSERT INTO marker VALUES ('yeni')")
    live.commit()
    try:
        res = backup.restore(bk["id"], "seo")
        assert res["ok"], res
        assert _values() == ["eski"]
        assert [r[0] for r in live.execute("SELECT v FROM marker")] == ["eski"]
    finally:
        live.close()
    pre = Path(res["previous_saved_to"])
    assert b"SQLite format" not in pre.read_bytes()  # oncesi kopyasi da sifreli
    with backup.opened(pre) as plain:
        assert _values(plain) == ["eski", "yeni"]
    assert _mode(pre) == 0o600 and _mode(pre.parent) == 0o700
    assert backup.get(bk["id"])  # yedek kaydi geri yuklemeden sonra da duruyor
    assert _sql("SELECT 1 FROM audit_log WHERE action='backup_restored'")
    assert "restore ok" in (backup.BACKUP_ROOT / "restore.log").read_text()
    assert not list(env.glob("*.restoring-*"))


@pytest.mark.parametrize("damage", ["empty", "garbage", "tampered"])
def test_damaged_backup_is_refused(env, damage):
    bk = backup.create()
    p = Path(bk["files"][0]["path"])
    if damage == "empty":
        p.write_bytes(b"")
    elif damage == "garbage":
        p.write_bytes(b"not a database" * 100)
    else:
        p.write_bytes(p.read_bytes() + b"x")  # sifreli icerik degistirilmis
    _sql("INSERT INTO marker VALUES ('yeni')")
    assert not backup.verify(bk["id"])["ok"]
    assert not backup.restore(bk["id"], "seo")["ok"]
    assert _values() == ["eski", "yeni"]
    assert _sql("SELECT 1 FROM audit_log WHERE action='backup_restore_failed'")


def test_record_pointing_outside_backup_root_is_refused(env):
    bk = backup.create()
    outside = env / "outside.db"
    outside.write_bytes(Path(bk["files"][0]["path"]).read_bytes())
    link = backup.BACKUP_ROOT / "link.db"
    link.symlink_to(outside)
    for path in (outside, link, backup.BACKUP_ROOT / ".." / "outside.db"):
        files = [dict(bk["files"][0], path=str(path))]
        _sql("UPDATE backups SET files=? WHERE id=?", json.dumps(files), bk["id"])
        assert not backup.restore(bk["id"], "seo")["ok"]


def test_failure_during_apply_preserves_data_without_leaking(env, monkeypatch):
    bk = backup.create()
    _sql("INSERT INTO marker VALUES ('yeni')")

    def boom(*a, **k):
        raise OSError("gizli/yol/ayrintisi")

    monkeypatch.setattr(backup, "_apply", boom)
    res = backup.restore(bk["id"], "seo")
    assert not res["ok"] and "gizli" not in res["error"]
    assert _values() == ["eski", "yeni"]


def test_locked_target_aborts_and_preserves(env, monkeypatch):
    bk = backup.create()
    _sql("INSERT INTO marker VALUES ('yeni')")
    monkeypatch.setattr(backup, "_BUSY_SECONDS", 0)
    lock = sqlite3.connect(config.settings.DB_PATH)
    lock.execute("BEGIN IMMEDIATE")
    try:
        assert not backup.restore(bk["id"], "seo")["ok"]
    finally:
        lock.rollback()
        lock.close()
    assert _values() == ["eski", "yeni"]


def test_corrupt_target_is_preserved_then_replaced(env):
    bk = backup.create()
    record = json.dumps(bk["files"])
    target = config.settings.DB_PATH
    for suffix in ("-wal", "-shm"):
        Path(f"{target}{suffix}").unlink(missing_ok=True)
    garbage = b"bozuk veri " * 500
    target.write_bytes(garbage)
    # bozuk DB'den kayit okunamaz; kaydi baska DB'den verelim
    real_get = backup.get
    backup.get = lambda bid: {"id": bid, "files": json.loads(record)}
    try:
        res = backup.restore(bk["id"], "seo")
    finally:
        backup.get = real_get
    assert res["ok"], res
    assert Path(res["previous_saved_to"]).read_bytes() == garbage
    assert _values() == ["eski"]


def test_list_is_newest_first_and_nothing_is_deleted(env):
    ids = [backup.create(str(i))["id"] for i in range(4)]
    assert [b["id"] for b in backup.list_backups()] == ids[::-1]
    assert len(list(backup.BACKUP_ROOT.glob("*/seo.db"))) == 4


def test_note_is_bounded(env):
    backup.create("x" * 5000)
    assert len(backup.list_backups()[0]["note"]) == backup.MAX_NOTE


def test_backup_is_encrypted_and_key_lives_elsewhere(env):
    bk = backup.create()
    raw = Path(bk["files"][0]["path"]).read_bytes()
    assert secretbox.is_encrypted(raw) and b"SQLite format" not in raw
    key = secretbox.key_file()
    assert _mode(key) == 0o600 and backup.BACKUP_ROOT not in key.parents
    assert backup.verify(bk["id"])["ok"]


def test_wrong_key_refuses_restore_and_keeps_data(env, monkeypatch):
    bk = backup.create()
    _sql("INSERT INTO marker VALUES ('yeni')")
    monkeypatch.setenv("ORACLE_DATA_KEY", Fernet.generate_key().decode())
    assert not backup.restore(bk["id"], "seo")["ok"]
    assert _values() == ["eski", "yeni"]


def test_old_plaintext_backup_still_restores(env, monkeypatch):
    monkeypatch.setenv("ORACLE_BACKUP_ENCRYPT", "0")
    bk = backup.create()
    assert Path(bk["files"][0]["path"]).read_bytes().startswith(b"SQLite format 3")
    monkeypatch.delenv("ORACLE_BACKUP_ENCRYPT")
    _sql("INSERT INTO marker VALUES ('yeni')")
    assert backup.restore(bk["id"], "seo")["ok"]
    assert _values() == ["eski"]
