"""Single-operator sender demo. Only this launcher enables the demo endpoints."""

import asyncio
from collections.abc import Generator
from contextlib import contextmanager
from getpass import getpass
from hashlib import sha256
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Literal

import httpx
from alembic.config import Config
from backend.app import auth, registry
from backend.app.contracts import Contract, FieldPath, Reason
from backend.app.db import open_database
from backend.app.gateway import feed
from backend.app.gateway.audit import Entry, Journal
from backend.app.gateway.proxy import PrivateTransport
from backend.app.gateway.service import Gateway
from backend.app.main import create_app
from backend.app.models import (
    ApiService,
    ConsentGrant,
    Credential,
    Finding,
    Partner,
    ScanRun,
    Subject,
)
from backend.app.proof import Observation, ProofSession, summarize
from demo.control import provision
from demo.lending_api import DEMO
from demo.runner import ROOT, loopback_server
from demo.seed import ORGANIZATION
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import URL, Table, select
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from alembic import command


class Result(Contract):
    status: int
    fields: list[str]
    reason: Reason | None = None
    transfer_id: str | None = None


class FindingView(Contract):
    path: FieldPath
    classification: str | None
    confidence_band: str | None
    category: str | None
    discrepancy: str
    observed_type: str | None
    evidence: dict[str, str] | None


class RunView(Contract):
    id: str
    stage: str
    case_id: str
    status: str
    reason_code: str | None


class Snapshot(Contract):
    service: str
    revision: str
    case: str
    policy: registry.PolicyView
    grants: list[registry.GrantView]
    runs: list[RunView]
    findings: list[FindingView]
    proof: dict[str, object] | None
    transfer: Result | None
    recent: list[Entry]


class Action(Contract):
    action: Literal["baseline", "transfer", "marketing", "rescan"]


