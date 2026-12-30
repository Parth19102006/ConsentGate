"""Offline initialization and the gateway's private container entry point."""

import os
import sys
from pathlib import Path
from secrets import token_bytes, token_urlsafe

import uvicorn
from alembic.config import Config
from backend.app.db import open_database
from backend.app.gateway.audit import Journal
from backend.app.gateway.service import Gateway
from backend.app.main import create_app
from backend.app.models import Base
from demo.control import PRINCIPALS, provision
from demo.seed import ORGANIZATION
from sqlalchemy import URL
from sqlalchemy.orm import Session

from alembic import command

STATE = Path("/state/sender.sqlite3")
RECORDS = Path("/journal/records.sqlite3")
HEAD = Path("/trusted/checkpoint.sqlite3")
KEY = Path("/trusted/audit.key")
UPSTREAM = Path("/trusted/upstream.token")
PARTNER = Path("/partner/token")
REVIEWER = Path("/reviewer")


def initialize() -> None:
    if any(path.exists() for path in (STATE, RECORDS, HEAD, KEY, UPSTREAM, PARTNER)):
        raise RuntimeError("A fresh set of volumes is required")
    os.umask(0o007)
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = URL.create("sqlite", database=str(STATE))
    command.upgrade(config, "head")
    records = open_database(URL.create("sqlite", database=str(RECORDS)))
    try:
        Base.metadata.tables["audit_records"].create(records)
    finally:
        records.dispose()
    RECORDS.chmod(0o660)
    tokens = {role: token_urlsafe(32) for role in PRINCIPALS}
    sender = open_database(URL.create("sqlite", database=str(STATE)))
    try:
        with Session(sender) as db, db.begin():
            provision(db, tokens)
    finally:
        sender.dispose()
    os.umask(0o077)
    secret = token_bytes(32)
    KEY.write_bytes(secret)
    UPSTREAM.write_text(token_urlsafe(32), encoding="ascii")
    Journal(HEAD, secret).initialize(ORGANIZATION)
    for path, role in (
        (PARTNER, "partner"),
        (REVIEWER / "admin", "admin"),
        (REVIEWER / "subject", "subject"),
    ):
        path.write_text(tokens[role], encoding="ascii")
        path.chmod(0o640)


def serve() -> None:
    os.umask(0o007)
    engine = open_database(
        URL.create("sqlite", database=str(STATE)), journal_path=RECORDS
    )
    try:
        journal = Journal(HEAD, KEY.read_bytes())
        gateway = Gateway(journal, UPSTREAM.read_text(encoding="ascii"))
        uvicorn.run(
            create_app(engine, gateway),
            host="0.0.0.0",
            port=8000,
            proxy_headers=False,
            access_log=False,
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    if sys.argv[1:] == ["init"]:
        initialize()
    elif sys.argv[1:] == ["serve"]:
        serve()
    else:
        raise SystemExit("Use init or serve")
