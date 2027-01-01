"""Loopback HTTP adapter for the authorized staging scanner."""

from demo.loan_data import DEMO as DEMO
from demo.loan_data import Lending
from fastapi import FastAPI, Request, Response


def lending_api(scanner_token: str, *, fixture_sha256: str | None = None) -> FastAPI:
    service = Lending(scanner_token, fixture_sha256)
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.state.fixture_sha256 = service.digest

    @app.get("/loans/{subject_ref}")
    def get_loan(subject_ref: str, request: Request) -> Response:
        headers = [
            value for key, value in request.headers.raw if key == b"authorization"
        ]
        result = service.get(subject_ref, headers)
        return Response(
            result.body,
            status_code=result.status,
            media_type="application/json" if result.body else None,
        )

    return app
