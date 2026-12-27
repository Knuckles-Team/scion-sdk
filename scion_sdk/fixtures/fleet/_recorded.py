"""The tool of a recorded connector. It is answered from the recording and sends nothing."""

from __future__ import annotations

from typing import Any

from fastmcp.tools import Tool
from fastmcp.tools.base import ToolResult

from scion_sdk.own_tools import record_silent_class


@record_silent_class
class RecordedTool(Tool):
    """A declared tool whose answer comes from the fixture dispatcher."""

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        """Refuse: the dispatcher answers before a tool runs."""
        raise RuntimeError("fixture tools are answered by the dispatcher")
