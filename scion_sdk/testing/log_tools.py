"""Tools that return the log of a program and do not say so.

No filter finds a password that stands alone in a line of a log. A tool that returns such
text states ``logs`` in the ``SENSITIVE`` table of its connector, so its caller is told and
a rule can hold it back (SCION-CONNECTOR-CONTROL-R995.4). A tool named for a log that
returns none states an empty list.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from typing import Any

from scion_sdk.mcp.declared_effects import SENSITIVE_META_KEY
from scion_sdk.tool_labels import stated_effect

__all__ = ["LOG_NOT_MARKED", "unmarked_logs"]

LOG_NOT_MARKED = "LOG_NOT_MARKED"
_LOGS = frozenset({"log", "logs", "stdout", "stderr"})


def unmarked_logs(tools: Iterable[Any], stated: Collection[str] = ()) -> list[str]:
    """``LOG_NOT_MARKED tool`` for each read named for a log that states nothing."""
    return sorted(
        f"{LOG_NOT_MARKED} {tool.name}"
        for tool in tools
        if tool.name not in stated
        and SENSITIVE_META_KEY not in (tool.meta or {})
        and stated_effect(tool) == "read"
        and _LOGS & set(re.split(r"[_\-.]+", tool.name.casefold()))
    )
