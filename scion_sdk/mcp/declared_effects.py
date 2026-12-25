"""A connector states the effect of each hand-written tool in typed code.

``<package>.connector_contracts.EFFECTS`` maps a served tool name to ``read``,
``write`` or ``destructive``. The SDK serves the declaration as the tool's
annotations and as the explicit ``effect`` in its metadata, so the caller's
approval rules read what the connector declared and certification can fail a
served tool that states nothing (SCION-CONNECTOR-CONTROL-R943).
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Mapping, Sequence
from typing import Any

from fastmcp.server.transforms import Transform
from fastmcp.tools import Tool
from mcp.types import ToolAnnotations

from scion_sdk.mcp._method_introspect import OPERATION_TAG

__all__ = [
    "CONSEQUENCE_VALUES",
    "EFFECT_VALUES",
    "DeclareToolEffects",
    "calling_package",
    "declared_consequences",
    "declared_effects",
    "declared_verb_arguments",
    "without_a_false_read",
]

#: What a change can lead to; the closed set of ``CONSEQUENCES``. An empty list
#: says "none of these", so the set never grows under the same key.
#: ``outsiders`` is any message or change that leaves the organisation;
#: ``mass_send`` is a message to a list of recipients.
CONSEQUENCE_VALUES = frozenset(
    {
        "access",
        "credentials",
        "delete",
        "mass_send",
        "merge",
        "money",
        "outsiders",
        "publish",
        "release",
        "settings",
    }
)
#: Tool meta that lists a tool's consequences; absent means unknown.
CONSEQUENCES_META_KEY = "scion/consequences"
#: The effects a connector may declare for a tool.
EFFECT_VALUES = frozenset({"read", "write", "destructive"})


def calling_package() -> str | None:
    """The top-level package of the first caller outside the SDK, else ``None``."""
    frame: Any = sys._getframe(1)
    while frame is not None:
        module = str(frame.f_globals.get("__name__", ""))
        root = module.partition(".")[0]
        if root not in {"scion_sdk", "__main__", "builtins", ""}:
            return root
        frame = frame.f_back
    return None


def _declared_table(package: str, name: str) -> dict[str, Any]:
    """The table ``name`` of ``<package>.connector_contracts``; empty when absent."""
    try:
        module = importlib.import_module(f"{package}.connector_contracts")
    except ModuleNotFoundError as error:
        if error.name in {package, f"{package}.connector_contracts"}:
            return {}
        raise
    return dict(getattr(module, name, {}))


def _consequence_list(values: Any) -> bool:
    """True for a list of plain names of the closed set."""
    return isinstance(values, list | tuple) and all(
        isinstance(value, str) and value in CONSEQUENCE_VALUES for value in values
    )


def declared_consequences(package: str) -> dict[str, list[str]]:
    """The ``CONSEQUENCES`` table of the package: tool name to its consequences.

    A tool with no entry is unknown, which is not the same as an empty list.
    """
    table = _declared_table(package, "CONSEQUENCES")
    unknown = {
        name: values for name, values in table.items() if not _consequence_list(values)
    }
    if unknown:
        raise ValueError(
            f"CONSEQUENCES takes lists of {sorted(CONSEQUENCE_VALUES)}: {unknown}"
        )
    return {name: sorted(set(values)) for name, values in table.items()}


def declared_effects(package: str) -> dict[str, str]:
    """The ``EFFECTS`` table of ``<package>.connector_contracts``; empty when absent."""
    table = _declared_table(package, "EFFECTS")
    unknown = {
        name: value for name, value in table.items() if value not in EFFECT_VALUES
    }
    if unknown:
        raise ValueError(
            f"EFFECTS holds values outside {sorted(EFFECT_VALUES)}: {unknown}"
        )
    return table


def declared_verb_arguments(package: str) -> dict[str, frozenset[str]]:
    """The ``VERB_ARGUMENTS`` table: arguments of a tool that name no HTTP method.

    ``{"demo_can_i": {"verb": "the action the question is about"}}`` says why this
    one argument of this one tool is part of a question and not of the request
    (SCION-CONNECTOR-CONTROL-R960.14).
    """
    found = {}
    for tool, arguments in _declared_table(package, "VERB_ARGUMENTS").items():
        reasoned = isinstance(arguments, Mapping) and all(
            isinstance(why, str) and len(why.split()) > 2 for why in arguments.values()
        )
        if not arguments or not reasoned:
            raise ValueError(
                f"VERB_ARGUMENTS takes an argument and why it is no HTTP method: {tool!r}"
            )
        found[tool] = frozenset(str(name).casefold() for name in arguments)
    return found


def without_a_false_read(tool: Any) -> Any:
    """``tool`` without a read-only mark that its settled effect does not allow.

    A connector may rewrite the annotations after registration and mark what it
    does not know as a read. The call gate judges by the mark, so the effect that
    registration recorded in the metadata wins (SCION-CONNECTOR-CONTROL-R960.6).
    """
    meta = tool.meta or {}
    asks = meta.get("effect") == "destructive" or meta.get("effect_unresolved") is True
    if not asks and meta.get("effect") != "write":
        return tool
    marked = tool.annotations
    hints = (
        getattr(marked, "read_only_hint", None),
        getattr(marked, "destructive_hint", None),
    )
    if not hints[0] and (hints[1] or not asks):
        return tool
    annotations = ToolAnnotations(
        title=getattr(marked, "title", None),
        read_only_hint=False,
        destructive_hint=asks,
        open_world_hint=getattr(marked, "open_world_hint", True),
    )
    return tool.model_copy(update={"annotations": annotations})


class DeclareToolEffects(Transform):
    """Serves each declared tool with the annotations and metadata its effect states."""

    def __init__(
        self, effects: Mapping[str, str] | None = None, *, package: str | None = None
    ) -> None:
        self._table = None if effects is None else dict(effects)
        self._package = package
        self._consequence_table: dict[str, list[str]] | None = None

    @property
    def _consequences(self) -> dict[str, list[str]]:
        if self._consequence_table is None:
            package = self._package
            self._consequence_table = declared_consequences(package) if package else {}
        return self._consequence_table

    @property
    def _effects(self) -> dict[str, str]:
        """The table, read from the package's declaration at first use."""
        if self._table is None:
            self._table = declared_effects(self._package) if self._package else {}
        return self._table

    def _mark(self, tool: Any) -> Any:
        return None if tool is None else without_a_false_read(self._declared(tool))

    def _declared(self, tool: Any) -> Any:
        if (named := self._consequences.get(tool.name)) is not None:
            meta = {**(tool.meta or {}), CONSEQUENCES_META_KEY: named}
            tool = tool.model_copy(update={"meta": meta})
        effect = self._effects.get(tool.name)
        if effect is None:
            return tool
        if effect != "destructive" and OPERATION_TAG in (tool.tags or ()):
            # Registration weighed this declaration against the stated verb.
            return tool
        title = getattr(tool.annotations, "title", None)
        annotations = ToolAnnotations(
            title=title,
            read_only_hint=effect == "read",
            destructive_hint=effect == "destructive",
            idempotent_hint=True if effect == "read" else None,
            open_world_hint=getattr(tool.annotations, "open_world_hint", True),
        )
        meta = {**(tool.meta or {}), "effect": effect}
        return tool.model_copy(update={"annotations": annotations, "meta": meta})

    async def list_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        return [self._mark(tool) for tool in tools]

    async def get_tool(self, name: str, call_next: Any, *, version: Any = None) -> Any:
        return self._mark(await call_next(name, version=version))
