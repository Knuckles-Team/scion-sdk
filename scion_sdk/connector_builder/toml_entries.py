"""Take entries out of one array of a TOML file and keep every other byte.

The standard library reads TOML and does not write it. So the places come from a
small scanner that tells strings from comments, and the parser of the standard
library judges the result: anything but the wanted change is an error.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable
from typing import Any

__all__ = ["with_strings", "without_entries"]

#: A string, a comment or any other character, whichever begins first.
_TOKEN = re.compile(
    r'"""(?:\\.|[^\\])*?"""|\'\'\'.*?\'\'\'|"(?:\\.|[^"\\\n])*"|\'[^\'\n]*\'|#[^\n]*|.',
    re.DOTALL,
)
_HEADER = re.compile(r"[ \t]*\[([^\[\]\n]+)\][ \t]*(?:#[^\n]*)?\n?")


def without_entries(
    text: str, table: str, key: str, unwanted: Callable[[str], bool]
) -> str:
    """``text`` without the unwanted strings of the array ``table.key``.

    An array with nothing left goes with its key, and so does a table with nothing
    left. An array with a comment stays, and so does each comment.

    Raises:
        ValueError: the change cannot be made to this text alone; edit it by hand.
    """
    before = tomllib.loads(text)
    holder: Any = before
    for part in table.split("."):
        holder = holder.get(part, {}) if isinstance(holder, dict) else {}
    entries = holder.get(key) if isinstance(holder, dict) else None
    if not isinstance(entries, list):
        return text
    kept = [e for e in entries if not (isinstance(e, str) and unwanted(e))]
    if len(kept) == len(entries):
        return text
    by_hand = ValueError(f"{table}.{key} is written in a form to edit by hand")
    place = _array(text, table, key)
    if place is None:
        raise by_hand
    first, start, end = place
    inner, holds_more = _without(text[start:end], unwanted)
    if holds_more:
        new = text[:start] + inner + text[end:]
    else:
        line_end = text.find("\n", end)
        new = text[:first] + (text[line_end + 1 :] if line_end >= 0 else "")
        empty = re.compile(rf"^\[{re.escape(table)}\]\n\s*(?=\[|\Z)", re.MULTILINE)
        new = empty.sub("", new)
    holder[key] = kept
    try:
        after = tomllib.loads(new)
    except tomllib.TOMLDecodeError as broken:
        raise by_hand from broken
    if _filled(after) != _filled(before):
        raise by_hand
    return new


def with_strings(text: str, change: Callable[[str], str]) -> str:
    """``text`` with each string value replaced by ``change`` of it.

    Raises:
        ValueError: a string cannot be changed in this text alone; edit it by hand.
    """
    out = []
    for token in _TOKEN.finditer(text):
        found = token[0]
        if (
            found[0] in "\"'"
            and not found.startswith(('"""', "'''"))
            and len(found) > 1
        ):
            old = tomllib.loads(f"e = {found}")["e"]
            if change(old) != old:
                found = json.dumps(change(old), ensure_ascii=False)
        out.append(found)
    new = "".join(out)
    if tomllib.loads(new) != _changed(tomllib.loads(text), change):
        raise ValueError("a string is written in a form to edit by hand")
    return new


def _changed(value: Any, change: Callable[[str], str]) -> Any:
    if isinstance(value, dict):
        return {name: _changed(each, change) for name, each in value.items()}
    if isinstance(value, list):
        return [_changed(each, change) for each in value]
    return change(value) if isinstance(value, str) else value


def _array(text: str, table: str, key: str) -> tuple[int, int, int] | None:
    """The start of the key's line, and the first and last byte of its array."""
    opening = re.compile(rf"[ \t]*{re.escape(key)}[ \t]*=[ \t]*(?=\[)")
    inside, at_line_start, position = False, True, 0
    while position < len(text):
        if at_line_start and (header := _HEADER.match(text, position)):
            inside = header[1].strip() == table
            position = header.end()
            continue
        if at_line_start and inside and (found := opening.match(text, position)):
            end = _closing(text, found.end())
            return None if end is None else (position, found.end(), end)
        token = _TOKEN.match(text, position)
        if token is None:
            return None
        at_line_start, position = token[0] == "\n", token.end()
    return None


def _closing(text: str, start: int) -> int | None:
    depth = 0
    for token in _TOKEN.finditer(text, start):
        depth += {"[": 1, "]": -1}.get(token[0], 0)
        if depth == 0:
            return token.end()
    return None


def _without(array: str, unwanted: Callable[[str], bool]) -> tuple[str, bool]:
    """The array without these strings, and whether it still holds anything."""
    out, holds_more, position = "", False, 0
    while position < len(array):
        token = _TOKEN.match(array, position)
        if token is None:
            break
        found, position = token[0], token.end()
        if found[0] in "\"'":
            if unwanted(tomllib.loads(f"e = {found}")["e"]):
                after = re.compile(r"\s*,[ \t]*").match(array, position)
                position = after.end() if after else position
                alone = not out.rpartition("\n")[2].strip()
                if alone and array[position : position + 1] == "\n":
                    out = out.rpartition("\n")[0]
                continue
            holds_more = True
        holds_more = holds_more or found[0] in "#{"
        out += found
    return out, holds_more


def _filled(document: Any) -> Any:
    """``document`` without empty tables and arrays, which may go or stay."""
    if not isinstance(document, dict):
        return document
    held = {name: _filled(value) for name, value in document.items()}
    return {name: value for name, value in held.items() if value not in ({}, [])}
