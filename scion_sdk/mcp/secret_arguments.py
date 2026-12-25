"""Declared secret arguments are never shown again (SCION-CONNECTOR-CONTROL-R987).

A tool names its secret arguments by dotted path, also inside a free-form body
(``password``, ``body.auth.token``; a list applies the rest of the path to each
item). The values of one call are masked in its answer, its errors and its log
records, a preview included. The approval digest still covers the real value,
so an approval shows that a value is set, not which.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Final

__all__ = [
    "PLAIN_ARGUMENTS_META_KEY",
    "SECRET_ARGUMENTS_META_KEY",
    "mask_arguments",
    "mask_values",
    "masking",
    "plain_arguments_meta",
    "secret_arguments_meta",
    "secret_values",
]

SECRET_ARGUMENTS_META_KEY: Final = "scion/secretArguments"
PLAIN_ARGUMENTS_META_KEY: Final = "scion/plainArguments"
_MASK = "[REDACTED_SECRET]"
#: A shorter value is masked only where it is the whole text, else every answer
#: would be shredded.
_SHORTEST_INSIDE_TEXT = 4
_current: ContextVar[frozenset[str]] = ContextVar(
    "scion_secret_values", default=frozenset()
)


def _paths(paths: tuple[Any, ...], kind: str) -> list[str]:
    for path in paths:
        if not isinstance(path, str) or not all(path.split(".")):
            raise ValueError(f"name each {kind} argument by a non-empty dotted path")
    return list(paths)


def secret_arguments_meta(*paths: str) -> dict[str, Any]:
    """Tool metadata naming the arguments whose values are secrets.

    Without a path it says that a person looked and found none.
    """
    return {SECRET_ARGUMENTS_META_KEY: _paths(paths, "secret")}


def plain_arguments_meta(*paths: str, secret: Collection[str] = ()) -> dict[str, Any]:
    """Tool metadata naming the arguments that only sound like a secret.

    A host shows their values to the person who approves. A path that is also ``secret``,
    or lies in or around a secret one, is left out: the secret counts
    (SCION-CONNECTOR-CONTROL-R987.1).
    """
    plain = [
        path
        for path in _paths(paths, "plain")
        if not any(f"{path}.".startswith(f"{s}.") for s in secret)
        and not any(f"{s}.".startswith(f"{path}.") for s in secret)
    ]
    return {PLAIN_ARGUMENTS_META_KEY: plain}


def _leaves(value: Any) -> Iterator[str]:
    if isinstance(value, Mapping):
        for item in value.values():
            yield from _leaves(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _leaves(item)
    elif value is not None and not isinstance(value, bool):
        yield str(value)


def _at(value: Any, parts: list[str]) -> Iterator[str]:
    if not parts:
        yield from _leaves(value)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _at(item, parts)
    elif isinstance(value, Mapping) and parts[0] in value:
        yield from _at(value[parts[0]], parts[1:])


def _names_once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """One JSON object; refused when a name stands in it twice, as readers differ."""
    held = dict(pairs)
    if len(held) != len(pairs):
        raise ValueError("a name stands twice")
    return held


def _free_body(arguments: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The arguments given as one JSON text; ``None`` when nobody can read it."""
    body = arguments.get("params_json") or {}
    if isinstance(body, str):
        try:
            body = json.loads(body, object_pairs_hook=_names_once)
        except (RecursionError, ValueError):
            return None
    return body if isinstance(body, Mapping) else None


def secret_values(
    arguments: Mapping[str, Any] | None, paths: Collection[str]
) -> frozenset[str]:
    """The texts of the declared arguments of one call, as they could appear again."""
    given = arguments or {}
    found: set[str] = set()
    body = _free_body(given)
    for source in (given, body or {}):
        for path in paths:
            found.update(_at(source, path.split(".")))
    if body is None and paths:
        # A declared secret may stand anywhere in it, so the whole of it is one.
        found.update(_leaves(given["params_json"]))
    escaped = {
        json.dumps(value, ensure_ascii=ascii_only)[1:-1]
        for value in found
        for ascii_only in (True, False)
    }
    return frozenset(value for value in found | escaped if value)


def mask_arguments(
    arguments: Mapping[str, Any], paths: Collection[str], secrets: Collection[str]
) -> dict[str, Any]:
    """``arguments`` as they may be logged: masked where declared, not by value.

    Masking the named places only means a secret equal to another argument does
    not hide that argument. A free-form body is one text, so it is masked by value.
    """
    shown: dict[str, Any] = dict(arguments)
    for path in paths:
        shown = _masked_at(shown, path.split("."))
    if "params_json" in shown:
        shown["params_json"] = mask_values(shown["params_json"], secrets)
    return shown


def _masked_at(value: Any, parts: list[str]) -> Any:
    if not parts:
        return _MASK
    if isinstance(value, list | tuple):
        return [_masked_at(item, parts) for item in value]
    if isinstance(value, Mapping) and parts[0] in value:
        return {**value, parts[0]: _masked_at(value[parts[0]], parts[1:])}
    return value


def mask_values(value: Any, secrets: Collection[str]) -> Any:
    """``value`` with every secret text masked, in keys and values."""
    if not secrets:
        return value
    if isinstance(value, Mapping):
        return {
            mask_values(key, secrets): mask_values(item, secrets)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return [mask_values(item, secrets) for item in value]
    if isinstance(value, bool) or value is None:
        return value
    text = str(value)
    if text in secrets:
        return _MASK
    for secret in sorted(secrets, key=len, reverse=True):
        if len(secret) >= _SHORTEST_INSIDE_TEXT:
            text = text.replace(secret, _MASK)
    return value if text == str(value) else text


class _MaskRecords(logging.Filter):
    """The server logs a tool's exception before this SDK sees it; mask it there."""

    def filter(self, record: logging.LogRecord) -> bool:
        if secrets := _current.get():
            text = record.getMessage()
            if record.exc_info:
                text += "\n" + logging.Formatter().formatException(record.exc_info)
            record.msg, record.args = mask_values(text, secrets), None
            record.exc_info = record.exc_text = None
        return True


_FILTER = _MaskRecords()
_LOGGERS = ("fastmcp.server.server",)


@contextmanager
def masking(secrets: frozenset[str]) -> Iterator[None]:
    """Within the block, the server's own log records hold none of ``secrets``."""
    for name in _LOGGERS:
        logging.getLogger(name).addFilter(_FILTER)  # adding twice adds once
    token = _current.set(_current.get() | secrets)
    try:
        yield
    finally:
        _current.reset(token)
