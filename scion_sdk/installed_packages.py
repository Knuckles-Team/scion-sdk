"""Which installed distribution ships a package (SCION-CONNECTOR-CONTROL-R960.21)."""

from __future__ import annotations

import sys
from functools import lru_cache
from importlib.metadata import packages_distributions

__all__ = ["distributions_of"]


def distributions_of(package: str) -> tuple[str, ...]:
    """The distributions that ship ``package``.

    The scan of every installed distribution takes most of a second, so a process makes
    it once for each search path.
    """
    return tuple(_scanned(tuple(sys.path)).get(package, ()))


@lru_cache(maxsize=4)
def _scanned(_path: tuple[str, ...]) -> dict[str, list[str]]:
    return dict(packages_distributions())
