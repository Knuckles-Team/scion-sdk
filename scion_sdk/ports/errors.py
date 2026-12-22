"""Errors raised through the extension ports."""

from __future__ import annotations

__all__ = [
    "MalformedArtifactError",
    "MalformedSourceDataError",
    "McpTransportError",
    "SchemaTooLargeError",
    "SourceContractError",
]


class SourceContractError(RuntimeError):
    """The live source does not satisfy its pinned contract, or was not verified."""


class MalformedSourceDataError(ValueError):
    """A source returned data that does not match the declared record shape."""


class MalformedArtifactError(ValueError):
    """An MCP-served content entry is malformed for its kind."""


class SchemaTooLargeError(MalformedArtifactError):
    """The composed schema members of a connector pack exceed the engine bound (SCION-CONNECTOR-CONTROL-R999.4)."""

    code = "ATTACH_PACK_SCHEMA_TOO_LARGE"


class McpTransportError(RuntimeError):
    """An MCP operation failed; the message names the operation, not the payload."""
