"""A connector declares what it provides, in typed code (SCION-CONNECTOR-CONTROL-R075.9 to .11)."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from scion_sdk.certify.certification import _declaration_defects
from scion_sdk.certify.listing import ToolListing
from scion_sdk.manifest.connector_declaration import (
    CapabilityClaim,
    Compatibility,
    ConnectorDeclaration,
    DashboardCard,
    DeclarationProblem,
    declaration_problems,
)
from scion_sdk.manifest.sources import IngestSourceDeclaration


def claim(**extra: object) -> CapabilityClaim:
    return CapabilityClaim(id="web.search", tool="web_search", **extra)


class Tool:
    def __init__(self, name: str, *params: str) -> None:
        self.name = name
        self.inputSchema = {"type": "object", "properties": {key: {} for key in params}}


def listing(body: dict[str, object], *tools: Tool) -> ToolListing:
    return ToolListing("s", "1", tuple(tools), resources=json.dumps(body))


def served(declaration: ConnectorDeclaration) -> dict[str, object]:
    return {"connector": "fixture", **declaration.served_fields()}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R075.9")
def test_the_declaration_is_typed_and_strict_when_authored() -> None:
    with pytest.raises(ValidationError):
        CapabilityClaim(id="web.search", tool="t", surprise=1)
    with pytest.raises(ValidationError):
        CapabilityClaim(id="web.search")
    with pytest.raises(ValidationError):
        ConnectorDeclaration(title="Fixture")  # silence is not a statement
    ok = ConnectorDeclaration.provides_nothing(title="Fixture")
    assert ok.served_fields()["capabilities"] == []
    assert ok.served_fields()["compatibility"]["core_catalog_min"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R075.10")
def test_reading_ignores_unknown_keys_that_authoring_refuses() -> None:
    body = served(
        ConnectorDeclaration(
            title="Fixture",
            capabilities=(claim(arguments={"query": "q"}),),
            dashboard=DashboardCard(
                widget_type="w", name="n", category="c", icon="i", env_prefix="FIX"
            ),
        )
    )
    body["a_future_field"] = {"x": 1}
    body["capabilities"][0]["a_future_key"] = True  # type: ignore[index]
    body["dashboard"]["future"] = 2  # type: ignore[index]
    with pytest.raises(ValidationError):
        IngestSourceDeclaration.model_validate(body)
    read = IngestSourceDeclaration.read(json.dumps(body))
    assert read.capabilities[0].arguments == {"query": "q"}
    assert read.dashboard is not None and read.dashboard.env_prefix == "FIX"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R075.11")
def test_certification_requires_the_declaration_and_every_name_it_uses() -> None:
    good = ConnectorDeclaration(
        title="Fixture", capabilities=(claim(arguments={"query": "q"}),)
    )
    tool = Tool("web_search", "q")
    assert _declaration_defects(listing(served(good), tool)) == ()
    assert _declaration_defects(listing({"connector": "fixture"}, tool))
    missing_tool = ConnectorDeclaration(title="F", capabilities=(claim(),))
    assert "not served" in _declaration_defects(listing(served(missing_tool)))[0]
    missing_param = ConnectorDeclaration(
        title="F", capabilities=(claim(arguments={"query": "nope"}),)
    )
    defects = _declaration_defects(listing(served(missing_param), tool))
    assert defects and "nope" in defects[0]
    nothing = ConnectorDeclaration.provides_nothing(title="F")
    assert _declaration_defects(listing(served(nothing), tool)) == ()
    assert declaration_problems(good, {"web_search": ["q"]}) == ()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R075.9")
def test_compatibility_is_an_ordered_range_and_problems_are_typed() -> None:
    with pytest.raises(ValidationError):
        Compatibility(
            core_catalog_min="3.4", core_catalog_max="3.3", built_with_sdk="0.18"
        )
    filled = ConnectorDeclaration.provides_nothing(title="F").served_fields()
    assert Compatibility.model_validate(filled["compatibility"])
    wrong = ConnectorDeclaration(title="F", capabilities=(claim(),))
    (problem,) = declaration_problems(wrong, {})
    assert (
        isinstance(problem, DeclarationProblem) and problem.capability == "web.search"
    )
