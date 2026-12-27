"""What stands under the plural name of a secret is hidden, in each shape (R025.7.2)."""

from __future__ import annotations

from typing import Any

import pytest

from scion_sdk.privacy import sanitize_for_persistence, sanitize_tool_response
from scion_sdk.privacy_rules import HIDDEN_SECRET, masked_secrets
from scion_sdk.testing.secret_answers import answer_fields

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R025.7.2")
SECRET = "Zq9xV7plainTr4"  # sanitizer:ignore - synthetic redaction probe
PLURALS = ["api_keys", "tokens", "secrets", "passwords", "access_tokens", "cookies"]
SHAPES: list[Any] = [
    {"ci": SECRET},
    {"ci": [SECRET]},
    {SECRET: {"name": "ci"}},
    {"ci": {"name": "ci", "hash": SECRET}},
    [{"hash": SECRET}],
    [{"name": "ci", "hash": SECRET}],
    [{"name": "ci", "more": {"plain": SECRET}}],
    [{"name": "ci", "more": [SECRET]}],
    [{"name": "ci"}, SECRET],
    [["ci", SECRET]],
    [{"id": 1, "session_id": SECRET, "prefix": SECRET}],
]


@pytest.mark.parametrize("plural", PLURALS)
@pytest.mark.parametrize("shape", SHAPES)
def test_no_shape_shows_the_secret(plural: str, shape: Any) -> None:
    for answer in ({plural: shape}, {"data": [{plural: shape}]}):
        assert SECRET not in str(sanitize_tool_response(answer))
        assert SECRET not in str(sanitize_for_persistence(answer)[0])


def test_the_labels_of_an_entry_stay() -> None:
    entry = {"id": 7, "name": "ci", "expires_at": "2027-01-01", "scopes": ["read"]}
    shown = sanitize_tool_response({"api_keys": [{**entry, "hash": SECRET}]})
    assert shown == {"api_keys": [{**entry, "hash": HIDDEN_SECRET}]}
    counted = {"tokens": {"prompt": 12, "completion": 30}}
    assert sanitize_tool_response(counted) == counted
    assert sanitize_tool_response({"passwords": {"db": 1234}}) == {
        "passwords": HIDDEN_SECRET
    }
    pins = masked_secrets("api_keys", [{"name": "ci", "pin": 1234, "uses": 5}], str)
    assert pins == [{"name": "ci", "pin": HIDDEN_SECRET, "uses": 5}]


@pytest.mark.parametrize(
    "name",
    [
        "secretText",
        "privateKeyPem",
        "secret_id",
        "jwt",
        "pwd",
        "otp",
        "cookies",
        "webhook_urls",
        "api_key_1",
        "password2",
        "clientSecret_3",
    ],
)
def test_more_names_of_a_secret(name: str) -> None:
    assert sanitize_tool_response({name: SECRET}) == {name: HIDDEN_SECRET}
    assert sanitize_tool_response({name: [SECRET]}) == {name: HIDDEN_SECRET}
    assert SECRET not in sanitize_tool_response(f"set {name}={SECRET} now")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.26")
def test_the_check_reads_a_map_under_a_plural() -> None:
    text, number = {"type": "string"}, {"type": "integer"}
    schema = {
        "type": "object",
        "properties": {
            "passwords": {"type": "object", "additionalProperties": text},
            "secrets": {"$ref": "#/$defs/Named"},
            "api_keys": {"anyOf": [{"type": "object"}, {"type": "null"}]},
            "tokens": {"type": "object", "properties": {"prompt": number}},
        },
        "$defs": {"Named": {"type": "object", "properties": {"ci": text}}},
    }
    found = answer_fields(schema)
    assert found["passwords"] and found["secrets"] and found["api_keys"]
    assert not found["tokens"]
