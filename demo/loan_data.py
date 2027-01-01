"""Shared synthetic lending operation for HTTP and the private pipe."""

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest

DEMO = Path(__file__).resolve().parent
MAX_BYTES = 64 * 1024


@dataclass(frozen=True)
class LoanResponse:
    status: int
    body: bytes = b""


class Lending:
    def __init__(self, token: str, fixture_sha256: str | None = None):
        if not token or not token.isascii():
            raise ValueError("A scanner credential is required")
        self.expected = f"Bearer {token}".encode()
        with (DEMO / "fixtures/loans.json").open("rb") as source:
            fixture = source.read(MAX_BYTES + 1)
        if len(fixture) > MAX_BYTES:
            raise ValueError("Oversized fixture")
        self.digest = sha256(fixture).hexdigest()
        if fixture_sha256 is not None and self.digest != fixture_sha256:
            raise ValueError("Fixture revision mismatch")
        self.loans: dict[str, object] = json.loads(fixture)

    def get(self, subject_ref: str, headers: list[bytes]) -> LoanResponse:
        if len(headers) != 1 or not compare_digest(headers[0], self.expected):
            return LoanResponse(403)
        if subject_ref == "subject-05":
            return LoanResponse(200, b'{"loan_status":')
        if subject_ref == "subject-06":
            return LoanResponse(503, b'{"error":"unavailable"}')
        if subject_ref not in self.loans:
            return LoanResponse(404)
        body = json.dumps(
            self.loans[subject_ref],
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode()
        if len(body) > MAX_BYTES:
            raise ValueError("Oversized response")
        return LoanResponse(200, body)
