"""Capture MCP content into medulla's generated ConnectorPack archive."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from functools import cache
from typing import TYPE_CHECKING

from medulla.connector_pack import (
    ConnectorPackArchiveBuilder,
    ConnectorPackEntryContent,
)
from medulla.generated.connector_pack import PackEntryKind

from scion_sdk.artifacts.common import json_object
from scion_sdk.artifacts.declared_contract import with_readable_contract
from scion_sdk.artifacts.ontology_imports import scope_ontology_imports
from scion_sdk.artifacts.pack_sources import (
    _check_contract_transports,
    _source_contract_entries,
    _unmapped_resources,
    _validate_resource_descriptors,
)
from scion_sdk.artifacts.schema_individuals import schema_member_findings
from scion_sdk.artifacts.schema_size import (
    MAX_SCHEMA_DOCUMENT_BYTES,
    composed_schema_bytes,
    oversized_member,
)
from scion_sdk.artifacts.seed_shape import (
    check_seed_tools,
    is_old_seed_file,
    seed_parts,
)
from scion_sdk.contracts import CapturedArtifact, ServerIdentity
from scion_sdk.manifest.pack_declaration import ConnectorPackDeclaration
from scion_sdk.manifest.resource_descriptor import (
    RESOURCES_URI,
)
from scion_sdk.manifest.seed_graph import SEED_MAX_TOTAL_BYTES_ENV, seed_max_total_bytes
from scion_sdk.manifest.sources import IngestSourceDeclaration
from scion_sdk.ports.artifact_kind import ArtifactKind
from scion_sdk.ports.errors import (
    MalformedArtifactError,
)
from scion_sdk.ports.session import McpSession, TransportEndpoint
from scion_sdk.ports.sink import CapturedConnectorPack

if TYPE_CHECKING:
    from scion_sdk.mcp.content import ConnectorContent

__all__ = ["build_content_pack"]

_STATUS_URI = "connector://status"


_SEED_PART_PATH = re.compile(
    r"^seed://[^/]+/(?P<part>identity|catalog|references)(?:/(?P<n>0|[1-9][0-9]*))?\.ttl$"
)


#: The number of a split seed part in its pack URI.
_SEED_PART_NUMBER = re.compile(r"^(seed://(?:identity|catalog|references))/[0-9]+$")
#: The bytes the engine takes for one document of a pack.
MAX_PACK_BODY_BYTES = 2 << 20

_logger = logging.getLogger(__name__)


def _pack_uri(entry: CapturedArtifact) -> str:
    """The pack URI of an entry: a served seed part is ``seed://<part>`` (R936.3)."""
    match = _SEED_PART_PATH.match(entry.uri)
    if match is None:
        return entry.uri
    number = match.group("n")
    return f"seed://{match.group('part')}" + (f"/{number}" if number else "")


