"""Every served tool result and error is redacted by default.

SCION-CONNECTOR-CONTROL-R025.7.1, R025.7.3 and R025.7.4. One middleware, installed by
``build_server``, passes each tool result and tool error through
``sanitize_tool_response`` before it is serialized. A tool that must return a
newly minted secret declares the field with ``secret_bearing_meta`` or types it
``SecretBearing``; only that tool's own result keeps those fields.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Collection, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Any

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.tools import InputRequiredToolResult, ToolResult
from mcp import types as mt
from pydantic import Field, PlainSerializer

from scion_sdk.connector_hooks import MAX_ANSWER_BYTES
from scion_sdk.error_text import client_text
from scion_sdk.exceptions import RefusalError
from scion_sdk.mcp.answer_bound import (
    OfferAnswerParts,
    Wish,
    answer_characters,
    chooses_a_part,
    own_page,
    part_of,
    text_part,
    wish_of,
)
from scion_sdk.mcp.call_context import _refusal_of
from scion_sdk.mcp.dispatch_lookup import dispatched_tool
from scion_sdk.mcp.plain_types import PlainTable, plain_table
from scion_sdk.mcp.secret_arguments import (
    SECRET_ARGUMENTS_META_KEY,
    mask_arguments,
    mask_values,
    masking,
    secret_values,
)
from scion_sdk.plain_places import PlainPlaces
from scion_sdk.privacy import sanitize_tool_response
from scion_sdk.privacy_rules import (
    RETURNS_SECRET_META_KEY,
    SECRET_FIELDS_META_KEY,
    declared_secret_fields,
    schema_properties,
)

__all__ = [
    "REDACTED",
    "VENDOR_OUTPUT_META_KEY",
    "Redacted",
    "SecretBearing",
    "SecretBearingDeclarationError",
    "SecretRedactionMiddleware",
    "plain_table_of",
    "secret_bearing_meta",
    "stamp_secret_bearing",
]

REDACTED = "[REDACTED_SECRET]"
#: Metadata of a tool that hands on its vendor's answer, which has no schema.
VENDOR_OUTPUT_META_KEY = "scion/output"
#: Longest answer of such a tool, in bytes, measured after secret filtering.
_VENDOR_LIMIT = 1024 * 1024
#: Words of an argument that makes an answer shorter.
_ASKS_FOR_LESS = frozenset(
    [
        "columns",
        "count",
        "cursor",
        "end",
        "fields",
        "filter",
        "first",
        "from",
        "last",
        "limit",
        "max",
        "maximum",
        "offset",
        "page",
        "query",
        "rows",
        "select",
        "since",
        "size",
        "skip",
        "start",
        "take",
        "to",
        "top",
        "until",
        "where",
    ]
)
_logger = logging.getLogger("scion_sdk.mcp.tool_call")

type SecretBearing[T] = Annotated[
    T, Field(json_schema_extra={"x-secret-bearing": True})
]
type Redacted[T] = Annotated[
    T,
    PlainSerializer(lambda _value: REDACTED, return_type=str),
    Field(json_schema_extra={"x-redacted": True}),
]


class SecretBearingDeclarationError(ValueError):
    """A ``secret_bearing`` name is not a field of the tool's output schema."""

    def __init__(self, tool: str, field: str) -> None:
        self.tool = tool
        self.field = field
        super().__init__(
            f"tool {tool!r} declares secret_bearing field {field!r} "
            "that its output schema does not have"
        )


def secret_bearing_meta(*fields: str) -> dict[str, Any]:
    """Tool metadata declaring the fields of a newly minted secret."""
    if not fields:
        raise ValueError("name at least one secret-bearing field")
    return {RETURNS_SECRET_META_KEY: True, SECRET_FIELDS_META_KEY: list(fields)}


