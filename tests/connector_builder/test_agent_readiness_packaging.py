"""The builder's packaged resources resolve through the public package path."""

from __future__ import annotations

import importlib
import importlib.resources
import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "scion_sdk.connector_builder"
RESOURCES = {
    "agent_readiness_schema.json",
    "au-to-sdk-map.tsv",
    "unicode_properties.json",
    "templates/connector.yml",
    "templates/LICENSE",
    "templates/kiss.toml",
}


# spec: SCION-CONNECTOR-BUILDER-R011.1
def test_resources_are_declared_as_package_data_of_the_one_package() -> None:
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    package_data = metadata["tool"]["setuptools"]["package-data"]
    assert set(package_data) == {"scion_sdk"}
    assert any(
        pattern.startswith("connector_builder/")
        for pattern in package_data["scion_sdk"]
    )


# spec: SCION-CONNECTOR-BUILDER-R011.1
def test_resources_resolve_through_the_public_package_path() -> None:
    resources = importlib.resources.files(PACKAGE)
    for name in RESOURCES:
        assert resources.joinpath(name).is_file(), name
    schema = json.loads(resources.joinpath("agent_readiness_schema.json").read_text())
    assert schema["$schema"]
    module = importlib.import_module(PACKAGE + ".agent_readiness")
    assert callable(module.main)
