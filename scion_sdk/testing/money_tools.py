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
from scion_sdk.mcp.tool_labels import stated_effect

__all__ = ["MONEY_NOT_DECLARED", "undeclared_payments"]

MONEY_NOT_DECLARED = "MONEY_NOT_DECLARED"
_PAYS = frozenset(
    {
        "buy",
        "charge",
        "checkout",
        "donate",
        "escrow",
        "invoice",
        "offer",
        "order",
        "orders",
        "pay",
        "payment",
        "payments",
        "payout",
        "payouts",
        "purchase",
        "refund",
        "refunds",
        "sell",
        "subscription",
        "swap",
        "trade",
        "trades",
        "wallet",
        "withdraw",
        "withdrawal",
        "x402",
    }
)


def undeclared_payments(tools: Iterable[Any]) -> list[str]:
    """``MONEY_NOT_DECLARED tool`` for each one that is no read and says nothing."""
    return sorted(
        f"{MONEY_NOT_DECLARED} {tool.name}"
        for tool in tools
        if CONSEQUENCES_META_KEY not in (tool.meta or {})
        and stated_effect(tool) != "read"
        and _PAYS & set(re.split(r"[_\-.]+", tool.name.casefold()))
    )
