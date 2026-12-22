"""CSV ice aktarma sinirlari, dosya icerik denetimi ve DB izinleri (yalniz tmp verisi)."""

import os
import stat

import pytest

from app import config, db, importer

HEAD = "Top queries,Clicks,Impressions,CTR,Position\n"


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "DB_PATH", tmp_path / "seo.db")
    db.init_db()
    return tmp_path


def _csv(tmp, text, name="a.csv"):
    p = tmp / name
    p.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return p


def _rows():
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(*) FROM search_console").fetchone()[0]
    finally:
        conn.close()


def _rejected(path, status):
    with pytest.raises(importer.CsvError) as exc:
        importer.import_search_console(path)
    assert exc.value.status_code == status
    assert _rows() == 0


def test_extension_rejected(tmp_db):
    _rejected(_csv(tmp_db, HEAD, "a.txt"), 400)


@pytest.mark.parametrize("body", [b"PK\x03\x04zip", b"SQLite format 3\x00", b"%PDF-1.7", b"a,b\n\x00,1\n", b"query\n\xff\xfe\n"])
def test_non_text_content_rejected(tmp_db, body):
    _rejected(_csv(tmp_db, body), 400)


def test_size_limit(tmp_db, monkeypatch):
    monkeypatch.setattr(importer, "MAX_CSV_BYTES", 100)
    _rejected(_csv(tmp_db, HEAD + "x,1,1,1,1\n" * 50), 413)


def test_row_limit(tmp_db, monkeypatch):
    monkeypatch.setattr(importer, "MAX_CSV_ROWS", 3)
    _rejected(_csv(tmp_db, HEAD + "x,1,1,1,1\n" * 4), 413)


def test_column_and_cell_limits(tmp_db):
    _rejected(_csv(tmp_db, ",".join(f"c{i}" for i in range(201)) + "\n"), 413)
    _rejected(_csv(tmp_db, HEAD + "x" * (importer.MAX_CSV_CELL + 1) + ",1,1,1,1\n"), 413)


def test_symlink_rejected(tmp_db):
    real = _csv(tmp_db, HEAD + "x,1,1,1,1\n", "real.txt")
    link = tmp_db / "link.csv"
    link.symlink_to(real)
    _rejected(link, 400)


def test_huge_and_nonfinite_numbers_do_not_crash(tmp_db):
    p = _csv(tmp_db, HEAD + "a,inf,1e400,nan,inf\nb,1e300,-1e300,5%,2\n")
    assert importer.import_search_console(p) == 2


@pytest.mark.parametrize("name", ["../secret.csv", "/etc/x.csv", "a/../../b.csv", "..%2F..%2Fsecret.csv"])
def test_api_filename_stays_in_data_dir(tmp_path, monkeypatch, name):
    from app import main
    monkeypatch.setattr(config.settings, "DATA_DIR", tmp_path / "raw")
    assert main._safe_csv(name).parent == tmp_path / "raw"


def test_db_and_wal_are_owner_only(tmp_path, monkeypatch):
    old = os.umask(0o022)
    try:
        path = tmp_path / "p.db"
        conn = db.connect(path)
        conn.execute("CREATE TABLE t(x)")
        conn.commit()
        for p in (path, tmp_path / "p.db-wal", tmp_path / "p.db-shm"):
            assert stat.S_IMODE(p.stat().st_mode) == 0o600, p.name
        conn.close()
        path.chmod(0o644)  # eski kurulum
        db.connect(path).close()
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    finally:
        os.umask(old)
