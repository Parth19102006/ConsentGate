"""Private receiver application. Only the demo bridge exposes operator routes."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import Field
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from .. import auth
from ..contracts import Contract
from ..gateway.audit import Entry, Head, ReviewNote
from ..gateway.envelope import RECEIVER
from ..models import Credential
from . import manifest
from .guard import Guard, records


class Intake(Contract):
    header: str = Field(max_length=4096)
    payload: dict[str, object]


class Draft(Contract):
    manifest: manifest.Manifest
    expected_version: int = Field(ge=0, strict=True)


class Publish(Contract):
    expected_version: int = Field(gt=0, strict=True)


class Review(Contract):
    event_id: UUID
    note: ReviewNote


class Feed(Contract):
    head: Head
    items: list[Entry]


def operator(identity: auth.Identity) -> Credential:
    if (
        identity.organization_id != RECEIVER
        or identity.role != "admin"
        or identity.principal != "receiver-admin"
    ):
        raise HTTPException(403, "FORBIDDEN")
    return identity


Operator = Annotated[Credential, Depends(operator)]


def create_receiver(engine: Engine, guard: Guard) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.engine = engine

    @app.post("/api/receiver/login")
    def login(body: auth.Login, db: auth.Db) -> auth.SessionToken:
        session = auth.login(body, db)
        if session.organization_id != RECEIVER or session.role != "admin":
            raise HTTPException(403, "FORBIDDEN")
        return session

    @app.post("/api/receiver/logout")
    def logout(request: Request, db: auth.Db, identity: Operator) -> Response:
        return auth.logout(request, db, identity)

    @app.get("/api/receiver/manifests")
    def versions(db: auth.Db, identity: Operator) -> list[manifest.Revision]:
        return manifest.history(db)

    @app.post("/api/receiver/manifests/validate")
    def validate(body: manifest.Manifest, identity: Operator) -> manifest.Manifest:
        return body

    @app.post("/api/receiver/manifests")
    def save(body: Draft, db: auth.Db, identity: Operator) -> manifest.Revision:
        try:
            return manifest.save(db, body.manifest, body.expected_version)
        except ValueError:
            raise HTTPException(409, "STALE_MANIFEST") from None

    @app.post("/api/receiver/manifests/publish")
    def publish(body: Publish, db: auth.Db, identity: Operator) -> manifest.Revision:
        try:
            return manifest.publish(db, body.expected_version)
        except ValueError:
            raise HTTPException(409, "STALE_MANIFEST") from None

    @app.get("/api/receiver/audit/verify")
    def verify(db: auth.Db, identity: Operator) -> Head:
        with guard.journal.locked_head(RECEIVER, write=False) as (_, head):
            guard.journal.verify(db, head)
            return head

    @app.get("/api/receiver/events")
    def events(db: auth.Db, identity: Operator) -> Feed:
        head = verify(db, identity)
        return Feed(head=head, items=records(db, head))

    @app.get("/api/receiver/quarantine")
    def quarantine(db: auth.Db, identity: Operator) -> list[Entry]:
        return [
            e
            for e in events(db, identity).items
            if e.context.receipt
            and e.context.receipt.status in ("quarantined", "reviewed")
        ]

    @app.post("/api/receiver/quarantine/review")
    def review(body: Review, db: auth.Db, identity: Operator) -> Entry:
        try:
            return guard.review(db, body.event_id, body.note, identity.id)
        except ValueError:
            raise HTTPException(409, "REVIEW_UNAVAILABLE") from None

    @app.post("/private/receive")
    def receive(body: Intake) -> Entry:
        with Session(engine) as db:
            entry, projected = guard.receive(db, body.header, body.payload)
            # The synthetic consumer takes only the safe projection. No value leaves
            # this process. The receipt lists the paths actually released.
            if set(projected) != {
                field.path[0] for field in entry.event.fields if field.action == "allow"
            }:
                raise RuntimeError("Projection mismatch")
            return entry

    return app
