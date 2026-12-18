"""Errors raised through the extension ports."""

from __future__ import annotations

__all__ = [
    "MalformedArtifactError",
    "MalformedSourceDataError",
    "McpTransportError",
    "SchemaInstanceDataError",
    "SchemaTooLargeError",
    "SourceContractError",
]


class SourceContractError(RuntimeError):
    """The live source does not satisfy its pinned contract, or was not verified."""


class MalformedSourceDataError(ValueError):
    """A source returned data that does not match the declared record shape."""


class MalformedArtifactError(ValueError):
    """An MCP-served content entry is malformed for its kind."""


class SchemaInstanceDataError(MalformedArtifactError):
    """A schema member of a connector pack holds an individual (SCION-CONNECTOR-CONTROL-R936.4).

    Instance data ships as the ``catalog`` seed part; ``code`` is the engine's
    refusal code, so a connector reads the same word at build time.
    """

    code = "ATTACH_PACK_SCHEMA_INSTANCE_DATA"


class SchemaTooLargeError(MalformedArtifactError):
    """The composed schema members of a connector pack exceed the engine bound (SCION-CONNECTOR-CONTROL-R936.4)."""

    code = "ATTACH_PACK_SCHEMA_TOO_LARGE"


class McpTransportError(RuntimeError):
    """An MCP operation failed; the message names the operation, not the payload."""
