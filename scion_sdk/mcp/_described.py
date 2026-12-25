"""Resources with which the SDK describes a connector (SCION-CONNECTOR-CONTROL-R650.1.7).

The class is the mark: a connector's own resource never has it, whatever its address is.
"""

from __future__ import annotations

from fastmcp.resources import FileResource, FunctionResource, TextResource


class _Described:
    """Served whatever a tool list or a filter hides."""


class _DescribedFile(_Described, FileResource):
    pass


class _DescribedText(_Described, TextResource):
    pass


class _DescribedFunction(_Described, FunctionResource):
    pass
