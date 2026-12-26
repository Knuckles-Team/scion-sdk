"""Take a tool's own confirm guard out only where the server is proven to ask.

A guard is the last thing between an agent and the call. So the name of the tool comes
from the server that serves it, and never from the text of a decorator. The guard goes,
the server is built again, and every tool behind the function has to ask. What is not
proven stays as it was (SCION-CONNECTOR-BUILDER-R062.8).
"""

from __future__ import annotations

import asyncio
import functools
import importlib
import inspect
import sys
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import FunctionType
from typing import Any

from scion_sdk.connector_builder import move_edits, verb_tables
from scion_sdk.tool_labels import NOT_STATED, needs_approval

__all__ = [
    "MoveUnsafe",
    "Removal",
    "forget",
    "functions_of",
    "places_of",
    "remove_guards",
    "running_tools",
    "tools_of",
]

#: A function by the file and the line where it begins, its decorators included.
Place = tuple[Path, int]
_DEEPEST = 6


class MoveUnsafe(RuntimeError):
    """The move would let a tool run that did not run before; nothing was changed."""


@dataclass
class Removal:
    """What one run took out and what it left."""

    #: The new text of each changed file.
    changed: dict[Path, str] = field(default_factory=dict)
    #: The served tools whose caller could confirm the call; each of them asks now.
    tools: list[str] = field(default_factory=list)
    #: The tools that got the entry that asks.
    entries: list[str] = field(default_factory=list)
    #: Each guard that stays, by the place and the name for a person.
    kept: dict[Place, str] = field(default_factory=dict)


def forget(package: str) -> None:
    """The next import reads the changed files."""
    for name in [n for n in sys.modules if n.partition(".")[0] == package]:
        del sys.modules[name]
    importlib.invalidate_caches()


def tools_of(package: str) -> dict[str, Any]:
    """Each tool under the name that a caller uses, mounted and renamed ones included."""
    from scion_sdk.connector import build_server
    from scion_sdk.mcp.tool_surface import registered_tools

    _, server = build_server(package, command_args=[])
    hidden = {each.name: each for each in registered_tools(server).values()}
    return hidden | {each.name: each for each in asyncio.run(server.list_tools())}


def places_of(tool: Any) -> set[Place]:
    """Where the functions behind ``tool`` begin.

    It looks through a rename, a mount, a wrapper and a closure. One function too many
    makes a tool ask; one too few would leave a guard in its place.
    """
    found: set[Place] = set()
    for function in functions_of(tool):
        code = function.__code__
        found.add((Path(code.co_filename).resolve(), code.co_firstlineno))
    return found


def functions_of(tool: Any) -> list[FunctionType]:
    """Each function behind ``tool``, through renames, mounts, wrappers and closures."""
    parent = getattr(tool, "parent_tool", None)
    found = functions_of(parent) if parent is not None else []
    server, name = (
        getattr(tool, "_server", None),
        getattr(tool, "_original_name", None),
    )
    if server is not None and name:
        inner = [t for t in asyncio.run(server.list_tools()) if t.name == name]
        found += [each for tool in inner for each in functions_of(tool)]
    waiting: list[tuple[Any, int]] = [(getattr(tool, "fn", None), 0)]
    if not type(tool).run.__module__.startswith("fastmcp"):
        # A class of tools that the connector made itself.
        waiting.append((type(tool).run, 0))
    while waiting:
        value, depth = waiting.pop()
        value = inspect.unwrap(value, stop=_note(waiting, depth)) if value else value
        if isinstance(value, functools.partial):
            waiting.append((value.func, depth + 1))
        value = getattr(value, "__func__", value)
        if not isinstance(value, FunctionType) or value in found or depth > _DEEPEST:
            continue
        found.append(value)
        for cell in value.__closure__ or ():
            try:
                waiting.append((cell.cell_contents, depth + 1))
            except ValueError:  # the name is not bound yet
                continue
    return found


def _note(waiting: list[tuple[Any, int]], depth: int) -> Any:
    """Keep each function that a wrapper stands before, too."""

    def each(function: Any) -> bool:
        waiting.append((function.__wrapped__, depth + 1))
        return False

    return each


def running_tools(
    tools: Mapping[str, Any], held: Collection[Place] = ()
) -> dict[str, bool]:
    """For each tool whether a call runs without a question.

    A tool of a function in ``held``, whose effect the import refuses, does not run. Nor
    does one with an argument by which the caller confirms itself: with it, no server
    starts.
    """
    from scion_sdk.mcp.self_approval import self_approvals

    return {
        name: not (
            needs_approval(tool)
            or self_approvals([tool])
            or (held and places_of(tool) & set(held))
        )
        for name, tool in tools.items()
    }


def remove_guards(package: str, files: Iterable[Path], contracts: Path) -> Removal:
    """Take out every guard whose tools ask without it, and write the entry that asks.

    The files hold the result. After an error they hold what they held before.
    """
    before = {path: path.read_text(encoding="utf-8") for path in files}
    if contracts.is_file():
        before.setdefault(contracts, contracts.read_text(encoding="utf-8"))
    guarded = {
        (path.resolve(), line): name
        for path, text in before.items()
        for line, name in move_edits.guarded_functions(text).items()
    }
    if not guarded:
        return Removal()
    forget(package)
    behind: dict[Place, set[str]] = {}
    for name, tool in tools_of(package).items():
        for place in places_of(tool) & guarded.keys():
            behind.setdefault(place, set()).add(name)
    passed = move_edits.confirmed_by_caller(before.values())
    reached = move_edits.referred_to(before.values())
    refused: set[str] = set()
    while True:
        texts, names = {}, set()
        for path, text in before.items():
            served = {
                line: tools
                for (where, line), tools in behind.items()
                if where == path.resolve() and not tools & refused
            }
            new, changed = move_edits.drop_confirmations(text, passed, served, reached)
            texts[path] = new
            names |= set(changed)
        done = Removal(tools=sorted(names))
        try:
            unproven = _tried(package, texts, names, contracts, done) if names else {""}
        except BaseException:
            _put(before)
            raise
        if not unproven:
            break
        _put(before)
        if not names:
            done = Removal()
            break
        # The whole function stays as it was, with each tool behind it.
        refused |= unproven
    now = {path: path.read_text(encoding="utf-8") for path in before}
    done.changed = {path: text for path, text in now.items() if text != before[path]}
    done.kept = {
        place: name
        for place, name in guarded.items()
        if not behind.get(place, set()) & set(done.tools)
    }
    forget(package)
    return done


def _tried(
    package: str,
    texts: Mapping[Path, str],
    names: set[str],
    contracts: Path,
    done: Removal,
) -> set[str]:
    """Write the texts and serve them; the tools that are not proven to ask."""
    from scion_sdk.mcp.self_approval import self_approvals

    _put(texts)
    forget(package)
    running = running_tools(tools_of(package))
    done.entries = sorted(name for name in names if running.get(name))
    if done.entries and contracts.is_file():
        entries = dict.fromkeys(done.entries, NOT_STATED)
        text = contracts.read_text(encoding="utf-8")
        contracts.write_text(
            verb_tables.set_entries(text, "EFFECTS", entries), encoding="utf-8"
        )
        forget(package)
    tools = tools_of(package)
    running = running_tools(tools)
    return {
        name
        for name in names
        if running.get(name, True) or self_approvals([tools[name]])
    }


def _put(texts: Mapping[Path, str]) -> None:
    for path, text in texts.items():
        if path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
