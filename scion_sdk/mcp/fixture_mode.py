"""Explicit fixture serving mode for any connector (SCION-CONNECTOR-CONTROL-R931).

A connector started with ``--fixture-mode`` (or ``SCION_FIXTURE_MODE=true``) lists
its full declared surface but answers each tool call from a recorded fixture in
its package ``fixtures/`` directory. The call never reaches the tool body, so no
backend client is used, no network connection is opened and no credential is
read. A call with no recorded fixture is refused with ``fixture_not_found``; no
response is invented. The mode is never implied by a missing credential, a
failed backend call or a test environment.

A fixture file is JSON: a list of ``{"tool", "arguments", "result"}`` entries.
``result`` carries ``text`` and/or ``structured``. Entries are keyed by tool name
and the digest of the canonical JSON of the arguments. ``effect`` may say what the
recorded tool does: ``read``, ``write`` or ``destructive``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.tools import ToolResult
from mcp.types import TextContent

__all__ = [
    "EVENTS_FILE",
    "EVENTS_TOOL",
    "FIXTURE_DIRECTORY",
    "FixtureEventsInvalid",
    "FixtureMiddleware",
    "FixtureNotFound",
    "FixtureStore",
    "argument_digest",
]

FIXTURE_DIRECTORY = "fixtures"
EVENTS_FILE = "events.json"
EVENTS_TOOL = "fixture_events"
_REFUSAL_CODE = -32000
_EFFECTS = ("read", "write", "destructive")


class FixtureNotFound(Exception):
    """No recorded fixture matches the call; the typed refusal ``fixture_not_found``."""

    code = _REFUSAL_CODE
    reason = "fixture_not_found"


class FixtureEventsInvalid(ValueError):
    """``events.json`` breaks the scenario step format (SCION-CONNECTOR-CONTROL-R931.1).

    The message is ``fixture_events_invalid: <json path of the first fault>``.
    """

    reason = "fixture_events_invalid"

    def __init__(self, path: str) -> None:
        self.path = path
        super().__init__(f"{self.reason}: {path}")


_SECRET_KEY = re.compile(r"secret|token|passw|credential|api[_-]?key", re.IGNORECASE)
_HOST = re.compile(r"[a-z][a-z0-9+.-]*://(?:[^/@\s]*@)?([^/:?#\s]+)", re.IGNORECASE)


def _public_safe(value: Any, path: str) -> None:
    """Refuse a credential-named field or a host outside ``example.test``."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            if _SECRET_KEY.search(str(key)):
                raise FixtureEventsInvalid(f"{path}.{key}")
            _public_safe(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _public_safe(item, f"{path}[{index}]")
    elif isinstance(value, str):
        for host in _HOST.findall(value):
            if host != "example.test" and not host.endswith(".example.test"):
                raise FixtureEventsInvalid(path)


def load_events(path: Path) -> list[dict[str, Any]]:
    """Read and validate ``events.json``; the first fault names its JSON path."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FixtureEventsInvalid("$") from exc
    if not isinstance(document, dict) or document.get("version") != 1:
        raise FixtureEventsInvalid("$.version")
    events = document.get("events")
    if not isinstance(events, list):
        raise FixtureEventsInvalid("$.events")
    served: list[dict[str, Any]] = []
    previous = 0.0
    for ordinal, item in enumerate(events):
        base = f"$.events[{ordinal}]"
        if not isinstance(item, dict):
            raise FixtureEventsInvalid(base)
        at_s = item.get("at_s")
        if (
            isinstance(at_s, bool)
            or not isinstance(at_s, int | float)
            or at_s < previous
        ):
            raise FixtureEventsInvalid(f"{base}.at_s")
        if not isinstance(item.get("stream"), str) or not item["stream"]:
            raise FixtureEventsInvalid(f"{base}.stream")
        if not isinstance(item.get("entry"), dict):
            raise FixtureEventsInvalid(f"{base}.entry")
        _public_safe(item["entry"], f"{base}.entry")
        previous = float(at_s)
        served.append(
            {
                "ordinal": ordinal,
                "at_s": at_s,
                "stream": item["stream"],
                "entry": item["entry"],
            }
        )
    return served


def argument_digest(arguments: Mapping[str, Any] | None) -> str:
    """The sha256 of the canonical JSON of the arguments (sorted keys, no spaces)."""
    canonical = json.dumps(
        dict(arguments or {}), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class FixtureStore:
    """Recorded answers keyed by tool name and canonical argument digest."""

    def __init__(
        self,
        answers: Mapping[tuple[str, str], Mapping[str, Any]],
        events: list[dict[str, Any]] | None = None,
        effects: Mapping[str, str] | None = None,
    ) -> None:
        #: What the recording states of a tool; a tool without a statement is missing.
        self.effects: dict[str, str] = dict(effects or {})
        self._answers = dict(answers)
        self.events: list[dict[str, Any]] = list(events or [])

    @classmethod
    def load(cls, directory: Path) -> FixtureStore:
        """Read every ``*.json`` fixture file; a malformed file refuses to load."""
        answers: dict[tuple[str, str], Mapping[str, Any]] = {}
        effects: dict[str, str] = {}
        for path in sorted(directory.glob("*.json")):
            if path.name == EVENTS_FILE:
                continue
            entries = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(entries, list):
                raise ValueError(f"{path.name}: a fixture file is a list of entries")
            for entry in entries:
                tool, result = entry.get("tool"), entry.get("result")
                if not isinstance(tool, str) or not isinstance(result, dict):
                    raise ValueError(f"{path.name}: an entry needs a tool and a result")
                answers[(tool, argument_digest(entry.get("arguments")))] = result
                effect = entry.get("effect")
                if effect is None:
                    continue
                if effect not in _EFFECTS or effects.setdefault(tool, effect) != effect:
                    raise ValueError(f"{path.name}: {tool} needs one effect")
        events_path = directory / EVENTS_FILE
        events = load_events(events_path) if events_path.is_file() else []
        return cls(answers, events, effects)

    def __len__(self) -> int:
        return len(self._answers)

    def recorded(self) -> list[tuple[str, str]]:
        """The ``(tool, argument digest)`` pairs that have a recorded answer."""
        return list(self._answers)

    def answer(self, tool: str, arguments: Mapping[str, Any] | None) -> ToolResult:
        """The recorded result, flagged as a fixture, or ``FixtureNotFound``."""
        recorded = self._answers.get((tool, argument_digest(arguments)))
        if recorded is None:
            raise FixtureNotFound(
                f"no recorded fixture for {tool} with these arguments"
            )
        text = recorded.get("text")
        structured = recorded.get("structured")
        if text is None and structured is not None:
            text = json.dumps(structured, sort_keys=True)
        return ToolResult(
            content=[TextContent(type="text", text=str(text or ""))],
            structured_content=structured,
            meta={"fixture_mode": True},
        )


class FixtureMiddleware(Middleware):
    """Answer tool calls from the store; the tool body and its backend never run."""

    def __init__(self, store: FixtureStore) -> None:
        self._store = store

    async def on_call_tool(
        self, context: MiddlewareContext[Any], call_next: Any
    ) -> ToolResult:
        message = context.message
        if message.name == EVENTS_TOOL and self._store.events:
            return await call_next(context)  # type: ignore[no-any-return]
        return self._store.answer(message.name, message.arguments)
