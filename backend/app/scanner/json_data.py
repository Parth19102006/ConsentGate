import json
from math import isfinite
from typing import cast

MAX_DEPTH = 24
MAX_NODES = 512


class InvalidData(ValueError):
    """Malformed or oversized data. Messages never include source values."""


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if not key or len(key) > 128 or any(ord(c) < 32 or ord(c) == 127 for c in key):
            raise InvalidData("Invalid key")
        if key in result:
            raise InvalidData("Duplicate key")
        result[key] = value
    return result


def decode(raw: bytes, limit: int) -> object:
    if len(raw) > limit:
        raise InvalidData("Size exceeded")
    try:
        value: object = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, RecursionError) as exc:
        raise InvalidData("Invalid JSON") from exc
    pending = [(value, 0)]
    count = 0
    while pending:
        item, depth = pending.pop()
        count += 1
        if depth > MAX_DEPTH or count > MAX_NODES:
            raise InvalidData("JSON limits exceeded")
        if isinstance(item, dict):
            pending.extend(
                (child, depth + 1) for child in cast(dict[str, object], item).values()
            )
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in cast(list[object], item))
        elif isinstance(item, float) and not isfinite(item):
            raise InvalidData("Invalid number")
    return value


def mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise InvalidData("Expected object")
    return cast(dict[str, object], value)


def array(value: object) -> list[object]:
    if not isinstance(value, list):
        raise InvalidData("Expected array")
    return cast(list[object], value)
