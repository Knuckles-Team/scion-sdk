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
* **Annotations** from the stated HTTP verb: GET, HEAD, OPTIONS, PROPFIND, REPORT
  and QUERY are reads, every other verb is destructive. The verb is stated by the manifest, an
  ``__http_method__`` attribute or a ``VERB /path`` docstring line. The name and
  the source of a method never classify it; an operation that states nothing
  is served with the question and carries :data:`UNRESOLVED_META_KEY`.

A destructive operation calls its client only with an approval that the serving gate
redeemed (:func:`scion_sdk.mcp.confirmation.confirm_this_call`,
SCION-CONNECTOR-CONTROL-R994.2).
"""

from __future__ import annotations

import inspect
import logging
from collections.abc import Callable, Collection, Iterable, Mapping
from functools import partial
from types import UnionType
from typing import Any, Union, get_args, get_origin, get_type_hints

from fastmcp.tools import Tool
from mcp.types import ToolAnnotations

from scion_sdk.mcp._method_introspect import (
    CONTRADICTED,
    GRAPHQL_BY_GET,
    NOT_STATED,
    OPERATION_TAG,
    READ_VERBS,
    VERB_CHOSEN,
    VERB_UNKNOWN,
    WRITE_VERBS,
    OperationVerb,
    _caller_chooses_verb,
    _derive_domains,
    _domain_methods,
    _manifest_index,
    _tool_name,
    operation_tool_names,
    operation_verb,
    operation_words,
    resolve_verb,
    top_package,
)
from scion_sdk.mcp._method_invoke import _typed_tool, _untyped_tool, jsonable_result
from scion_sdk.mcp._method_params import (
    _json_return,
    _manifest_parameters,
    _method_parameters,
    _ParamShape,
)
from scion_sdk.mcp._own_tools import record_own_tool
from scion_sdk.mcp.consequences import stated_row
from scion_sdk.mcp.declared_effects import (
    CONSEQUENCES_META_KEY,
    calling_package,
    declared_consequences,
    declared_effects,
    declared_verb_arguments,
)
from scion_sdk.mcp.destructive import is_declared_destructive
from scion_sdk.mcp.plain_writes import (
    WRITE_CODES,
    WRITE_NOT_STATED,
    PlainWrite,
    closed,
    plain_writes,
    settled_write,
)
from scion_sdk.mcp.secret_arguments import plain_arguments_meta, secret_arguments_meta
from scion_sdk.mcp.secret_redaction import VENDOR_OUTPUT_META_KEY

__all__ = [
    "APPROVAL_FLAG_MISSING",
    "EFFECT_NOT_STATED",
    "GATED_TAG",
    "GRANULAR_TAG",
    "OPERATION_TAG",
    "UNRESOLVED_META_KEY",
    "UNRESOLVED_REASON_META_KEY",
    "UNTYPED_TOOLS_ATTRIBUTE",
    "jsonable_result",
    "misstated_tools",
    "operation_annotations",
    "operation_effect",
    "operation_tool_names",
    "operation_verb",
    "register_method_tools",
    "resolve_verb",
]

logger = logging.getLogger(__name__)

#: ``EFFECTS`` states less than the verb the operation states or lets a caller choose.
DECLARED_BELOW_VERB = "EFFECT_DECLARED_BELOW_VERB"
#: Nobody states the effect of the tool.
EFFECT_NOT_STATED = NOT_STATED
#: A merge method without ``owner_approval_required``; its tool needs the approval.
APPROVAL_FLAG_MISSING = "TOOL_APPROVAL_FLAG_MISSING"
#: The reasons a release is refused for: a statement of the connector is wrong.
_MISSTATED = WRITE_CODES | {CONTRADICTED, DECLARED_BELOW_VERB, APPROVAL_FLAG_MISSING}
#: The strictest last.
_EFFECT_ORDER = ("read", "write", "destructive")

#: Tool meta of an operation whose statements do not settle its effect.
UNRESOLVED_META_KEY = "effect_unresolved"
#: Tool meta with the reason code of an effect that is not settled.
UNRESOLVED_REASON_META_KEY = "effect_unresolved_reason"
#: Tool meta that says what speaks against a stated write.
UNRESOLVED_DOUBT_META_KEY = "scion/effectDoubt"
#: Tag stamped on every operation tool and every compatibility action tool.
GRANULAR_TAG = "granular"
#: Tag stamped on every served tool, held back from a default session view.
GATED_TAG = "gated"
#: Server attribute recording operation tools that fell back to ``params_json``.
UNTYPED_TOOLS_ATTRIBUTE = "_untyped_operation_tools"

#: First words a merge method may carry without the approval flag. They never
#: classify an effect.
_READ_TOKENS = frozenset(
    {"get", "list", "search", "read", "fetch", "find", "query", "count", "ping"}
)


def operation_annotations(
    name: str,
    verb: str | None,
    *,
    title: str | None = None,
    declared_destructive: bool = False,
    declared_effect: str | None = None,
) -> ToolAnnotations:
    """MCP tool annotations for one operation, from its HTTP verb and never its name.

    GET, HEAD, OPTIONS, PROPFIND, REPORT and QUERY are reads; every other verb, and a verb nobody knows,
    changes the other system (SCION-CONNECTOR-CONTROL-R960.1). An explicit
    declaration beats the verb: a GET declared destructive is not read-only and
    not idempotent, and a POST declared ``read`` is a read. An effect that nobody
    states has the hints of a destructive one, so that the call asks.
    """
    effect = _effect(verb, declared_destructive, declared_effect) or "destructive"
    return ToolAnnotations(
        title=title or name.replace("_", " ").capitalize(),
        read_only_hint=effect == "read",
        destructive_hint=effect == "destructive",
        idempotent_hint=True if effect == "read" else None,
        open_world_hint=True,
    )


def _verb_effect(verb: str | None) -> str | None:
    """What an HTTP verb settles alone: a read and a DELETE, and nothing else."""
    if verb in READ_VERBS:
        return "read"
    return "destructive" if verb == "DELETE" else None


def _effect(
    verb: str | None, declared_destructive: bool, declared_effect: str | None
) -> str | None:
    if declared_destructive:
        return "destructive"
    return declared_effect or _verb_effect(verb)


def operation_effect(
    verb: str | None,
    *,
    declared_destructive: bool = False,
    declared_effect: str | None = None,
) -> str | None:
    """The effect a served operation tool states, or ``None`` when nobody knows it.

    The tool of an unknown effect is still served with the question of a
    destructive one; it states no effect, so no reader takes it for a read
    (SCION-CONNECTOR-CONTROL-R960.8).
    """
    return _effect(verb, declared_destructive, declared_effect)


def _needs_owner_approval(name: str, verb: str | None) -> bool:
    """Whether a merge or arm-merge method must carry ``owner_approval_required``.

    A method whose name holds the ``merge`` token must be flagged, unless it
    is a read (a read verb, or a read name token) or starts with ``cancel_``
    or ``disable_`` (SCION-SCM-R003.3).
    """
    if name.startswith(("cancel_", "disable_")):
        return False
    if verb in READ_VERBS:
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
    writes: bool,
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
        writes=writes,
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
        writes=writes,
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
        function = typed()
        mcp.tool(**options)(function)
    except (TypeError, ValueError) as error:
        if name in _registered_names(mcp):
            raise ValueError(f"operation tool {name!r}: {error}") from error
        mcp.tool(**options)(untyped)
        record_own_tool(untyped, options["meta"]["effect"])
        return False
    record_own_tool(function, options["meta"]["effect"])
    return True


def _declared_read(
    tool_name: str,
    resolved: OperationVerb,
    operation: Mapping[str, Any],
    dangerous: bool,
) -> bool:
    """Whether the entry declares a POST that only reads, naming where the vendor says so."""
    source = operation.get("read_operation")
    if source is None:
        return False
    named = isinstance(source, str) and bool(source.strip())
    fits = resolved.verb in ("POST", None) or bool(resolved.reason)
    if not named or not fits or dangerous or operation.get("destructive"):
        raise ValueError(
            f"operation tool {tool_name!r}: read_operation takes the vendor source "
            "of a POST that only reads, on a tool not declared destructive or "
            "owner-approved"
        )
    return True


def _declaration_below_verb(
    stated: str | None, resolved: OperationVerb, *, reasoned: bool, chosen: bool
) -> bool:
    """Whether a declaration lowers a request the operation states or leaves open.

    Only a reasoned read of a stated POST may, and only while the caller cannot
    choose another verb or the document of a GraphQL request.
    """
    if not reasoned and stated not in ("read", "write"):
        return False
    never = (CONTRADICTED, GRAPHQL_BY_GET, VERB_CHOSEN, VERB_UNKNOWN)
    if chosen or resolved.reason in never:
        return True
    if resolved.verb == "DELETE":
        return not reasoned
    return resolved.verb in WRITE_VERBS and stated == "read" and not reasoned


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


def _argument_meta(
    tool_name: str, method: Callable[..., Any], operation: Mapping[str, Any]
) -> dict[str, Any]:
    """The secret and the plain arguments that the operation states.

    Raises:
        ValueError: a plain argument is no parameter of the operation.
    """
    secret = operation.get("secret_arguments")
    plain = operation.get("plain_arguments")
    meta = {} if secret is None else secret_arguments_meta(*secret)
    if plain is None:
        return meta
    parameters = inspect.signature(method).parameters
    known = {
        *parameters,
        *(str(p.get("name")) for p in operation.get("parameters", ())),
    }
    # A free body has names that nobody declares.
    free = any(p.kind is p.VAR_KEYWORD for p in parameters.values())
    unknown = [path for path in plain if str(path).split(".")[0] not in known]
    if unknown and not free:
        raise ValueError(
            f"operation tool {tool_name!r}: plain_arguments names no parameter: "
            + ", ".join(map(str, unknown))
        )
    return meta | plain_arguments_meta(*plain, secret=secret or ())


def _given_schema(
    build: Callable[..., Any], operation: Mapping[str, Any]
) -> Mapping[str, Any] | None:
    """The input schema that the caller of this tool will see; ``None`` without types."""
    typed, _ = build(destructive=True, writes=True)
    if typed is None:
        return None
    try:
        given = Tool.from_function(typed()).parameters
    except (TypeError, ValueError):
        return None
    # A type of the signature drops a field that it does not list; a manifest does not.
    return closed(given) if _manifest_parameters(operation) is None else given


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
    stated: str | None = None,
    why: PlainWrite | None = None,
    consequences: list[str] | None = None,
    named: Collection[str] = (),
    asked_about: Collection[str] = (),
) -> bool:
    resolved = resolve_verb(method, operation, asked_about=asked_about)
    verb, reason = resolved.verb, resolved.reason
    declared = is_declared_destructive(method) or bool(operation.get("destructive"))
    effective_name = str(operation.get("name") or method_name)
    flagged = bool(operation.get("owner_approval_required"))
    # The start never fails on a missing flag: the tool needs the approval all the same.
    unflagged = not flagged and _needs_owner_approval(effective_name, verb)
    approval_required = flagged or unflagged
    stated = None if unflagged else stated
    dangerous = declared or approval_required
    reads = _declared_read(tool_name, resolved, operation, dangerous)
    if declared and stated not in (None, "destructive"):
        raise ValueError(
            f"operation tool {tool_name!r}: EFFECTS states {stated!r} and the method "
            "is declared destructive; keep one of the two"
        )
    chosen = _caller_chooses_verb(method, operation, asked_about)
    if _declaration_below_verb(stated, resolved, reasoned=reads, chosen=chosen):
        # The start never fails on a doubtful verb: the tool asks, the check names it.
        stated, reads = None, False
        reason = reason if reason == CONTRADICTED else DECLARED_BELOW_VERB
    elif reads:
        stated = "read"
    effect = operation_effect(
        verb, declared_destructive=declared, declared_effect=stated
    )
    vendor = _vendor_output(tool_name, method, operation, typed_returns)
    build = partial(
        _build_tool,
        method_name=method_name,
        method=method,
        get_client=get_client,
        operation=operation,
        coercer=coercer,
        returns=_json_return(method) if typed_returns and not vendor else Any,
        instances=instances,
        approval_required=approval_required,
    )
    doubt = ""
    # A write that nobody confirmed asks: one rule, whatever verb the operation states.
    weighs = verb in WRITE_VERBS or stated == "write"
    if weighs and effect != "read" and not declared and reason in ("", NOT_STATED):
        effect, reason, doubt = settled_write(
            verb,
            stated="destructive" if approval_required else stated,
            why=why,
            words=operation_words(tool_name, method, operation),
            schema=_given_schema(build, operation)
            if stated == "write" and why
            else None,
            consequences=[*(consequences or ()), *named],
        )
        stated = effect
    options: dict[str, Any] = {
        "name": tool_name,
        "description": _description(method, operation),
        "tags": {domain, OPERATION_TAG, GRANULAR_TAG, GATED_TAG},
        "annotations": operation_annotations(
            method_name,
            verb,
            declared_destructive=declared,
            # What nobody states has the hints of a destructive tool.
            declared_effect=effect or "destructive",
        ),
    }
    options["meta"] = {"effect": effect}
    if doubt:
        options["meta"][UNRESOLVED_DOUBT_META_KEY] = doubt
    if unflagged:
        options["meta"][UNRESOLVED_META_KEY] = True
        options["meta"][UNRESOLVED_REASON_META_KEY] = APPROVAL_FLAG_MISSING
    elif reason and stated is None and not declared:
        options["meta"][UNRESOLVED_META_KEY] = True
        options["meta"][UNRESOLVED_REASON_META_KEY] = reason
    if reads:
        # A reviewer of the pack sees why a POST is a read.
        options["meta"]["scion/readOperation"] = operation["read_operation"]
    if approval_required:
        options["meta"]["owner_approval_required"] = True
    if vendor:
        options["meta"][VENDOR_OUTPUT_META_KEY] = "vendor"
    if consequences is not None:
        options["meta"][CONSEQUENCES_META_KEY] = consequences
    options["meta"] |= _argument_meta(tool_name, method, operation)
    tools = build(destructive=effect in (None, "destructive"), writes=effect != "read")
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
        ValueError: a manifest entry is malformed, or a tool name collides with
            one already registered on ``mcp``.
    """
    coercer = result_coercer or jsonable_result
    operations = _manifest_index(manifest)
    owners = _domain_methods(client_cls)
    domains = _derive_domains(owners)
    untyped: set[str] = set(getattr(mcp, UNTYPED_TOOLS_ATTRIBUTE, set()))
    existing = _registered_names(mcp)
    # The client class may come from another package than the connector.
    packages = (calling_package(), top_package(client_cls))
    stated: dict[str, str] = {}
    for package in filter(None, packages):
        for name, effect in declared_effects(package).items():
            stated[name] = max(
                stated.get(name, effect), effect, key=_EFFECT_ORDER.index
            )
    reasons: dict[str, PlainWrite] = {}
    named: dict[str, list[str]] = {}
    asked_about: dict[str, frozenset[str]] = {}
    for package in filter(None, packages):
        asked_about |= declared_verb_arguments(package)
        reasons |= plain_writes(package)
        for tool, consequences in declared_consequences(package).items():
            named[tool] = [*named.get(tool, ()), *consequences]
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
            stated=stated.get(tool_name),
            why=reasons.get(tool_name),
            consequences=stated_row(
                packages[0] or packages[1],
                client_cls,
                getattr(client_cls, method_name),
                operation,
            ),
            named=named.get(tool_name, ()),
            asked_about=asked_about.get(tool_name, ()),
        )
        if not typed:
            untyped.add(tool_name)
        existing.add(tool_name)
        registered.append(tool_name)
    setattr(mcp, UNTYPED_TOOLS_ATTRIBUTE, untyped)
    _warn_unresolved(mcp, registered)
    return registered


