"""A connector states the effect of each hand-written tool in typed code.

``<package>.connector_contracts.EFFECTS`` maps a served tool name to ``read``,
``write`` or ``destructive``. The SDK serves the declaration as the tool's
annotations and as the explicit ``effect`` in its metadata, so the caller's
approval rules read what the connector declared and certification can fail a
served tool that states nothing (SCION-CONNECTOR-CONTROL-R943).

``not stated`` is the entry for a tool that nobody has judged yet. It states no effect:
the tool asks before each call, whatever its hints say (SCION-CONNECTOR-CONTROL-R960.20).
"""

from __future__ import annotations

import importlib
import logging
import sys
import weakref
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from fastmcp.server.transforms import Transform
from fastmcp.tools import Tool
from mcp.types import ToolAnnotations

from scion_sdk.mcp._method_introspect import OPERATION_TAG
from scion_sdk.mcp.listing_memo import ListingMemo
from scion_sdk.tool_labels import (
    NOT_STATED,
    declares_destructive,
    functions_behind,
    needs_approval,
    stated_effect,
)

__all__ = [
    "CONSEQUENCE_VALUES",
    "EFFECT_VALUES",
    "SENSITIVE_VALUES",
    "DeclareToolEffects",
    "calling_package",
    "check_money_tools",
    "declared_consequences",
    "declared_effects",
    "declared_sensitive",
    "declared_verb_arguments",
    "without_a_false_read",
]

_logger = logging.getLogger(__name__)

#: What a change can lead to; the closed set of ``CONSEQUENCES``. An empty list
#: says "none of these", so the set never grows under the same key.
#: ``outsiders`` is any message or change that leaves the organisation;
#: ``mass_send`` is a message to a list of recipients.
#: ``money`` is a payment, a transfer, a spent balance or an order.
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
#: What the answer of a tool can hold that not everybody may see; the closed set of
#: ``SENSITIVE``. ``logs`` is free text that other programs wrote.
SENSITIVE_VALUES = frozenset({"contact", "finance", "health", "location", "logs"})
#: Tool meta that lists them (SCION-CONNECTOR-CONTROL-R995.4).
SENSITIVE_META_KEY = "scion/sensitive"
#: No filter knows a password that stands alone in a line, so the caller is told.
_LOGS_NOTE = (
    "The text was written by other programs and can hold a secret that no filter finds."
)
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


def declared_sensitive(package: str) -> dict[str, list[str]]:
    """The ``SENSITIVE`` table of the package: tool name to what its answer can hold."""
    table = _declared_table(package, "SENSITIVE")
    for name, values in table.items():
        if not isinstance(values, list | tuple) or not set(values) <= SENSITIVE_VALUES:
            raise ValueError(
                f"SENSITIVE takes lists of {sorted(SENSITIVE_VALUES)}: {name!r}"
            )
    return {name: sorted(set(values)) for name, values in table.items() if values}


class _MoneyWithoutApproval(ValueError):
    """A tool declares that it moves money, and its calls would ask nobody."""


def _may_move_money(meta: Mapping[str, Any]) -> bool:
    """Whether the declared consequences of a tool name money, or cannot be read.

    A tool without a declaration says nothing: there the rule of the host decides.
    """
    if CONSEQUENCES_META_KEY not in meta:
        return False
    declared = meta[CONSEQUENCES_META_KEY]
    return not _consequence_list(declared) or "money" in declared


def declared_effects(package: str) -> dict[str, str]:
    """The effects that ``EFFECTS`` of the package states; empty when absent.

    A tool whose entry is ``not stated`` has none, so it is left out here.
    """
    return _stated(_effect_table(package))


def _effect_table(package: str) -> dict[str, str]:
    """``EFFECTS`` of ``<package>.connector_contracts`` as written."""
    table = _declared_table(package, "EFFECTS")
    known = EFFECT_VALUES | {NOT_STATED}
    if unknown := {name: value for name, value in table.items() if value not in known}:
        raise ValueError(f"EFFECTS holds values outside {sorted(known)}: {unknown}")
    return table


def _stated(table: Mapping[str, str]) -> dict[str, str]:
    return {name: effect for name, effect in table.items() if effect != NOT_STATED}


