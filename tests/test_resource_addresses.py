"""No address of a pack holds a credential or a host path (SCION-CONNECTOR-CONTROL-R074.10)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from scion_sdk.testing.release_pack import PackBuildError, require_safe_addresses
from scion_sdk.testing.resource_addresses import address_faults, shown_address

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R074.10")


def _pack(*addresses: str) -> Any:
    entries = [SimpleNamespace(uri=address) for address in addresses]
    return SimpleNamespace(archive=SimpleNamespace(entries=entries))


def test_an_address_with_user_information_stops_the_release() -> None:
    safe = (
        "data://demo-mcp/items",
        "skill://demo-operations/SKILL.md",
        "https://example.org/a?key=one",
        "tool://demo-mcp/demo_get_item",
    )
    require_safe_addresses(_pack(*safe))
    with pytest.raises(PackBuildError) as refused:
        require_safe_addresses(
            _pack(
                *safe,
                "https://kim:zz9word@example.org/a?key=zz9value",
                "file:///var/kim/zz9file",
                "/srv/zz9file",
                "http://[zz9",
            )
        )
    text = str(refused.value)
    assert text.startswith("RESOURCE_ADDRESS_UNSAFE")
    assert text.count("\n") == 4
    assert "https://example.org?key holds user information" in text
    assert text.count("names a file of the host") == 2
    assert "zz9" not in text and "kim" not in text


def test_a_shown_address_has_the_names_of_the_parameters_only() -> None:
    assert shown_address("https://e.org/x?b=1&a=2&b=3") == "https://e.org?a, b"
    assert address_faults(["items"]) == [":// has no scheme"]
