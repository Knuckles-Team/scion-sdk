"""The declaration a fixture connector serves when it provides nothing to the core."""

from __future__ import annotations

from scion_sdk.manifest.connector_declaration import ConnectorDeclaration

NOTHING = {"DECLARATION": ConnectorDeclaration.provides_nothing(title="Fixture")}