#: Metadata of a tool whose effect nobody has settled, and why.
_OPEN_MARKS = ("effect_unresolved", "effect_unresolved_reason", "scion/effectDoubt")


def _left_open(tool: Any) -> Any:
    """``tool`` as one that nobody has judged; a stricter statement in it stands."""
    if stated_effect(tool) == "destructive" or declares_destructive(tool):
        return tool
    meta = {
        # An open effect that already has a reason keeps it.
        "effect_unresolved_reason": "EFFECT_NOT_STATED",
        **(tool.meta or {}),
        "effect": None,
        "effect_unresolved": True,
    }
    return tool.model_copy(update={"meta": meta})


def _write_by_hand(tool: Any) -> Any:
    """``tool``; left open when only its own metadata says that it is a plain write.

    A write runs without a question, so it needs an entry with its reason (R960.15).
    The SDK states the effect of the tools that it makes itself.
    """
    from scion_sdk.mcp.plain_writes import WRITE_NOT_STATED

    meta = tool.meta or {}
    if meta.get("effect") != "write" or OPERATION_TAG in (tool.tags or ()):
        return tool
    functions = [*functions_behind(tool)]
    # A tool whose function nobody finds was not proven to be one of the SDK. Only a
    # recorded answer has none and runs nothing.
    recorded = type(tool).__module__.startswith("scion_sdk.fixtures.")
    if (functions or recorded) and all(
        str(getattr(function, "__module__", "")).startswith("scion_sdk.")
        for function in functions
    ):
        return tool
    reason = {"effect_unresolved_reason": WRITE_NOT_STATED}
    return _left_open(tool.model_copy(update={"meta": {**meta, **reason}}))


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
    marked = tool.annotations
    if declares_destructive(tool):
        if meta.get("effect") != "destructive":
            meta = {**meta, "effect": "destructive"}
            tool = tool.model_copy(update={"meta": meta})
    elif (
        # A bare hint that its name speaks against; a tool without one is told apart.
        getattr(marked, "destructive_hint", None) is False
        or getattr(marked, "read_only_hint", None) is True
    ) and (
        getattr(marked, "destructive_hint", None) is not True
        and meta.get("effect_unresolved") is not True
        and needs_approval(tool)
    ):
        meta = {**meta, "effect_unresolved": True}
        tool = tool.model_copy(update={"meta": meta})
    asks = meta.get("effect") == "destructive" or meta.get("effect_unresolved") is True
    if not asks and meta.get("effect") != "write":
        return tool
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


def _with_a_consequence(tool: Any) -> Any:
    """An operation tool with a named consequence: it is no plain write (R960.15)."""
    from scion_sdk.mcp.plain_writes import WRITE_NOT_STATED

    meta = dict(tool.meta or {})
    open_write = meta.get("effect_unresolved_reason") == WRITE_NOT_STATED
    if meta.get("effect") != "write" and not open_write:
        return tool
    meta["effect"] = "destructive"
    meta.pop("effect_unresolved", None)
    meta.pop("effect_unresolved_reason", None)
    return tool.model_copy(update={"meta": meta})


