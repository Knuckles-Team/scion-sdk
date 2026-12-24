"""A failed resource read or prompt render tells a client nothing unsafe.

SCION-CONNECTOR-CONTROL-R999.12. The framework puts the text of the exception
into its answer and its traceback into the log. Every served resource, template
and prompt is wrapped here, where the error arises, as
:mod:`scion_sdk.mcp.argument_errors` does for tools.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any

from fastmcp.exceptions import FastMCPError, PromptError, ResourceError
from fastmcp.prompts.base import Prompt
from fastmcp.resources import Resource
from fastmcp.resources.template import ResourceTemplate
from fastmcp.server.transforms import (
    GetPromptNext,
    GetResourceNext,
    GetResourceTemplateNext,
    Transform,
)
from fastmcp.utilities.versions import VersionSpec

from scion_sdk.httpsupport.redaction import contains_secret
from scion_sdk.mcp.error_text import error_text, is_written_for_client

__all__ = ["SafeReadErrors"]

_logger = logging.getLogger(__name__)


class SafeReadErrors(Transform):
    """Serve every resource, template and prompt with safe error texts."""

    async def get_resource(
        self,
        uri: str,
        call_next: GetResourceNext,
        *,
        version: VersionSpec | None = None,
    ) -> Resource | None:
        found = await call_next(uri, version=version)
        return None if found is None else _guarded(found, "_read", ResourceError)

    async def get_resource_template(
        self,
        uri: str,
        call_next: GetResourceTemplateNext,
        *,
        version: VersionSpec | None = None,
    ) -> ResourceTemplate | None:
        found = await call_next(uri, version=version)
        return None if found is None else _guarded(found, "_read", ResourceError)

    async def get_prompt(
        self, name: str, call_next: GetPromptNext, *, version: VersionSpec | None = None
    ) -> Prompt | None:
        found = await call_next(name, version=version)
        return None if found is None else _guarded(found, "_render", PromptError)


def _guarded[C: (Resource, ResourceTemplate, Prompt)](
    component: C, entry: str, kind: type[FastMCPError]
) -> C:
    run: Callable[..., Awaitable[Any]] = getattr(component, entry)

    @wraps(run)
    async def safe_run(*args: Any, **kwargs: Any) -> Any:
        try:
            return await run(*args, **kwargs)
        except Exception as error:
            if is_written_for_client(error) and not contains_secret(str(error)):
                raise  # it keeps its type and its code
            text = error_text(error)
        _logger.error("%s failed: %s", component.name, text.log)
        # Raised outside the handler: the error that holds the values is not
        # kept as cause or context, so no traceback can print it.
        raise kind(text.client)

    copy = component.model_copy()
    object.__setattr__(copy, entry, safe_run)
    return copy
