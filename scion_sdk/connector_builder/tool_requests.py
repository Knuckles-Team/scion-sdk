"""What the code of each hand-written tool sends, by the verb trace of this SDK.

The server settles a tool that it built from a client method. Of any other tool it sees
the statement only, so a check follows its code (SCION-CONNECTOR-CONTROL-R960.22). What the
trace cannot follow is named: silence is never a proof that a tool sends nothing.
"""

from __future__ import annotations

import hashlib
import inspect
import re
import tomllib
import typing
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from scion_sdk.upstream_wire import UPSTREAM_META_KEY

__all__ = [
    "NOT_SEEN",
    "READ_STATED_AS_CHANGE",
    "ToolRequests",
    "declared_sign_in",
    "reads_stated_as_changes",
    "tool_requests",
]

#: The code of a tool whose requests nobody could read.
NOT_SEEN = "REQUEST_NOT_SEEN"
#: A tool that asks as a change, although each request it can make is a read.
READ_STATED_AS_CHANGE = "READ_STATED_AS_CHANGE"


class ToolRequests(NamedTuple):
    """The HTTP methods that a tool sends, and why the list may lack one."""

    sends: tuple[str, ...] = ()
    #: Empty when the whole code was followed, or when a person reviewed it.
    not_seen: str = ""
    #: What an entry of ``REVIEWED_READS`` names after a person read the code.
    digest: str = ""
    #: The one word of that entry, when its digest fits.
    reviewed: str = ""


def declared_sign_in(repo: Path | str) -> list[tuple[str, str]]:
    """The token and session addresses of ``[tool.scion-connector] sign_in``."""
    project = Path(repo, "pyproject.toml")
    text = project.read_text(encoding="utf-8") if project.is_file() else ""
    declared = tomllib.loads(text).get("tool", {}).get("scion-connector", {})
    try:
        return [(str(verb), str(path)) for verb, path in declared.get("sign_in", [])]
    except (TypeError, ValueError):
        from .api_surface import SurfaceError

        raise SurfaceError(
            "SIGN_IN_ADDRESS_INVALID", "each sign_in entry is [method, address]"
        ) from None


def _clients(package: str) -> dict[Any, type]:
    """The class that each declared client factory of ``package`` makes."""
    from scion_sdk.connector import resolve_connector

    connector = resolve_connector(package).connector
    found = {}
    if connector.api is not None:
        found[connector.get_client] = connector.api
    for target in connector.verbose_targets:
        found.setdefault(target["get_client"], target["client_cls"])
    return found


def tool_requests(
    tools: Iterable[Any], package: str, *, sign_in: Sequence[tuple[str, str]] = ()
) -> dict[str, ToolRequests]:
    """What each hand-written tool of ``tools`` sends; no entry for any other tool.

    A tool of a mounted server or behind a rename is followed by its own function. A tool
    that is proven to store its own records in the graph and nothing else sends nothing.
    """
    found = _followed(tools, package, sign_in)
    if any(each.not_seen for each in found.values()):
        for name in _only_ingest(package, sign_in) & found.keys():
            found[name] = ToolRequests()
    return found


def reads_stated_as_changes(
    tools: Iterable[Any], package: str, *, sign_in: Sequence[tuple[str, str]] = ()
) -> dict[str, str]:
    """The request of each tool that is served as a change and can only read.

    The proof is the request in the code and never the name of the tool. A named consequence
    is a reason to ask, so is an answer that is a secret, so is the word of an action in the
    operation or its address, so is a stated method that changes, for a system that changes
    something on a GET, and so is a request that nobody could follow (SCION-CONNECTOR-CONTROL-R960.23).
    """
    from fastmcp.tools.base import Tool

    from scion_sdk.mcp.declared_effects import CONSEQUENCES_META_KEY
    from scion_sdk.tool_labels import stated_effect

    from ._verb_sources import WRITE_VERBS
    from .verb_statements import (
        READS,
        gives_a_secret,
        judged_operations,
        named_action,
    )

    changes = {
        tool.name: tool
        for tool in tools
        if stated_effect(tool) == "destructive"
        and not (tool.meta or {}).get(CONSEQUENCES_META_KEY)
    }
    if not changes:
        return {}
    found = {
        each.tool: f"{each.verb} {next(iter(each.addresses), '')} "
        f"({Path(each.file).name}:{each.line})"
        for each in judged_operations(package, sign_in=sign_in)
        if each.tool in changes
        and each.effect == READS
        and not gives_a_secret(each)
        and each.stated not in WRITE_VERBS
    }
    # A tool in its wire form shows no code to follow.
    own = [tool for tool in changes.values() if isinstance(tool, Tool)]
    sent = tool_requests(own, package, sign_in=sign_in)
    for name, each in sent.items():
        reads = each.sends and set(each.sends) <= {"GET", "HEAD"}
        if reads and not each.not_seen and not named_action(name, (), ()):
            found[name] = f"{' and '.join(each.sends)} in its own code"
    return dict(sorted(found.items()))


