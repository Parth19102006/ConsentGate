"""Authorize, fetch privately, recheck under the writer lock and commit evidence."""

import re
import sqlite3
from dataclasses import dataclass
from time import monotonic, time
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..auth import authenticate, partner
from ..authorization import Resolution, resolve
from ..contracts import Reason, TransferEvent
from ..core.decisions import (
    OPERATION,
    PURPOSE,
    ROUTE,
    SCOPE,
    DecisionRequest,
    GrantState,
    PublishedPolicy,
    deny,
)
from ..models import Credential
from ..scanner.comparator import PathRedactor
from ..scanner.json_data import InvalidData
from .audit import AuditFailure, Journal, TransferContext
from .envelope import Exchange
from .projection import project
from .proxy import ORIGIN, FetchedLoan, PrivateTransport, fetch

router = APIRouter()


@dataclass(frozen=True)
class Snapshot:
    """Only trusted, authorized state is carried across the network call."""

    service: tuple[str, str, str]
    grant_id: str
    grant: GrantState
    policy_id: str
    policy: PublishedPolicy


def snapshot(state: Resolution) -> Snapshot | None:
    if state.decision.outcome != "allow":
        return None
    service, grant, policy = state.service, state.grant, state.policy
    if (
        service is None
        or grant is None
        or policy is None
        or service.upstream_origin != ORIGIN
    ):
        return None
    return Snapshot(
        (service.id, service.upstream_origin, service.spec_revision),
        grant.id,
        GrantState.model_validate(grant, from_attributes=True),
        policy.id,
        PublishedPolicy.model_validate(policy, from_attributes=True),
    )


