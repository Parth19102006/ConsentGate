"""Authenticated metadata for the fixed synthetic lending exchange."""

import hmac
import json
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from ..contracts import Contract
from ..core.decisions import Version
from ..scanner.json_data import decode

SENDER = "demo-lender"
RECEIVER = "demo-receiver"
TTL = 30
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Scope(Contract):
    sender: Literal["demo-lender"] = SENDER
    receiver: Literal["demo-receiver"] = RECEIVER
    operation: Literal["getLoan"] = "getLoan"
    route: Literal["/loans/{subject_ref}"] = "/loans/{subject_ref}"
    purpose: Literal["loan_processing"] = "loan_processing"


class Envelope(Scope):
    transfer_id: UUID
    policy_version: Version
    schema_revision: Literal["1.0.0"]
    key_id: Literal["demo-v1"]
    issued_at: Version
    expires_at: Version
    projection: dict[Literal["name", "loan_status"], Literal["string"]]
    payload_digest: Digest
    signature: Digest


def canonical(data: object) -> bytes:
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")


class Exchange:
    def __init__(self, key: bytes):
        if len(key) != 32:
            raise ValueError("Expected a dedicated 256-bit exchange key")
        self._key = key

    def mac(self, domain: bytes, data: object) -> str:
        return hmac.digest(self._key, domain + canonical(data), "sha256").hex()

    def sign(
        self, transfer_id: UUID, version: int, payload: dict[str, object], now: int
    ) -> str:
        metadata = {
            **Scope().model_dump(),
            "transfer_id": str(transfer_id),
            "policy_version": version,
            "schema_revision": "1.0.0",
            "key_id": "demo-v1",
            "issued_at": now,
            "expires_at": now + TTL,
            "projection": {name: "string" for name in payload},
            "payload_digest": self.mac(b"payload:", payload),
        }
        envelope = Envelope.model_validate(
            {**metadata, "signature": self.mac(b"envelope:", metadata)}
        )
        return envelope.model_dump_json()

    def verify(self, header: str, payload: dict[str, object], now: int) -> Envelope:
        data = decode(header.encode(), 4096)
        envelope = Envelope.model_validate(data)
        metadata = envelope.model_dump(mode="json", exclude={"signature"})
        if (
            canonical(data) != canonical(envelope.model_dump(mode="json"))
            or not hmac.compare_digest(
                envelope.signature, self.mac(b"envelope:", metadata)
            )
            or not hmac.compare_digest(
                envelope.payload_digest, self.mac(b"payload:", payload)
            )
            or not envelope.issued_at <= now < envelope.expires_at
            or envelope.expires_at - envelope.issued_at != TTL
            or envelope.projection.keys() != payload.keys()
            or not payload
        ):
            raise ValueError("Invalid transfer envelope")
        return envelope