def dashboard(app: FastAPI, gateway: Gateway, tokens: dict[str, str], pin: str) -> None:
    lock = Lock()
    baseline: Observation | None = None
    proof_report: dict[str, object] | None = None
    transfer: Result | None = None
    engine = app.state.engine
    spec = (DEMO / "openapi/lending.json").read_bytes()
    cases = (DEMO / "cases/loans.json").read_bytes()

    @app.get("/api/demo/available")
    def available() -> bool:
        return True

    @app.get("/api/demo/state")
    def state(request: Request) -> Snapshot:
        with lock, Session(engine) as db, db.begin():
            identity = auth.admin(auth.authenticate(request, db))
            return snapshot(request, db, identity)

    def snapshot(request: Request, db: Session, identity: Credential) -> Snapshot:
        if identity.organization_id != ORGANIZATION:
            raise HTTPException(403, "FORBIDDEN")
        head = feed.verified(request, db, identity)
        records: Table = db.connection().info["audit_records"]
        recent = db.scalars(
            select(records.c.body)
            .where(records.c.organization_id == str(head.organization_id))
            .order_by(records.c.sequence.desc())
            .limit(100)
        )
        policies = registry.list_policies(db, identity)
        if not policies:
            raise HTTPException(409, "POLICY_UNAVAILABLE")
        policy = policies[0]
        service = db.get(ApiService, policy.service_id)
        if service is None:
            raise HTTPException(409, "SERVICE_UNAVAILABLE")
        rows = db.scalars(
            select(ConsentGrant)
            .join(Partner)
            .join(Subject)
            .where(
                Partner.organization_id == identity.organization_id,
                Subject.organization_id == identity.organization_id,
            )
            .order_by(ConsentGrant.version.desc())
            .limit(100)
        )
        grants = [registry.view_grant(row, auth.utc_now()) for row in rows]
        runs = db.scalars(
            select(ScanRun)
            .where(ScanRun.service_id == service.id)
            .order_by(ScanRun.id)
            .limit(100)
        )
        findings = db.scalars(
            select(Finding)
            .where(Finding.run_id == (baseline.result.run_id if baseline else None))
            .order_by(Finding.id)
        )
        return Snapshot(
            service=service.id,
            revision=service.spec_revision,
            case="leaky",
            policy=policy,
            grants=grants,
            runs=[RunView.model_validate(r, from_attributes=True) for r in runs],
            findings=[
                FindingView.model_validate(f, from_attributes=True) for f in findings
            ],
            proof=proof_report,
            transfer=transfer,
            recent=[Entry.model_validate_json(row) for row in recent],
        )

    def partner_action(port: int, proof: ProofSession, action: str) -> None:
        nonlocal proof_report, transfer
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            trust_env=False,
            timeout=8,
            follow_redirects=False,
        ) as client:
            login = client.post("/api/auth/login", json={"token": tokens["partner"]})
            login.raise_for_status()
            session = auth.SessionToken.model_validate(login.json())
            if session.role != "partner" or session.organization_id != ORGANIZATION:
                raise HTTPException(403, "FORBIDDEN")
            headers = {"Authorization": "Bearer " + session.access_token}
            try:
                if action == "rescan":
                    if baseline is None:
                        raise HTTPException(409, "BASELINE_REQUIRED")
                    observation = asyncio.run(proof.replay(port, session.access_token))
                    proof_report = summarize(baseline, observation)
                    return
                response = client.get(
                    f"/gateway/loans/{proof.case.subject_ref}",
                    headers=headers,
                    params={
                        "purpose": "marketing"
                        if action == "marketing"
                        else proof.policy.purpose
                    },
                )
                if response.status_code == 200:
                    # Display the delivered field names only.
                    transfer = Result(
                        status=200,
                        fields=sorted(response.json()),
                        transfer_id=response.headers["X-Transfer-ID"],
                    )
                elif response.status_code in (403, 502):
                    transfer = Result(
                        status=response.status_code,
                        fields=[],
                        reason=Reason(response.json()["code"]),
                    )
                else:
                    raise HTTPException(503, "TRANSFER_UNAVAILABLE")
            finally:
                client.post("/api/auth/logout", headers=headers).raise_for_status()

    @app.post("/api/demo/actions")
    def act(body: Action, request: Request) -> bool:
        nonlocal baseline, proof_report, transfer
        # Close the admin read transaction before the gateway starts its own writes.
        with lock, Session(engine, expire_on_commit=False) as db:
            with db.begin():
                identity = auth.admin(auth.authenticate(request, db))
                if identity.organization_id != ORGANIZATION:
                    raise HTTPException(403, "FORBIDDEN")
                policies = registry.list_policies(db, identity)
                if not policies:
                    raise HTTPException(409, "POLICY_UNAVAILABLE")
                policy = policies[0]
            proof = ProofSession(db, gateway.journal, spec, cases, pin, "leaky", policy)
            if body.action == "baseline":
                baseline = asyncio.run(proof.baseline(tokens["scanner"]))
                gateway.redactor = proof.redactor
                proof_report = None
                transfer = None
            else:
                if baseline is None or baseline.comparison is None:
                    raise HTTPException(409, "BASELINE_REQUIRED")
                if policy.status != "published":
                    raise HTTPException(409, "POLICY_REQUIRED")
                proof.redactor = gateway.redactor
                partner_action(app.state.port, proof, body.action)
            return True


@contextmanager
def serve(admin: str, subject: str, *, ui: bool = True) -> Generator[int]:
    tokens = {
        "admin": admin,
        "subject": subject,
        "partner": token_urlsafe(32),
        "scanner": token_urlsafe(32),
    }
    pin = sha256((DEMO / "fixtures/loans.json").read_bytes()).hexdigest()
    with TemporaryDirectory() as directory:
        root = Path(directory)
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
            secret = token_urlsafe(32)
            gateway = Gateway(
                journal, secret, PrivateTransport(secret, fixture_sha256=pin)
            )
            app = create_app(engine, gateway)
            app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
            dashboard(app, gateway, tokens, pin)
            if ui:
                dist = ROOT / "frontend/dist"
                if not (dist / "index.html").is_file():
                    raise SystemExit("Build the frontend with npm run build first.")
                app.mount("/assets", StaticFiles(directory=dist / "assets"))
                app.get("/")(lambda: FileResponse(dist / "index.html"))
            with loopback_server(app) as port:
                app.state.port = port
                yield port
        finally:
            engine.dispose()


if __name__ == "__main__":
    admin = getpass("New admin credential (43 URL-safe characters): ")
    subject = getpass("New subject credential (43 URL-safe characters): ")
    with serve(admin, subject) as port:
        print(f"Open http://127.0.0.1:{port}/ in your browser.")
        input("Press Enter to end the demo and remove its temporary data. ")