def stamp_secret_bearing(tools: Iterable[Any]) -> None:
    """Check each declaration against its output schema and stamp the properties."""
    for tool in tools:
        fields = declared_secret_fields(tool)
        if fields and (getattr(tool, "meta", None) or {}).get(VENDOR_OUTPUT_META_KEY):
            raise ValueError(
                f"tool {tool.name!r}: an answer without a schema can declare no "
                "secret_bearing field"
            )
        for field in fields:
            props = schema_properties(getattr(tool, "output_schema", None))
            if field not in props:
                raise SecretBearingDeclarationError(tool.name, field)
            props[field]["x-secret-bearing"] = True


#: No field of the answer is stated as an identifier.
_NOTHING = PlainPlaces()


def _keep(value: Any, fields: tuple[str, ...], plain: PlainPlaces = _NOTHING) -> Any:
    """Sanitize ``value`` but leave top-level ``fields`` of a mapping in place."""
    if (
        isinstance(value, dict)
        and set(value) == {"result"} - set(fields)
        and isinstance(value["result"], str)
    ):
        # A tool that answers with a text: its text block is read the same way.
        return {"result": _text(value["result"], fields, plain.field("result"))}
    if not fields or not isinstance(value, dict):
        return sanitize_tool_response(value, plain=plain)
    kept = {name: value[name] for name in fields if name in value}
    clean = sanitize_tool_response(
        {k: v for k, v in value.items() if k not in kept}, plain=plain
    )
    return {**clean, **kept}


class SecretRedactionMiddleware(Middleware):
    """Redacts every served tool result and error; a connector cannot opt out.

    It also bounds each answer, because it holds the form that is sent.
    """

    def __init__(
        self,
        max_answer_bytes: int = MAX_ANSWER_BYTES,
        plain: PlainTable | None = None,
    ) -> None:
        self.plain = plain or PlainTable()
        self._limit = max_answer_bytes
        # Read before the first call: a wrong setting stops the start and never
        # takes the answer from a write that has already run.
        self._characters = min(answer_characters(), max_answer_bytes)

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: Any,
    ) -> ToolResult:
        name = context.message.name
        plain = self.plain.of(name)
        arguments = context.message.arguments or {}
        server = context.fastmcp_context.fastmcp if context.fastmcp_context else None
        tool = (
            await dispatched_tool(server, context.message)
            if server is not None
            else None
        )
        meta = getattr(tool, "meta", None) or {}
        paths = meta.get(SECRET_ARGUMENTS_META_KEY) or ()
        secrets = secret_values(arguments, paths)
        try:
            wish, given = wish_of(tool, arguments)
        except RefusalError as error:
            raise ToolError(client_text(error)) from None
        if len(given) < len(arguments):
            message = context.message.model_copy(update={"arguments": given})
            context = context.copy(message=message)
        shown = mask_arguments(arguments, paths, secrets)
        try:
            with masking(secrets):
                result = await call_next(context)
        except Exception as error:
            message = sanitize_tool_response(mask_values(_said(error), secrets))
            refused = _refusal_of(error)
            _logger.warning(
                "tool_call_failed",
                extra={
                    "tool": name,
                    "arguments": sanitize_tool_response(shown),
                    "error": message,
                },
            )
            if refused is None:
                raise ToolError(message) from None
            # A refusal keeps its code and data; its words are redacted too.
            raise type(refused)(
                refused.error.code,
                str(
                    sanitize_tool_response(mask_values(refused.error.message, secrets))
                ),
                sanitize_tool_response(mask_values(refused.error.data, secrets)),
            ) from None
        if not isinstance(result, ToolResult) or isinstance(
            result, InputRequiredToolResult
        ):
            # A question carries no tool output, but it can name an argument.
            _mask_questions(result, secrets)
            return result
        fields = declared_secret_fields(tool) if tool is not None else ()
        structured = mask_values(result.structured_content, secrets)
        content = [
            block.model_copy(
                update={
                    "text": mask_values(
                        _text(block.text, fields, plain, _is_wrapped(tool)), secrets
                    )
                }
            )
            if isinstance(block, mt.TextContent)
            else block
            for block in result.content
        ]
        cut = None
        if not result.is_error and not own_page(tool):
            structured, content, cut = _parted(
                structured, content, fields, self._characters, wish, plain
            )
        if not result.is_error:
            vendor = meta.get(VENDOR_OUTPUT_META_KEY) == "vendor"
            limit = min(self._limit, _VENDOR_LIMIT) if vendor else self._limit
            clean = cut and _too_long(cut, tool)
            clean = clean or _bounded(content, structured, fields, limit, tool, plain)
            if clean is not None:
                _logger.info(
                    "tool_call",
                    extra={
                        "tool": name,
                        "arguments": sanitize_tool_response(shown),
                        "result": clean,
                    },
                )
                return ToolResult(
                    content=[mt.TextContent(type="text", text=clean)],
                    meta={**(result.meta or {}), "reason": "answer_over_limit"},
                    is_error=True,
                )
        _logger.info(
            "tool_call",
            extra={
                "tool": name,
                "arguments": sanitize_tool_response(shown),
                "result": _keep(structured, ()),
            },
        )
        return ToolResult(
            content=content,
            structured_content=_keep(structured, fields, plain)
            if structured is not None
            else None,
            meta=result.meta,
            is_error=result.is_error,
        )


