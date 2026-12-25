"""A FastMCP server that listens only with the boundary that was validated for it."""

from __future__ import annotations

import logging
import os
from typing import Any

import uvicorn
from fastmcp import FastMCP

from scion_sdk.mcp.exposure import NetworkExposureError, is_loopback_host
from scion_sdk.mcp.http_boundary import _OriginPolicyMiddleware
from scion_sdk.mcp.listener_key import LISTENER_KEY_SETTING
from scion_sdk.mcp.network import NetworkServingConfig

__all__ = ["BoundedServer"]

_logger = logging.getLogger(__name__)
_VALIDATED = frozenset({"transport", "host", "port"})
_KNOWN = _VALIDATED | {
    "json_response",
    "log_level",
    "path",
    "show_banner",
    "stateless_http",
}


class BoundedServer(FastMCP[Any]):
    """Each way to serve HTTP ends in :meth:`run_http_async`, so the boundary is here.

    A connector that calls ``run`` with its own arguments gets the same checks, limits
    and certificate as one that is started by ``scion_sdk.run``.
    """

    def __init__(
        self, *args: Any, boundary: NetworkServingConfig | None, **options: Any
    ) -> None:
        super().__init__(*args, **options)
        self._boundary = boundary

    async def run_http_async(  # type: ignore[override]
        self, *, middleware: Any = None, uvicorn_config: Any = None, **options: Any
    ) -> None:
        """Serve HTTP until the process is stopped.

        Raises:
            NetworkExposureError: the caller names another listener than the one that
                was validated.
        """
        boundary = self._boundary
        if boundary is None:
            if LISTENER_KEY_SETTING in os.environ:
                raise NetworkExposureError(
                    f"{LISTENER_KEY_SETTING} needs a server that was built for a port"
                )
            _logger.warning(
                "This server was built for stdio and now listens on a port without "
                "the checked network settings. Pass --transport when it is built."
            )
            await super().run_http_async(
                middleware=middleware, uvicorn_config=uvicorn_config, **options
            )
            return
        _require_validated(boundary, options)
        app: Any = self.http_app(
            path=options.get("path"),
            transport=boundary.transport,
            middleware=middleware,
            # The exact Host and Origin checks of the boundary take its place.
            host_origin_protection=False,
            json_response=options.get("json_response"),
            stateless_http=options.get("stateless_http"),
            max_request_body_size=boundary.max_request_bytes,
        )
        serving = boundary.fastmcp_run_kwargs()
        # Around the whole application, so nothing of a sign-in runs before them.
        for check in reversed(serving["middleware"]):
            if check.cls is _OriginPolicyMiddleware and _takes_each_origin(boundary):
                continue
            app = check.cls(app, *check.args, **check.kwargs)
        config = uvicorn.Config(
            app,
            host=boundary.host,
            port=boundary.port,
            **{
                "lifespan": "on",
                "ws": "websockets-sansio",
                "log_level": str(options.get("log_level") or "info").lower(),
                **(uvicorn_config or {}),
                **serving["uvicorn_config"],
            },
        )
        async with self._lifespan_manager():
            await uvicorn.Server(config).serve()


def _takes_each_origin(boundary: NetworkServingConfig) -> bool:
    """Whether a listener without a list of origins goes on to answer all of them.

    Release 0.19.0 ends this (SCION-CONNECTOR-CONTROL-R025.3.3).
    """
    if (
        boundary.allowed_origins
        or boundary.listener_key is not None
        or is_loopback_host(boundary.host)
    ):
        return False
    _logger.warning(
        "MCP_ALLOWED_ORIGINS is not set, so a page of any origin can send requests to "
        "this listener. From release 0.19.0 an origin that is not listed is refused."
    )
    return True


def _require_validated(boundary: NetworkServingConfig, options: dict[str, Any]) -> None:
    """Refuse what the validated boundary would silently replace."""
    asked = {name: value for name, value in options.items() if value is not None}
    if asked.get("transport") == "http":
        asked["transport"] = "streamable-http"
    if asked.get("host_origin_protection") is False:
        # The exact checks of the boundary run in any case.
        del asked["host_origin_protection"]
    unknown = sorted(asked.keys() - _KNOWN)
    if unknown:
        raise NetworkExposureError(
            f"set {', '.join(unknown)} with the options of the connector"
        )
    for name in _VALIDATED & asked.keys():
        if asked[name] != getattr(boundary, name):
            raise NetworkExposureError(
                f"the server was checked for {name} {getattr(boundary, name)} "
                f"and is told to use {asked[name]}"
            )
