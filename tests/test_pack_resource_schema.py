"""SCION-CONNECTOR-CONTROL-R075.7: the declaration entry carries its content schema."""

from __future__ import annotations

import json

import pytest
from fixture_server import PROMPT_SOURCES
from medulla.generated.connector_pack import PackEntryKind

from scion_sdk.artifacts.pack import build_content_pack
from scion_sdk.artifacts.prompts import PromptArtifactKind
from scion_sdk.artifacts.resources import ResourceArtifactKind
from scion_sdk.artifacts.skills import SkillArtifactKind
from scion_sdk.artifacts.tools import ToolArtifactKind
from scion_sdk.manifest.sources import IngestSourceDeclaration
from scion_sdk.testing.results import SessionFactory

KINDS = (
    ToolArtifactKind(),
    SkillArtifactKind(),
    PromptArtifactKind(PROMPT_SOURCES),
    ResourceArtifactKind(),
)


def _section(data: bytes, ref: object) -> bytes:
    return data[ref.offset : ref.offset + ref.length]  # type: ignore[attr-defined]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R075.7")
async def test_pack_satisfies_engine_resource_schema_rule(
    sessions: SessionFactory,
) -> None:
    """Mirror of EG ``validate_mcp_schemas``: a resource needs a content schema."""
    async with sessions() as session:
        pack = await build_content_pack(session, connector="demo-agent", kinds=KINDS)
    resources = [e for e in pack.archive.entries if e.kind is PackEntryKind.RESOURCE]
    assert [e.uri for e in resources] == ["connector://resources"]
    seeds = [e for e in pack.archive.entries if e.kind is PackEntryKind.SEED_PART]
    assert [e.uri for e in seeds] == ["seed://identity"]
    for entry in pack.archive.entries:
        if entry.kind is PackEntryKind.RESOURCE:
            assert entry.output_schema is not None, (
                "resource content schema is required"
            )
        if entry.kind is PackEntryKind.RESOURCE_TEMPLATE:
            assert entry.input_schema is not None
            assert entry.output_schema is not None
    declaration = resources[0]
    schema = json.loads(_section(pack.archive.data, declaration.output_schema))
    assert schema == IngestSourceDeclaration.model_json_schema()
    body = json.loads(_section(pack.archive.data, declaration.body))
    IngestSourceDeclaration.model_validate(body)
    assert set(schema["required"]) <= set(body)
