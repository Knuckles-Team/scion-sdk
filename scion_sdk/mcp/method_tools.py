"""One typed, annotated MCP tool per API operation of a connector's client class.

SCION-CONNECTOR-CONTROL-R020 makes this the connector standard: every public
operation of the connector's API client (``client_cls``) is served as its own
MCP tool. A fleet gateway scales the large catalog through lazy ``find`` and
load, so no operation is folded behind an ``action`` string.

For each operation the tool carries:

* **Name** ``<prefix>_<operation>`` (no doubled prefix), stable snake_case.
  ``<operation>`` is the client method name, or the manifest entry's ``name``.
* **Input schema** from the operation manifest (OpenAPI ``parameters`` and
  ``requestBody``) when the connector ships one, otherwise from the client
  method's signature and type hints (for a bare ``**kwargs`` method, from the
  one Pydantic model it validates its keywords through). Required parameters stay required;
  optional ones default. A bare ``**kwargs`` method, or one whose types cannot
  form a schema, takes one ``params_json`` object and is recorded on the server
  under :data:`UNTYPED_TOOLS_ATTRIBUTE` so the debt stays visible.
* **Description** from the manifest summary or the method docstring.
* **Annotations** from the HTTP verb: GET/HEAD are read-only and idempotent;
  PUT and DELETE are idempotent; DELETE is destructive; every non-GET verb is
  not read-only. The verb comes from the manifest, an ``__http_method__``
  attribute, a ``VERB /path`` docstring line, or the single verb the method
  body sends; without one, name tokens classify the operation.

A destructive operation asks the connected caller to confirm through
:func:`scion_sdk.mcp.context.ctx_confirm_destructive` before the
client is called (SCION-CONNECTOR-CONTROL-R026.1).
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from functools import partial
from types import UnionType
from typing import Any, Union, get_args, get_origin, get_type_hints

from mcp.types import ToolAnnotations

from scion_sdk.mcp._method_introspect import (
    _derive_domains,
    _domain_methods,
    _manifest_index,
    _tool_name,
    operation_tool_names,
    operation_verb,
)
from scion_sdk.mcp._method_invoke import _typed_tool, _untyped_tool, jsonable_result
from scion_sdk.mcp._method_params import (
    _json_return,
    _manifest_parameters,
    _method_parameters,
    _ParamShape,
)
from scion_sdk.mcp.action_dispatch import is_destructive_action
from scion_sdk.mcp.destructive import is_declared_destructive
from scion_sdk.mcp.secret_arguments import secret_arguments_meta
from scion_sdk.mcp.secret_redaction import VENDOR_OUTPUT_META_KEY

__all__ = [
    "GATED_TAG",
    "GRANULAR_TAG",
    "OPERATION_TAG",
    "UNTYPED_TOOLS_ATTRIBUTE",
    "jsonable_result",
    "operation_annotations",
    "operation_effect",
    "operation_tool_names",
    "operation_verb",
    "register_method_tools",
]

#: Tag stamped on every operation tool and every compatibility action tool.
GRANULAR_TAG = "granular"
#: Tag stamped on every served tool, held back from a default session view.
GATED_TAG = "gated"
#: Tag stamped on every per-operation tool.
OPERATION_TAG = "operation"
#: Server attribute recording operation tools that fell back to ``params_json``.
UNTYPED_TOOLS_ATTRIBUTE = "_untyped_operation_tools"

_READ_TOKENS = frozenset(
    {"get", "list", "search", "read", "fetch", "find", "query", "count", "ping"}
)


def operation_annotations(
    name: str,
    verb: str | None,
    *,
    title: str | None = None,
    declared_destructive: bool = False,
    approval_required: bool = False,
) -> ToolAnnotations:
    """MCP tool annotations for one operation, from its HTTP verb or name tokens.

    An owner-approved tool is annotated destructive even without a
    destructive verb or name tokens (SCION-SCM-R003.3). An explicit
    declaration beats the verb: a GET declared destructive is not read-only
    and not idempotent (verb is not effect).
    """
    destructive = (
        declared_destructive
        or verb == "DELETE"
        or is_destructive_action(name)
        or approval_required
    )
    if verb is None:
        read_only = name.split("_", 1)[0] in _READ_TOKENS and not destructive
        idempotent = True if read_only else None
    else:
        declared = declared_destructive or approval_required
        read_only = verb in ("GET", "HEAD") and not declared
        idempotent = verb in ("GET", "HEAD", "PUT", "DELETE") and not declared
    return ToolAnnotations(
        title=title or name.replace("_", " ").capitalize(),
        read_only_hint=read_only,
        destructive_hint=False if read_only else destructive,
        idempotent_hint=idempotent,
        open_world_hint=True,
    )


def operation_effect(annotations: ToolAnnotations, verb: str | None) -> str | None:
    """The explicit effect a served operation tool declares, when exact.

    ``read`` and ``destructive`` follow the annotations; ``write`` is stated
    only for a POST, PUT or PATCH operation whose name carries no effect token.
    A hand-written tool with no verb and no read or destructive annotation
    states nothing, so the certification flags it.
    """
    if annotations.read_only_hint:
        return "read"
    if annotations.destructive_hint:
        return "destructive"
    if verb in ("POST", "PUT", "PATCH"):
        return "write"
    return None


def _needs_owner_approval(name: str, verb: str | None) -> bool:
    """Whether a merge or arm-merge method must carry ``owner_approval_required``.

    A method whose name holds the ``merge`` token must be flagged, unless it
    is a read (a read verb, or a read name token) or starts with ``cancel_``
    or ``disable_`` (SCION-SCM-R003.3).
    """
    if name.startswith(("cancel_", "disable_")):
        return False
    if verb in ("GET", "HEAD"):
        return False
    if "merge" not in name.casefold().split("_"):
        return False
    return name.split("_", 1)[0] not in _READ_TOKENS


def _description(method: Callable[..., Any], operation: Mapping[str, Any]) -> str:
    text = operation.get("summary") or operation.get("description")
    if not text:
        text = inspect.getdoc(method)
    return str(text or f"Invoke the {method.__name__} operation.").strip()


def _build_tool(
    *,
    method_name: str,
    method: Callable[..., Any],
    get_client: Any,
    operation: Mapping[str, Any],
    destructive: bool,
    coercer: Callable[[Any], Any],
    returns: Any,
    instances: Any = None,
    approval_required: bool = False,
) -> tuple[Callable[[], Callable[..., Any]] | None, Callable[..., Any]]:
    """``(typed-tool factory or None, untyped fallback)`` for one operation."""
    params = _manifest_parameters(operation)
    shape = _ParamShape(params) if params is not None else _method_parameters(method)
    untyped = _untyped_tool(
        method_name,
        get_client,
        destructive=destructive,
        coercer=coercer,
        instances=instances,
        approval_required=approval_required,
    )
    if shape is None:
        return None, untyped
    typed = partial(
        _typed_tool,
        method_name,
        get_client,
        shape,
        destructive=destructive,
        coercer=coercer,
        returns=returns,
        instances=instances,
        approval_required=approval_required,
        method=method,
    )
    return typed, untyped


def _register_tool(
    mcp: Any,
    options: dict[str, Any],
    tools: tuple[Callable[[], Callable[..., Any]] | None, Callable[..., Any]],
) -> bool:
    """Register the typed tool (built lazily), else the ``params_json`` one.

    Returns ``True`` when the typed tool registered.
    """
    typed, untyped = tools
    name = options["name"]
    try:
        if typed is None:
            raise TypeError("no typed parameters")
        mcp.tool(**options)(typed())
    except (TypeError, ValueError) as error:
        if name in _registered_names(mcp):
            raise ValueError(f"operation tool {name!r}: {error}") from error
        mcp.tool(**options)(untyped)
        return False
    return True


def _declared_read(
    tool_name: str,
    verb: str | None,
    operation: Mapping[str, Any],
    dangerous: bool,
) -> bool:
    """Whether the entry declares a POST that only reads, naming where the vendor says so."""
    source = operation.get("read_operation")
    if source is None:
        return False
    stated = isinstance(source, str) and bool(source.strip())
    if not stated or verb != "POST" or dangerous or operation.get("destructive"):
        raise ValueError(
            f"operation tool {tool_name!r}: read_operation takes the vendor source "
            "of a POST that only reads, on a tool not declared destructive or "
            "owner-approved"
        )
    return True


def _vendor_output(
    tool_name: str,
    method: Callable[..., Any],
    operation: Mapping[str, Any],
    typed_returns: bool,
) -> bool:
    """Whether the entry declares the answer as the vendor's own, without a schema."""
    output = operation.get("output")
    if output is None:
        return False
    if output != "vendor" or not typed_returns or not _returns_plain_json(method):
        raise ValueError(
            f"operation tool {tool_name!r}: output takes only 'vendor', on a method "
            "that returns plain JSON and a connector without a result_coercer"
        )
    return True


