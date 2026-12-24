"""The builder writes effects and reviews into the connector's tables."""

from __future__ import annotations

import sys
import types

import pytest

from scion_sdk.connector_builder.verb_tables import (
    REVIEWS,
    WHY,
    reviewed_reads,
    set_entries,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.12")


def _values(text: str) -> dict[str, object]:
    space: dict[str, object] = {}
    exec(text, space)
    return {name: value for name, value in space.items() if name.isupper()}


@pytest.mark.parametrize(
    "before",
    [
        "X = 1\n",
        "EFFECTS = {}\n",
        'EFFECTS = {"a": "read"}\n',
        'EFFECTS: dict[str, str] = {\n    "a": "read",  # kept\n    "b": "write",\n}\nY = 2\n',
        'EFFECTS = {\n    "ü": "read", "b": "write"\n}\n',
    ],
)
def test_entries_are_added_and_replaced_and_the_rest_stays(before: str) -> None:
    old = _values(before)
    after = set_entries(before, "EFFECTS", {"b": "destructive", "c": "read"})
    table = {**old.get("EFFECTS", {}), "b": "destructive", "c": "read"}  # type: ignore[dict-item]
    assert _values(after) == {**old, "EFFECTS": table}
    assert ("# kept" in before) == ("# kept" in after)
    assert set_entries(after, "EFFECTS", {}) == after


def test_a_table_that_is_computed_is_left_to_a_person() -> None:
    with pytest.raises(ValueError, match="not a plain literal"):
        set_entries("EFFECTS = dict(a=1)\n", "EFFECTS", {"b": "read"})
    with pytest.raises(ValueError, match="not a plain literal"):
        set_entries("EFFECTS = {**OTHER}\n", "EFFECTS", {"b": "read"})


def test_a_review_names_one_of_the_known_reasons(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = types.ModuleType("crm.connector_contracts")
    monkeypatch.setitem(sys.modules, "crm", types.ModuleType("crm"))
    monkeypatch.setitem(sys.modules, "crm.connector_contracts", module)
    assert reviewed_reads("crm") == {}
    module.REVIEWED_READS = {"crm_find": ("search", "0123456789ab")}  # type: ignore[attr-defined]
    assert reviewed_reads("crm") == {"crm_find": ("search", "0123456789ab")}
    assert "harmless" not in WHY
    setattr(module, REVIEWS, {"crm_find": ("harmless", "0123456789ab")})
    with pytest.raises(ValueError, match="crm_find"):
        reviewed_reads("crm")
