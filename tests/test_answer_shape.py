"""A recorded answer proves a type and leaves no value (SCION-CONNECTOR-CONTROL-R021.1)."""

from __future__ import annotations

import io
import json

import pytest

from scion_sdk.ontology.answer_shape import answer_shape, contradictions, main

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R021.1")
SEEN = {
    "system": "shop",
    "version": "4.2",
    "date": "2026-12-25",
    "operation": "shop_list",
}
RECORDS = [
    {
        "id": 7,
        "name": "zz9-a",
        "price": 1,
        "owner": {"mail": "zz9@example.org"},
        "gone": None,
    },
    {
        "id": 8,
        "name": "zz9-b",
        "price": 2.5,
        "owner": None,
        "gone": "",
        "tags": ["zz9"],
    },
]


def test_only_names_types_and_nesting_are_kept() -> None:
    proof = answer_shape([{"items": RECORDS}, {"items": []}], **SEEN)
    assert "zz9" not in json.dumps(proof)
    assert (proof["origin"], proof["version"], proof["records"]) == (
        "recorded",
        "4.2",
        2,
    )
    record = proof["schema"]["properties"]["items"]["items"]
    assert record["properties"] == {
        "id": {"type": "integer"},
        "name": {"type": "string"},
        "owner": {
            "type": "object",
            "properties": {"mail": {"type": "string"}},
            "x-in-every-record": ["mail"],
            "x-not-seen": [],
        },
        "price": {"type": "number"},
        "tags": {"type": "array", "items": {"type": "string"}},
    }
    # Always empty is not seen, and not absent.
    assert record["x-not-seen"] == ["gone"]
    assert record["x-in-every-record"] == ["id", "name", "owner", "price"]


@pytest.mark.parametrize(
    "keyed",
    [
        {"zz9kim": {"n": 1}},
        {"zz9kim": {"n": 1}, "zz9lee": {"n": 2, "m": 3}},
        {"zz9@example.org": 1},
        {"zz9.example.org": 1, "b": "x"},
        {"0f3a-zz9": 1, "b": "x"},
        {"2026-12-25zz9": 1, "b": "x"},
        {"zz9 with words": True},
        {"zz9" * 30: 1, "b": "x"},
    ],
    ids=["one object", "objects", "address", "host", "id", "date", "text", "long"],
)
def test_a_key_that_can_be_a_value_is_withheld(keyed: dict[str, object]) -> None:
    record = {"id": 1, "by": keyed}
    proof = answer_shape([record, record], **SEEN)
    assert "zz9" not in json.dumps(proof)
    assert ".by" in proof["look_at"]
    held = proof["schema"]["properties"]["by"]
    if len(keyed) == 1:
        assert list(held["properties"]) == ["<one key, name withheld>"]
    else:
        assert "properties" not in held


def test_keys_that_differ_from_record_to_record_are_withheld() -> None:
    records = [
        {"id": "a", "n": 1, "by": {"zz9kim": 1}},
        {"id": "b", "n": 2, "by": {"zz9lee": 2}},
    ]
    proof = answer_shape(records, **SEEN)
    assert "zz9" not in json.dumps(proof) and ".by" in proof["look_at"]
    # Always there and of one type: the names stay, and a person looks.
    size = {"id": "a", "n": 1, "size": {"width": 1, "height": 2}}
    proof = answer_shape([size, size], **SEEN)
    assert set(proof["schema"]["properties"]["size"]["properties"]) == {
        "width",
        "height",
    }
    assert proof["look_at"] == [".size"]


def test_one_record_proves_nothing_and_a_later_one_can_withdraw() -> None:
    with pytest.raises(ValueError, match="ANSWER_SHAPE_UNPROVEN"):
        answer_shape([RECORDS[0]], **SEEN)
    first = answer_shape([RECORDS], **SEEN)["schema"]
    same = answer_shape([[*RECORDS, {"id": 9, "gone": True, "new": 1}]], **SEEN)[
        "schema"
    ]
    assert contradictions(first, same) == []
    other = answer_shape([[{"id": "x", "tags": [1]}, {"id": "y"}]], **SEEN)["schema"]
    assert contradictions(first, other) == ["[].id", "[].tags[]"]


def test_the_program_prints_the_shape_and_never_an_answer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    given = [part for key, value in SEEN.items() for part in (f"--{key}", value)]
    lines = "\n".join(json.dumps(record) for record in RECORDS)
    monkeypatch.setattr("sys.stdin", io.StringIO(lines))
    assert main(given) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["records"] == 2 and "zz9" not in out
    monkeypatch.setattr("sys.stdin", io.StringIO('{"a": "zz9'))
    assert main(given) == 1
    said = capsys.readouterr()
    assert "zz9" not in said.out + said.err


@pytest.mark.parametrize(
    "answers",
    [
        # Names of persons as keys: members of mixed types, or never filled.
        [{"n": 1, "by": {"kim": 1}}, {"n": 2, "by": {"kim": "x", "lou": 2}}],
        [{"n": 1, "by": {"kim": None, "lou": ""}}, {"n": 2, "by": {"kim": None}}],
        [{"n": 1, "by": {"kim": 1, "lou": "x"}}, {"n": 2, "by": {"kim": 1, "max": 2}}],
    ],
)
def test_keys_that_can_be_values_are_named_for_a_look(answers: list[dict]) -> None:
    assert ".by" in answer_shape(answers, **SEEN)["look_at"]
