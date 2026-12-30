"""Private synthetic upstream. The only authorized caller in P1 is the scanner."""

import json
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

DEMO = Path(__file__).resolve().parent


def lending_api(scanner_token: str, *, fixture_sha256: str | None = None) -> FastAPI:
    if not scanner_token or not scanner_token.isascii():
        raise ValueError("A scanner credential is required")
    expected = f"Bearer {scanner_token}".encode()
    fixture = (DEMO / "fixtures/loans.json").read_bytes()
    actual_sha256 = sha256(fixture).hexdigest()
    if fixture_sha256 is not None and actual_sha256 != fixture_sha256:
        raise ValueError("Fixture revision mismatch")
    loans = json.loads(fixture)
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.state.fixture_sha256 = actual_sha256

    @app.get("/loans/{subject_ref}")
    def get_loan(subject_ref: str, request: Request) -> Response:
        headers = [
            value for key, value in request.headers.raw if key == b"authorization"
        ]
        if len(headers) != 1 or not compare_digest(headers[0], expected):
            return Response(status_code=403)
        if subject_ref == "subject-05":
            return Response(b'{"loan_status":', media_type="application/json")
        if subject_ref == "subject-06":
            return JSONResponse({"error": "unavailable"}, status_code=503)
        if subject_ref not in loans:
            return Response(status_code=404)
        return JSONResponse(loans[subject_ref])

    return app
