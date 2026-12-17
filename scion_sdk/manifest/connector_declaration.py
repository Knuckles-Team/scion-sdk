"""What a connector provides to the core, declared in typed code (SCION-CONNECTOR-CONTROL-R075.9 to .11).

Every connector ships one module, ``<package>.connector_declaration``, holding one
``DECLARATION = ConnectorDeclaration(...)``. The served ``connector://resources``
body is derived from it: ``capabilities``, ``dashboard``, ``enforces`` and
``compatibility``. A connector that provides nothing the core asks for says so
with ``ConnectorDeclaration.provides_nothing(title=...)``; certification requires
the declaration from every connector, and a tool or parameter it names that the
connector does not serve fails certification.

Authoring is strict (unknown keys are refused). Reading is lenient
(:func:`read_declared_fields`), so a runner older than a future field still reads a
newer connector's body.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from scion_sdk.manifest.connector_profile import ConnectorProfile

__all__ = [
    "CapabilityClaim",
    "Compatibility",
    "ConnectorDeclaration",
    "DashboardCard",
    "DeclarationProblem",
    "declaration_problems",
    "read_declared_fields",
]

_CAPABILITY_ID = r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){0,5}$"
_NAME = r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$"
_VERSION = re.compile(r"^\d+(\.\d+){0,3}$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CapabilityClaim(_Strict):
    """One core capability this connector serves, and the tool that serves it.

    ``arguments`` renames core argument names to tool parameters (``a.b`` nests),
    ``fixed`` adds constants, ``ignore`` drops core arguments the tool does not
    take, ``json_into`` packs the rest into one JSON-text parameter. A capability
    that writes, moves money or carries a credential is never won by ``priority``;
    the core decides which those are, not the connector.
    """

    id: str = Field(pattern=_CAPABILITY_ID)
    tool: str | None = Field(default=None, pattern=_NAME)
    uri: str | None = Field(default=None, max_length=512)
    arguments: dict[str, str] = Field(default_factory=dict)
    fixed: dict[str, Any] = Field(default_factory=dict)
    ignore: tuple[str, ...] = ()
    json_into: str | None = Field(default=None, pattern=_NAME)
    priority: int = 0

    @model_validator(mode="after")
    def _one_target(self) -> CapabilityClaim:
        if (self.tool is None) == (self.uri is None):
            raise ValueError("a capability names exactly one of tool and uri")
        return self


class DashboardCard(_Strict):
    """The card the web console shows for this connector's service."""

    widget_type: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    category: str = Field(min_length=1, max_length=64)
    icon: str = Field(min_length=1, max_length=64)
    env_prefix: str = Field(pattern=r"^[A-Z][A-Z0-9]*(_[A-Z0-9]+)*$", max_length=64)


class Compatibility(_Strict):
    """The core versions this connector was built for; the SDK fills it."""

    core_catalog_min: str
    core_catalog_max: str
    built_with_sdk: str

    @model_validator(mode="after")
    def _ordered(self) -> Compatibility:
        for value in (
            self.core_catalog_min,
            self.core_catalog_max,
            self.built_with_sdk,
        ):
            if not _VERSION.fullmatch(value):
                raise ValueError(f"{value!r} is not a dotted version")
        if _key(self.core_catalog_min) >= _key(self.core_catalog_max):
            raise ValueError("core_catalog_min must be below core_catalog_max")
        return self


