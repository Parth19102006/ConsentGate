"""Local P5 bootstrap and loopback server. No public raw upstream listener."""

import os
import sys
from base64 import urlsafe_b64decode
from pathlib import Path

import uvicorn
from backend.app.auth import digest
from backend.app.db import database_url, open_database
from backend.app.gateway.audit import Journal
from backend.app.gateway.service import Gateway
from backend.app.main import create_app
from backend.app.models import Credential
from demo.seed import ORGANIZATION
from sqlalchemy import select
from sqlalchemy.orm import Session


def main() -> None:
    url = database_url()
    if "CONSENTGATE_DATABASE" not in os.environ:
        url = url.set(
            database=str(
                Path(__file__).resolve().parents[1] / "backend/consentgate.sqlite3"
            )
        )
    checkpoint = Path(os.environ["CONSENTGATE_CHECKPOINT"]).resolve()
    if not url.database or checkpoint == Path(url.database).resolve():
        raise ValueError("Use a separate trusted checkpoint database")
    token = os.environ["CONSENTGATE_UPSTREAM_TOKEN"]
    key = os.environ["CONSENTGATE_AUDIT_KEY"]
    hashes = {digest(token), digest(key)}
    if len(hashes) != 2:
        raise ValueError("Separate audit and upstream secrets are required")
    journal = Journal(checkpoint, urlsafe_b64decode(key + "="))
    engine = open_database(url)
    try:
        with Session(engine) as db:
            credentials = set(db.scalars(select(Credential.digest)))
            if not credentials or hashes & credentials:
                raise ValueError("Provision separate role credentials first")
        if sys.argv[1:] == ["init"]:
            journal.initialize(ORGANIZATION)
            print("Trusted checkpoint initialized.")
        elif not sys.argv[1:]:
            application = create_app(engine, Gateway(journal, token))
            uvicorn.run(
                application,
                host="127.0.0.1",
                port=8000,
                access_log=False,
                proxy_headers=False,
            )
        else:
            raise SystemExit("Use init once, then start without arguments.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
