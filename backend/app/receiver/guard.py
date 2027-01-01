"""Receiver decisions are derived from the signed payload and local manifest."""

from time import monotonic, time
from uuid import UUID, uuid4

from sqlalchemy import Table, delete, func, select
from sqlalchemy.orm import Session

from ..contracts import FieldDecision, Reason, TransferEvent
from ..gateway.audit import (
    AuditFailure,
    Entry,
    Head,
    Journal,
    Receipt,
    ReviewNote,
    TransferContext,
)
from ..gateway.envelope import RECEIVER, SENDER, Envelope, Exchange
from ..models import Replay
from .manifest import Revision, history

MAX_REPLAYS = 256
MAX_EVENTS = 512


def records(db: Session, head: Head) -> list[Entry]:
    records: Table = db.connection().info["audit_records"]
    rows = db.scalars(
        select(records.c.body)
        .where(records.c.organization_id == str(head.organization_id))
        .order_by(records.c.sequence.desc())
    )
    return [Entry.model_validate_json(row) for row in rows]


def claim(db: Session, envelope: Envelope, now: int) -> bool:
    db.execute(
        delete(Replay).where(
            Replay.organization_id == RECEIVER, Replay.expires_at <= now
        )
    )
    identifier = str(envelope.transfer_id)
    if db.get(Replay, (RECEIVER, identifier)) is not None:
        return False
    count = db.scalar(
        select(func.count())
        .select_from(Replay)
        .where(Replay.organization_id == RECEIVER)
    )
    if count is None or count >= MAX_REPLAYS:
        raise AuditFailure("Receiver replay capacity reached")
    db.add(
        Replay(
            organization_id=RECEIVER,
            transfer_id=identifier,
            expires_at=envelope.expires_at,
        )
    )
    return True


def project(
    manifest: Revision, payload: dict[str, object]
) -> tuple[dict[str, str], tuple[FieldDecision, ...]]:
    rules = {rule.path[0]: rule for rule in manifest.fields}
    projected: dict[str, str] = {}
    decisions: list[FieldDecision] = []
    for name, value in payload.items():
        if name not in rules:
            decisions.append(
                FieldDecision(
                    path=(name,), action="strip", reason=Reason.FIELD_NOT_ALLOWED
                )
            )
        elif isinstance(value, str) and value.strip():
            projected[name] = value
            decisions.append(
                FieldDecision(path=(name,), action="allow", reason=Reason.ALLOW)
            )
        else:
            raise ValueError("Invalid receiver type")
    if any(rule.required and name not in projected for name, rule in rules.items()):
        raise ValueError("Missing required field")
    return projected, tuple(decisions)


class Guard:
    def __init__(self, journal: Journal, exchange: Exchange):
        self.journal = journal
        self.exchange = exchange

    def receive(
        self, db: Session, header: str, payload: dict[str, object]
    ) -> tuple[Entry, dict[str, str]]:
        start = monotonic()
        with self.journal.locked_head(RECEIVER) as (store, head), db.begin():
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            self.journal.verify(db, head)
            if head.sequence >= MAX_EVENTS:
                raise AuditFailure("Receiver event capacity reached")
            now = int(time())
            envelope = None
            try:
                envelope = self.exchange.verify(header, payload, now)
            except ValueError:
                pass
            manifest = next((r for r in history(db) if r.published), None)
            projection: dict[str, str] = {}
            fields: tuple[FieldDecision, ...] = ()
            reason = Reason.ENVELOPE_INVALID
            if envelope:
                reason = Reason.RECEIVER_MANIFEST_MISMATCH
                if not claim(db, envelope, now):
                    reason = Reason.REPLAY_DETECTED
                elif manifest:
                    try:
                        projection, fields = project(manifest, payload)
                        if all(f.action == "allow" for f in fields):
                            reason = Reason.ALLOW
                    except ValueError:
                        pass
            status = (
                "accepted"
                if reason == Reason.ALLOW
                else ("quarantined" if projection else "rejected")
            )
            event = TransferEvent(
                transfer_id=envelope.transfer_id if envelope else uuid4(),
                request_id=uuid4(),
                partner_id=self.journal.pseudonym("sender", SENDER),
                purpose=envelope.purpose if envelope else "unverified",
                outcome="allow" if projection else "deny",
                reason=reason,
                fields=fields,
                policy_version=envelope.policy_version if envelope else None,
                consent_version=None,
                latency_ms=int((monotonic() - start) * 1000),
            )
            context = TransferContext(
                service_id=self.journal.pseudonym("receiver", RECEIVER),
                subject_id=None,
                grant_id=None,
                policy_id=None,
                operation_id=envelope.operation if envelope else "unverified",
                path_scope=head.chain_id,
                receipt=Receipt(
                    status=status,
                    verified=envelope is not None,
                    manifest_version=manifest.version if manifest else None,
                ),
            )
            entry = self.journal.append(db, store, head, event, context)
        return entry, projection

    def review(
        self, db: Session, event_id: UUID, note: ReviewNote, reviewer: str
    ) -> Entry:
        with self.journal.locked_head(RECEIVER) as (store, head):
            self.journal.verify(db, head)
            rows = records(db, head)
            original = next((e for e in rows if e.event_id == event_id), None)
            if (
                head.sequence >= MAX_EVENTS
                or not original
                or not original.context.receipt
                or original.context.receipt.status != "quarantined"
                or any(
                    e.context.receipt and e.context.receipt.review_of == event_id
                    for e in rows
                )
            ):
                raise ValueError("Quarantine unavailable")
            context = original.context.model_copy(
                update={
                    "receipt": Receipt(
                        status="reviewed",
                        verified=True,
                        manifest_version=original.context.receipt.manifest_version,
                        review_of=event_id,
                        note=note,
                        resolution="kept_withheld",
                        reviewer_id=self.journal.pseudonym("reviewer", reviewer),
                    )
                }
            )
            event = original.event.model_copy(
                update={
                    "request_id": uuid4(),
                    "fields": (),
                    "outcome": "deny",
                    "latency_ms": 0,
                }
            )
            return self.journal.append(db, store, head, event, context)
