"""Runner configuration, descriptors, endpoints, plans, checkpoints and backoff."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from fleet_fixtures import FRESHRSS_READING_LIST
from pydantic import ValidationError
from runner_support import DeclaredSession, freshrss_descriptor

from scion_sdk.credentials.resolver import EnvironmentCredentialResolver
from scion_sdk.ingest.backoff import Backoff
from scion_sdk.ports.change_source import ChangeEvent
from scion_sdk.runner.connector_registry import ConnectorRegistry
from scion_sdk.runner.descriptors import (
    ConnectorDescriptor,
    EndpointSpec,
    RunnerConfig,
    RunnerSettings,
)
from scion_sdk.runner.endpoints import CredentialEndpoints, EndpointFactory
from scion_sdk.runner.errors import (
    CredentialResolutionError,
    RunnerConfigurationError,
)
from scion_sdk.runner.plans import (
    CyclePlan,
    change_plan,
    full_plan,
    load_sync_adapters,
)
from scion_sdk.runner.static_registry import (
    StaticConfigRegistry,
    load_runner_config,
)

_SETTINGS = {"settings": {}}


def _connector(**endpoint: Any) -> dict[str, Any]:
    return {
        "connector": "freshrss-agent",
        "endpoint": endpoint or {"url": "https://freshrss.example.invalid/mcp"},
    }


def _write(path: Path, document: object) -> Path:
    path.write_text(yaml.safe_dump(document))
    return path


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.55")
async def test_config_anchors_paths_and_lists_connectors(tmp_path: Path) -> None:
    config = _write(
        tmp_path / "runner.yml",
        {
            "settings": {"max_concurrency": 2},
            "connectors": [_connector()],
        },
    )
    loaded = load_runner_config(config)
    assert isinstance(loaded, RunnerConfig)
    assert isinstance(loaded.settings, RunnerSettings)
    (descriptor,) = loaded.connectors
    assert descriptor.resolved_mapping_reference == "connector:freshrss-agent"
    registry = StaticConfigRegistry(config)
    assert isinstance(registry, ConnectorRegistry)
    (listed,) = await registry.connectors()
    assert isinstance(listed, ConnectorDescriptor) and listed == descriptor


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.55")
def test_config_rejects_literal_secrets_without_echoing_them(tmp_path: Path) -> None:
    literal = "example-literal-value-9f2c"
    endpoint = {"url": "https://freshrss.example.invalid/mcp", "bearer_token": literal}
    config = _write(
        tmp_path / "literal.yml", {**_SETTINGS, "connectors": [_connector(**endpoint)]}
    )
    with pytest.raises(RunnerConfigurationError) as caught:
        load_runner_config(config)
    assert literal not in str(caught.value) and caught.value.__cause__ is None
    duplicate = _write(
        tmp_path / "duplicate.yml",
        {**_SETTINGS, "connectors": [_connector(), _connector()]},
    )
    (tmp_path / "broken.yml").write_text("connectors: [unclosed")
    (tmp_path / "large.yml").write_text("#" * (1024 * 1024 + 1))
    for path, message in (
        (duplicate, "more than once"),
        (tmp_path / "broken.yml", "not valid YAML"),
        (tmp_path / "large.yml", "too large"),
        (tmp_path / "missing.yml", "unreadable"),
    ):
        with pytest.raises(RunnerConfigurationError, match=message):
            load_runner_config(path)


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.55")
def test_endpoint_spec_rules() -> None:
    for bad in (
        {},
        {"url": "https://a.invalid/mcp", "command": "demo-mcp"},
        {"command": "demo-mcp", "bearer_token": "env://TOKEN"},
        {"command": "demo-mcp", "env": {"TOKEN": "plain-value"}},
    ):
        with pytest.raises(ValidationError):
            EndpointSpec.model_validate(bad)


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.55")
def test_credential_endpoints_resolve_or_refuse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONNECTOR_SYNC_TEST_VALUE", "resolved-value-1")
    factory: EndpointFactory = CredentialEndpoints(EnvironmentCredentialResolver())
    descriptor = freshrss_descriptor(
        endpoint=EndpointSpec(
            command="freshrss-mcp",
            env={"FRESHRSS_TOKEN": "env://CONNECTOR_SYNC_TEST_VALUE"},
        )
    )
    endpoint = factory(descriptor)
    assert endpoint.env == {"FRESHRSS_TOKEN": "resolved-value-1"}
    assert "resolved-value-1" not in repr(endpoint)
    monkeypatch.delenv("CONNECTOR_SYNC_TEST_VALUE")
    with pytest.raises(CredentialResolutionError, match="could not be resolved"):
        factory(descriptor)


async def test_load_sync_adapters_fails_closed() -> None:
    session: Any = DeclaredSession()
    assert list(await load_sync_adapters(freshrss_descriptor(), session)) == [
        "freshrss"
    ]
    exact = "connector:freshrss-agent#mappings/news_article"
    adapters = await load_sync_adapters(
        freshrss_descriptor(mapping_reference=exact), session
    )
    assert list(adapters) == ["freshrss"]
    for overrides, message in (
        ({"presets": ("missing",)}, "is not declared"),
        ({"data_resources": {"data://x": ("other",)}}, "is not selected"),
        ({"connector": "archivebox-api", "data_resources": {}}, "declares connector"),
        (
            {"mapping_reference": ("connector:freshrss-agent#mappings/missing")},
            "does not name a declared mapping",
        ),
        (
            {"mapping_reference": "connector:other#mappings/news_article"},
            "must name this connector",
        ),
        (
            {"mapping_reference": "opaque:mapping"},
            "must name this connector",
        ),
    ):
        with pytest.raises(RunnerConfigurationError, match=message):
            await load_sync_adapters(freshrss_descriptor(**overrides), session)


def test_cycle_plans() -> None:
    descriptor = freshrss_descriptor()
    assert full_plan(descriptor, ["freshrss"]) == CyclePlan(
        True, frozenset({"freshrss"})
    )
    updates = [
        ChangeEvent("resource", FRESHRSS_READING_LIST),
        ChangeEvent("resource", "data://unmapped"),
    ]
    assert change_plan(descriptor, updates, frozenset()) == CyclePlan(
        False, frozenset({"freshrss"})
    )
    skill = "skill://freshrss-feed-reader/SKILL.md"
    assert change_plan(
        descriptor, [ChangeEvent("resource", skill)], frozenset({skill})
    ).provision
    silent = freshrss_descriptor(provision=False)
    assert change_plan(silent, [ChangeEvent("tools")], frozenset()) == CyclePlan(
        False, frozenset()
    )


def test_backoff_doubles_to_its_maximum_and_resets() -> None:
    backoff = Backoff(1.0, 3.0)
    assert [backoff.next_delay() for _ in range(4)] == [1.0, 2.0, 3.0, 3.0]
    backoff.reset()
    assert backoff.next_delay() == 1.0
    with pytest.raises(ValueError):
        Backoff(2.0, 1.0)