def _only_ingest(package: str, sign_in: Sequence[tuple[str, str]]) -> set[str]:
    from .ingest_proof import ingest_proofs
    from .verb_statements import judged_operations

    judged = judged_operations(package, sign_in=sign_in)
    proofs = ingest_proofs(package, judged)
    return {name for name, proof in proofs.items() if proof.only_ingests}


def _followed(
    tools: Iterable[Any], package: str, sign_in: Sequence[tuple[str, str]]
) -> dict[str, ToolRequests]:
    from fastmcp.server.dependencies import get_context
    from uncalled_for import get_dependency_parameters

    from scion_sdk.mcp.method_tools import OPERATION_TAG

    from ._verb_sources import GRAPHQL_QUERY
    from .guard_removal import functions_of
    from .verb_statements import review_digest
    from .verb_trace import followed_tool

    clients = _clients(package)
    reviews = _reviews(package)
    found = {}
    for tool in tools:
        if OPERATION_TAG in (tool.tags or ()) or UPSTREAM_META_KEY in (tool.meta or {}):
            continue
        sends: set[str] = set()
        reasons = []
        read = []
        own = [
            function
            for function in functions_of(tool)
            if function.__module__.partition(".")[0] != "fastmcp"
        ]
        for function in own:
            given: dict[str, tuple[Callable[..., Any], type | None]] = {}
            for name in _contexts(function):
                given[name] = (get_context, None)
            for name, dependency in get_dependency_parameters(function).items():
                factory = getattr(dependency, "factory", None)
                factory = getattr(factory, "__scion_factory__", factory)
                if inspect.isroutine(factory):
                    given[name] = (factory, clients.get(factory))
            owner = type(tool) if function is type(tool).run else None
            trace = followed_tool(
                function, package, given, owner=owner, sign_in=sign_in
            )
            read.append(review_digest(function, trace))
            sends |= {
                "GET" if call.verb == GRAPHQL_QUERY else call.verb
                for call in trace.reached
            }
            reasons += [
                f"{each.code} {each.call} ({Path(each.file).name}:{each.line})"
                for each in trace.unresolved
                # The function of the tool is followed beside its class.
                if not (owner is not None and each.call == "self.fn" and len(own) > 1)
            ]
            reasons += [
                f"ADDRESS_OPEN {call.verb} {next(iter(sorted(call.addresses)), '')}"
                for call in trace.reached
                if call.open
            ]
        if not own:
            reasons = ["the tool has no function that can be read"]
        why, digest = next(iter(reasons), ""), ""
        reviewed = ""
        if why and all(read):
            text = f"{sorted(read)}{sorted(set(reasons))}"
            digest = hashlib.sha256(text.encode()).hexdigest()[:12]
            word, seen = reviews.get(tool.name, ("", ""))
            if seen == digest:
                why, reviewed = "", word
        found[tool.name] = ToolRequests(tuple(sorted(sends)), why, digest, reviewed)
    return found


def _contexts(function: Any) -> list[str]:
    """The parameters that get the context of the call."""
    from fastmcp import Context

    return [
        name
        for name, hint in getattr(function, "__annotations__", {}).items()
        if hint is Context
        or Context in typing.get_args(hint)
        or (isinstance(hint, str) and re.match(r"(Optional\[)?Context\b", hint))
    ]


def _reviews(package: str) -> dict[str, tuple[str, str]]:
    from .verb_tables import reviewed_reads

    try:
        return reviewed_reads(package)
    except ModuleNotFoundError:
        return {}
