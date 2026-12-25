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
        "https://example.org/a?page=one",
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


@pytest.mark.parametrize(
    "address",
    [
        "https://e.org/x?api_key=zz9",
        "https://e.org/x?page=1&access_token=zz9",
        "https://e.org/x?key=zz9",
        "https://e.org/x#token=zz9",
        "https://e.org/x?X-Amz-Signature=zz9",
    ],
)
def test_a_credential_in_a_parameter_is_a_fault(address: str) -> None:
    (fault,) = address_faults([address])
    assert fault.endswith("holds a credential in a parameter")
    assert "zz9" not in fault


def test_a_template_or_another_parameter_is_no_credential() -> None:
    assert not address_faults(
        ["https://e.org/x?api_key={api_key}", "https://e.org/x?monkey=1&keyword=a"]
    )


def test_a_shown_address_has_the_names_of_the_parameters_only() -> None:
    assert shown_address("https://e.org/x?b=1&a=2&b=3") == "https://e.org?a, b"
    assert address_faults(["items"]) == [":// has no scheme"]
