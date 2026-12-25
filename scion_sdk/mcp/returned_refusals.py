"""The error mark of an answer that says it was refused or has failed.

A tool may return its refusal in place of raising it. Its caller then reads success
unless it knows the form of that one tool. :func:`marked` gives such an answer the error
mark and a reason in its meta (SCION-CONNECTOR-CONTROL-R967.1). Only the forms of this
package count: ``refused`` or ``failed`` as ``true`` with a ``code`` or a ``reason``, and an
``outcome`` with a ``reason``, as an object or as its JSON text. An object with any field
beside those of a refusal is a record of the other system and stays as it is. A record that
has only such fields cannot be told from a refusal by its form; it gets the mark.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping
from typing import Any, Final

__all__ = ["REFUSED", "marked"]

#: The reason of a refusal that states no usable code of its own.
REFUSED: Final = "refused"
#: The reason of a failure of the other system that states no usable code of its own.
_UPSTREAM_FAILED: Final = "failed"
_CODE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
#: Everything that a refusal of this package says.
_FIELDS = frozenset(
    {
        "action",
        "cancelled",
        "code",
        "detail",
        "details",
        "error",
        "failed",
        "hint",
        "message",
        "operation",
        "outcome",
        "reason",
        "refused",
        "retryable",
        "tool",
    }
)


def _said(content: Any) -> tuple[str, Any] | None:
    """``refused`` or ``failed`` with the stated code, or ``None`` for an answer."""
    if not isinstance(content, Mapping):
        return None
    if set(content) == {"result"}:
        # The wrapper of a return type that is no object of its own.
        return _said(_read(content["result"]))
    if not set(content) <= _FIELDS:
        return None
    code = content.get("code")
    outcome, reason = content.get("outcome"), content.get("reason")
    if content.get("refused") is True:
        return REFUSED, code or reason
    if content.get("failed") is True and (code or reason):
        return _UPSTREAM_FAILED, code or reason
    if outcome in (REFUSED, _UPSTREAM_FAILED) and isinstance(reason, str) and reason:
        return str(outcome), reason
    return None


def _read(value: Any) -> Any:
    """The object that a JSON text writes, else ``value`` itself."""
    if isinstance(value, str) and value.lstrip().startswith("{"):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _content(result: Any) -> Any:
    """The object of an answer: the structured one, or its only text."""
    found = getattr(result, "structured_content", None)
    blocks = list(getattr(result, "content", None) or ())
    if found is None and len(blocks) == 1:
        return _read(getattr(blocks[0], "text", None))
    return found


def marked(result: Any, reserved: Collection[str]) -> Any:
    """``result`` with the error mark when it says that it was refused or has failed.

    A code of ``reserved`` is a promise of the gate, for example that nothing happened and
    that the call may be sent again. A tool cannot give that promise, so its answer gets
    the plain reason.
    """
    said = _said(_content(result))
    if said is None or getattr(result, "is_error", False):
        return result
    kind, code = said
    usable = isinstance(code, str) and _CODE.fullmatch(code) and code not in reserved
    meta = {**(result.meta or {}), "reason": code if usable else kind}
    return result.model_copy(update={"is_error": True, "meta": meta})
