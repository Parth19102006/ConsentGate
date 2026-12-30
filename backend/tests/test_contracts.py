from uuid import uuid4

import pytest
from pydantic import TypeAdapter, ValidationError

from app.contracts import FieldPath, TransferEvent

paths: TypeAdapter[FieldPath] = TypeAdapter(FieldPath)


def test_path_round_trip() -> None:
    nested = paths.validate_python(["accounts", None, "balance"])
    literal = paths.validate_python(["accounts[].balance"])
    assert nested != literal
    assert paths.validate_json(paths.dump_json(nested)) == nested
    assert paths.validate_python(["a.b"]) != paths.validate_python(["a", "b"])


@pytest.mark.parametrize("value", [[], [""], ["a" * 129], ["x"] * 33, [1], ["a\n"]])
def test_invalid_path(value: object) -> None:
    with pytest.raises(ValidationError):
        paths.validate_python(value)


def test_event_rejects_sensitive_extras() -> None:
    event: dict[str, object] = {
        "transfer_id": uuid4(),
        "request_id": uuid4(),
        "partner_id": uuid4(),
        "purpose": "loan_processing",
        "outcome": "deny",
        "reason": "CONSENT_REVOKED",
        "consent_version": 2,
        "policy_version": 1,
        "latency_ms": 3,
        "fields": [],
    }
    assert (
        TransferEvent.model_validate(event).model_dump(mode="json")["reason"]
        == "CONSENT_REVOKED"
    )
    for key in ("token", "body", "subject_name"):
        with pytest.raises(ValidationError, match="extra_forbidden"):
            TransferEvent.model_validate({**event, key: "synthetic"})
    with pytest.raises(ValidationError, match="extra_forbidden"):
        TransferEvent.model_validate(
            {
                **event,
                "fields": [
                    {
                        "path": ["phone"],
                        "reason": "FIELD_NOT_ALLOWED",
                        "action": "strip",
                        "value": "synthetic",
                    }
                ],
            }
        )
