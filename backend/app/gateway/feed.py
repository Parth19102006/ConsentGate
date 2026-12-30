"""Organization-scoped, verified and bounded audit reads."""

import sqlite3
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import Table, func, select
from sqlalchemy.exc import SQLAlchemyError

from ..auth import Db, admin
from ..contracts import Contract, Reason, TransferEvent
from ..models import Credential
from .audit import AuditFailure, Entry, Head, Journal

router = APIRouter(prefix="/api")
Admin = Annotated[Credential, Depends(admin)]


class Page(Contract):
    items: list[Entry] | list[TransferEvent]
    next_after: int | None


def verified(request: Request, db: Db, identity: Admin) -> Head:
    journal: Journal = request.app.state.gateway.journal
    try:
        with journal.locked_head(identity.organization_id, write=False) as (_, head):
            journal.verify(db, head)
            return head
    except AuditFailure, sqlite3.Error, SQLAlchemyError, ValueError, OSError, TypeError:
        raise HTTPException(503, Reason.AUDIT_UNAVAILABLE.value) from None


@router.get("/audit/verify")
def verify(request: Request, db: Db, identity: Admin) -> Head:
    return verified(request, db, identity)


@router.get("/transfers")
@router.get("/audit/events")
def events(
    request: Request,
    db: Db,
    identity: Admin,
    after: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    outcome: Literal["allow", "deny"] | None = None,
    reason: Reason | None = None,
    partner_id: UUID | None = None,
) -> Page:
    head = verified(request, db, identity)
    records: Table = db.connection().info["audit_records"]
    query = select(records.c.body).where(
        records.c.organization_id == str(head.organization_id),
        records.c.sequence > after,
    )
    for name, value in (
        ("outcome", outcome),
        ("reason", reason),
        ("partner_id", partner_id),
    ):
        if value is not None:
            query = query.where(
                func.json_extract(records.c.body, "$.event." + name) == str(value)
            )
    rows = db.scalars(query.order_by(records.c.sequence).limit(limit + 1)).all()
    entries = [Entry.model_validate_json(row) for row in rows[:limit]]
    cursor = entries[-1].sequence if len(rows) > limit else None
    if request.url.path == "/api/transfers":
        return Page(items=[entry.event for entry in entries], next_after=cursor)
    return Page(items=entries, next_after=cursor)