def _check_schema_members(
    entries: Sequence[CapturedArtifact],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The individuals of the schema members and the schemas too large to project.

    Neither stops the capture of a released connector. The states of a state machine are
    individuals and still vocabulary. The engine imports a pack whose schema is over its
    bound and leaves only the projection of that schema out. A connector's own build
    refuses such a schema (SCION-CONNECTOR-CONTROL-R999.4).
    """
    by_scheme: dict[str, list[tuple[str, str]]] = {"ontology": [], "shapes": []}
    for entry in entries:
        scheme = entry.uri.partition("://")[0]
        if entry.kind == "resource" and scheme in by_scheme:
            by_scheme[scheme].append((entry.uri, entry.body))
    findings = schema_member_findings([m for ms in by_scheme.values() for m in ms])
    for finding in findings:
        _logger.warning("%s", finding)
    unprojected: list[str] = []
    for scheme, members in by_scheme.items():
        size = composed_schema_bytes(members)
        member = oversized_member(members)
        if member is None and size <= MAX_SCHEMA_DOCUMENT_BYTES:
            continue
        largest = "" if member is None else f"; member {member} alone is over it"
        unprojected.append(
            f"{scheme}: {size} bytes composed, bound {MAX_SCHEMA_DOCUMENT_BYTES}"
            f"{largest}; the schema is not projected"
        )
        _logger.warning("%s", unprojected[-1])
    return tuple(findings), tuple(unprojected)


def _check_seed_total(entries: Sequence[CapturedArtifact]) -> None:
    """Refuse a pack whose seed parts together exceed the total knob (R936.7)."""
    total = sum(len(entry.body.encode()) for entry in seed_parts(entries))
    if total > seed_max_total_bytes():
        raise MalformedArtifactError(
            f"SEED_TOO_LARGE: the seed parts total {total} bytes, over {SEED_MAX_TOTAL_BYTES_ENV}"
        )


def _check_body_sizes(pack: CapturedConnectorPack) -> None:
    """Refuse a document of the connector's own pack that the engine does not take.

    Each document stays in one body: the engine reads no numbered seed parts
    (SCION-CONNECTOR-CONTROL-R999.10).

    Raises:
        MalformedArtifactError: ``PACK_TOO_LARGE``, naming the document and both sizes.
    """
    bodies: dict[str, list[int]] = {}
    for entry in pack.archive.entries:
        document = _SEED_PART_NUMBER.sub(r"\1", entry.uri)
        bodies.setdefault(document, []).append(entry.body.length)
    for uri, sizes in bodies.items():
        if len(sizes) > 1 or sizes[0] > MAX_PACK_BODY_BYTES:
            raise MalformedArtifactError(
                f"PACK_TOO_LARGE: {uri} has {sum(sizes)} bytes, and the engine takes "
                f"one body of at most {MAX_PACK_BODY_BYTES} bytes"
            )


def _note_old_seed_files(entries: Sequence[CapturedArtifact]) -> None:
    """Say once that a single seed file is kept and not imported (R936.8)."""
    for entry in entries:
        if entry.kind == "resource" and is_old_seed_file(entry.uri):
            _logger.warning(
                "%s is the single seed file of an older release: it is kept as a "
                "document of the pack and not imported. The seed of this connector "
                "comes with its next release.",
                entry.uri,
            )


_RESOURCE_KINDS = {
    # MCP Apps are an extension of the generic resource entry, not a new
    # generated pack enum member.
    "ui": PackEntryKind.RESOURCE,
    "ontology": PackEntryKind.ONTOLOGY,
    "shapes": PackEntryKind.SHAPES,
    "model-profile": PackEntryKind.MODEL_PROFILE,
    "a2a-card": PackEntryKind.A2A_CARD,
    "data": PackEntryKind.RESOURCE,
    "seed": PackEntryKind.SEED_PART,
}
_KINDS = {
    "tool": PackEntryKind.TOOL,
    "skill": PackEntryKind.SKILL,
    "prompt": PackEntryKind.PROMPT,
}


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


@cache
def declaration_content_schema() -> bytes:
    """The JSON Schema of the ``connector://resources`` body, from its model."""
    return _canonical_json_bytes(IngestSourceDeclaration.model_json_schema())


def _entry_kind(entry: CapturedArtifact) -> PackEntryKind:
    kind_name = entry.kind
    uri = entry.uri
    if kind_name == "resource":
        pack_kind = (
            PackEntryKind.RESOURCE
            if uri == RESOURCES_URI or is_old_seed_file(uri)
            else _RESOURCE_KINDS.get(uri.partition("://")[0])
        )
        if pack_kind is None:
            raise MalformedArtifactError(f"{uri} has no ConnectorPack entry kind")
    else:
        pack_kind = _KINDS.get(kind_name)
        if pack_kind is None:
            raise MalformedArtifactError(
                f"{kind_name!r} has no ConnectorPack entry kind"
            )
    return pack_kind


def _entry_content(entry: CapturedArtifact) -> ConnectorPackEntryContent:
    uri = _pack_uri(entry)
    pack_kind = _entry_kind(entry)
    body = entry.body
    input_schema = output_schema = None
    if pack_kind is PackEntryKind.TOOL:
        document = json_object(entry)
        input_schema = _canonical_json_bytes(document["input_schema"])
        if document.get("output_schema") is not None:
            output_schema = _canonical_json_bytes(document["output_schema"])
    elif pack_kind is PackEntryKind.RESOURCE and uri == RESOURCES_URI:
        output_schema = declaration_content_schema()
    elif uri.startswith("seed://"):
        output_schema = _canonical_json_bytes(
            {"type": "string", "contentMediaType": "text/turtle"}
        )
    elif pack_kind is PackEntryKind.RESOURCE and uri.startswith("data://"):
        from pydantic import TypeAdapter

        from scion_sdk.manifest.resource_descriptor import ResourceDescriptor

        output_schema = _canonical_json_bytes(
            TypeAdapter(ResourceDescriptor).json_schema()
        )
    elif pack_kind is PackEntryKind.RESOURCE:
        # The engine wants the content schema of every resource, also of a page.
        output_schema = _canonical_json_bytes(
            {"type": "string", "contentMediaType": entry.media_type}
        )
    return ConnectorPackEntryContent(
        kind=pack_kind,
        uri=uri,
        name=entry.name,
        media_type=entry.media_type,
        body=body.encode("utf-8"),
        input_schema=input_schema,
        output_schema=output_schema,
        annotations=entry.annotations,
    )


async def _capture_entries(
    session: McpSession, kinds: Sequence[ArtifactKind], server: ServerIdentity
) -> tuple[CapturedArtifact, ...]:
    entries: list[CapturedArtifact] = []
    for kind in kinds:
        for entry in await kind.list_entries(session, server):
            kind.validate(entry)
            entries.append(entry)
    return tuple(entries)


def _scope_imports(
    entries: Sequence[CapturedArtifact],
) -> tuple[CapturedArtifact, ...]:
    ontology_uris = frozenset(
        entry.uri for entry in entries if entry.uri.startswith("ontology://")
    )
    return tuple(
        scope_ontology_imports(entry, ontology_uris)
        if entry.kind == "resource" and entry.uri in ontology_uris
        else entry
        for entry in entries
    )


def _require_unique_uris(entries: Sequence[CapturedArtifact]) -> None:
    uris = [entry.uri for entry in entries]
    if len(uris) != len(set(uris)):
        raise MalformedArtifactError("a content URI is served more than once")


async def _require_seed(session: McpSession, connector: str) -> None:
    """Refuse a server whose status names a failed seed: its pack would lack it."""
    served = {str(getattr(r, "uri", "")) for r in await session.list_resources()}
    if _STATUS_URI not in served:
        return
    try:
        status = json.loads(await session.read_resource(_STATUS_URI))
    except ValueError:
        return  # another server's own status, which names no seed
    failure = status.get("seed") if isinstance(status, dict) else None
    if failure:
        raise MalformedArtifactError(f"{connector}: {failure}")


async def build_content_pack(
    session: McpSession,
    *,
    connector: str,
    kinds: Sequence[ArtifactKind],
    declaration: ConnectorPackDeclaration | None = None,
) -> CapturedConnectorPack:
    """Read, validate, and archive every MCP-served entry exactly once.

    Raises:
        MalformedArtifactError: an entry is malformed, two entries share a URI or
            the server reports that its seed was not built.
    """
    server = await session.server_identity()
    entries = await _capture_entries(session, kinds, server)
    await _require_seed(session, connector)
    _require_unique_uris(entries)
    _validate_resource_descriptors(entries)
    entries = _scope_imports(entries)
    individuals, unprojected = _check_schema_members(entries)
    _check_seed_total(entries)
    check_seed_tools(entries)
    _note_old_seed_files(entries)
    contract_entries = _source_contract_entries(entries, connector, declaration)
    if declaration is None:
        _check_contract_transports(contract_entries)
    server_entry = ConnectorPackEntryContent(
        kind=PackEntryKind.MCP_SERVER,
        uri=f"mcp-server://{connector}",
        name=connector,
        media_type="application/json",
        body=_canonical_json_bytes({"name": server.name, "version": server.version}),
    )
    members = tuple(_entry_content(entry) for entry in entries) + contract_entries
    if declaration is not None:
        members = with_readable_contract(members, declaration)
    archive = ConnectorPackArchiveBuilder.build(
        server_entry,
        members,
    )
    return CapturedConnectorPack(
        connector=connector,
        server_package_version=server.version,
        archive=archive,
        refused_prompts=tuple(
            item for kind in kinds for item in getattr(kind, "refused", ())
        ),
        unmapped_resources=_unmapped_resources(entries),
        schema_individuals=individuals,
        unprojected_schemas=unprojected,
        unread_resources=tuple(
            item for kind in kinds for item in getattr(kind, "unread", ())
        ),
        resource_uris=frozenset(
            entry.uri for entry in entries if entry.kind in {"skill", "resource"}
        )
        | frozenset(entry.uri for entry in contract_entries),
    )


async def build_connector_content_pack(
    content: ConnectorContent, declaration: ConnectorPackDeclaration | None = None
) -> CapturedConnectorPack:
    """Capture one declared provider into its own generated archive.

    The temporary in-process server exercises the same MCP listings and reads
    as a remotely served connector. One invocation has exactly one connector
    identity, so composing multiple providers cannot merge their pack heads.

    Raises:
        MalformedArtifactError: an entry is malformed, a document is too large or
            the seed cannot be built.
    """
    from fastmcp import FastMCP

    from scion_sdk.artifacts.prompts import PromptArtifactKind
    from scion_sdk.artifacts.resources import ResourceArtifactKind
    from scion_sdk.artifacts.skills import SkillArtifactKind
    from scion_sdk.mcp.agent_groups import agent_groups
    from scion_sdk.mcp.content import finish_seed, register_connector_content
    from scion_sdk.transports.mcp import McpTransport

    server: FastMCP[object] = FastMCP(
        content.connector, version=content.package_version
    )
    register_connector_content(server, content)
    groups = agent_groups(server)
    if groups and groups.paths:
        # Only a server knows its tools; nothing here can stand for a group.
        names = ", ".join(groups.paths)
        raise MalformedArtifactError(f"AGENT_PATTERN_IN_CONTENT: {names}")
    failure = finish_seed(server)
    if failure is not None:
        raise MalformedArtifactError(f"{content.connector}: {failure}")
    endpoint = TransportEndpoint(in_process=server)
    prompt_sources = {
        path.stem: path
        for path in sorted((content.package_root / "prompts").glob("*.json"))
        if not path.name.startswith("_")
    }
    kinds: tuple[ArtifactKind, ...] = (
        SkillArtifactKind(),
        PromptArtifactKind(prompt_sources),
        ResourceArtifactKind(),
    )
    async with McpTransport().session(endpoint) as session:
        pack = await build_content_pack(
            session, connector=content.connector, kinds=kinds, declaration=declaration
        )
    _check_body_sizes(pack)
    if pack.unprojected_schemas:
        # The engine would take the pack and answer no question over its ontology.
        raise MalformedArtifactError(
            f"PACK_SCHEMA_TOO_LARGE: {content.connector}: "
            + "; ".join(pack.unprojected_schemas)
            + "; move individuals to the seed catalog"
        )
    return pack
