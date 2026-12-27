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
from weakref import WeakKeyDictionary, WeakSet

from scion_sdk.tool_labels import functions_behind, tools_behind
from scion_sdk.upstream_wire import UPSTREAM_META_KEY

__all__ = [
    "is_own_tool",
    "is_sdk_function",
    "is_upstream_tool",
    "record_own_tool",
    "record_passing_class",
    "record_silent_class",
]

_ROOT = str(Path(__file__).resolve().parent) + "/"
_REGISTERED: WeakKeyDictionary[Callable[..., Any], str | None] = WeakKeyDictionary()
_SILENT: WeakSet[type] = WeakSet()
_PASSING: WeakSet[type] = WeakSet()
#: From the effect that asks least to the one that asks most; an open effect asks too.
_RANK = {"read": 0, "write": 1, "destructive": 2, None: 2}


def _in_sdk(code: Any) -> bool:
    return str(Path(code.co_filename).resolve()).startswith(_ROOT)


def _require_sdk_caller() -> None:
    if not _in_sdk(sys._getframe(2).f_code):
        raise PermissionError("only the SDK records its own tools")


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
    _require_sdk_caller()
    _REGISTERED[function] = effect


def record_silent_class[T: type](made: T) -> T:
    """Record a class of tools of the SDK that run nothing, such as a recorded answer.

    Raises:
        PermissionError: the caller is no code of this SDK.
    """
    _require_sdk_caller()
    _SILENT.add(made)
    return made


def record_passing_class[T: type](made: T) -> T:
    """Record a class of tools of the SDK that only pass a call to an upstream.

    Raises:
        PermissionError: the caller is no code of this SDK.
    """
    _require_sdk_caller()
    _PASSING.add(made)
    return made


def _runs_its_function(tool: Any) -> bool:
    from fastmcp.server.providers.fastmcp_provider import FastMCPProviderTool
    from fastmcp.tools.function_tool import FunctionTool
    from fastmcp.tools.tool_transform import TransformedTool

    known = (FunctionTool, TransformedTool, FastMCPProviderTool)
    return type(tool) in known and "run" not in vars(tool)


def is_own_tool(tool: Any) -> bool:
    """Whether the SDK registered ``tool`` and nobody lowered its effect since.

    Every function that a call can run must be in the record, and each tool on its way
    must be of an exact class of FastMCP or of the SDK: a subclass can run something else
    and keep the recorded function. A transformed tool is weighed again, because it can
    change the arguments.
    """
    if type(tool) in _SILENT:
        return True
    if not all(map(_runs_its_function, tools_behind(tool))):
        return False
    functions = [*functions_behind(tool)]
    if not functions or any(each not in _REGISTERED for each in functions):
        return False
    stated = (getattr(tool, "meta", None) or {}).get("effect")
    now = _RANK.get(stated, 2)
    return all(now >= _RANK.get(_REGISTERED[each], 2) for each in functions)


def is_upstream_tool(tool: Any) -> bool:
    """Whether ``tool`` only passes its call on to an upstream server."""
    from fastmcp.tools.base import Tool

    if UPSTREAM_META_KEY not in (getattr(tool, "meta", None) or {}):
        return False
    # The bare class stands for a declared tool and can run nothing.
    return type(tool) is Tool or type(tool) in _PASSING
