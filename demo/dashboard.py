"""Single-operator sender demo. Only this launcher enables the demo endpoints."""

import asyncio
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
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
from backend.app.gateway.envelope import Exchange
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
from backend.app.scanner.cases import Cases
from backend.app.scanner.json_data import decode, mapping
from backend.app.scanner.openapi import parse_spec
from demo.control import provision
from demo.lending_api import DEMO
from demo.receiver import Receiver
from demo.runner import ROOT, loopback_server
from demo.seed import ORGANIZATION
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import TypeAdapter
from sqlalchemy import URL, Integer, Table, literal_column, select
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import Receive, Scope, Send

from alembic import command


class Result(Contract):
    status: int
    fields: list[str]
    reason: Reason | None = None
    transfer_id: str | None = None
    receiver_status: str | None = None
    receiver_reason: Reason | None = None
    replay_reason: Reason | None = None


class FindingView(Contract):
    finding_key: str | None
    path: FieldPath
    expected_type: str | None
    classification: str | None
    confidence_band: str | None
    category: str | None
    discrepancy: str
    observed_type: str | None
    evidence: dict[str, str] | None


class Shape(Contract):
    path: tuple[str | None, ...]
    type: str


SHAPES = TypeAdapter(list[Shape])


class RunView(Contract):
    id: str
    stage: str
    case_id: str
    status: str
    reason_code: str | None
    observed: list[Shape] | None


class Snapshot(Contract):
    service: str
    revision: str
    case: str
    subject: str
    spec_sha256: str
    documented: list[Shape]
    baseline_id: str | None
    since_sequence: int
    since_grant: int
    policy: registry.PolicyView
    grants: list[registry.GrantView]
    runs: list[RunView]
    findings: list[FindingView]
    proof: dict[str, object] | None
    transfer: Result | None
    recent: list[Entry]


class Action(Contract):
    action: Literal[
        "baseline", "transfer", "marketing", "rescan", "deliver", "invalid", "replay"
    ]
    case: Literal["leaky"] = "leaky"
    spec_sha256: str | None = None


class Reset(Contract):
    confirm: Literal["fresh synthetic session"]