def _returns_plain_json(method: Callable[..., Any]) -> bool:
    try:
        returns = get_type_hints(method, include_extras=True).get("return", Any)
    except (NameError, TypeError):
        return False
    return _is_plain_json(returns)


def _is_plain_json(annotation: Any) -> bool:
    origin = get_origin(annotation)
    if origin in (dict, list, Union, UnionType):
        return all(_is_plain_json(each) for each in get_args(annotation))
    return annotation in (Any, object, str, int, float, bool, dict, list, type(None))


def _register_operation(
    mcp: Any,
    *,
    tool_name: str,
    method_name: str,
    method: Callable[..., Any],
    operation: Mapping[str, Any],
    domain: str,
    get_client: Any,
    coercer: Callable[[Any], Any],
    typed_returns: bool,
    instances: Any = None,
) -> bool:
    verb = operation_verb(method, operation)
    declared = is_declared_destructive(method)
    approval_required = bool(operation.get("owner_approval_required"))
    reads = _declared_read(tool_name, verb, operation, declared or approval_required)
    effective_name = str(operation.get("name") or method_name)
    if _needs_owner_approval(effective_name, verb) and not approval_required:
        raise ValueError(
            f"operation tool {tool_name!r}: TOOL_APPROVAL_FLAG_MISSING — merge or "
            "arm-merge methods must set owner_approval_required on their "
            "manifest entry"
        )
    options: dict[str, Any] = {
        "name": tool_name,
        "description": _description(method, operation),
        "tags": {domain, OPERATION_TAG, GRANULAR_TAG, GATED_TAG},
        "annotations": operation_annotations(
            method_name,
            verb,
            declared_destructive=declared,
            approval_required=approval_required,
        ),
    }
    if reads:
        options["annotations"] = ToolAnnotations(
            title=options["annotations"].title,
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=True,
        )
    annotations = options["annotations"]
    options["meta"] = {"effect": operation_effect(annotations, verb)}
    if reads:
        # A reviewer of the pack sees why a POST is a read.
        options["meta"]["scion/readOperation"] = operation["read_operation"]
    if approval_required:
        options["meta"]["owner_approval_required"] = True
    vendor = _vendor_output(tool_name, method, operation, typed_returns)
    if vendor:
        options["meta"][VENDOR_OUTPUT_META_KEY] = "vendor"
    if secret := operation.get("secret_arguments"):
        options["meta"] |= secret_arguments_meta(*secret)
    tools = _build_tool(
        method_name=method_name,
        method=method,
        get_client=get_client,
        operation=operation,
        destructive=not reads
        and (
            declared
            or verb == "DELETE"
            or is_destructive_action(method_name, operation)
        ),
        coercer=coercer,
        returns=_json_return(method) if typed_returns and not vendor else Any,
        instances=instances,
        approval_required=approval_required,
    )
    return _register_tool(mcp, options, tools)


