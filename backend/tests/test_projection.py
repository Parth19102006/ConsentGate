"""Required paths apply to every object occurrence, not just one match."""

import pytest

from app.contracts import FieldDecision, FieldPath, Reason
from app.gateway.projection import project
from app.scanner.comparator import PathRedactor
from app.scanner.json_data import InvalidData

NAME: FieldPath = ("accounts", None, "customer", "name")
PHONE: FieldPath = ("accounts", None, "customer", "phone")
NESTED: FieldPath = ("accounts", None, "contacts", None, "customer", "name")


def rule(path: FieldPath) -> FieldDecision:
    return FieldDecision(path=path, action="allow", reason=Reason.ALLOW)


@pytest.mark.parametrize(
    "accounts",
    [
        [{"customer": {"name": "Synthetic"}}, {}],
        [{}, {"customer": {"name": "Synthetic"}}],
        [{"customer": {"name": "Synthetic"}}, {"customer": {}}],
        [{"customer": {"name": "Synthetic"}}, {"customer": []}],
        [{"customer": {"name": "Synthetic"}}, {"customer": None}],
        [{"customer": {"name": "Synthetic"}}, {"customer": {"name": None}}],
        [
            {"customer": {"name": "Synthetic"}},
            {"customer": {"name": {"extra": "text"}}},
        ],
        [{"customer": {"name": "Synthetic"}}, []],
        [],
        {},
    ],
)
def test_required_customer_in_each_element(accounts: object) -> None:
    with pytest.raises(InvalidData):
        project({"accounts": accounts}, (rule(NAME),), (NAME,), PathRedactor())


@pytest.mark.parametrize(
    "second",
    [
        dict[str, object](),
        {"contacts": list[object]()},
        {"contacts": [dict[str, object]()]},
        {"contacts": [{"customer": dict[str, object]()}]},
        {"contacts": {"customer": {"name": "Synthetic"}}},
        {"contacts": [{"customer": {"name": "Synthetic"}}, dict[str, object]()]},
    ],
)
def test_required_across_nested_arrays(second: object) -> None:
    first = {"contacts": [{"customer": {"name": "Synthetic"}}]}
    with pytest.raises(InvalidData):
        project(
            {"accounts": [first, second]}, (rule(NESTED),), (NESTED,), PathRedactor()
        )


def test_missing_object_ancestor_and_empty_required_array() -> None:
    path = ("customer", "contacts", None, "name")
    cases: list[dict[str, object]] = [
        {},
        {"customer": {}},
        {"customer": {"contacts": []}},
    ]
    for body in cases:
        with pytest.raises(InvalidData):
            project(body, (rule(path),), (path,), PathRedactor())


def test_optional_fields_preserve_array_positions_and_strip_unknowns() -> None:
    payload: dict[str, object] = {
        "accounts": [
            {"customer": {"name": "Synthetic", "phone": "Example", "pan": "hidden"}},
            {"customer": {"name": "Example"}},
            {"pan": "hidden"},
        ]
    }
    result = project(payload, (rule(NAME), rule(PHONE)), (), PathRedactor())
    assert result.body == {
        "accounts": [
            {"customer": {"name": "Synthetic", "phone": "Example"}},
            {"customer": {"name": "Example"}},
            {},
        ]
    }
    with pytest.raises(InvalidData):
        project(payload, (rule(NAME), rule(PHONE)), (NAME,), PathRedactor())


def test_empty_optional_array_and_missing_optional_branch() -> None:
    rules = (rule(NAME), rule(("name",)))
    result = project(
        {"name": "Synthetic", "accounts": []}, rules, (("name",),), PathRedactor()
    )
    assert result.body == {"name": "Synthetic"}
    successful = project(
        {
            "accounts": [
                {"customer": {"name": "Synthetic"}},
                {"customer": {"name": "Example"}},
            ]
        },
        (rule(NAME), rule(PHONE)),
        (NAME,),
        PathRedactor(),
    )
    assert successful.body == {
        "accounts": [
            {"customer": {"name": "Synthetic"}},
            {"customer": {"name": "Example"}},
        ]
    }


def test_required_paths_cannot_be_stripped() -> None:
    with pytest.raises(InvalidData):
        project(
            {"name": "Synthetic"}, (rule(("name",)),), (("phone",),), PathRedactor()
        )
