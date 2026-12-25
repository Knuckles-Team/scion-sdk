"""SCION-CONNECTOR-CONTROL-R029: the structured AgentConfig singleton."""

from __future__ import annotations

from pathlib import Path

import pytest

from scion_sdk.config import (
    AgentConfig,
    AuthConfigSection,
    ConfigurationError,
    LimitsConfigSection,
    TransportConfigSection,
    agent_config,
    read_document,
)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R029")
def test_constructs_from_environment_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONNECTOR_AUTH_TOKEN_URL", "https://issuer.example.com/token")
    monkeypatch.setenv("CONNECTOR_AUTH_CLIENT_ID", "fleet-client")
    monkeypatch.setenv("CONNECTOR_TRANSPORT_TIMEOUT_SECONDS", "45")
    monkeypatch.setenv("CONNECTOR_LIMITS_MAX_CONNECTIONS", "50")
    monkeypatch.setenv("CONNECTOR_LIMITS_MAX_KEEPALIVE_CONNECTIONS", "10")

    config = agent_config(reload=True)

    assert config.auth.token_url == "https://issuer.example.com/token"
    assert config.auth.client_id == "fleet-client"
    assert config.transport.timeout_seconds == 45
    assert config.limits.max_connections == 50
    assert config.limits.max_keepalive_connections == 10


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R029")
@pytest.mark.parametrize(
    "section_factory",
    [
        lambda: TransportConfigSection(timeout_seconds=0),
        lambda: TransportConfigSection(timeout_seconds=-1),
        lambda: LimitsConfigSection(max_connections=0),
        lambda: LimitsConfigSection(max_keepalive_connections=0),
        lambda: LimitsConfigSection(max_connections=5, max_keepalive_connections=10),
    ],
)
def test_invalid_combinations_fail_at_construction(section_factory) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ConfigurationError):
        section_factory()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R029")
def test_singleton_accessor_returns_the_same_instance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CONNECTOR_AUTH_TOKEN_URL", raising=False)
    first = agent_config(reload=True)
    second = agent_config()
    third = agent_config()
    assert first is second is third
    assert isinstance(first, AgentConfig)
    assert isinstance(first.auth, AuthConfigSection)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R780.5")
def test_a_host_reads_a_document_as_load_config_sets_it(tmp_path: Path) -> None:
    target = tmp_path / "config.json"
    with pytest.raises(ConfigurationError, match="unreadable"):
        read_document(target)
    target.write_text('{"A": true, "B": 3, "C_TOKEN": "env://C"}', "utf-8")
    assert read_document(target) == {"A": "true", "B": "3", "C_TOKEN": "env://C"}
    target.write_text("{}", "utf-8")
    assert read_document(target) == {}
    refused = {
        "": "not valid JSON",
        "{": "not valid JSON",
        "[]": "JSON object",
        '{"A": {}}': "scalar",
        '{"C_TOKEN": "plain"}': "reference",
    }
    for text, reason in refused.items():
        target.write_text(text, "utf-8")
        with pytest.raises(ConfigurationError, match=reason):
            read_document(target)
