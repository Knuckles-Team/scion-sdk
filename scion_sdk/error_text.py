"""What an exception says to a client and to the log: the one place that decides.

SCION-CONNECTOR-CONTROL-R999.12. The text of an exception may hold a value from
the environment or a name the server hides. A client reads the text only of an
error that was written for it; for any other it reads a closed code. The log
holds the text of errors that carry names from the connector's declarations,
and the type and place of every other one.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path
from typing import NamedTuple

from pydantic import ValidationError

from scion_sdk.exceptions import RefusalError, WrittenForClient
from scion_sdk.http.errors import HttpProblemError
from scion_sdk.httpsupport.redaction import redact_text
from scion_sdk.ingest.live_declaration import DeclarationError, UnknownToolError
from scion_sdk.ingest.record_classes import RecordClassConflict
from scion_sdk.links.pack_vocabulary import LinkVocabularyConflict
from scion_sdk.manifest.prompt_source import ContentError
from scion_sdk.manifest.resource_descriptor import ResourceDeclarationError
from scion_sdk.manifest.seed_graph import SeedGraphError

__all__ = ["ErrorText", "client_text", "error_text", "is_written_for_client"]


class ErrorText(NamedTuple):
    """The two texts of one exception."""

    client: str
    log: str


def client_text(error: BaseException) -> str:
    """What a client may read of ``error``."""
    return error_text(error).client


def error_text(error: BaseException) -> ErrorText:
    """What a client and the log may read of ``error``."""
    if is_written_for_client(error):
        text = redact_text(str(error))
        return ErrorText(text, text)
    if _is_framework(error, "FastMCPError") and error.__cause__ is not None:
        # The framework puts the text of an unexpected error into its own.
        return error_text(error.__cause__)
    if isinstance(error, ValidationError):
        text = _validation_text(error)
        return ErrorText(text, text)
    if isinstance(error, SeedGraphError):
        return ErrorText(error.code, redact_text(str(error)))
    if isinstance(error, ResourceDeclarationError):
        # A bad field entry is quoted as it was written, whatever it holds.
        quoted = error.code == "FIELD_INVALID"
        return ErrorText(error.code, error.code if quoted else redact_text(str(error)))
    if isinstance(error, HttpProblemError):
        # The title is the upstream's own text.
        return ErrorText(
            error.reason, f"{error.reason}: {type(error).__name__}{_place(error)}"
        )
    for kind, code in _CODES.items():
        if isinstance(error, kind):
            return ErrorText(code, f"{code}: {redact_text(str(error))}")
    return ErrorText(
        "UNEXPECTED_ERROR", f"UNEXPECTED_ERROR: {type(error).__name__}{_place(error)}"
    )


#: Errors that carry names from the declarations, and the code a client reads.
_CODES: dict[type[Exception], str] = {
    UnknownToolError: "SOURCE_TOOL_UNKNOWN",
    ContentError: "PROMPT_INVALID",
    DeclarationError: "SOURCES_INVALID",
    RecordClassConflict: "RECORD_CLASS_CONFLICT",
    LinkVocabularyConflict: "LINK_VOCABULARY_CONFLICT",
}


def is_written_for_client(error: BaseException) -> bool:
    """Whether the message was written for a client: a refusal raised on purpose."""
    if _is_framework(error, "FastMCPError"):
        cause = str(error.__cause__ or "")
        return not cause or cause not in str(error)
    if isinstance(error, RefusalError | WrittenForClient) or _is_framework(
        error, "MCPError", "NotFoundError", "DisabledError"
    ):
        return True
    # With a number it is the system's own denial, which names a path.
    return isinstance(error, PermissionError) and error.errno is None


def _is_framework(error: BaseException, *names: str) -> bool:
    """Whether ``error`` is one of these errors of the served MCP framework.

    The framework is an extra: an error can be its own only once it is loaded.
    """
    modules = (
        sys.modules.get("fastmcp.exceptions"),
        sys.modules.get("mcp.shared.exceptions"),
    )
    kinds = tuple(
        kind
        for module in modules
        for name in names
        if isinstance(kind := getattr(module, name, None), type)
    )
    return isinstance(error, kinds)


def _validation_text(error: ValidationError) -> str:
    """Model, field and error type; never the input, nor a key taken from it."""
    named_model = error.title.isidentifier()
    found = []
    for item in error.errors(
        include_url=False, include_context=False, include_input=False
    ):
        field = item["loc"][0] if item["loc"] else ""
        named = (
            named_model
            and item["type"] != "extra_forbidden"
            and isinstance(field, str)
            and field.isidentifier()
        )
        found.append(f"{field} {item['type']}" if named else item["type"])
    model = error.title if named_model else "a value"
    return f"{model} is not valid ({', '.join(dict.fromkeys(found))})"


def _place(error: BaseException) -> str:
    """Where the error was raised, without its text."""
    frames = traceback.extract_tb(error.__traceback__)
    if not frames:
        return ""
    last = frames[-1]
    return f" in {last.name} ({Path(last.filename).name}:{last.lineno})"
