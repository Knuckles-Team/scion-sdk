"""Connector data sources declared in code and served live over MCP.

SCION-CONNECTOR-CONTROL-R075: the connector's MCP server is the only place its
metadata is read from. A read tool carries its data-source declaration in its
tool ``meta`` (:func:`source_meta`); the server serves the assembled
declaration as the ``connector://resources`` resource. Tool fingerprints come
from the handshake.
"""

from __future__ import annotations

import importlib
import importlib.util
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from scion_sdk.ingest.record_classes import complete_mappings
from scion_sdk.ingest.source_metadata import (
    META_KEY,
    SOURCES_MODULE,
    _entries,
    source_meta,
)
from scion_sdk.links.contracts import declaration_problem
from scion_sdk.links.pack_vocabulary import link_mapping, link_relations
from scion_sdk.manifest.link_vocabulary import LINK_KEY_NODE_TYPE
from scion_sdk.manifest.model import ResourceSpec, SchemaMapping
from scion_sdk.manifest.resource_derivation import scan_ontology
from scion_sdk.manifest.resource_descriptor import RESOURCES_URI
from scion_sdk.manifest.sources import (
    IngestSourceDeclaration,
    IngestSourceSpec,
)

__all__ = [
    "DECLARATION_SCHEMA_VERSIONS",
    "META_KEY",
    "RESOURCES_URI",
    "SOURCES_MODULE",
    "DeclarationError",
    "build_declaration",
    "expand_field_sets",
    "load_declaration",
    "load_sources_module",
    "source_meta",
]


#: ``SCHEMA_VERSION`` values the reader accepts. 1 spells each mapping's fields
#: inline; 2 may also name shared ``FIELD_SETS`` (SCION-SOURCE-INGEST-R004.29).
DECLARATION_SCHEMA_VERSIONS = (1, 2)


class DeclarationError(ValueError):
    """A connector's declared sources are missing or malformed."""


class UnknownToolError(ValueError):
    """A declared source names a tool that the server does not register."""

    def __init__(self, tool: str) -> None:
        self.tool = tool
        super().__init__(f"connector_sources declares unknown tool {tool!r}")


def expand_field_sets(
    mapping: Mapping[str, Any], field_sets: Mapping[str, Mapping[str, str]]
) -> dict[str, Any]:
    """Merge the shared field sets a mapping names into its own ``fields``.

    A mapping lists ``field_sets`` by name; its inline ``fields`` win over a
    set. The result has no ``field_sets`` key.

    Raises:
        DeclarationError: a mapping names a set that is not declared.
    """
    merged: dict[str, str] = {}
    for name in mapping.get("field_sets", ()):
        if name not in field_sets:
            raise DeclarationError(f"mapping names unknown field set {name!r}")
        merged.update(field_sets[name])
    merged.update(mapping.get("fields", {}))
    return {
        **{k: v for k, v in mapping.items() if k != "field_sets"},
        "fields": merged,
    }


def _expanded_sources(
    sources: Iterable[Mapping[str, Any]], field_sets: Mapping[str, Mapping[str, str]]
) -> tuple[Mapping[str, Any], ...]:
    out = []
    for item in sources:
        entries = []
        for entry in item.get(META_KEY, ()):
            mapping = entry.get("mapping")
            entries.append(
                {**entry, "mapping": expand_field_sets(mapping, field_sets)}
                if mapping
                else entry
            )
        out.append({**item, META_KEY: entries})
    return tuple(out)


def load_connector_declaration(package_root: Path | str | None) -> Any | None:
    """The package's ``connector_declaration.DECLARATION``, or ``None`` when it ships none."""
    if package_root is None:
        return None
    module = Path(package_root).name
    name = f"{module}.connector_declaration"
    try:
        loaded = importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name in (module, name):
            return None
        raise
    return getattr(loaded, "DECLARATION", None)


def declared_module(package_root: Path | str | None) -> Mapping[str, Any]:
    """The sources module attributes plus the typed ``DECLARATION``, when present."""
    return {
        **(load_sources_module(package_root) or {}),
        "DECLARATION": load_connector_declaration(package_root),
        "ONTOLOGY_CLASSES": _ontology_classes(package_root),
    }


def _ontology_classes(package_root: Path | str | None) -> dict[str, str]:
    """The classes the connector's own ontology declares, by local name."""
    if package_root is None:
        return {}
    folder = Path(package_root) / "ontology"
    # A file that is no UTF-8 is a finding of the ontology check; it stops no start.
    texts = [
        path.read_text(encoding="utf-8", errors="surrogateescape")
        for path in sorted(folder.glob("*.ttl"))
    ]
    terms = scan_ontology(texts)
    # Of two classes with one local name the one declared last counts.
    found = [*sorted(terms.class_iris), *sorted(terms.classes.values())]
    return {re.split(r"[#/]", iri)[-1]: iri for iri in found}


