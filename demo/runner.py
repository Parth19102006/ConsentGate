"""Exercise the fixed P1 fixtures against a private, short-lived HTTP service."""

import json
import socket
import subprocess
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from typing import Literal

import httpx
import uvicorn
from alembic.config import Config
from backend.app.contracts import Contract
from backend.app.db import open_database
from demo.identities import Identities
from demo.lending_api import DEMO, lending_api
from demo.seed import seed
from pydantic import Field
from sqlalchemy import URL
from sqlalchemy.orm import Session

from alembic import command

ROOT = DEMO.parent


class Case(Contract):
    id: str
    subject_ref: str = Field(pattern=r"^subject-0[1-6]$")
    expected_status: Literal[200, 503]
    expected_schema: Literal["loan_summary", "invalid_json", "unavailable"]


class Cases(Contract):
    fixture_revision: Literal["1.0.0"]
    operation_id: Literal["getLoan"]
    partner_id: Literal["partner-01"]
    purpose: Literal["loan_processing"]
    cases: tuple[Case, ...] = Field(min_length=6, max_length=6)


@contextmanager
def private_service(scanner: str) -> Generator[int]:
    config = uvicorn.Config(
        lending_api(scanner),
        access_log=False,
        log_level="warning",
        proxy_headers=False,
    )
    server = uvicorn.Server(config)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 5
            while not server.started:
                if not thread.is_alive() or monotonic() >= deadline:
                    raise RuntimeError("Lending service startup failed")
                sleep(0.01)
            yield port
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            if thread.is_alive():
                raise RuntimeError("Lending service shutdown failed")


def check_cases(port: int, scanner: str, manifest: Cases) -> None:
    fixtures = json.loads((DEMO / "fixtures/loans.json").read_text(encoding="utf-8"))
    with httpx.Client(
        base_url=f"http://127.0.0.1:{port}",
        headers={"Authorization": f"Bearer {scanner}"},
        timeout=3,
        trust_env=False,
    ) as client:
        for case in manifest.cases:
            response = client.get(f"/loans/{case.subject_ref}")
            if response.status_code != case.expected_status:
                raise RuntimeError(f"{case.id}: unexpected HTTP status")
            if response.headers.get("content-type") != "application/json":
                raise RuntimeError(f"{case.id}: unexpected content type")
            if case.expected_schema == "invalid_json":
                try:
                    response.json()
                except json.JSONDecodeError:
                    continue
                raise RuntimeError(f"{case.id}: expected malformed JSON")
            expected = (
                {"error": "unavailable"}
                if case.expected_schema == "unavailable"
                else fixtures[case.subject_ref]
            )
            if response.json() != expected:
                raise RuntimeError(f"{case.id}: fixture mismatch")


def run() -> None:
    manifest = Cases.model_validate_json((DEMO / "cases/loans.json").read_bytes())
    identities = Identities()
    with TemporaryDirectory() as directory, private_service(identities.scanner) as port:
        url = URL.create("sqlite", database=str(Path(directory) / "demo.sqlite3"))
        config = Config(str(ROOT / "backend/alembic.ini"))
        config.attributes["database_url"] = url
        command.upgrade(config, "head")
        engine = open_database(url)
        try:
            with Session(engine) as db, db.begin():
                seed(db, identities, identities.admin, f"http://127.0.0.1:{port}")
                if not identities.authorize_partner(
                    db, identities.partner, manifest.operation_id, manifest.purpose
                ):
                    raise RuntimeError("Loan processing scope unavailable")
                if identities.authorize_partner(
                    db, identities.partner, manifest.operation_id, "marketing"
                ):
                    raise RuntimeError("Marketing scope was granted")
                if identities.subject_session(db, identities.subject) != "subject-02":
                    raise RuntimeError("Subject session unavailable")
            check_cases(port, identities.scanner, manifest)
            subprocess.run(
                [sys.executable, "-m", "demo.partner_app", str(port)],
                input=identities.partner,
                text=True,
                cwd=ROOT,
                timeout=10,
                check=True,
            )
        finally:
            engine.dispose()


if __name__ == "__main__":
    run()
    print("Six saved cases passed. Loan processing allowed, marketing denied.")
    print("Subject session verified. Partner raw access denied (HTTP 403).")
