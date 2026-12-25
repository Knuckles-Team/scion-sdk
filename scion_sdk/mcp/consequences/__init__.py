"""What an operation of a system can lead to, once for every connector.

SCION-CONNECTOR-CONTROL-R974.2. One data file holds the operations of one system. Its key
is the HTTP method and the path; its value is the full list of consequences, one sentence
of evidence and the place in a connector or an API description that it comes from.

An empty list says that none of the closed set applies. It never says that the operation
reads, and never that nobody has to be asked: the effect is stated apart. An operation
without a row is unknown, and the host asks. A connector adds to a row and never takes away.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator, Mapping
from functools import cache
from importlib import resources
from typing import Any

from scion_sdk.mcp.declared_effects import CONSEQUENCE_VALUES, _declared_table

__all__ = ["consequence_table", "operation_address", "row_changes", "stated_row"]

#: System, then ``VERB /path``, then the consequences.
Table = dict[str, dict[str, list[str]]]
_ADDRESS = re.compile(r"[A-Z]+ /\S*")
_LINE = re.compile(r"^\s*([A-Z]{3,7})\s+(/\S*)\s*$", re.M)
_PATH = re.compile(r"^\s*Path:\s*(/\S*)\s*$", re.M)
_METHOD = re.compile(r"^\s*Method:\s*([A-Z]{3,7})\s*$", re.M)


def _one_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    held = dict(pairs)
    if len(held) != len(pairs):
        raise ValueError("CONSEQUENCE_TABLE_INVALID: a key stands twice")
    return held


def _address(verb: str, path: str) -> str:
    """``VERB /path`` where every parameter of the path is ``{}``."""
    return f"{verb.upper()} {re.sub(r'{[^}]*}', '{}', path)}"


def _rows(name: str, text: str) -> tuple[str, dict[str, list[str]]]:
    """The system and the rows of one file.

    Raises:
        ValueError: ``CONSEQUENCE_TABLE_INVALID`` with the file and the row.
    """
    document = json.loads(text, object_pairs_hook=_one_object)
    rows: dict[str, list[str]] = {}
    for key, row in document["operations"].items():
        values = row["consequences"]
        known = isinstance(values, list) and set(values) <= CONSEQUENCE_VALUES
        verb, _, path = key.partition(" ")
        proven = row.get("evidence") and row.get("source")
        if not known or not proven or not _ADDRESS.fullmatch(key):
            raise ValueError(f"CONSEQUENCE_TABLE_INVALID: {name}: {key}")
        if _address(verb, path) in rows:
            raise ValueError(f"CONSEQUENCE_TABLE_INVALID: {name}: {key} stands twice")
        rows[_address(verb, path)] = sorted(set(values))
    return str(document["system"]), rows


def _files() -> Iterator[tuple[str, str]]:
    for file in sorted(resources.files(__name__).iterdir(), key=lambda f: f.name):
        if file.name.endswith(".json"):
            yield file.name, file.read_text(encoding="utf-8")


def read_table(files: Iterator[tuple[str, str]]) -> Table:
    """The rows of each system; two files of one system are refused."""
    table: Table = {}
    for name, text in files:
        system, rows = _rows(name, text)
        if system in table:
            raise ValueError(f"CONSEQUENCE_TABLE_INVALID: {name}: a second {system}")
        table[system] = rows
    return table


@cache
def consequence_table() -> Table:
    """The packaged table."""
    return read_table(_files())


def operation_address(
    method: Callable[..., Any], operation: Mapping[str, Any]
) -> str | None:
    """``VERB /path`` as the operation states it, or ``None`` without one clear statement."""
    verb, path = operation.get("http"), operation.get("path")
    if isinstance(verb, str) and isinstance(path, str):
        return _address(verb, path)
    text = method.__doc__ or ""
    lines = _LINE.findall(text)
    if not lines:
        lines = list(zip(_METHOD.findall(text), _PATH.findall(text), strict=False))
    return _address(*lines[0]) if len(lines) == 1 else None


def stated_row(
    package: str | None,
    client_cls: type,
    method: Callable[..., Any],
    operation: Mapping[str, Any],
) -> list[str] | None:
    """The consequences of the row for this operation, or ``None`` when it has none.

    The declaration names the system of each client class: ``SYSTEMS = {"Api": "name"}``.
    An entry of the manifest may name another one under ``system``.
    """
    systems = _declared_table(package, "SYSTEMS") if package else {}
    system = operation.get("system") or systems.get(client_cls.__name__)
    rows = consequence_table().get(str(system)) if system else None
    address = operation_address(method, operation) if rows else None
    return rows.get(address) if rows and address else None


def row_changes(before: Table, after: Table) -> tuple[list[str], list[str]]:
    """Each changed row as a line, and the operations that no longer state ``money``.

    A row that is gone counts as well: nothing then says that the operation costs money.
    """
    lines, lost = [], []
    old = {f"{s} {a}": v for s, rows in before.items() for a, v in rows.items()}
    new = {f"{s} {a}": v for s, rows in after.items() for a, v in rows.items()}
    for name in sorted(old.keys() | new.keys()):
        was, now = old.get(name), new.get(name)
        if was == now:
            continue
        kind = "added" if was is None else "removed" if now is None else "changed"
        lines.append(f"{kind}: {name}: {was} -> {now}")
        if was and "money" in was and "money" not in (now or ()):
            lost.append(name)
    return lines, lost
