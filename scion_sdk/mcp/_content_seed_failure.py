"""What a failed seed build says: one text for clients, one for the server log.

SCION-CONNECTOR-CONTROL-R999.11. An error's own text may hold a value from the
environment or a tool name the server hides, so a client reads only what is
listed here, and the log holds the full text only of errors that carry names
from the connector's declarations.
"""

from __future__ import annotations

import traceback
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple

from pydantic import ValidationError

from scion_sdk.httpsupport.redaction import redact_text
from scion_sdk.ingest.live_declaration import DeclarationError, UnknownToolError
from scion_sdk.ingest.record_classes import RecordClassConflict
from scion_sdk.manifest.prompt_source import ContentError
from scion_sdk.manifest.resource_descriptor import ResourceDeclarationError
from scion_sdk.manifest.seed_graph import SeedGraphError

__all__ = ["SeedFailure", "describe_seed_failure"]

_PREFIX = "seed not built: "


class SeedFailure(NamedTuple):
    """The two texts of one failed build."""

    client: str
    log: str


def describe_seed_failure(mcp: Any, error: Exception) -> SeedFailure:
    """The texts for ``error``."""
    client, log = _texts(mcp, error)
    return SeedFailure(_PREFIX + client, _PREFIX + log)


def _texts(mcp: Any, error: Exception) -> tuple[str, str]:
    if isinstance(error, ValidationError):
        text = _validation_text(error)
        return text, text
    if isinstance(error, UnknownToolError):
        if _shown(mcp, error.tool):
            return str(error), str(error)
        return "connector_sources declares an unknown tool", str(error)
    if isinstance(error, SeedGraphError):
        return error.code, redact_text(str(error))
    if isinstance(error, ResourceDeclarationError):
        # A bad field entry is quoted as it was written, whatever it holds.
        quoted = error.code == "FIELD_INVALID"
        return (
            f"{error.code}: a data resource is refused",
            error.code if quoted else redact_text(str(error)),
        )
    if isinstance(error, ContentError):
        return "a prompt is refused", redact_text(str(error))
    if isinstance(error, DeclarationError | RecordClassConflict):
        return "the declared sources are refused", redact_text(str(error))
    return "unexpected error", f"unexpected {type(error).__name__}{_place(error)}"


def _validation_text(error: ValidationError) -> str:
    """Model, field and error type; never the input, nor a key taken from it."""
    model = error.title if error.title.isidentifier() else "a value"
    found = []
    for item in error.errors(
        include_url=False, include_context=False, include_input=False
    ):
        field = item["loc"][0] if item["loc"] else ""
        named = (
            model == error.title
            and item["type"] != "extra_forbidden"
            and isinstance(field, str)
            and field.isidentifier()
        )
        found.append(f"{field} {item['type']}" if named else item["type"])
    return f"{model} is not valid ({', '.join(dict.fromkeys(found))})"


def _place(error: Exception) -> str:
    """Where the error was raised, without its text."""
    frames = traceback.extract_tb(error.__traceback__)
    if not frames:
        return ""
    last = frames[-1]
    return f" in {last.name} ({Path(last.filename).name}:{last.lineno})"


def _shown(mcp: Any, tool: str) -> bool:
    """Whether the server's visibility lists show a tool of this name."""
    from scion_sdk.mcp.tool_surface import registered_tools
    from scion_sdk.mcp.visibility import VisibilityTransform

    component = registered_tools(mcp).get(tool) or SimpleNamespace(name=tool, tags=())
    return all(
        transform.permits(component)
        for transform in mcp.transforms
        if isinstance(transform, VisibilityTransform)
    )
