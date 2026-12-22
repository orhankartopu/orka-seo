import pytest


@pytest.fixture(autouse=True)
def _isolated_backup_root(tmp_path, monkeypatch):
    """Testler gercek data/backups klasorune yedek yazmasin."""
    from app.modules import backup
    monkeypatch.setattr(backup, "BACKUP_ROOT", tmp_path / "backups")
