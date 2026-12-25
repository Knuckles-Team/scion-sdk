"""The ``tool`` artifact kind: tools from ``tools/list``."""

from __future__ import annotations

from typing import Any

from medulla.generated.connector_pack import PackAnnotations, ToolSideEffects

from scion_sdk.artifacts.annotations import _annotations_from_mcp
from scion_sdk.artifacts.common import (
    canonical_json,
    json_object,
    require_kind,
    server_uri,
)
from scion_sdk.artifacts.tool_facts import (
    _facts,
    _tool_body,
)
from scion_sdk.artifacts.tool_labels import stated_effect, tool_labels
from scion_sdk.contracts import CapturedArtifact, ServerIdentity
from scion_sdk.manifest.fingerprints import tool_fingerprint
from scion_sdk.manifest.tool_schema import read_field
from scion_sdk.ports.errors import MalformedArtifactError
from scion_sdk.ports.session import McpSession

__all__ = ["ToolArtifactKind"]


def _with_contract_facts(
    annotations: PackAnnotations, tokens: int, effect: str | None
) -> PackAnnotations:
    """Fill ``side_effects`` and ``schema_tokens`` unless the connector declared them.

    A tool whose effect nobody stated gets no side effect: absent means unknown.
    """
    update: dict[str, Any] = {}
    if annotations.side_effects is None and effect is not None:
        writes = effect != "read"
        update["side_effects"] = ToolSideEffects("external_write" if writes else "none")
    if annotations.schema_tokens is None:
        update["schema_tokens"] = tokens
    return annotations.model_copy(update=update) if update else annotations


def _tool_entry(tool: Any, server: ServerIdentity) -> CapturedArtifact:
    body = _tool_body(tool)
    facts = _facts(tool, body)
    if facts.readable_form is not None:
        body["readable_form"] = {
            "template_id": facts.readable_form.template_id,
            "max_chars": facts.readable_form.max_chars,
            "question_set_ref": facts.readable_form.question_set_ref,
        }
    meta = read_field(tool, "_meta", "meta", attr_names=("meta", "_meta")) or {}
    effect = stated_effect(tool)
    if effect is not None:
        body["effect"] = effect
    else:
        body["effect_unresolved"] = True
    body["labels"] = sorted(tool_labels(tool))
    # Absent means unknown, so an empty list is kept.
    if isinstance(meta.get("scion/consequences"), list):
        body["consequences"] = meta["scion/consequences"]
    if isinstance(meta.get("scion/secretArguments"), list):
        body["secret_arguments"] = meta["scion/secretArguments"]
    if isinstance(meta.get("scion/plainArguments"), list):
        body["plain_arguments"] = meta["scion/plainArguments"]
    if isinstance(meta.get("scion/readOperation"), str):
        body["read_operation"] = meta["scion/readOperation"]
    if meta.get("scion/output") == "vendor":
        body["output"] = "vendor"
    if meta.get("scion/effect_by_call") is True:
        body["effect_by_call"] = True
    name = body["name"]
    return CapturedArtifact(
        kind=ToolArtifactKind.kind,
        uri=server_uri("tool", server, name),
        name=name,
        media_type="application/json",
        body=canonical_json(body),
        server=server,
        annotations=_with_contract_facts(
            _annotations_from_mcp(
                tool,
                tool_annotations=getattr(tool, "annotations", None),
                sdk_contract_pin=tool_fingerprint(tool),
            ),
            facts.schema_tokens,
            effect,
        ),
    )


class ToolArtifactKind:
    """Tools with canonical input and output schemas."""

    kind = "tool"

    async def list_entries(
        self, session: McpSession, server: ServerIdentity
    ) -> tuple[CapturedArtifact, ...]:
        """One entry per listed tool."""
        return tuple(_tool_entry(tool, server) for tool in await session.list_tools())

    def validate(self, entry: CapturedArtifact) -> None:
        """The body names this tool and carries an object input schema."""
        require_kind(entry, self.kind)
        document = json_object(entry)
        schema = document.get("input_schema")
        if document.get("name") != entry.name:
            raise MalformedArtifactError(f"{entry.uri} body names a different tool")
        if not isinstance(schema, dict) or schema.get("type") != "object":
            raise MalformedArtifactError(f"{entry.uri} input schema is not an object")
