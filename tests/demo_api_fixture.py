"""Shared demo API-client hierarchy for condensed tool-surface tests.

Used by the condensed tool surface (``test_tool_surface.py``,
``test_condensed_surface.py``): a small class hierarchy with a
base-infrastructure method that must never become an operation, a
destructive method, and two domain classes whose class-name prefix
derivation can be exercised. Each operation method carries its
``VERB /path`` docstring line, so the surface loader reads it as a
layer-1 operation (SCION-CONNECTOR-CONTROL-R940.1).
"""

from __future__ import annotations

__all__ = [
    "DemoApiBase",
    "DemoApiItems",
    "DemoApiUsers",
    "get_client",
    "get_client_async",
]


class DemoApiBase:
    def authenticate(self) -> None:
        """Infrastructure, never a tool."""


class DemoApiItems(DemoApiBase):
    def get_item(self, item_id: str) -> dict[str, str]:
        """Fetch one item.

        GET /items/{item_id}
        """
        return {"id": item_id}

    def delete_item(self, item_id: str) -> str:
        """Delete one item.

        DELETE /items/{item_id}
        """
        return item_id


class DemoApiUsers(DemoApiItems):
    def list_users(self) -> list[str]:
        """List users.

        GET /users
        """
        return ["u1"]


def get_client() -> DemoApiUsers:
    return DemoApiUsers()


async def get_client_async() -> DemoApiUsers:
    return DemoApiUsers()