def _key(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def _filled_compatibility() -> Compatibility:
    """The range this SDK build supports: its own catalog's release up to the next major."""
    from scion_sdk.ontology.core_catalog import catalog_medulla_version

    floor = catalog_medulla_version()
    try:
        sdk = version("scion-sdk")
    except PackageNotFoundError:  # pragma: no cover - an uninstalled checkout
        sdk = "0"
    return Compatibility(
        core_catalog_min=floor,
        core_catalog_max=f"{int(floor.split('.')[0]) + 1}.0.0",
        built_with_sdk=sdk,
    )


class ConnectorDeclaration(_Strict):
    """The connector's statement of what it provides to the core.

    ``title`` is the person-readable name; ``capabilities`` may be empty only
    through :meth:`provides_nothing`, so an empty list is always deliberate.
    """

    title: str = Field(min_length=1, max_length=128)
    capabilities: tuple[CapabilityClaim, ...] = ()
    dashboard: DashboardCard | None = None
    enforces: tuple[str, ...] = ()
    provides_none: bool = False
    profile: ConnectorProfile | None = None

    @model_validator(mode="after")
    def _deliberate(self) -> ConnectorDeclaration:
        ids = [claim.id for claim in self.capabilities]
        if len(set(ids)) != len(ids):
            raise ValueError("a capability is claimed once per connector")
        if self.provides_none and (self.capabilities or self.enforces):
            raise ValueError("provides_none excludes capabilities and enforces")
        if not self.provides_none and not (self.capabilities or self.enforces):
            raise ValueError(
                "declare capabilities or enforces, or state "
                "ConnectorDeclaration.provides_nothing(title=...)"
            )
        return self

    @classmethod
    def provides_nothing(
        cls,
        *,
        title: str,
        dashboard: DashboardCard | None = None,
        profile: ConnectorProfile | None = None,
    ) -> ConnectorDeclaration:
        """The explicit statement that nothing the core asks for is provided."""
        return cls(
            title=title, dashboard=dashboard, provides_none=True, profile=profile
        )

    def served_fields(self) -> dict[str, Any]:
        """The keys added to the ``connector://resources`` body."""
        body: dict[str, Any] = {
            "title": self.title,
            "capabilities": [
                claim.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
                | {"id": claim.id}
                for claim in self.capabilities
            ],
            "enforces": list(self.enforces),
            "compatibility": _filled_compatibility().model_dump(mode="json"),
        }
        if self.dashboard is not None:
            body["dashboard"] = self.dashboard.model_dump(mode="json")
        if self.profile is not None:
            body["profile"] = self.profile.model_dump(mode="json")
        return body


class DeclarationProblem(BaseModel):
    """One way a declaration disagrees with what the connector serves."""

    model_config = ConfigDict(frozen=True)

    capability: str
    problem: str


def declaration_problems(
    declaration: ConnectorDeclaration,
    served: Mapping[str, Sequence[str]],
    resource_uris: Sequence[str] | None = None,
) -> tuple[DeclarationProblem, ...]:
    """What the declaration names that the connector does not serve.

    ``served`` maps each served tool name to its parameter names. A capability
    naming a missing tool, a missing resource, a ``fixed`` or mapped parameter
    the tool does not take, or an ``ignore`` of nothing, fails certification.
    """
    found: list[DeclarationProblem] = []
    for claim in declaration.capabilities:
        found.extend(_claim_problems(claim, served, resource_uris))
    return tuple(found)


def _claim_problems(
    claim: CapabilityClaim,
    served: Mapping[str, Sequence[str]],
    resource_uris: Sequence[str] | None,
) -> list[DeclarationProblem]:
    def problem(text: str) -> DeclarationProblem:
        return DeclarationProblem(capability=claim.id, problem=text)

    if claim.uri is not None:
        if resource_uris is None or claim.uri in resource_uris:
            return []  # a server's resource list is not part of the tool listing
        return [problem(f"resource {claim.uri!r} is not served")]
    if claim.tool is None:
        return [problem("the claim names no tool and no resource")]
    if claim.tool not in served:
        return [problem(f"tool {claim.tool!r} is not served")]
    parameters = set(served[claim.tool])
    named = {value.partition(".")[0] for value in claim.arguments.values()}
    named |= set(claim.fixed)
    if claim.json_into:
        named = {claim.json_into} | set(claim.fixed)
    return [
        problem(f"tool {claim.tool!r} has no parameter {name!r}")
        for name in sorted(named - parameters)
    ]


_READ_FIELDS: dict[str, type[BaseModel]] = {
    "dashboard": DashboardCard,
    "compatibility": Compatibility,
    "profile": ConnectorProfile,
}


def read_declared_fields(body: Mapping[str, Any]) -> dict[str, Any]:
    """The four declared keys of a served body, with unknown nested keys dropped.

    A reader older than a future field keeps working: it keeps what it knows.
    """
    out: dict[str, Any] = {}
    claim_fields = set(CapabilityClaim.model_fields)
    capabilities = body.get("capabilities")
    if isinstance(capabilities, list):
        out["capabilities"] = [
            {k: v for k, v in item.items() if k in claim_fields}
            for item in capabilities
            if isinstance(item, Mapping)
        ]
    if isinstance(body.get("enforces"), list):
        out["enforces"] = [str(x) for x in body["enforces"]]
    for key, model in _READ_FIELDS.items():
        value = body.get(key)
        if isinstance(value, Mapping):
            out[key] = {k: v for k, v in value.items() if k in model.model_fields}
    return out
