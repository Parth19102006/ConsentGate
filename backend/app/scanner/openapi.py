"""Compile the supported OpenAPI JSON subset before any network access."""

import re
from dataclasses import dataclass, field

from .json_data import InvalidData, array, decode, mapping

ROUTE = "/loans/{subject_ref}"
SCALARS = {"string", "integer", "number", "boolean", "null"}
ANNOTATIONS = {"description", "title", "example", "examples", "deprecated", "default"}


class Unsupported(InvalidData):
    """The scanner cannot establish complete coverage."""


@dataclass(frozen=True)
class Schema:
    kind: str
    nullable: bool = False
    properties: dict[str, Schema] = field(default_factory=dict[str, "Schema"])
    required: frozenset[str] = frozenset()
    additional: bool | Schema = True
    items: Schema | None = None
    all_of: tuple[Schema, ...] = ()


@dataclass(frozen=True)
class Operation:
    statuses: frozenset[int]
    schema: Schema


def keys(data: dict[str, object], allowed: set[str]) -> None:
    if data.keys() - allowed - ANNOTATIONS:
        raise Unsupported("Unsupported keyword")


def resolve(doc: dict[str, object], ref: object) -> dict[str, object]:
    if not isinstance(ref, str) or not re.fullmatch(
        r"#/components/schemas/[A-Za-z0-9_.-]+", ref
    ):
        raise Unsupported("Only local schema references are supported")
    schemas = mapping(mapping(doc.get("components")).get("schemas"))
    return mapping(schemas.get(ref.rsplit("/", 1)[1]))


def compile_schema(doc: dict[str, object], root: object) -> Schema:
    remaining = 256

    def visit(value: object, depth: int) -> Schema:
        nonlocal remaining
        remaining -= 1
        if depth > 16 or remaining < 0:
            raise Unsupported("Schema expansion limit")
        data = mapping(value)
        if "$ref" in data:
            keys(data, {"$ref"})
            return visit(resolve(doc, data["$ref"]), depth + 1)
        if "allOf" in data:
            keys(data, {"allOf"})
            members = array(data["allOf"])
            if not members:
                raise InvalidData("Empty allOf")
            return Schema(
                "allOf", all_of=tuple(visit(item, depth + 1) for item in members)
            )

        kind = data.get("type")
        nullable = data.get("nullable", False)
        if not isinstance(nullable, bool):
            raise InvalidData("Invalid nullable flag")
        if "nullable" in data and doc["openapi"] != "3.0.3":
            raise Unsupported("Use a nullable type union in OpenAPI 3.1")
        if isinstance(kind, list):
            options = array(data["type"])
            if len(options) != 2 or "null" not in options or doc["openapi"] == "3.0.3":
                raise Unsupported("Unsupported union")
            kind = next((option for option in options if option != "null"), None)
            nullable = True
        if not isinstance(kind, str):
            raise Unsupported("Missing or unsupported type")
        if kind == "null" and doc["openapi"] == "3.0.3":
            raise Unsupported("OpenAPI 3.0 uses nullable on a declared type")
        common = {"type", "nullable"}
        if kind in SCALARS:
            keys(data, common)
            return Schema(kind, nullable)
        if kind == "array":
            keys(data, common | {"items"})
            return Schema(kind, nullable, items=visit(data.get("items"), depth + 1))
        if kind != "object":
            raise Unsupported("Unsupported type")
        keys(data, common | {"properties", "required", "additionalProperties"})
        props = mapping(data.get("properties", {}))
        names = array(data.get("required", []))
        required = [name for name in names if isinstance(name, str)]
        if len(required) != len(names) or len(set(required)) != len(required):
            raise InvalidData("Invalid required fields")
        if not set(required) <= props.keys():
            raise Unsupported("Undeclared required field")
        extra = data.get("additionalProperties", True)
        additional = extra if isinstance(extra, bool) else visit(extra, depth + 1)
        return Schema(
            kind,
            nullable,
            properties={name: visit(child, depth + 1) for name, child in props.items()},
            required=frozenset(required),
            additional=additional,
        )

    return visit(root, 0)


def parse_spec(raw: bytes, revision: str) -> Operation:
    doc = mapping(decode(raw, 128 * 1024))
    if doc.get("openapi") not in ("3.0.3", "3.1.0"):
        raise Unsupported("Unsupported OpenAPI version")
    info = mapping(doc.get("info"))
    if not isinstance(info.get("title"), str) or info.get("version") != revision:
        raise InvalidData("Spec revision mismatch")
    if "components" in doc:
        components = mapping(doc["components"])
        keys(components, {"schemas", "securitySchemes"})
        if "schemas" in components:
            mapping(components["schemas"])
        if "securitySchemes" in components:
            mapping(components["securitySchemes"])
    keys(doc, {"openapi", "info", "paths", "components", "security"})
    paths = mapping(doc.get("paths"))
    if paths.keys() != {ROUTE}:
        raise Unsupported("Unapproved route")
    route = mapping(paths[ROUTE])
    if route.keys() != {"get"}:
        raise Unsupported("Only the approved GET operation is supported")
    operation = mapping(route["get"])
    keys(
        operation,
        {"operationId", "parameters", "responses", "security", "summary", "tags"},
    )
    if operation.get("operationId") != "getLoan":
        raise Unsupported("Unapproved operation")
    params = array(operation.get("parameters"))
    if len(params) != 1:
        raise Unsupported("Unexpected parameters")
    param = mapping(params[0])
    keys(param, {"name", "in", "required", "schema"})
    if (
        param.get("name") != "subject_ref"
        or param.get("in") != "path"
        or param.get("required") is not True
        or param.get("schema") != {"type": "string"}
    ):
        raise Unsupported("Unsupported parameter")
    responses = mapping(operation.get("responses"))
    if any(not re.fullmatch(r"[1-5][0-9]{2}", status) for status in responses):
        raise Unsupported("Unsupported response status")
    if "200" not in responses:
        raise InvalidData("Missing success response")
    for response in responses.values():
        entry = mapping(response)
        if not isinstance(entry.get("description"), str):
            raise InvalidData("Invalid response description")
        keys(entry, {"content"})
    content = mapping(mapping(responses["200"]).get("content"))
    if content.keys() != {"application/json"}:
        raise Unsupported("Unsupported media type")
    media = mapping(content["application/json"])
    keys(media, {"schema"})
    return Operation(
        frozenset(int(code) for code in responses),
        compile_schema(doc, media.get("schema")),
    )
