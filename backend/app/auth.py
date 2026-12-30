"""Opaque role-bound sessions for high-entropy provisioned credentials."""

import re
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from .contracts import Contract
from .models import Credential, LoginSession

router = APIRouter(prefix="/api/auth")
SESSION_LIFETIME = timedelta(minutes=15)


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def digest(token: str) -> str:
    # Only 256-bit randomly generated credentials are provisioned.
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise HTTPException(401, "UNAUTHENTICATED")
    return sha256(token.encode("ascii")).hexdigest()


def database(request: Request) -> Generator[Session]:
    with Session(request.app.state.engine) as db, db.begin():
        # Serialize writers before reading versions. A decision sees one
        # consistent snapshot, including earlier committed revocations.
        db.connection().exec_driver_sql(
            "BEGIN IMMEDIATE" if request.method == "POST" else "BEGIN"
        )
        yield db


Db = Annotated[Session, Depends(database, scope="function")]


def session_digest(request: Request) -> str:
    headers = request.headers.getlist("authorization")
    if len(headers) != 1 or not headers[0].startswith("Bearer "):
        raise HTTPException(401, "UNAUTHENTICATED")
    return digest(headers[0][7:])


def authenticate(request: Request, db: Db) -> Credential:
    session = db.get(LoginSession, session_digest(request))
    if session is None or session.expires_at <= utc_now():
        raise HTTPException(401, "UNAUTHENTICATED")
    identity = db.get(Credential, session.credential_id)
    if identity is None or not identity.active:
        raise HTTPException(401, "UNAUTHENTICATED")
    return identity


Identity = Annotated[Credential, Depends(authenticate)]


def admin(identity: Identity) -> Credential:
    if identity.role != "admin":
        raise HTTPException(403, "FORBIDDEN")
    return identity


def subject(identity: Identity) -> Credential:
    if identity.role != "subject":
        raise HTTPException(403, "FORBIDDEN")
    return identity


def partner(identity: Identity) -> Credential:
    if identity.role != "partner":
        raise HTTPException(403, "FORBIDDEN")
    return identity


class Login(Contract):
    token: SecretStr


class Profile(Contract):
    role: str
    organization_id: str


class SessionToken(Profile):
    access_token: str
    expires_in: int


@router.post("/login")
def login(body: Login, db: Db) -> SessionToken:
    credential = db.scalar(
        select(Credential).where(
            Credential.digest == digest(body.token.get_secret_value()),
            Credential.active.is_(True),
        )
    )
    if credential is None:
        raise HTTPException(401, "UNAUTHENTICATED")
    token = token_urlsafe(32)
    db.add(
        LoginSession(
            digest=digest(token),
            credential_id=credential.id,
            expires_at=utc_now() + SESSION_LIFETIME,
        )
    )
    return SessionToken(
        access_token=token,
        role=credential.role,
        organization_id=credential.organization_id,
        expires_in=int(SESSION_LIFETIME.total_seconds()),
    )


@router.get("/me")
def me(identity: Identity) -> Profile:
    return Profile(role=identity.role, organization_id=identity.organization_id)


@router.post("/logout", status_code=204)
def logout(request: Request, db: Db, identity: Identity) -> Response:
    session = db.get(LoginSession, session_digest(request))
    if session is not None and session.credential_id == identity.id:
        db.delete(session)
    return Response(status_code=204)
