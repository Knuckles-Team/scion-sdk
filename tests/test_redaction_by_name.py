"""Served answers: what a field name alone redacts, and what stays readable."""

from typing import Any

import pytest
from fastmcp import Client, FastMCP
from pydantic import BaseModel

from scion_sdk.mcp.secret_redaction import (
    Redacted,
    install,
    secret_bearing_meta,
)
from scion_sdk.privacy import sanitize_tool_response
from scion_sdk.privacy_rules import holds_secret, names_private_field

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R975")

MADE_UP = "s3cr3t-VALUE-123456"
HIDDEN = "[REDACTED_SECRET]"


def _login(value: str) -> str:
    """The user part of a URL that carries ``value``."""
    return f"admin:{value}@"


@pytest.mark.parametrize(
    "name",
    [
        "webhook",
        "webhook_url",
        "discordWebhookUrl",
        "streamKey",
        "stream-key",
        "registrationKey",
        "license_key",
        "encryption_key",
        "privateKey",
        "psk",
        "wpa_psk",
        "wifiPsk",
        "pass",
        "smtp.pass",
        "smtpPass",
        "passphrase",
        "totp",
        "otp_seed",
        "recovery_codes",
        "authPass",
        "secretData",
    ],
)
def test_a_secret_name_hides_its_value(name):
    assert sanitize_tool_response({"a": [{name: MADE_UP}]}) == {"a": [{name: HIDDEN}]}


def test_keys_of_a_list_are_hidden_with_it():
    answer = {"streamKeys": [{"key": MADE_UP}], "recoveryCodes": [MADE_UP]}
    assert sanitize_tool_response(answer) == {
        "streamKeys": [{"key": HIDDEN}],
        "recoveryCodes": HIDDEN,
    }


@pytest.mark.parametrize("naming", ["name", "key", "id", "field"])
@pytest.mark.parametrize("secret", ["apiKey", "password", "GITHUB_TOKEN", "psk"])
def test_a_value_named_secret_by_its_sibling_is_hidden(naming, secret):
    clean = sanitize_tool_response([{naming: secret, "value": MADE_UP}])
    assert clean == [{naming: secret, "value": HIDDEN}]


@pytest.mark.parametrize(
    "answer",
    [
        # A git commit and a file hash.
        {"sha": "9f8c2b1", "commit": {"hash": "9f8c2b1", "message": "fix pass"}},
        {"file": "a.iso", "hash": "abc123", "salt": "n/a", "checksum": "ff00"},
        # A media play session.
        {"session": "play-42", "sessionId": "8a1", "state": "playing"},
        # A test result.
        {"passed": 12, "passes": 3, "bypass": "none", "pass": 12, "status": "pass"},
        # A repository's webhooks and a setting about them.
        {"webhooks": [{"id": 1, "active": True}], "enable_webhook": True},
        {"webhook": {"id": 1, "events": ["push"]}, "has_webhook": "yes"},
        {"name": "region", "value": "eu-west"},
        {"key": "commit_hash", "value": "9f8c2b1"},
        {"next_page_token": "p2", "has_password": True},
    ],
)
def test_ordinary_answers_stay_readable(answer):
    assert sanitize_tool_response(answer) == answer


class _Hook(BaseModel):
    webhook_url: str
    media_session: Redacted[str]


async def test_the_answer_model_marker_and_the_one_time_return():
    mcp: FastMCP[Any] = FastMCP("hooks")

    @mcp.tool(meta=secret_bearing_meta("webhook_url"))
    async def create_hook() -> _Hook:
        return _Hook(webhook_url=MADE_UP, media_session=MADE_UP)

    @mcp.tool
    async def read_hook() -> _Hook:
        return _Hook(webhook_url=MADE_UP, media_session=MADE_UP)

    install(mcp)
    async with Client(mcp) as client:
        created = (await client.call_tool("create_hook", {})).structured_content
        read = (await client.call_tool("read_hook", {})).structured_content
    assert created["webhook_url"] == MADE_UP
    assert read["webhook_url"] == HIDDEN
    assert MADE_UP not in created["media_session"] + read["media_session"]


def test_an_assignment_inside_one_string_is_hidden():
    lines = [
        f"DB_PASSWORD={MADE_UP}",
        f"WEBHOOK_URL={MADE_UP}",
        f"DB_PASS: {MADE_UP}",
        f"environment:\n  DB_PASSWORD: {MADE_UP}",
    ]
    assert MADE_UP not in str(sanitize_tool_response({"env": lines}))


@pytest.mark.parametrize(
    "line",
    ["next_page_token=abcdef123", "PASS: test_login_flow", "passed=1234567"],
)
def test_an_ordinary_line_stays_readable(line):
    assert sanitize_tool_response({"log": line}) == {"log": line}


@pytest.mark.parametrize(
    "address",
    [
        f"tgram://{MADE_UP}/12345",
        f"discord://123/{MADE_UP}",
        f"ntfys://user@host/{MADE_UP}",
        f"https://hooks.slack.com/services/T0/B0/{MADE_UP}",
        f"https://discord.com/api/webhooks/123/{MADE_UP}",
        "https://chat.example.com/hooks/abcdefghij0123456789abcdef",
        f"https://{_login(MADE_UP)}example.com/path",
        f"https://example.com/feed?user=a&apikey={MADE_UP}",
        f"https://example.com/feed?access_token={MADE_UP}&x=1",
    ],
)
def test_an_address_that_carries_a_credential_is_hidden(address):
    clean = sanitize_tool_response({"url": address})["url"]
    assert MADE_UP not in clean and "abcdefghij0123456789abcdef" not in clean


@pytest.mark.parametrize(
    "address",
    [
        "https://example.com/a/b?page=2&q=token",
        "https://api.github.com/repos/o/r/hooks/12345678",
        "https://hooks.example.com/docs",
        "http://host:8080/items?next_page_token=abc&sort=key",
        "git://example.com/repo.git",
    ],
)
def test_an_ordinary_address_stays_readable(address):
    assert sanitize_tool_response({"url": address}) == {"url": address}


def test_the_rule_looks_at_the_name_and_at_its_siblings():
    assert holds_secret("value", "abc", {"name": "api_key", "value": "abc"})
    assert not holds_secret("value", "abc", {"name": "colour", "value": "abc"})
    assert not holds_secret("passed", True, {})


@pytest.mark.parametrize("name", ["accessToken", "apiKey", "userEmail"])
def test_a_camel_case_name_is_private_like_its_snake_case_form(name):
    assert names_private_field(name, ("userRecord",))
