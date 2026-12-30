import sqlite3
from pathlib import Path

from alembic.config import Config
from pytest import MonkeyPatch

from alembic import command


def test_clean_baseline(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    database = tmp_path / "test.sqlite3"
    monkeypatch.setenv("CONSENTGATE_DATABASE", str(database))
    config = Config("alembic.ini")
    command.upgrade(config, "0001")
    command.upgrade(config, "0001")
    with sqlite3.connect(database) as connection:
        assert connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchall() == [("0001",)]
    command.upgrade(config, "head")
    command.check(config)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)


def test_existing_p1_rows_survive_upgrade(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    database = tmp_path / "existing.sqlite3"
    monkeypatch.setenv("CONSENTGATE_DATABASE", str(database))
    config = Config("alembic.ini")
    command.upgrade(config, "0002")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO api_services VALUES ('lending', 'demo', 'local', 1, '1.0.0')"
        )
        connection.execute(
            "INSERT INTO scan_runs VALUES "
            "('r', 'lending', 'leaky', 'raw', 'complete', NULL)"
        )
        connection.execute(
            "INSERT INTO findings (id, run_id, path, discrepancy, status) "
            "VALUES ('f', 'r', '[\"phone\"]', 'extra', 'open')"
        )
    command.upgrade(config, "head")
    with sqlite3.connect(database) as connection:
        assert connection.execute(
            "SELECT id, run_id, path, finding_key FROM findings"
        ).fetchall() == [("f", "r", '["phone"]', None)]
        assert connection.execute("SELECT id, coverage FROM scan_runs").fetchall() == [
            ("r", None)
        ]
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
