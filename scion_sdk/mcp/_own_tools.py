"""The record of the tools that this SDK registered itself (SCION-CONNECTOR-CONTROL-R960.28).

Registration weighed the effect of these tools, so the checks do not weigh them again. A
tag, a name, a module name or metadata proves nothing about that, because a connector can
write each of them. So the record holds the function object itself, with the effect that
registration settled. Only code of this SDK can add to it.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from types import FunctionType
from typing import Any
from weakref import WeakKeyDictionary

from scion_sdk.tool_labels import functions_behind
from scion_sdk.upstream_wire import UPSTREAM_META_KEY

_ROOT = str(Path(__file__).resolve().parents[1]) + "/"
_REGISTERED: WeakKeyDictionary[Callable[..., Any], str | None] = WeakKeyDictionary()
#: From the effect that asks least to the one that asks most; an open effect asks too.
_RANK = {"read": 0, "write": 1, "destructive": 2, None: 2}


def _in_sdk(code: Any) -> bool:
    return str(Path(code.co_filename).resolve()).startswith(_ROOT)


def is_sdk_function(function: Any) -> bool:
    """Whether the code of ``function`` lies in this SDK, whatever its name says."""
    if not isinstance(function, FunctionType) or not _in_sdk(function.__code__):
        return False
    held = sys.modules.get(str(function.__globals__.get("__name__")))
    return held is not None and vars(held) is function.__globals__


def record_own_tool(function: Callable[..., Any], effect: str | None) -> None:
    """Record ``function`` as a tool that the SDK registered with ``effect``.

    Raises:
        PermissionError: the caller is no code of this SDK.
    """
    if not _in_sdk(sys._getframe(1).f_code):
        raise PermissionError("only the SDK records its own tools")
    _REGISTERED[function] = effect


def is_own_tool(tool: Any) -> bool:
    """Whether the SDK registered ``tool`` and nobody lowered its effect since.

    Every function that a call can run must be in the record. A tool of a recording runs
    nothing, so its class stands for it.
    """
    from scion_sdk.fixtures.fleet._recorded import RecordedTool

    if type(tool) is RecordedTool:
        return True
    functions = [*functions_behind(tool)]
    if not functions or any(each not in _REGISTERED for each in functions):
        return False
    stated = (getattr(tool, "meta", None) or {}).get("effect")
    now = _RANK.get(stated, 2)
    return all(now >= _RANK.get(_REGISTERED[each], 2) for each in functions)


def is_upstream_tool(tool: Any) -> bool:
    """Whether ``tool`` only passes its call on to an upstream server."""
    from fastmcp.tools.base import Tool

    from scion_sdk.mcp.upstreams.elicitation import ForwardingProxyTool
    from scion_sdk.mcp.upstreams.exchange import ExchangeProxyTool

    if UPSTREAM_META_KEY not in (getattr(tool, "meta", None) or {}):
        return False
    # The bare class stands for a declared tool and can run nothing.
    return type(tool) in (ForwardingProxyTool, ExchangeProxyTool, Tool)
