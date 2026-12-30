from collections.abc import Awaitable, Callable
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from . import auth, authorization, registry
from .db import database_url, open_database
from .gateway import feed, service
from .gateway.service import Gateway


class Health(BaseModel):
    status: Literal["ok"] = "ok"


def error(status: int, code: str) -> JSONResponse:
    return JSONResponse(
        {"code": code, "trace_id": str(uuid4())},
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )


def create_app(engine: Engine, gateway: Gateway | None = None) -> FastAPI:
    application = FastAPI(
        title="ConsentGate", docs_url=None, redoc_url=None, openapi_url=None
    )
    application.state.engine = engine
    application.include_router(auth.router)
    application.include_router(registry.router)
    application.include_router(authorization.router)
    if gateway is not None:
        application.state.gateway = gateway
        application.include_router(service.router)
        application.include_router(feed.router)
    application.get("/api/health")(health)

    @application.middleware("http")
    async def prevent_caching(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @application.exception_handler(RequestValidationError)
    async def invalid_input(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return error(422, "INVALID_REQUEST")

    @application.exception_handler(HTTPException)
    async def rejected(request: Request, exc: HTTPException) -> JSONResponse:
        code = exc.detail if exc.detail.isupper() else "REQUEST_REJECTED"
        return error(exc.status_code, code)

    @application.exception_handler(SQLAlchemyError)
    async def unavailable(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        return error(503, "STORE_UNAVAILABLE")

    return application


def health() -> Health:
    """Process liveness only."""
    return Health()


app = create_app(open_database(database_url()))
