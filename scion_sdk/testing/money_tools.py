"""Tools that pay by their name and do not say so.

A standing approval never covers a tool whose declared consequences name ``money``. A tool
that declares nothing is covered, so a payment without its declaration would run without a
person (SCION-CONNECTOR-CONTROL-R994.1). The consequence table of this SDK reaches the
generated tools by itself; this check finds the rest by the words of their names. A tool
that such a word describes and that moves no money states its consequences without it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from scion_sdk.mcp.declared_effects import CONSEQUENCES_META_KEY
from scion_sdk.tool_labels import PAYING_NAME_WORDS, stated_effect

__all__ = [
    "CONSEQUENCES_NOT_STATED",
    "MONEY_NOT_DECLARED",
    "undeclared_payments",
    "writes_without_consequences",
]

MONEY_NOT_DECLARED = "MONEY_NOT_DECLARED"
CONSEQUENCES_NOT_STATED = "CONSEQUENCES_NOT_STATED"


def undeclared_payments(tools: Iterable[Any]) -> list[str]:
    """``MONEY_NOT_DECLARED tool`` for each one that is no read and says nothing."""
    return sorted(
        f"{MONEY_NOT_DECLARED} {tool.name}"
        for tool in tools
        if CONSEQUENCES_META_KEY not in (tool.meta or {})
        and stated_effect(tool) != "read"
        and PAYING_NAME_WORDS & set(re.split(r"[_\-.]+", tool.name.casefold()))
    )


def writes_without_consequences(tools: Iterable[Any]) -> list[str]:
    """``CONSEQUENCES_NOT_STATED tool`` for each write without a list of consequences.

    A host lets a write run in a group only when its list is there and empty
    (SCION-CONNECTOR-CONTROL-R960.27). A missing list means that nobody has looked.
    """
    return sorted(
        f"{CONSEQUENCES_NOT_STATED} {tool.name}"
        for tool in tools
        if stated_effect(tool) == "write"
        and CONSEQUENCES_META_KEY not in (tool.meta or {})
    )