def _is_wrapped(tool: Any) -> bool:
    """Whether the structured form holds the answer of ``tool`` under ``result``."""
    schema = getattr(tool, "output_schema", None) or {}
    return bool(schema.get("x-fastmcp-wrap-result"))


def _said(error: Exception) -> str:
    """The words of an error; a client that was not built says why it was refused."""
    if "Failed to resolve dependency" in str(error):
        cause: BaseException | None = error
        while cause is not None:
            if isinstance(cause, RefusalError):
                return f"{cause.reason}: {cause}"
            cause = cause.__cause__ or cause.__context__
    return str(error)


def _parted(
    structured: Any,
    content: list[Any],
    fields: tuple[str, ...],
    limit: int,
    wish: Wish,
    plain: PlainPlaces = _NOTHING,
) -> tuple[Any, list[Any], tuple[int, int] | None]:
    """The answer within ``limit`` characters; at the end its size when nothing fits."""
    texts = [block for block in content if isinstance(block, mt.TextContent)]
    rest = [block for block in content if not isinstance(block, mt.TextContent)]
    size = sum(len(block.text) for block in texts)
    if structured is not None:
        value = _keep(structured, fields, plain)
        size = max(size, len(json.dumps(value, ensure_ascii=False)))
    if size <= limit and not wish.stated:
        return structured, content, None
    if structured is not None:
        alone = value.get("result") if set(value) == {"result"} else None
        if isinstance(alone, str):
            # A tool that answers with a text: both forms hold it.
            said = text_part(alone, limit, wish)
            if said is None:
                return structured, content, (size, limit)
            return (
                {"result": said},
                [mt.TextContent(type="text", text=said), *rest],
                None,
            )
        part = part_of(value, limit, wish)
        if part is None:
            return structured, content, (size, limit)
        if part is value and size <= limit:
            return structured, content, None
        text = json.dumps(part, ensure_ascii=False, separators=(",", ":"))
        return part, [mt.TextContent(type="text", text=text), *rest], None
    said = None
    if len(texts) == 1:
        try:
            document = json.loads(texts[0].text)
        except ValueError:
            said = text_part(texts[0].text, limit, wish)
        else:
            part = part_of(document, limit, wish)
            if part is not None:
                said = json.dumps(part, ensure_ascii=False, separators=(",", ":"))
    if said is None:
        return structured, content, (size, limit)
    return structured, [mt.TextContent(type="text", text=said), *rest], None