class DeclareToolEffects(Transform):
    """Serves each declared tool with the annotations and metadata its effect states."""

    def __init__(
        self, effects: Mapping[str, str] | None = None, *, package: str | None = None
    ) -> None:
        self._table = None if effects is None else dict(effects)
        self._package = package
        self._consequence_table: dict[str, list[str]] | None = None
        self._sensitive_table: dict[str, list[str]] | None = None
        #: Tools found unfit and not served, until a list or a call finds them fit.
        self.withheld: frozenset[str] = frozenset()
        self._marked = ListingMemo(self._mark)
        #: For each upstream without a declared list, the entries that fit none of its
        #: tools. It is empty for an upstream that has not listed its tools yet.
        self._unfit: dict[str, tuple[str, ...]] = {}
        self._server: Any = None

    def serve(self, server: Any) -> None:
        """Look the upstreams up on ``server``, to compare the entries with their tools."""
        self._server = weakref.ref(server)

    def _entries_for(self, prefix: str) -> set[str]:
        tables: list[Collection[str]] = [
            self._effects,
            self._consequences,
            self._sensitive,
        ]
        if self._package:
            names = ("PLAIN_WRITES", "VERB_ARGUMENTS")
            tables += [_declared_table(self._package, name) for name in names]
        return {name for table in tables for name in table if name.startswith(prefix)}

    def _compare(self, names: Collection[str]) -> None:
        """Note the entries for an upstream that name none of the tools it lists."""
        from scion_sdk.mcp.upstreams.declared import open_prefixes

        server = self._server() if self._server else None
        for prefix, on in open_prefixes(server).items() if server else ():
            listed = {name for name in names if name.startswith(prefix)}
            if not on or not listed:
                continue
            unfit = tuple(sorted(self._entries_for(prefix) - listed))
            if unfit and unfit != self._unfit.get(prefix):
                _logger.error(
                    "ENTRY_NAMES_NO_TOOL: %s name no tool of the upstream, so each of "
                    "its tools without an entry asks",
                    ", ".join(unfit),
                )
            if unfit != self._unfit.get(prefix):
                self._unfit[prefix] = unfit
                self._marked = ListingMemo(self._mark)

    async def _known(self, name: str, *, anew: bool = False) -> None:
        """Read what the upstream of ``name`` lists: the caller may see less than that.

        A call reads it when no list came before it. The upstream keeps its list, so this
        asks it no more often than a list of the server does.
        """
        from scion_sdk.mcp.upstreams.declared import open_prefixes, upstream_provider

        server = self._server() if self._server else None
        for prefix, on in open_prefixes(server).items() if server else ():
            if (
                on
                and (prefix.startswith(name) if anew else name.startswith(prefix))
                and (anew or prefix not in self._unfit)
                and self._entries_for(prefix)
            ):
                tools = await upstream_provider(server).list_tools()
                self._compare({tool.name for tool in tools})

    def _meant_another(self, name: str) -> bool:
        """Whether an entry that fits no tool of the upstream could be for this one."""
        return name not in self._effects and any(
            unfit and name.startswith(prefix) for prefix, unfit in self._unfit.items()
        )

    @property
    def _consequences(self) -> dict[str, list[str]]:
        if self._consequence_table is None:
            package = self._package
            self._consequence_table = declared_consequences(package) if package else {}
        return self._consequence_table

    @property
    def _sensitive(self) -> dict[str, list[str]]:
        if self._sensitive_table is None:
            package = self._package
            self._sensitive_table = declared_sensitive(package) if package else {}
        return self._sensitive_table

    @property
    def _effects(self) -> dict[str, str]:
        """The table, read from the package's declaration at first use."""
        if self._table is None:
            self._table = _effect_table(self._package) if self._package else {}
        return self._table

    def _mark(self, tool: Any) -> Any:
        if tool is None:
            return None
        return self._require_asks_for_money(without_a_false_read(self._declared(tool)))

    def _require_asks_for_money(self, tool: Any) -> Any:
        """``tool``; refused when it declares money and its calls ask nobody.

        Raises:
            _MoneyWithoutApproval: the tool is not destructive.
        """
        asks = getattr(tool.annotations, "destructive_hint", None) is True
        if not asks and _may_move_money(tool.meta or {}):
            raise _MoneyWithoutApproval(
                f"MONEY_WITHOUT_APPROVAL: {tool.name} declares that it moves money, "
                "or its consequences cannot be read; declare its effect destructive"
            )
        return tool

    def _declared(self, tool: Any) -> Any:
        if held := self._sensitive.get(tool.name):
            text = tool.description or ""
            if "logs" in held and _LOGS_NOTE not in text:
                text = f"{text}\n\n{_LOGS_NOTE}".strip()
            meta = {**(tool.meta or {}), SENSITIVE_META_KEY: held}
            tool = tool.model_copy(update={"meta": meta, "description": text})
        if (named := self._consequences.get(tool.name)) is not None:
            # The table of the package adds to what the operation states (R974.2).
            held = (tool.meta or {}).get(CONSEQUENCES_META_KEY)
            if isinstance(held, list) and _consequence_list(held):
                named = sorted({*held, *named})
            meta = {**(tool.meta or {}), CONSEQUENCES_META_KEY: named}
            tool = tool.model_copy(update={"meta": meta})
            if named and OPERATION_TAG in (tool.tags or ()):
                tool = _with_a_consequence(tool)
        effect = self._effects.get(tool.name)
        if self._meant_another(tool.name):
            return _left_open(tool)
        if effect is None:
            return _write_by_hand(tool)
        if effect == NOT_STATED:
            return _left_open(tool)
        if effect != "destructive" and OPERATION_TAG in (tool.tags or ()):
            # Registration weighed this declaration against the stated verb.
            return tool
        if effect == "write":
            effect, open_because = self._weighed(tool)
            if effect is None:
                meta = {**(tool.meta or {}), **open_because}
                return _left_open(tool.model_copy(update={"meta": meta}))
        title = getattr(tool.annotations, "title", None)
        annotations = ToolAnnotations(
            title=title,
            read_only_hint=effect == "read",
            destructive_hint=effect == "destructive",
            idempotent_hint=True if effect == "read" else None,
            open_world_hint=getattr(tool.annotations, "open_world_hint", True),
        )
        # The entry settles the tool: a mark that it was open goes with it.
        meta = {k: v for k, v in (tool.meta or {}).items() if k not in _OPEN_MARKS}
        meta["effect"] = effect
        return tool.model_copy(update={"annotations": annotations, "meta": meta})

    def _weighed(self, tool: Any) -> tuple[str | None, dict[str, Any]]:
        """Whether a tool that no registration weighed and that is stated as a write is one."""
        # The rule reads the tables of this module.
        from scion_sdk.mcp.plain_writes import plain_writes, settled_write

        meta = tool.meta or {}
        effect, code, doubt = settled_write(
            None,
            stated="write",
            why=plain_writes(self._package).get(tool.name) if self._package else None,
            words=[tool.name, (tool.description or "").partition(".")[0]],
            schema=tool.parameters,
            consequences=meta.get(CONSEQUENCES_META_KEY),
        )
        found = {"effect_unresolved": True, "effect_unresolved_reason": code}
        return effect, {**found, "scion/effectDoubt": doubt} if doubt else found

    async def list_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        """The tools as :meth:`settle` leaves them."""
        for prefix in {f"{tool.name.partition('_')[0]}_" for tool in tools}:
            await self._known(prefix, anew=True)
        return self.settle(tools)

    def settle(self, tools: Iterable[Tool]) -> list[Tool]:
        """Every tool with its effect, but those that may move money and ask nobody.

        One such tool, mounted or registered late, must not take the list from the
        others: a client that cannot list also fails a call that has already run.
        """
        kept = []
        for tool in tools:
            try:
                kept.append(self._marked(tool))
            except _MoneyWithoutApproval as error:
                self._withhold(tool.name, error)
        self.withheld -= {tool.name for tool in kept}
        return kept

    async def get_tool(self, name: str, call_next: Any, *, version: Any = None) -> Any:
        tool = await call_next(name, version=version)
        if tool is not None:
            await self._known(tool.name)
        try:
            return self._mark(tool)
        except _MoneyWithoutApproval as error:
            self._withhold(tool.name, error)
            raise

    def _withhold(self, name: str, error: _MoneyWithoutApproval) -> None:
        """Remember that the tool is not served, and log it once."""
        if name not in self.withheld:
            _logger.error("the tool is not served: %s", error)
        self.withheld |= {name}


def _withheld_tools(mcp: Any) -> str:
    """The tools of the server that are not served, for its status; else empty."""
    marks = (mark for mark in mcp.transforms if isinstance(mark, DeclareToolEffects))
    return ", ".join(sorted({name for mark in marks for name in mark.withheld})[:20])


def check_money_tools(mcp: Any) -> None:
    """Refuse the start of a server with a tool that moves money and asks nobody.

    Raises:
        ValueError: ``MONEY_WITHOUT_APPROVAL``, with the name of the tool.
    """
    from scion_sdk.mcp.tool_surface import registered_tools

    for marks in mcp.transforms:
        if isinstance(marks, DeclareToolEffects):
            for tool in registered_tools(mcp).values():
                marks._mark(tool)
