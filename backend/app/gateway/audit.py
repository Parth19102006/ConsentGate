"""Canonical audit records and independently stored, authenticated chain heads."""

import hmac
import json
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field
from sqlalchemy import Table, select
from sqlalchemy.orm import Session

from ..contracts import AuditEntry, Contract, TransferEvent

GENESIS = "0" * 64


class AuditFailure(Exception):
    """Reject release when durable evidence cannot be established."""


ReviewNote = Literal[
    "Outside approved scope", "Sender policy needs review", "Manifest needs review"
]


class Receipt(Contract):
    status: Literal["accepted", "quarantined", "rejected", "reviewed"]
    manifest_version: int | None
    verified: bool
    review_of: UUID | None = None
    note: ReviewNote | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    resolution: Literal["kept_withheld"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    reviewer_id: UUID | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class TransferContext(Contract):
    service_id: UUID
    subject_id: UUID | None
    grant_id: UUID | None
    policy_id: UUID | None
    operation_id: str
    path_scope: UUID
    receipt: Receipt | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    # Omit absent metadata to preserve canonical bytes for older entries.
    fixture_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$", exclude_if=lambda value: value is None
    )


class Entry(AuditEntry):
    context: TransferContext


def canonical(entry: Entry, *, include_hash: bool = True) -> str:
    data = entry.model_dump(
        mode="json", exclude=None if include_hash else {"current_hash"}
    )
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def entry_hash(entry: Entry) -> str:
    return sha256(canonical(entry, include_hash=False).encode("ascii")).hexdigest()


class Head(Contract):
    organization_id: UUID
    chain_id: UUID
    sequence: int
    current_hash: str


class Journal:
    """The checkpoint file and its secret must be controlled outside the sender DB."""

    def __init__(self, checkpoint: Path, key: bytes) -> None:
        if len(key) < 32:
            raise ValueError("A random audit key of at least 32 bytes is required")
        self.checkpoint = checkpoint.resolve()
        self._key = key

    def pseudonym(self, domain: str, identifier: str) -> UUID:
        message = json.dumps(["identity", domain, identifier]).encode()
        return UUID(bytes=hmac.digest(self._key, message, "sha256")[:16], version=4)

    def signature(self, head: Head) -> str:
        return hmac.digest(
            self._key, b"head:" + head.model_dump_json().encode(), "sha256"
        ).hex()

    def initialize(self, organization: str) -> None:
        """Explicit offline setup. Requests never recreate a missing checkpoint."""
        head = Head(
            organization_id=self.pseudonym("organization", organization),
            chain_id=uuid4(),
            sequence=0,
            current_hash=GENESIS,
        )
        with closing(sqlite3.connect(self.checkpoint)) as store, store:
            store.execute(
                "CREATE TABLE IF NOT EXISTS heads (organization TEXT PRIMARY KEY, "
                "body TEXT NOT NULL, signature TEXT NOT NULL)"
            )
            store.execute(
                "INSERT INTO heads VALUES (?, ?, ?)",
                (
                    str(head.organization_id),
                    head.model_dump_json(),
                    self.signature(head),
                ),
            )

    @contextmanager
    def locked_head(
        self, organization: str, *, write: bool = True
    ) -> Generator[tuple[sqlite3.Connection, Head]]:
        org = self.pseudonym("organization", organization)
        with (
            closing(
                sqlite3.connect(
                    self.checkpoint.as_uri() + "?mode=rw", uri=True, timeout=3
                )
            ) as store,
            store,
        ):
            store.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            row = store.execute(
                "SELECT body, signature FROM heads WHERE organization = ?", (str(org),)
            ).fetchone()
            if row is None:
                raise AuditFailure("Missing checkpoint")
            head = Head.model_validate_json(row[0])
            if head.organization_id != org or not hmac.compare_digest(
                self.signature(head), row[1]
            ):
                raise AuditFailure("Invalid checkpoint")
            yield store, head

    def verify(self, db: Session, head: Head) -> None:
        records: Table = db.connection().info["audit_records"]
        rows = db.execute(
            select(records.c.sequence, records.c.body)
            .where(records.c.organization_id == str(head.organization_id))
            .order_by(records.c.sequence)
        )
        previous = GENESIS
        count = 0
        for count, row in enumerate(rows, 1):
            entry = Entry.model_validate_json(row.body)
            if (
                entry.organization_id != head.organization_id
                or entry.chain_id != head.chain_id
                or entry.sequence != count
                or row.sequence != count
                or entry.previous_hash != previous
                or entry.current_hash != entry_hash(entry)
                or row.body != canonical(entry)
            ):
                raise AuditFailure("Invalid audit record")
            previous = entry.current_hash
        if head.sequence != count or not hmac.compare_digest(
            head.current_hash, previous
        ):
            raise AuditFailure("Checkpoint mismatch")

    def append(
        self,
        db: Session,
        store: sqlite3.Connection,
        head: Head,
        event: TransferEvent,
        context: TransferContext,
    ) -> Entry:
        self.verify(db, head)
        entry = Entry(
            organization_id=head.organization_id,
            chain_id=head.chain_id,
            sequence=head.sequence + 1,
            recorded_at=datetime.now(UTC),
            event_id=uuid4(),
            event=event,
            context=context,
            previous_hash=head.current_hash,
            current_hash=GENESIS,
        )
        entry = entry.model_copy(update={"current_hash": entry_hash(entry)})
        records: Table = db.connection().info["audit_records"]
        db.execute(
            records.insert().values(
                organization_id=str(entry.organization_id),
                sequence=entry.sequence,
                body=canonical(entry),
            )
        )
        updated = head.model_copy(
            update={"sequence": entry.sequence, "current_hash": entry.current_hash}
        )
        updated_rows = store.execute(
            "UPDATE heads SET body = ?, signature = ? WHERE organization = ?",
            (
                updated.model_dump_json(),
                self.signature(updated),
                str(head.organization_id),
            ),
        )
        if updated_rows.rowcount != 1:
            raise AuditFailure("Checkpoint update failed")
        return entry
