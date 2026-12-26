"""Give the operation tools another client, for the checks of a connector.

No server module imports this one: a served tool always asks for the client of its
connector (SCION-CONNECTOR-CONTROL-R980).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import patch

from scion_sdk.config.instances import ConnectorInstances
from scion_sdk.mcp import _method_invoke

__all__ = ["replaced_clients"]


@contextmanager
def replaced_clients(stand_in: Callable[[], Any]) -> Iterator[None]:
    """Give every operation tool ``stand_in()`` for its client."""

    async def resolve(_get_client: Any, **_key: Any) -> Any:
        return stand_in()

    with (
        patch.object(_method_invoke, "_resolve_client", resolve),
        patch.object(ConnectorInstances, "client_for", lambda *_: stand_in()),
    ):
        yield
