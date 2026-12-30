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