def register_method_tools(
    mcp: Any,
    client_cls: type,
    get_client: Any,
    *,
    prefix: str,
    manifest: list[dict[str, Any]] | None = None,
    result_coercer: Callable[[Any], Any] | None = None,
    instances: Any = None,
) -> list[str]:
    """Register one typed, annotated MCP tool per public method of ``client_cls``.

    Each tool is named ``<prefix>_<method>`` (or ``<prefix>_<name>`` from its
    manifest entry), tagged with a domain derived from the method's defining
    class, :data:`OPERATION_TAG`, :data:`GRANULAR_TAG` and :data:`GATED_TAG`.
    ``manifest`` entries (``{method, http, name?, summary?, parameters?,
    requestBody?}``) supply the OpenAPI schema and verb; otherwise the method
    signature and type hints do. ``get_client`` is called fresh on every
    invocation (synchronous or returning an awaitable). ``result_coercer``
    shapes each client return value; :func:`jsonable_result` is the default.

    ``instances``, when given, advertises an optional ``instance`` argument
    on every registered tool; a named instance resolves its client through
    the connector's :class:`~scion_sdk.config.instances.ConnectorInstances`
    instead of the default client (SCION-CENTRALIZED-CAPABILITIES-R050).

    Skips methods defined only on a base-infrastructure class (auth,
    pagination, retry machinery -- never a real operation). A destructive
    operation is gated behind a live caller's confirmation.

    Returns:
        The registered tool names, in method-iteration order.

    Raises:
        ValueError: a manifest entry is malformed, a tool name collides with
            one already registered on ``mcp``, or a merge or arm-merge method
            lacks the ``owner_approval_required`` flag
            (``TOOL_APPROVAL_FLAG_MISSING``, SCION-SCM-R003.3).
    """
    coercer = result_coercer or jsonable_result
    operations = _manifest_index(manifest)
    owners = _domain_methods(client_cls)
    domains = _derive_domains(owners)
    untyped: set[str] = set(getattr(mcp, UNTYPED_TOOLS_ATTRIBUTE, set()))
    existing = _registered_names(mcp)
    registered: list[str] = []
    for method_name in owners:
        operation = operations.get(method_name, {})
        tool_name = _tool_name(str(operation.get("name") or method_name), prefix)
        if tool_name in existing:
            raise ValueError(f"operation tool name collides: {tool_name!r}")
        typed = _register_operation(
            mcp,
            tool_name=tool_name,
            method_name=method_name,
            method=getattr(client_cls, method_name),
            operation=operation,
            domain=domains[method_name],
            get_client=get_client,
            coercer=coercer,
            typed_returns=result_coercer is None,
            instances=instances,
        )
        if not typed:
            untyped.add(tool_name)
        existing.add(tool_name)
        registered.append(tool_name)
    setattr(mcp, UNTYPED_TOOLS_ATTRIBUTE, untyped)
    return registered


def _registered_names(mcp: Any) -> set[str]:
    provider = getattr(mcp, "_local_provider", None)
    components = getattr(provider, "_components", None)
    if not isinstance(components, dict):
        return set()
    return {
        str(getattr(value, "name", ""))
        for key, value in components.items()
        if str(key).startswith("tool:")
    }
