"""Compare normalized paths without retaining scalar values or unapproved keys."""

import hmac
import json
from dataclasses import dataclass, field
from secrets import token_bytes
from typing import Literal
from uuid import uuid4

from ..contracts import FieldPath
from ..core.classification import Assessment, classify, combine
from .json_data import InvalidData, array, mapping
from .openapi import Schema

# Only approved vocabulary can appear in persisted metadata. Never derive this
# list from a response or an uploaded spec.
SAFE_KEYS = frozenset(
    {
        "name",
        "loan_status",
        "phone",
        "pan",
        "internal_notes",
        "customer",
        "address",
        "city",
        "accounts",
        "balance",
    }
)


class PathRedactor:
    """A private key for a comparison scope, independent of HTTP credentials."""

    def __init__(self) -> None:
        self._key = token_bytes(32)
        self.scope_id = str(uuid4())

    def child(self, path: FieldPath, key: str) -> FieldPath:
        if key in SAFE_KEYS:
            return (*path, key)
        # The normalized parent separates equal names in different branches.
        # JSON framing preserves literal punctuation and array segments.
        message = json.dumps([path, key], ensure_ascii=True).encode("ascii")
        digest = hmac.digest(self._key, message, "sha256").hex()
        return (*path, f"[redacted:{digest}]")


def kind(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


@dataclass(frozen=True)
class Difference:
    path: FieldPath
    discrepancy: Literal["extra", "missing_required", "type_mismatch"]
    observed: str | None
    expected: str | None


@dataclass
class Comparison:
    expected: set[tuple[FieldPath, str]] = field(
        default_factory=set[tuple[FieldPath, str]]
    )
    observed: set[tuple[FieldPath, str]] = field(
        default_factory=set[tuple[FieldPath, str]]
    )
    findings: set[Difference] = field(default_factory=set[Difference])
    assessments: dict[FieldPath, Assessment] = field(
        default_factory=dict[FieldPath, Assessment]
    )
    fixture_sha256: str | None = None


def compare(
    schema: Schema, value: object, *, redactor: PathRedactor | None = None
) -> Comparison:
    child = (redactor or PathRedactor()).child
    result = Comparison()
    budget = 4096

    def expected(rule: Schema, path: FieldPath) -> None:
        if rule.all_of:
            for member in rule.all_of:
                expected(member, path)
            return
        result.expected.add((path, rule.kind))
        if rule.nullable:
            result.expected.add((path, "null"))
        for key, sub in rule.properties.items():
            expected(sub, child(path, key))
        if rule.items:
            expected(rule.items, (*path, None))

    def observe(data: object, path: FieldPath, label: str, extra: bool = False) -> None:
        actual = kind(data)
        result.observed.add((path, actual))
        if extra:
            result.findings.add(Difference(path, "extra", actual, None))
        else:
            assessment = classify(label, data)
            previous = result.assessments.get(path)
            result.assessments[path] = (
                assessment if previous is None else combine(previous, assessment)
            )
        if actual == "object":
            for key, sub in mapping(data).items():
                observe(sub, child(path, key), key, extra)
        elif actual == "array":
            for item in array(data):
                observe(item, (*path, None), label, extra)

    def check(rule: Schema, data: object, path: FieldPath) -> None:
        nonlocal budget
        budget -= 1
        if budget < 0:
            raise InvalidData("Comparison limit exceeded")
        if rule.all_of:
            for member in rule.all_of:
                check(member, data, path)
            return
        actual = kind(data)
        if actual == "null" and rule.nullable:
            return
        numeric_match = (actual == "integer" and rule.kind == "number") or (
            rule.kind == "integer" and isinstance(data, float) and data.is_integer()
        )
        if actual != rule.kind and not numeric_match:
            result.findings.add(Difference(path, "type_mismatch", actual, rule.kind))
            return
        if rule.items:
            for item in array(data):
                check(rule.items, item, (*path, None))
        if rule.kind != "object":
            return
        obj = mapping(data)
        for key in rule.required - obj.keys():
            result.findings.add(
                Difference(
                    child(path, key),
                    "missing_required",
                    None,
                    rule.properties[key].kind,
                )
            )
        for key, item in obj.items():
            sub = rule.properties.get(key, rule.additional)
            if sub is False:
                observe(item, child(path, key), key, extra=True)
            elif isinstance(sub, Schema):
                check(sub, item, child(path, key))

    expected(schema, ())
    observe(value, (), "")
    check(schema, value, ())
    return result