def misstated_tools(tools: Iterable[Any]) -> dict[str, str]:
    """The tools with a wrong statement about their effect, each with its reason code.

    Each is served and asks before it runs; a release is refused until the
    connector states one thing.
    """
    found = {
        str(tool.name): str((tool.meta or {}).get(UNRESOLVED_REASON_META_KEY))
        for tool in tools
    }
    return {name: code for name, code in sorted(found.items()) if code in _MISSTATED}


def _warn_unresolved(mcp: Any, names: list[str]) -> None:
    """One warning for each kind that counts and names the tools that ask to be safe."""
    marked = [
        tool
        for tool in _registered_tools(mcp)
        if tool.name in set(names) and (tool.meta or {}).get(UNRESOLVED_META_KEY)
    ]
    misstated = misstated_tools(marked)
    if misstated:
        logger.warning(
            "%d operation tool(s) have a wrong statement and ask before each call: %s",
            len(misstated),
            ", ".join(f"{name} ({code})" for name, code in misstated.items()),
        )
    left = {
        str(tool.name): (tool.meta or {}).get(UNRESOLVED_REASON_META_KEY)
        for tool in marked
        if tool.name not in misstated
    }
    writes = sorted(name for name, code in left.items() if code == WRITE_NOT_STATED)
    if writes:
        logger.warning(
            "%d operation tool(s) change something and nobody states that they only "
            "write, so each call asks: %s",
            len(writes),
            ", ".join(writes),
        )
    unknown = sorted(left.keys() - set(writes))
    if unknown:
        logger.warning(
            "%d operation tool(s) do not state their HTTP method and ask before each "
            "call; state it in the docstring or the manifest: %s",
            len(unknown),
            ", ".join(unknown),
        )


def _registered_tools(mcp: Any) -> list[Any]:
    provider = getattr(mcp, "_local_provider", None)
    components = getattr(provider, "_components", None)
    if not isinstance(components, dict):
        return []
    return [value for key, value in components.items() if str(key).startswith("tool:")]


def _registered_names(mcp: Any) -> set[str]:
    return {str(getattr(tool, "name", "")) for tool in _registered_tools(mcp)}