def _too_long(cut: tuple[int, int], tool: Any) -> str:
    """What the caller reads of an answer that no cut between two records makes fit."""
    said = (
        f"the call ran; its answer of {cut[0]} characters is over the limit of "
        f"{cut[1]} and holds no list of records that can be cut; "
    )
    if getattr(getattr(tool, "annotations", None), "read_only_hint", False):
        return said + _smaller(tool)
    return said + "do not repeat it"


def _smaller(tool: Any) -> str:
    """How the caller of a read asks for less, from the arguments of the tool."""
    schema = getattr(tool, "parameters", None) or {}
    names = [
        name
        for name, form in (schema.get("properties") or {}).items()
        if not chooses_a_part(name, form)
        and _ASKS_FOR_LESS & set(name.lower().split("_"))
    ]
    if not names:
        return "the tool has no argument that asks for less"
    return "ask for less with " + ", ".join(names[:8])


def _bounded(
    content: list[Any],
    structured: Any,
    fields: tuple[str, ...],
    limit: int,
    tool: Any,
    plain: PlainPlaces = _NOTHING,
) -> str | None:
    """The error text of an answer over the limit; ``None`` within it."""
    text = sum(
        len(block.text.encode("utf-8"))
        for block in content
        if isinstance(block, mt.TextContent)
    )
    shaped = 0
    if structured is not None:
        shaped = len(json.dumps(_keep(structured, fields, plain)).encode("utf-8"))
    size = max(text, shaped)
    if size <= limit:
        return None
    said = f"the call ran; its answer of {size} bytes is over the limit of {limit}; "
    if getattr(getattr(tool, "annotations", None), "read_only_hint", False):
        return said + _smaller(tool)
    return said + "do not repeat it"


def _mask_questions(result: Any, secrets: frozenset[str]) -> None:
    """Mask the words of each question; the ``request_state`` stays as it is."""
    asked = getattr(result, "input_required", None)
    asked = result if asked is None else asked
    for request in (getattr(asked, "input_requests", None) or {}).values():
        params: Any = getattr(request, "params", None)
        if message := getattr(params, "message", None):
            params.message = mask_values(message, secrets)


def _text(
    text: str,
    fields: tuple[str, ...],
    plain: PlainPlaces = _NOTHING,
    wrapped: bool = False,
) -> str:
    """Sanitize one text block; a JSON document is redacted by field name."""
    try:
        document = json.loads(text)
    except ValueError:
        return str(sanitize_tool_response(text))
    if isinstance(document, dict | list):
        if wrapped and not (isinstance(document, dict) and set(document) == {"result"}):
            plain = plain.field("result")  # The text can hold the bare answer.
        return json.dumps(_keep(document, fields, plain), separators=(",", ":"))
    return str(sanitize_tool_response(text))


def install(
    mcp: Any,
    *,
    max_answer_bytes: int = MAX_ANSWER_BYTES,
    plain_fields: Mapping[str, Collection[str]] | None = None,
    plain_types: Mapping[str, str] | None = None,
) -> None:
    """Install the middleware and validate declarations at server build."""

    async def read() -> tuple[list[Any], PlainTable]:
        tools = await _list_tools(mcp)
        return tools, await plain_table(tools, plain_fields or {}, plain_types or {})

    with ThreadPoolExecutor(max_workers=1) as pool:
        tools, plain = pool.submit(asyncio.run, read()).result()
    stamp_secret_bearing(tools)
    mcp.add_transform(OfferAnswerParts())
    mcp.add_middleware(SecretRedactionMiddleware(max_answer_bytes, plain))


def plain_table_of(mcp: Any) -> PlainTable:
    """The identifiers by which ``mcp`` masks its answers; the checks read the same."""
    return next(
        (m.plain for m in mcp.middleware if isinstance(m, SecretRedactionMiddleware)),
        PlainTable(),
    )


async def _list_tools(mcp: Any) -> list[Any]:
    # The build-time scan is internal: it carries no caller, so it must not run
    # through the served-security middleware that refuses an anonymous request.
    return list(await mcp.list_tools(run_middleware=False))
