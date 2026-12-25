"""The finished form of each listed tool, made once (SCION-CONNECTOR-CONTROL-R915).

A list of 10,000 tools is read in several pages, and every page passes the whole chain of
the server, because only the chain knows what this caller may see. What the chain does to
one tool is the same for every caller: its effect, its written-out schemas, its form on
the wire. A :class:`ListingMemo` keeps that work for one component. It holds no list and
nothing about a caller, and it compares the component itself, so a component that another
caller sees with other values is made anew.
"""

from __future__ import annotations

from collections.abc import Callable
from operator import is_
from typing import Any

__all__ = ["ListingMemo"]

#: Large values that a server shares between the copies of a component. They count as
#: equal only when they are the same object, so no list compares schemas.
_SHARED = frozenset({"parameters", "output_schema"})
#: How many components one memo keeps before it starts again.
_MOST = 50_000


class ListingMemo[Made]:
    """``make`` of a component, kept for as long as the component stays the same."""

    def __init__(self, make: Callable[[Any], Made]) -> None:
        self._make = make
        self._kept: dict[Any, tuple[Any, dict[str, Any], Made]] = {}

    def __call__(self, component: Any) -> Made:
        """What ``make`` gives for ``component``."""
        key = (component.name, component.version)
        held = self._kept.get(key)
        if held is not None and _unchanged(component, held[0], held[1]):
            return held[2]
        made = self._make(component)
        if len(self._kept) >= _MOST:
            self._kept.clear()
        # The values as they are now: an attribute that is set later is a change.
        self._kept[key] = (component, dict(vars(component)), made)
        return made


def _unchanged(component: Any, held: Any, values: dict[str, Any]) -> bool:
    current = vars(component)
    if component is held and all(map(is_, current.values(), values.values())):
        return len(current) == len(values)
    if type(component) is not type(held):
        return False
    if current.keys() != values.keys():
        return False
    for name, value in current.items():
        before = values[name]
        if value is before:
            continue
        if name in _SHARED or value != before:
            return False
    return bool(component.__pydantic_private__ == held.__pydantic_private__)
