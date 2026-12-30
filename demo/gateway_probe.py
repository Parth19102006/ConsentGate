"""Run the isolated P5 topology against disposable local databases."""

import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from tempfile import TemporaryDirectory

import httpx
from alembic.config import Config
from backend.app.db import open_database
from backend.app.gateway.audit import Journal
from backend.app.gateway.service import Gateway
from backend.app.main import create_app
from demo.control import PRINCIPALS, provision
from demo.runner import ROOT, loopback_server
from demo.seed import ORGANIZATION
from sqlalchemy import URL
from sqlalchemy.orm import Session

from alembic import command


def partner_probe(port: int, token: str, state: str, directory: str) -> None:
    env = {
        name: os.environ[name]
        for name in ("SystemRoot", "WINDIR")
        if name in os.environ
    }
    subprocess.run(
        [sys.executable, "-I", str(ROOT / "demo/partner_probe.py"), str(port), state],
        cwd=directory,
        env=env,
        input=token,
        text=True,
        check=True,
        timeout=20,
    )


def run() -> None:
    tokens = {role: token_urlsafe(32) for role in PRINCIPALS}
    with TemporaryDirectory() as directory:
        root = Path(directory)
        client_dir = root / "partner"
        client_dir.mkdir()
        url = URL.create("sqlite", database=str(root / "sender.sqlite3"))
        config = Config(str(ROOT / "backend/alembic.ini"))
        config.attributes["database_url"] = url
        command.upgrade(config, "head")
        engine = open_database(url)
        try:
            with Session(engine) as db, db.begin():
                provision(db, tokens)
            journal = Journal(root / "trusted.sqlite3", token_bytes(32))
            journal.initialize(ORGANIZATION)
            app = create_app(engine, Gateway(journal, token_urlsafe(32)))
            with (
                loopback_server(app) as port,
                httpx.Client(
                    base_url=f"http://127.0.0.1:{port}/api", trust_env=False, timeout=5
                ) as client,
            ):

                def login(role: str) -> dict[str, str]:
                    result = client.post("auth/login", json={"token": tokens[role]})
                    result.raise_for_status()
                    return {"Authorization": "Bearer " + result.json()["access_token"]}

                admin, subject = login("admin"), login("subject")
                client.post(
                    "policies/loan-v1/publish",
                    headers=admin,
                    json={"expected_version": 1},
                ).raise_for_status()
                grant = client.post(
                    "subject/consents",
                    headers=subject,
                    json={
                        "partner_id": "partner-01",
                        "purpose": "loan_processing",
                        "notice_version": "1",
                        "scope": [["name"], ["loan_status"]],
                        "expires_at": (
                            datetime.now(UTC) + timedelta(hours=1)
                        ).isoformat(),
                    },
                )
                grant.raise_for_status()
                partner_probe(port, tokens["partner"], "allow", str(client_dir))
                client.post(
                    f"subject/consents/{grant.json()['id']}/revoke", headers=subject
                ).raise_for_status()
                partner_probe(port, tokens["partner"], "deny", str(client_dir))
                head = client.get("audit/verify", headers=admin)
                head.raise_for_status()
                if head.json()["sequence"] != 2:
                    raise RuntimeError("Unexpected audit sequence")
        finally:
            engine.dispose()


if __name__ == "__main__":
    run()
    print(
        "Private worker, separate partner process, projection and revoke checks passed."
    )
    print(
        "Raw route HTTP 404. Partner audit read HTTP 403. Two audit entries verified."
    )
