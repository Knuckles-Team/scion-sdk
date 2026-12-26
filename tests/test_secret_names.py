"""One list of secret names for fields, texts and tools (R025.7.2)."""

from __future__ import annotations

import re
from typing import Any

import pytest

from scion_sdk.connector_builder.verb_statements import named_action
from scion_sdk.httpsupport.redaction import redact_text
from scion_sdk.privacy import sanitize_for_persistence, sanitize_tool_response
from scion_sdk.secret_names import (
    KEY_HOLDERS,
    KEY_KINDS,
    SECRET_WORDS,
    is_certain_secret,
    is_secret_field,
    is_secret_list,
    joined_names,
    spelled_names,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R025.7.2")
SECRET = (
    "Zq9xV7-plain-Tr4"  # sanitizer:ignore - synthetic redaction probe, not a credential
)
KINDS = [kind.replace("[sc]", "s") for kind in KEY_KINDS]
NAMES = [*SECRET_WORDS, *(f"{kind}_key" for kind in KINDS)]


def _camel(name: str) -> str:
    first, *rest = name.split("_")
    return first + "".join(part.capitalize() for part in rest)


@pytest.mark.parametrize("name", NAMES)
def test_a_name_of_the_list_is_masked_as_field_and_in_a_text(name: str) -> None:
    for said in (name, f"db_{name}", _camel(f"db_{name}"), f"{name}s"):
        assert SECRET not in str(sanitize_tool_response({said: SECRET})), said
        assert SECRET not in str(sanitize_for_persistence({said: SECRET})[0]), said
        assert SECRET not in redact_text(f"set {said}={SECRET} now"), said
        assert SECRET not in redact_text(f'{{"{said}": "{SECRET}"}}'), said


@pytest.mark.parametrize("kind", KINDS)
def test_a_key_of_the_list_makes_a_tool_ask(kind: str) -> None:
    assert named_action(f"get_{kind}_key", (), ()) == "key"


def test_each_holder_of_keys_makes_a_tool_ask() -> None:
    for holder in KEY_HOLDERS:
        said = re.sub(r"\[.*?\]\?", "_", holder).replace("?", "")
        assert named_action(f"get_{said}_by_id", (), ()), holder


@pytest.mark.parametrize(
    "record",
    [
        {"name": "access_token", "data": SECRET},
        {"attributes": {"name": "mfa_recovery", "data": [SECRET, "b"]}},
        {"key": "api_key", "content": SECRET},
        {"type": "password", "text": SECRET},
        {"name": "client_secret", "value": SECRET},
        {"host_config_key": SECRET},
        {"authorizationHeader": SECRET},
        {"headers": ["Authorization", SECRET]},
        {"headers": [["X-Api-Key", SECRET], ["Accept", "text/plain"]]},
        {"api_keys": [{"name": "ci", "key": SECRET}]},
        {"tokens": [SECRET]},
        {"endpoint": "e", "auth": SECRET, "p256dh": SECRET},
        {"keys": {"p256dh": SECRET, "auth": SECRET}},
        {"passcode": SECRET, "credentials": {"left": SECRET}},
        {"key_value": SECRET},
        {"url": f"https://files.example/a?tempauth={SECRET}&x=1"},
        {"url": f"https://files.example/a?X-Goog-Signature={SECRET}"},
        {"url": f"https://files.example/a?exp=1&sign={SECRET}"},
    ],
)
def test_a_secret_is_masked_in_each_shape_of_an_answer(record: Any) -> None:
    for answer in (record, {"data": [record]}, [record]):
        assert SECRET not in str(sanitize_tool_response(answer))
    if "headers" not in record and "url" not in record:
        assert SECRET not in str(sanitize_for_persistence(record)[0])


@pytest.mark.parametrize(
    "record",
    [
        {"name": "language", "data": "en_US"},
        {"title": "x", "name": "How to change a password", "content": "Open the page"},
        {"usage": {"tokens": 512, "total_tokens": 9000, "max_tokens": 100}},
        {"required": ["token", "name"]},
        {"columns": ["api_key", "created_at"]},
        {"auth": "basic", "endpoint": "e"},
        {"tokens": [{"name": "ci", "expires": "never"}]},
        {"has_password": True, "name": "password", "data": False},
        {"next_token": "abc", "page_tokens": ["a", "b"]},
        {"primary_key": "id", "partition_key": "day", "key": "PROJ-1"},
        {"range": ["last-day", "first-day"]},
        "tokens: 1234567, total_tokens=1234567",
    ],
)
def test_what_is_no_secret_stays(record: Any) -> None:
    assert sanitize_tool_response(record) == record


def test_a_plural_is_a_list_and_a_certain_name_hides_each_type() -> None:
    assert is_secret_list("api_keys") and not is_secret_list("api_key")
    assert is_secret_field("signing_key") and not is_secret_field("primary_key")
    assert is_certain_secret("db_password") and not is_certain_secret("tokens")
    assert sanitize_tool_response({"passcode": 123456}) != {"passcode": 123456}
    assert "Signing" in joined_names()
    assert "token" in spelled_names()


@pytest.mark.parametrize(
    ("name", "tool", "path", "word"),
    [
        ("get_preference", "", "/v1/preferences/{name}", "preferences"),
        ("get_job_template", "", "/api/v2/job_templates/{id}/", "job_template"),
        ("getsubscription", "demo_webhooks_getsubscription", "/s/{id}", "webhooks"),
        ("get_user_push_subscriptions", "", "/user/{id}/pushSubscriptions", "push"),
        ("get_restart_name", "", "/restart/{name}", "restart"),
        ("get_stats", "", "/stats/reset/all", "reset"),
        ("get_run", "", "/run/{id}", ""),
        ("get_lock", "", "/lock/{id}", ""),
        ("get_items", "demo_get_items", "/items", ""),
    ],
)
def test_the_tool_name_and_each_part_of_the_address_count(
    name: str, tool: str, path: str, word: str
) -> None:
    assert bool(named_action(name, [path], (), tool=tool)) == bool(word)