class Gateway:
    def __init__(
        self,
        journal: Journal,
        token: str,
        transport: httpx.AsyncBaseTransport | None = None,
        *,
        exchange: Exchange | None = None,
    ):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            raise ValueError("Missing private upstream credential")
        self.journal = journal
        self._token = token
        self.transport = transport or PrivateTransport(token)
        self.redactor = PathRedactor()
        self.exchange = exchange

    async def transfer(self, request: Request, target: DecisionRequest) -> Response:
        engine: Engine = request.app.state.engine
        start = monotonic()
        with Session(engine, expire_on_commit=False) as db, db.begin():
            db.connection().exec_driver_sql("BEGIN")
            actor = partner(authenticate(request, db))
            initial = resolve(target, db, actor)
            before = snapshot(initial)
        if initial.partner_id is None:
            raise HTTPException(403, Reason.PARTNER_NOT_AUTHORIZED.value)
        raw = None
        if before is not None:
            try:
                raw = await fetch(target.subject_ref, self._token, self.transport)
            except (
                InvalidData,
                httpx.HTTPError,
                httpx.InvalidURL,
                TimeoutError,
                OSError,
                ValueError,
            ):
                raw = None
        try:
            return self.finish(
                engine, request, target, actor, initial, before, raw, start
            )
        except (
            AuditFailure,
            SQLAlchemyError,
            sqlite3.Error,
            ValueError,
            OSError,
            TypeError,
        ):
            raise HTTPException(503, Reason.AUDIT_UNAVAILABLE.value) from None

    def finish(
        self,
        engine: Engine,
        request: Request,
        target: DecisionRequest,
        actor: Credential,
        initial: Resolution,
        before: Snapshot | None,
        raw: FetchedLoan | None,
        start: float,
    ) -> Response:
        journal = self.journal
        with journal.locked_head(actor.organization_id) as (store, head):
            with Session(engine) as db, db.begin():
                db.connection().exec_driver_sql("BEGIN IMMEDIATE")
                try:
                    current = partner(authenticate(request, db))
                except HTTPException:
                    current = None
                if (
                    current is None
                    or current.id != actor.id
                    or current.organization_id != actor.organization_id
                    or current.principal != actor.principal
                ):
                    state = Resolution(deny(Reason.PARTNER_NOT_AUTHORIZED))
                else:
                    state = resolve(target, db, current)
                result = state.decision
                payload: dict[str, object] | None = None
                fields = ()
                if initial.partner_id is None:
                    raise AuditFailure("Unbound partner")
                if initial.decision.outcome == "deny":
                    result = initial.decision
                elif result.outcome == "allow":
                    if (
                        before is None
                        or before != snapshot(state)
                        or initial.binding != state.binding
                    ):
                        result = deny(Reason.AUTHORIZATION_CHANGED)
                    elif raw is None:
                        result = deny(Reason.INVALID_UPSTREAM_RESPONSE)
                    else:
                        try:
                            projection = project(
                                raw.body,
                                result.fields,
                                before.policy.required,
                                self.redactor,
                            )
                            fields, payload = projection.fields, projection.body
                        except InvalidData:
                            result = deny(Reason.INVALID_UPSTREAM_RESPONSE)
                transfer_id = uuid4()
                binding = initial.binding
                if result.outcome == "allow" and payload is None:
                    raise AuditFailure("Missing projection")
                event = TransferEvent(
                    transfer_id=transfer_id,
                    request_id=uuid4(),
                    partner_id=journal.pseudonym("partner", initial.partner_id),
                    purpose=PURPOSE if target.purpose == PURPOSE else "unsupported",
                    outcome=result.outcome,
                    reason=result.reason,
                    fields=fields,
                    consent_version=state.grant.version if state.grant else None,
                    policy_version=state.policy.version if state.policy else None,
                    latency_ms=int((monotonic() - start) * 1000),
                )
                context = TransferContext(
                    service_id=journal.pseudonym("service", "lending"),
                    subject_id=journal.pseudonym("subject", binding.subject_ref)
                    if binding
                    else None,
                    grant_id=journal.pseudonym("grant", state.grant.id)
                    if state.grant
                    else None,
                    policy_id=journal.pseudonym("policy", state.policy.id)
                    if state.policy
                    else None,
                    operation_id=OPERATION,
                    path_scope=UUID(self.redactor.scope_id),
                    fixture_sha256=raw.fixture_sha256 if raw is not None else None,
                )
                journal.append(db, store, head, event, context)
        if payload is None:
            code = 502 if result.reason == Reason.INVALID_UPSTREAM_RESPONSE else 403
            return JSONResponse(
                {"code": result.reason.value, "trace_id": str(event.request_id)},
                status_code=code,
            )
        headers = {"X-Transfer-ID": str(transfer_id)}
        if self.exchange is not None:
            if event.policy_version is None:
                raise AuditFailure("Missing policy version")
            headers["X-Transfer-Envelope"] = self.exchange.sign(
                transfer_id, event.policy_version, payload, int(time())
            )
        return JSONResponse(payload, headers=headers)


@router.get("/gateway/loans/{subject_ref}")
async def loan(subject_ref: str, request: Request) -> Response:
    params = request.query_params
    if (
        not re.fullmatch(r"subject-[0-9]{2}", subject_ref)
        or request.scope.get("raw_path") != f"/gateway/loans/{subject_ref}".encode()
        or len(request.scope["query_string"]) > 128
        or len(params.multi_items()) > 1
        or set(params) - {"purpose"}
        or "transfer-encoding" in request.headers
        or request.headers.get("content-length", "0") != "0"
    ):
        raise HTTPException(400, "INVALID_REQUEST")
    purpose = params.get("purpose", PURPOSE)
    if request.headers.getlist("x-purpose") or request.headers.getlist("x-partner-id"):
        raise HTTPException(400, "INVALID_REQUEST")
    target = DecisionRequest(
        service_id="lending",
        subject_ref=subject_ref,
        purpose=purpose,
        operation_id=OPERATION,
        method="GET",
        route=ROUTE,
        paths=SCOPE,
    )
    gateway: Gateway = request.app.state.gateway
    return await gateway.transfer(request, target)
