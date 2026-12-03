"""Metadata declarations for connector read tools."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from scion_sdk.manifest.sources import IngestSourceSpec

#: The tool ``meta`` key holding a tool's source declarations.
META_KEY = "connector_sources"
#: The generated module a package may ship to declare sources by tool name.
SOURCES_MODULE = "connector_sources"


#: The ``ontology_class`` of a source that may declare an incident mapping.
INCIDENT_CLASS = "Incident"


class IncidentMapping(BaseModel):
    """How a source's urgency and state values map onto incident severity and resolution.

    SCION-CONNECTOR-CONTROL-R075.8.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    severity_map: dict[str, Literal["low", "medium", "high"]] = Field(min_length=1)
    resolved_states: list[str]


def source_meta(
    *,
    source_id: str,
    record_type: str,
    id_field: str,
    ontology_class: str | None = None,
    fields: Mapping[str, str] | None = None,
    tool: str | None = None,
    incident: Mapping[str, Any] | None = None,
    **options: Any,
) -> dict[str, Any]:
    """The ``meta=`` argument that declares a read tool as an ingestible source.

    ``options`` are the other :class:`IngestSourceSpec` fields (records path,
    title/text/cursor fields, paging) and ``preset`` (extra runner extraction
    fields). ``ontology_class`` and ``fields`` map the record type onto the
    connector ontology. Pass ``mcp.tool(..., meta=source_meta(...))``; combine
    several with :func:`merge_meta`-style dict update on ``META_KEY`` lists.
    ``tool`` names the read tool when the declaration lives in a module that
    does not decorate the tool (``<package>.connector_sources.SOURCES``).
    ``incident`` (``{"severity_map": ..., "resolved_states": [...]}``) is served
    as the ``incident`` entry of the source's ``preset``; only a source whose
    ``ontology_class`` is ``Incident`` may pass it (SCION-CONNECTOR-CONTROL-R075.8).

    Raises:
        ValueError: ``incident`` is malformed or the class is not ``Incident``.
    """
    if incident is not None and ontology_class != INCIDENT_CLASS:
        raise ValueError(
            f"incident mapping requires ontology_class {INCIDENT_CLASS!r}, "
            f"got {ontology_class!r}"
        )
    incident_entry = (
        IncidentMapping.model_validate(incident).model_dump(mode="json")
        if incident is not None
        else None
    )
    entry: dict[str, Any] = {
        "source_id": source_id,
        "record_type": record_type,
        "id_field": id_field,
        **options,
    }
    if ontology_class is not None or fields:
        entry["mapping"] = {
            "ontology_class": ontology_class,
            "fields": dict(fields or {}),
        }
    IngestSourceSpec.model_validate(
        {**{k: v for k, v in entry.items() if k != "mapping"}, "tools": ("x",)}
    )
    entry["preset"] = dict(entry.get("preset") or {})
    if incident_entry is not None:
        entry["preset"]["incident"] = incident_entry
    if tool is not None:
        entry["tool"] = tool
    return {META_KEY: [entry]}


def _cursor_delta_preset() -> dict[str, Any]:
    """Describe the shared checkpointed cursor stream contract."""
    return {
        "params_style": "args",
        "params": {"mode": "delta"},
        "pagination": "cursor",
        "cursor_param": "cursor",
        "cursor_path": "next",
        "updated_since_param": "state",
        "checkpoint_path": "checkpoint",
    }


def _entries(tool: Any) -> list[dict[str, Any]]:
    meta = getattr(tool, "meta", None) or {}
    value = meta.get(META_KEY) if isinstance(meta, dict) else None
    return [e for e in value or () if isinstance(e, dict)]