def dashboard(
    app: FastAPI, gateway: Gateway, tokens: dict[str, str], pin: str, receiver: Receiver
) -> None:
    lock = Lock()
    baseline: Observation | None = None
    proof_report: dict[str, object] | None = None
    transfer: Result | None = None
    since_sequence = 0
    since_grant = 0
    engine = app.state.engine
    spec = (DEMO / "openapi/lending.json").read_bytes()
    cases = (DEMO / "cases/loans.json").read_bytes()
    case = next(c for c in Cases.model_validate_json(cases).cases if c.id == "leaky")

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
            .order_by(literal_column("scan_runs.rowid", Integer).desc())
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
            case=case.id,
            subject=case.subject_ref,
            spec_sha256=sha256(spec).hexdigest(),
            documented=[
                Shape(path=(key,), type=value.kind)
                for key, value in parse_spec(
                    spec, service.spec_revision
                ).schema.properties.items()
            ],
            baseline_id=baseline.result.run_id if baseline else None,
            since_sequence=since_sequence,
            since_grant=since_grant,
            policy=policy,
            grants=grants,
            runs=[
                RunView(
                    id=r.id,
                    stage=r.stage,
                    case_id=r.case_id,
                    status=r.status,
                    reason_code=r.reason_code,
                    observed=SHAPES.validate_python(r.coverage["observed"])
                    if r.coverage
                    else None,
                )
                for r in runs
            ],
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
                    payload = mapping(decode(response.content, 65536))
                    transfer_id = response.headers["X-Transfer-ID"]
                    if action in ("deliver", "invalid", "replay"):
                        # A failed handoff must not leave the previous approval visible.
                        transfer = Result(
                            status=200,
                            transfer_id=transfer_id,
                            fields=[],
                            receiver_status="unconfirmed",
                        )
                        header = (
                            response.headers["X-Transfer-Envelope"]
                            if action != "invalid"
                            else ""
                        )
                        entry = receiver.deliver(header, payload)
                        receipt = entry.context.receipt
                        if not receipt or (
                            receipt.verified
                            and str(entry.event.transfer_id) != transfer_id
                        ):
                            raise HTTPException(503, "RECEIVER_UNAVAILABLE")
                        replay = (
                            receiver.deliver(header, payload)
                            if action == "replay"
                            else None
                        )
                        transfer = Result(
                            status=200,
                            transfer_id=transfer_id,
                            fields=sorted(
                                f.path[0]
                                for f in entry.event.fields
                                if f.action == "allow" and f.path[0]
                            ),
                            receiver_status=receipt.status,
                            receiver_reason=entry.event.reason,
                            replay_reason=replay.event.reason if replay else None,
                        )
                        return
                    transfer = Result(
                        status=200,
                        fields=sorted(payload),
                        transfer_id=transfer_id,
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
        nonlocal baseline, proof_report, transfer, since_sequence, since_grant
        sequence, version = 0, 0
        # Close the admin read transaction before the gateway starts its own writes.
        with lock, Session(engine, expire_on_commit=False) as db:
            with db.begin():
                identity = auth.admin(auth.authenticate(request, db))
                if identity.organization_id != ORGANIZATION:
                    raise HTTPException(403, "FORBIDDEN")
                if body.spec_sha256 and body.spec_sha256 != sha256(spec).hexdigest():
                    raise HTTPException(409, "STALE_SPEC")
                policies = registry.list_policies(db, identity)
                if not policies:
                    raise HTTPException(409, "POLICY_UNAVAILABLE")
                policy = policies[0]
                if body.action == "baseline":
                    sequence = feed.verified(request, db, identity).sequence
                    version = db.scalar(
                        select(ConsentGrant.version)
                        .where(ConsentGrant.subject_ref == case.subject_ref)
                        .order_by(ConsentGrant.version.desc())
                        .limit(1)
                    )
            proof = ProofSession(
                db, gateway.journal, spec, cases, pin, body.case, policy
            )
            if body.action == "baseline":
                baseline = asyncio.run(proof.baseline(tokens["scanner"]))
                since_sequence = sequence
                since_grant = version or 0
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
def workspace(
    admin: str,
    subject: str,
    receiver_credential: str,
    *,
    partner_token: str | None = None,
) -> Generator[FastAPI]:
    tokens = {
        "admin": admin,
        "subject": subject,
        "partner": partner_token or token_urlsafe(32),
        "scanner": token_urlsafe(32),
    }
    pin = sha256((DEMO / "fixtures/loans.json").read_bytes()).hexdigest()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        key = token_bytes(32)
        receiver = Receiver(root, receiver_credential, key)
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
                journal,
                secret,
                PrivateTransport(secret, fixture_sha256=pin),
                exchange=Exchange(key),
            )
            app = create_app(engine, gateway)
            dashboard(app, gateway, tokens, pin, receiver)
            receiver.mount(app)
            yield app
        finally:
            receiver.close()
            engine.dispose()


@contextmanager
def serve(
    admin: str, subject: str, *, ui: bool = True, receiver_credential: str | None = None
) -> Generator[int]:
    credential = receiver_credential or token_urlsafe(32)
    if credential in (admin, subject):
        raise ValueError("Receiver requires a distinct credential")
    # Retire whole workspaces. An in-flight request retains its original app.
    with ExitStack() as resources:
        current = resources.enter_context(workspace(admin, subject, credential))
        remaining = 3
        lock = Lock()
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])

        @app.post("/api/demo/reset")
        def reset(body: Reset, request: Request) -> bool:
            nonlocal current, remaining
            with lock:
                with Session(current.state.engine) as db, db.begin():
                    actor = auth.admin(auth.authenticate(request, db))
                    if actor.organization_id != ORGANIZATION:
                        raise HTTPException(403, "FORBIDDEN")
                if not remaining:
                    raise HTTPException(409, "DEMO_LIMIT")
                fresh = resources.enter_context(workspace(admin, subject, credential))
                fresh.state.port = current.state.port
                current = fresh
                remaining -= 1
            return True

        if ui:
            dist = ROOT / "frontend/dist"
            if not (dist / "index.html").is_file():
                raise SystemExit("Build the frontend with npm run build first.")
            app.mount("/assets", StaticFiles(directory=dist / "assets"))
            app.get("/")(lambda: FileResponse(dist / "index.html"))

        async def dispatch(scope: Scope, receive: Receive, send: Send) -> None:
            await current(scope, receive, send)

        app.mount("/", dispatch)
        with loopback_server(app) as port:
            current.state.port = port
            yield port


def main() -> None:
    admin = getpass("New admin credential (43 URL-safe characters): ")
    subject = getpass("New subject credential (43 URL-safe characters): ")
    receiver_token = getpass("New receiver credential (43 URL-safe characters): ")
    with serve(admin, subject, receiver_credential=receiver_token) as port:
        print(f"Open http://127.0.0.1:{port}/ in your browser.")
        input("Press Enter to end the demo and remove its temporary data. ")


if __name__ == "__main__":
    main()