def load_sources_module(package_root: Path | str | None) -> Mapping[str, Any] | None:
    """The package's ``connector_sources`` module attributes, or ``None``.

    The module holds ``SOURCES`` (``source_meta(tool=...)`` results),
    ``SCHEMA_MAPPINGS`` and ``RESOURCES``, so a generator declares sources for
    tools built from client methods without editing a tool function.
    """
    if package_root is None:
        return None
    module = Path(package_root).name
    try:
        loaded = importlib.import_module(f"{module}.{SOURCES_MODULE}")
    except ModuleNotFoundError as exc:
        if exc.name in (module, f"{module}.{SOURCES_MODULE}"):
            return None
        raise
    schema_version = getattr(loaded, "SCHEMA_VERSION", 1)
    if schema_version not in DECLARATION_SCHEMA_VERSIONS:
        raise DeclarationError(
            f"{module}.{SOURCES_MODULE} has SCHEMA_VERSION {schema_version!r}; "
            f"this SDK reads {DECLARATION_SCHEMA_VERSIONS}"
        )
    field_sets = dict(getattr(loaded, "FIELD_SETS", {}))
    return {
        "UPSTREAM_TOOLS": _declared_upstream_names(module),
        "SOURCES": _expanded_sources(getattr(loaded, "SOURCES", ()), field_sets),
        "SCHEMA_MAPPINGS": {
            key: expand_field_sets(mapping, field_sets)
            for key, mapping in dict(getattr(loaded, "SCHEMA_MAPPINGS", {})).items()
        },
        "RESOURCES": tuple(getattr(loaded, "RESOURCES", ())),
    }


def _declared_upstream_names(package: str) -> tuple[str, ...]:
    """Served names of the tools ``<package>.connector_contracts`` declares in ``UPSTREAM_TOOLS``."""
    try:
        contracts = importlib.import_module(f"{package}.connector_contracts")
    except ModuleNotFoundError as exc:
        if exc.name in (package, f"{package}.connector_contracts"):
            return ()
        raise
    return tuple(
        sorted(
            str(getattr(t, "name", ""))
            for t in getattr(contracts, "UPSTREAM_TOOLS", ())
        )
    )


def _by_record_type(
    sources: Mapping[str, IngestSourceSpec], own: Mapping[str, SchemaMapping]
) -> dict[str, SchemaMapping]:
    """The record-type mappings the sources' own mappings agree on.

    Two sources of one record type may map different raw keys. A record type
    whose sources disagree gets no record-type mapping, so a reference to it
    refuses; each source keeps its own in ``source_mappings``.
    """
    agreed: dict[str, SchemaMapping] = {}
    disputed: set[str] = set()
    for source_id, mapping in own.items():
        record_type = sources[source_id].record_type
        if record_type in agreed and agreed[record_type] != mapping:
            disputed.add(record_type)
        agreed.setdefault(record_type, mapping)
    return {k: v for k, v in agreed.items() if k not in disputed}


def _collect_declared_sources(
    items: Iterable[Mapping[str, Any]],
) -> tuple[dict[str, IngestSourceSpec], dict[str, SchemaMapping]]:
    """The declared sources and each source's own mapping, by source name."""
    sources: dict[str, IngestSourceSpec] = {}
    mappings: dict[str, SchemaMapping] = {}
    for item in items:
        for entry in item.get(META_KEY, ()):
            body = {k: v for k, v in entry.items() if k not in ("tool", "mapping")}
            spec_ = IngestSourceSpec.model_validate({**body, "tools": (entry["tool"],)})
            if spec_.source_id in sources:
                raise DeclarationError(f"duplicate source_id {spec_.source_id!r}")
            sources[spec_.source_id] = spec_
            if entry.get("mapping"):
                mappings[spec_.source_id] = SchemaMapping.model_validate(
                    entry["mapping"]
                )
    return sources, mappings


def _declared_pairs(
    tool_list: list[Any], declared: Mapping[str, Any]
) -> list[tuple[str, dict[str, Any]]]:
    names = {str(getattr(t, "name", "")) for t in tool_list}
    names |= set(declared.get("UPSTREAM_TOOLS", ()))
    pairs: list[tuple[str, dict[str, Any]]] = []
    for tool in sorted(tool_list, key=lambda t: str(getattr(t, "name", ""))):
        pairs += [(tool.name, entry) for entry in _entries(tool)]
    for item in declared.get("SOURCES", ()):
        for entry in item.get(META_KEY, ()):
            if entry.get("tool") not in names:
                raise UnknownToolError(str(entry.get("tool")))
            pairs.append((entry["tool"], entry))
    return pairs


