"""A private receiver process with a bounded pipe protocol and no socket."""

import asyncio
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from secrets import token_bytes
from threading import Lock
from typing import Literal
from uuid import uuid4

import httpx
from alembic.config import Config
from backend.app import auth
from backend.app.contracts import Contract
from backend.app.db import open_database
from backend.app.gateway.audit import Journal
from backend.app.gateway.envelope import RECEIVER, Exchange
from backend.app.models import Credential
from backend.app.receiver import service
from backend.app.scanner.json_data import decode, mapping
from demo.runner import ROOT
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import URL
from sqlalchemy.orm import Session

from alembic import command

LIMIT = 65536
MAX_RESULT = 2 * 1024 * 1024
CALL_TIMEOUT = 10.0
PREFIX = "/api/receiver/"


class Settings(Contract):
    database: str
    checkpoint: str
    audit_key: str
    exchange_key: str


class Call(Contract):
    path: str
    method: Literal["GET", "POST"]
    authorization: str
    body: dict[str, object] | None


async def worker(settings: Settings) -> None:
    engine = open_database(
        URL.create("sqlite", database=settings.database), short_lived=True
    )
    try:
        guard = service.Guard(
            Journal(Path(settings.checkpoint), bytes.fromhex(settings.audit_key)),
            Exchange(bytes.fromhex(settings.exchange_key)),
        )
        app = service.create_receiver(engine, guard)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://receiver",
            trust_env=False,
            follow_redirects=False,
        ) as client:
            while line := sys.stdin.buffer.readline(LIMIT + 1):
                message = Call.model_validate_json(line)
                response = await client.request(
                    message.method,
                    message.path,
                    json=message.body,
                    headers={"Authorization": message.authorization},
                )
                # Never forward validation messages containing input or credentials.
                body = (
                    response.content
                    if response.is_success
                    else b'{"code":"RECEIVER_REJECTED"}'
                )
                if len(body) > MAX_RESULT:
                    raise ValueError("Oversized response")
                sys.stdout.buffer.write(
                    str(response.status_code).encode() + b"\n" + body + b"\n"
                )
                sys.stdout.buffer.flush()
    finally:
        engine.dispose()


class Receiver:
    def __init__(self, root: Path, credential: str, key: bytes):
        self.database = root / "receiver.sqlite3"
        self.checkpoint = root / "receiver-head.sqlite3"
        self.audit_key = token_bytes(32)
        self.key = key
        self.lock = Lock()
        self.process: subprocess.Popen[bytes] | None = None
        self.pipe = ThreadPoolExecutor(max_workers=1)
        url = URL.create("sqlite", database=str(self.database))
        config = Config(str(ROOT / "backend/alembic.ini"))
        config.attributes["database_url"] = url
        command.upgrade(config, "head")
        engine = open_database(url, short_lived=True)
        try:
            with Session(engine) as db, db.begin():
                db.add(
                    Credential(
                        id=str(uuid4()),
                        role="admin",
                        active=True,
                        organization_id=RECEIVER,
                        principal="receiver-admin",
                        digest=auth.digest(credential),
                    )
                )
            Journal(self.checkpoint, self.audit_key).initialize(RECEIVER)
        finally:
            engine.dispose()

    def stop(self, *, abort: bool) -> None:
        process = self.process
        if process is None:
            return
        # A failed close must never leave a dead worker available for reuse.
        self.process = None
        try:
            try:
                if abort:
                    if process.poll() is None:
                        process.kill()
                elif process.stdin:
                    # EOF lets the worker dispose its engine before exiting.
                    process.stdin.close()
            finally:
                try:
                    code = process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    code = process.wait(timeout=5)
        finally:
            try:
                if process.stdin and not process.stdin.closed:
                    process.stdin.close()
            except BrokenPipeError:
                # A buffered write can flush again on close after a failed call.
                if not abort:
                    raise
            finally:
                if process.stdout:
                    process.stdout.close()
        if code and not abort:
            raise RuntimeError("Receiver did not shut down cleanly")

    def close(self) -> None:
        with self.lock:
            try:
                self.stop(abort=False)
            finally:
                self.pipe.shutdown()

    def start(self) -> bytes:
        if self.process is None:
            env = {
                k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ
            }
            self.process = subprocess.Popen(
                [sys.executable, "-m", "demo.receiver"],
                cwd=ROOT,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            settings = Settings(
                database=str(self.database),
                checkpoint=str(self.checkpoint),
                audit_key=self.audit_key.hex(),
                exchange_key=self.key.hex(),
            )
            return settings.model_dump_json().encode() + b"\n"
        return b""

    @staticmethod
    def exchange(process: subprocess.Popen[bytes], message: bytes) -> Response:
        source, sink = process.stdin, process.stdout
        if source is None or sink is None:
            raise OSError("Receiver pipe unavailable")
        source.write(message + b"\n")
        source.flush()
        status = int(sink.readline(8))
        data = sink.readline(MAX_RESULT + 1)
        if not data.endswith(b"\n"):
            raise ValueError("Invalid receiver reply")
        return Response(data[:-1], status_code=status, media_type="application/json")

    def call(
        self, path: str, body: dict[str, object] | None = None, authorization: str = ""
    ) -> Response:
        message = (
            Call(
                path=path,
                method="GET" if body is None else "POST",
                body=body,
                authorization=authorization,
            )
            .model_dump_json()
            .encode()
        )
        if len(message) > LIMIT:
            raise HTTPException(413, "RECEIVER_LIMIT")
        with self.lock:
            try:
                prefix = self.start()
                if self.process is None:
                    raise OSError("Receiver process unavailable")
                reply = self.pipe.submit(self.exchange, self.process, prefix + message)
                return reply.result(timeout=CALL_TIMEOUT)
            except OSError, ValueError, RuntimeError:
                self.stop(abort=True)
                raise HTTPException(503, "RECEIVER_UNAVAILABLE") from None

    def deliver(self, header: str, payload: dict[str, object]) -> service.Entry:
        response = self.call("/private/receive", {"header": header, "payload": payload})
        if response.status_code != 200 or not isinstance(response.body, bytes):
            raise HTTPException(503, "RECEIVER_UNAVAILABLE")
        return service.Entry.model_validate_json(response.body)

    def mount(self, app: FastAPI) -> None:
        # Explicit operator routes only. The private intake has no browser route.
        reads = {"manifests", "events", "audit/verify", "quarantine"}
        writes = {
            "login",
            "logout",
            "manifests",
            "manifests/validate",
            "manifests/publish",
            "quarantine/review",
        }

        @app.get(PREFIX + "{route:path}")
        def read(route: str, request: Request) -> Response:
            if route not in reads:
                raise HTTPException(404, "NOT_FOUND")
            return self.call(
                PREFIX + route, authorization=request.headers.get("authorization", "")
            )

        @app.post(PREFIX + "{route:path}")
        async def write(route: str, request: Request) -> Response:
            if route not in writes:
                raise HTTPException(404, "NOT_FOUND")
            raw = bytearray()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 4096:
                    raise HTTPException(413, "RECEIVER_LIMIT")
                raw.extend(chunk)
            try:
                body = mapping(decode(bytes(raw), 4096))
            except ValueError:
                return JSONResponse({"code": "INVALID_REQUEST"}, status_code=422)
            return await asyncio.to_thread(
                self.call,
                PREFIX + route,
                body,
                request.headers.get("authorization", ""),
            )


if __name__ == "__main__":
    asyncio.run(
        worker(Settings.model_validate_json(sys.stdin.buffer.readline(LIMIT + 1)))
    )
