"""Build the pack of a connector from what its server serves.

One place for both ways: the release builds the pack that a connector brings along, and
a host reads a running server that brings none. Both take the same kinds of entries, so
both give the same pack (SCION-CONNECTOR-CONTROL-R650.1.6).
"""

from __future__ import annotations

import dataclasses

from medulla.connector_pack import (
    ConnectorPackArchive,
    ConnectorPackArchiveBuilder,
    ConnectorPackEntryContent,
)
from medulla.generated.connector_pack import PackAnnotations, PackEntry, PackSection

from scion_sdk.artifacts.pack import build_content_pack
from scion_sdk.artifacts.prompts import PromptArtifactKind
from scion_sdk.artifacts.resources import ResourceArtifactKind
from scion_sdk.artifacts.skills import SkillArtifactKind
from scion_sdk.artifacts.tools import ToolArtifactKind
from scion_sdk.ports.errors import MalformedArtifactError
from scion_sdk.ports.session import McpSession
from scion_sdk.ports.sink import CapturedConnectorPack

__all__ = ["build_served_pack", "pack_named"]


async def build_served_pack(
    session: McpSession, *, connector: str
) -> CapturedConnectorPack:
    """The pack of the server behind ``session``: tools, skills, prompts, resources.

    Raises:
        MalformedArtifactError: an entry is malformed or the seed was not built.
    """
    kinds = (
        ToolArtifactKind(),
        SkillArtifactKind(),
        PromptArtifactKind(),
        ResourceArtifactKind(),
    )
    return await build_content_pack(session, connector=connector, kinds=kinds)


def pack_named(pack: CapturedConnectorPack, connector: str) -> CapturedConnectorPack:
    """``pack`` as a host captures it that serves this connector under ``connector``.

    Raises:
        MalformedArtifactError: the addresses of its data resources name the connector,
            so it is served under its own name only. A live read refuses it as well.
    """
    if connector == pack.connector:
        return pack
    if any(e.uri == f"contract://{pack.connector}" for e in pack.archive.entries):
        raise MalformedArtifactError(
            f"RESOURCE_URI_INVALID: {pack.connector} declares data resources and can "
            "not be served under another name"
        )
    server = dataclasses.replace(
        _content(pack.archive, pack.archive.server),
        uri=f"mcp-server://{connector}",
        name=connector,
    )
    entries = [_content(pack.archive, entry) for entry in pack.archive.entries]
    return dataclasses.replace(
        pack,
        connector=connector,
        archive=ConnectorPackArchiveBuilder.build(server, entries),
    )


def _section(
    archive: ConnectorPackArchive, section: PackSection | None
) -> bytes | None:
    if section is None:
        return None
    return archive.data[section.offset : section.offset + section.length]


def _content(
    archive: ConnectorPackArchive, entry: PackEntry
) -> ConnectorPackEntryContent:
    return ConnectorPackEntryContent(
        kind=entry.kind,
        uri=entry.uri,
        name=entry.name,
        media_type=entry.media_type,
        body=_section(archive, entry.body) or b"",
        input_schema=_section(archive, entry.input_schema),
        output_schema=_section(archive, entry.output_schema),
        annotations=entry.annotations or PackAnnotations(),
        references=tuple(entry.references),
    )