def _check_link_edges(sources: Iterable[IngestSourceSpec]) -> None:
    """Refuse a declared link edge that names no contract or the wrong role or class.

    A connector error, so it fails at load, before any sync starts
    (SCION-SOURCE-INGEST-R926.3).
    """
    for spec in sources:
        for edge in spec.edges:
            if edge.contract is None or edge.role is None:
                continue
            refusal = declaration_problem(
                edge.contract, edge.role, spec.record_type, edge.relationship
            )
            if refusal is not None:
                raise DeclarationError(f"source {spec.source_id!r}: {refusal}")


def _add_link_mapping(
    mappings: dict[str, SchemaMapping], sources: Iterable[IngestSourceSpec]
) -> None:
    """Declare the key node's mapping when a source declares a link edge."""
    if not link_relations(sources):
        return
    derived = link_mapping()
    if mappings.setdefault(LINK_KEY_NODE_TYPE, derived) != derived:
        raise DeclarationError(
            f"the connector declares its own {LINK_KEY_NODE_TYPE} mapping; remove it, "
            "the SDK derives it from the link edges"
        )


def load_declaration(package: str) -> IngestSourceDeclaration:
    """Build ``package``'s ingest declaration from its ``connector_sources`` data.

    The fleet name comes from the connector's declared identity. Shared
    ``FIELD_SETS`` expand once per mapping. This replaces the ``declaration()``
    helper that every connector carried (SCION-SOURCE-INGEST-R004.29).

    Raises:
        DeclarationError: the package ships no ``connector_sources`` module, or
            declares a link edge that names an unknown contract or the wrong role
            or class (certification reports the same edge as a verdict), or
            declares a duplicate source, an unknown field set or an unsupported
            ``SCHEMA_VERSION``.
    """
    from scion_sdk.connector_identity import connector_name

    top = package.split(".", 1)[0]
    spec = importlib.util.find_spec(top)
    locations = list(spec.submodule_search_locations or []) if spec else []
    declared = load_sources_module(Path(locations[0])) if locations else None
    if declared is None:
        raise DeclarationError(f"{top} ships no {SOURCES_MODULE} module")
    sources, own = _collect_declared_sources(declared["SOURCES"])
    mappings = _by_record_type(sources, own)
    for key, mapping in declared["SCHEMA_MAPPINGS"].items():
        mappings[key] = SchemaMapping.model_validate(mapping)
    _check_link_edges(sources.values())
    _add_link_mapping(mappings, sources.values())
    complete_mappings(
        connector_name(top),
        sources,
        mappings,
        own,
        own_classes=_ontology_classes(locations[0]),
        tools={},
    )
    return IngestSourceDeclaration(
        connector=connector_name(top),
        sources=tuple(sources.values()),
        schema_mappings=mappings,
        source_mappings=own,
        resources=tuple(ResourceSpec.model_validate(r) for r in declared["RESOURCES"]),
    )


def build_declaration(
    connector: str,
    tools: Iterable[Any],
    descriptors: Iterable[dict[str, Any]] = (),
    *,
    declared: Mapping[str, Any] | None = None,
) -> IngestSourceDeclaration:
    """Assemble the declaration from the tools' ``meta`` and a sources module.

    Raises:
        ValueError: the sources module names a tool the server neither registers nor
            declares in the connector's ``UPSTREAM_TOOLS``.
    """
    declared = declared or {}
    tool_list = list(tools)
    pairs = _declared_pairs(tool_list, declared)
    sources: dict[str, IngestSourceSpec] = {}
    own: dict[str, SchemaMapping] = {}
    for name, entry in pairs:
        body = {k: v for k, v in entry.items() if k != "tool"}
        mapping = body.pop("mapping", None)
        spec = IngestSourceSpec.model_validate({**body, "tools": (name,)})
        sources[spec.source_id] = spec
        if mapping:
            own[spec.source_id] = SchemaMapping.model_validate(mapping)
    mappings = _by_record_type(sources, own)
    for key, mapping in declared.get("SCHEMA_MAPPINGS", {}).items():
        mappings.setdefault(key, SchemaMapping.model_validate(mapping))
    _add_link_mapping(mappings, sources.values())
    complete_mappings(
        connector,
        sources,
        mappings,
        own,
        own_classes=declared.get("ONTOLOGY_CLASSES", {}),
        tools={str(getattr(t, "name", "")): t for t in tool_list},
    )
    claim = declared.get("DECLARATION")
    provided = claim.served_fields() if claim is not None else {}
    return IngestSourceDeclaration.model_validate(
        {
            "connector": connector,
            "sources": tuple(sources.values()),
            "schema_mappings": mappings,
            "source_mappings": own,
            "resources": tuple(
                ResourceSpec.model_validate(r) for r in declared.get("RESOURCES", ())
            ),
            "descriptors": tuple(descriptors),
            **provided,
        }
    )
