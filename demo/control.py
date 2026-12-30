"""Offline provisioning for a fresh, migrated local demo database."""

import os
import sys
from getpass import getpass
from pathlib import Path
from uuid import uuid4

from backend.app.auth import digest
from backend.app.db import database_url, open_database
from backend.app.gateway.proxy import ORIGIN
from backend.app.models import ApiService, Credential, PartnerAccess
from demo.identities import Identities
from demo.seed import ORGANIZATION, seed
from sqlalchemy import select
from sqlalchemy.orm import Session

PRINCIPALS = {
    "admin": "demo-admin",
    "subject": "demo-subject",
    "partner": "demo-partner",
    "scanner": "demo-scanner",
}


def provision(db: Session, tokens: dict[str, str]) -> None:
    if tokens.keys() != PRINCIPALS.keys() or len(set(tokens.values())) != len(
        PRINCIPALS
    ):
        raise ValueError("Provide four distinct credentials")
    if db.scalar(select(ApiService.id).limit(1)) or db.scalar(
        select(Credential.id).limit(1)
    ):
        raise ValueError("Use an empty migrated database")
    hashes = {role: digest(token) for role, token in tokens.items()}
    identities = Identities()
    seed(db, identities, identities.admin, ORIGIN, include_grant=False)
    db.flush()
    db.add(
        PartnerAccess(
            partner_id="partner-01", subject_ref="subject-02", service_id="lending"
        )
    )
    for role, principal in PRINCIPALS.items():
        db.add(
            Credential(
                id=str(uuid4()),
                digest=hashes[role],
                organization_id=ORGANIZATION,
                role=role,
                principal=principal,
                active=True,
            )
        )


def main() -> None:
    tokens: dict[str, str] = {}
    for role in PRINCIPALS:
        supplied = os.environ.get(f"CONSENTGATE_{role.upper()}_TOKEN")
        if not supplied and not sys.stdin.isatty():
            raise SystemExit(
                "Provision all four tokens or use an interactive terminal."
            )
        tokens[role] = supplied or getpass(f"{role} token: ")
    url = database_url()
    if "CONSENTGATE_DATABASE" not in os.environ:
        url = url.set(
            database=str(
                Path(__file__).resolve().parents[1] / "backend/consentgate.sqlite3"
            )
        )
    engine = open_database(url)
    try:
        with Session(engine) as db, db.begin():
            provision(db, tokens)
    finally:
        engine.dispose()
    print("Local identities and draft policy created.")


if __name__ == "__main__":
    main()
