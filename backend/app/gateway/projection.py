"""Exact, leaf-only projection. Raw values never enter decision metadata."""

from dataclasses import dataclass

from ..contracts import FieldDecision, FieldPath, Reason
from ..scanner.comparator import PathRedactor, kind
from ..scanner.json_data import InvalidData, array, mapping


@dataclass(frozen=True)
class Projection:
    body: dict[str, object]
    fields: tuple[FieldDecision, ...]


def project(
    payload: dict[str, object],
    decisions: tuple[FieldDecision, ...],
    required: tuple[FieldPath, ...],
    redactor: PathRedactor,
) -> Projection:
    """The lending contract allows only string leaves, including masked leaves."""
    allowed = {rule.path: rule for rule in decisions if rule.action != "strip"}
    parents = {path[:index] for path in allowed for index in range(len(path))}
    required_paths = set(required)
    if not required_paths <= allowed.keys():
        raise InvalidData("Required field lacks an action")
    required_children: dict[FieldPath, set[str | None]] = {}
    for rule in required_paths:
        for index, segment in enumerate(rule):
            required_children.setdefault(rule[:index], set()).add(segment)
    recorded: dict[FieldPath, FieldDecision] = {}

    def visit(data: object, path: FieldPath, safe_path: FieldPath) -> object:
        if path in allowed:
            if not isinstance(data, str) or not data.strip():
                raise InvalidData("Invalid field shape")
            try:
                data.encode("utf-8")
            except UnicodeEncodeError:
                raise InvalidData("Invalid string encoding") from None
            rule = allowed[path]
            recorded[safe_path] = rule.model_copy(update={"path": safe_path})
            return "[masked]" if rule.action == "mask" else data
        if path and path not in parents:
            recorded[safe_path] = FieldDecision(
                path=safe_path, action="strip", reason=Reason.FIELD_NOT_ALLOWED
            )
        if kind(data) == "object":
            if (*path, None) in parents or (*path, None) in allowed:
                raise InvalidData("Expected array")
            obj = mapping(data)
            if any(key not in obj for key in required_children.get(path, ())):
                raise InvalidData("Required field missing")
            projected: dict[str, object] = {}
            for key, item in obj.items():
                sub = (*path, key)
                value = visit(item, sub, redactor.child(safe_path, key))
                if sub in allowed or (sub in parents and value):
                    projected[key] = value
            return projected
        if kind(data) == "array":
            sub = (*path, None)
            if path in parents and sub not in parents and sub not in allowed:
                raise InvalidData("Expected object")
            source = array(data)
            if path in required_children and not source:
                raise InvalidData("Required array is empty")
            items = [visit(item, sub, (*safe_path, None)) for item in source]
            return items if sub in parents or sub in allowed else []
        if path in parents:
            raise InvalidData("Invalid container")
        return None

    body = mapping(visit(payload, (), ()))
    if not body:
        raise InvalidData("Required projection unavailable")
    return Projection(body=body, fields=tuple(recorded.values()))
