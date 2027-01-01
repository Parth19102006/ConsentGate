"""Receiver-owned schema. A published version is immutable."""

from typing import Literal

from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..contracts import Contract
from ..core.decisions import Version
from ..gateway.envelope import RECEIVER, Scope
from ..models import ReceiverManifest


class Rule(Contract):
    path: tuple[Literal["name", "loan_status"]]
    type: Literal["string"]
    required: bool = Field(strict=True)


class Manifest(Scope):
    fields: tuple[Rule, ...] = Field(min_length=1, max_length=2)

    @model_validator(mode="after")
    def validate_fields(self) -> Manifest:
        if len({rule.path for rule in self.fields}) != len(self.fields):
            raise ValueError("Duplicate receiver field")
        if not any(rule.required for rule in self.fields):
            raise ValueError("Require at least one field")
        return self


class Revision(Manifest):
    version: Version
    published: bool


def history(db: Session) -> list[Revision]:
    rows = db.scalars(
        select(ReceiverManifest)
        .where(ReceiverManifest.organization_id == RECEIVER)
        .order_by(ReceiverManifest.version.desc())
    )
    return [
        Revision(
            **Manifest.model_validate_json(row.schema_body).model_dump(),
            version=row.version,
            published=row.published,
        )
        for row in rows
    ]


def save(db: Session, draft: Manifest, expected: int) -> Revision:
    revisions = history(db)
    latest = revisions[0].version if revisions else 0
    if latest != expected or latest >= 100:
        raise ValueError("Stale or full receiver history")
    db.add(
        ReceiverManifest(
            organization_id=RECEIVER,
            version=latest + 1,
            schema_body=draft.model_dump_json(),
            published=False,
        )
    )
    return Revision(**draft.model_dump(), version=latest + 1, published=False)


def publish(db: Session, version: int) -> Revision:
    revisions = history(db)
    if not revisions or revisions[0].version != version or revisions[0].published:
        raise ValueError("Stale manifest")
    row = db.get(ReceiverManifest, (RECEIVER, version))
    if not row:
        raise ValueError("Missing manifest")
    row.published = True
    return revisions[0].model_copy(update={"published": True})
