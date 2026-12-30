from datetime import datetime, timedelta

import pytest

from app.contracts import Reason
from app.core.decisions import (
    OPERATION,
    PURPOSE,
    ROUTE,
    Binding,
    DecisionRequest,
    decide,
)

NOW = datetime(2030, 1, 1)
BINDING = Binding("partner-01", "lending", "subject-02", OPERATION, PURPOSE)
REQUEST = DecisionRequest(
    subject_ref="subject-02",
    service_id="lending",
    operation_id=OPERATION,
    purpose=PURPOSE,
    method="GET",
    route=ROUTE,
    paths=(("name",), ("loan_status",), ("phone",), ("name", "nested")),
)
GRANT = {
    "subject_ref": "subject-02",
    "partner_id": "partner-01",
    "purpose": PURPOSE,
    "scope": [["name"], ["loan_status"]],
    "notice_version": "1",
    "version": 1,
    "granted_at": NOW - timedelta(hours=1),
    "expires_at": NOW + timedelta(hours=1),
    "revoked_at": None,
}
POLICY = {
    "service_id": "lending",
    "partner_id": "partner-01",
    "operation_id": OPERATION,
    "purpose": PURPOSE,
    "method": "GET",
    "route": ROUTE,
    "version": 2,
    "status": "published",
    "fields": [
        {"path": ["name"], "action": "allow"},
        {"path": ["loan_status"], "action": "mask"},
    ],
    "required": [["name"]],
}


def test_projection_decisions() -> None:
    result = decide(REQUEST, BINDING, GRANT, POLICY, NOW)
    assert result.reason == Reason.ALLOW
    assert result.consent_version == 1 and result.policy_version == 2
    assert [(f.action, f.reason) for f in result.fields] == [
        ("allow", Reason.ALLOW),
        ("mask", Reason.FIELD_MASKED),
        ("strip", Reason.FIELD_NOT_ALLOWED),
        ("strip", Reason.FIELD_NOT_ALLOWED),
    ]
    partial = decide(REQUEST, BINDING, {**GRANT, "scope": [["name"]]}, POLICY, NOW)
    assert partial.fields[1].action == "strip"
    assert (
        decide(
            REQUEST, BINDING, {**GRANT, "scope": [["loan_status"]]}, POLICY, NOW
        ).reason
        == Reason.FIELD_NOT_ALLOWED
    )
    assert (
        decide(REQUEST, None, GRANT, POLICY, NOW).reason
        == Reason.PARTNER_NOT_AUTHORIZED
    )
    assert decide(REQUEST, BINDING, None, POLICY, NOW).reason == Reason.CONSENT_MISSING
    assert (
        decide(REQUEST, BINDING, GRANT, None, NOW).reason == Reason.POLICY_UNAVAILABLE
    )


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"subject_ref": "subject-03"}, Reason.SUBJECT_NOT_AUTHORIZED),
        ({"purpose": "marketing"}, Reason.PURPOSE_NOT_PERMITTED),
        ({"service_id": "other"}, Reason.PARTNER_NOT_AUTHORIZED),
        ({"method": "POST"}, Reason.PARTNER_NOT_AUTHORIZED),
        ({"route": "/loans/*"}, Reason.PARTNER_NOT_AUTHORIZED),
        ({"operation_id": "getOther"}, Reason.PARTNER_NOT_AUTHORIZED),
        ({"consent_version": 2}, Reason.CONSENT_VERSION_MISMATCH),
        ({"policy_version": 1}, Reason.POLICY_VERSION_MISMATCH),
        ({"paths": [["name", "nested"]]}, Reason.FIELD_NOT_ALLOWED),
    ],
)
def test_request_boundaries(changes: dict[str, object], reason: Reason) -> None:
    request = DecisionRequest.model_validate({**REQUEST.model_dump(), **changes})
    result = decide(request, BINDING, GRANT, POLICY, NOW)
    assert result.outcome == "deny" and result.reason == reason and not result.fields


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"partner_id": "other"}, Reason.CONSENT_MISSING),
        ({"purpose": "marketing"}, Reason.CONSENT_MISSING),
        ({"subject_ref": "subject-01"}, Reason.CONSENT_MISSING),
        ({"revoked_at": NOW}, Reason.CONSENT_REVOKED),
        ({"expires_at": NOW}, Reason.CONSENT_EXPIRED),
        ({"granted_at": NOW + timedelta(minutes=1)}, Reason.CONSENT_INACTIVE),
        ({"expires_at": NOW - timedelta(hours=2)}, Reason.CONSENT_INACTIVE),
        ({"notice_version": "old"}, Reason.CONSENT_INACTIVE),
        ({"scope": []}, Reason.CONSENT_INACTIVE),
        ({"scope": [["*"]]}, Reason.CONSENT_INACTIVE),
        ({"version": False}, Reason.CONSENT_INACTIVE),
    ],
)
def test_grant_boundaries(changes: dict[str, object], reason: Reason) -> None:
    result = decide(REQUEST, BINDING, {**GRANT, **changes}, POLICY, NOW)
    assert result.outcome == "deny" and result.reason == reason and not result.fields


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "draft"},
        {"status": "retired"},
        {"version": 0},
        {"partner_id": "other"},
        {"service_id": "other"},
        {"operation_id": "getOther"},
        {"purpose": "marketing"},
        {"method": "POST"},
        {"route": "/loans/*"},
        {"default_action": "allow"},
        {"fields": []},
        {"fields": "all"},
        {"fields": [{"path": ["*"], "action": "allow"}]},
        {"fields": [{"path": ["name"], "action": "copy"}]},
        {"fields": [{"path": ["name"], "action": "allow"}] * 2},
        {"fields": [{"path": ["phone"], "action": "mask"}]},
        {"required": [["phone"]]},
        {"required": [["name"], ["name"]]},
    ],
)
def test_malformed_policy(changes: dict[str, object]) -> None:
    result = decide(REQUEST, BINDING, GRANT, {**POLICY, **changes}, NOW)
    assert result.outcome == "deny" and result.reason == Reason.POLICY_UNAVAILABLE
    assert not result.fields
