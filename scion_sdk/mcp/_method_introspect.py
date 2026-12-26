"""Operation discovery, naming and stated HTTP verbs for :mod:`scion_sdk.mcp.method_tools`."""

from __future__ import annotations

import inspect
import os.path
import re
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import Any

#: Tag stamped on every per-operation tool.
OPERATION_TAG = "operation"
#: The safe methods of HTTP and of WebDAV: the standard says that they only read.
#: ``QUERY`` states a fixed GraphQL document that holds queries only (R960.19).
READ_VERBS = ("GET", "HEAD", "OPTIONS", "PROPFIND", "REPORT", "QUERY")
#: The strictest first. POST is last: it alone can be declared a read.
WRITE_VERBS = ("DELETE", "PATCH", "PUT", "POST")
_STRICTEST_FIRST = (*WRITE_VERBS, *READ_VERBS)
#: A default ``"query"`` names a kind of question and no method of a request.
_HTTP_METHODS = frozenset(_STRICTEST_FIRST) - {"QUERY"}
#: A ``VERB /path`` line; before a path, a word that is no known verb counts too.
_DOC_VERB = re.compile(
    rf"^\s*((?:{'|'.join(_STRICTEST_FIRST)})(?=\s+/)|[A-Z]{{2,}}(?=\s+/\S))",
    re.MULTILINE,
)
#: A ``Method: VERB`` line, the form of clients generated from an API description.
_DOC_METHOD = re.compile(r"^\s*Method:\s*([A-Z]{2,}\b.*)$", re.MULTILINE)
#: Parameters by which a caller names the HTTP method of the request.
VERB_PARAMETERS = frozenset(
    {"method", "verb", "http_method", "http_verb", "request_method"}
)
_QUOTED_WRITE = re.compile(r"""["'](POST|PUT|PATCH|DELETE)["']""", re.IGNORECASE)

#: Nothing states what the operation sends.
NOT_STATED = "EFFECT_NOT_STATED"
#: A stated verb that is none of the HTTP verbs the SDK knows.
VERB_UNKNOWN = "EFFECT_VERB_UNKNOWN"
#: A stated read whose caller chooses the HTTP method.
VERB_CHOSEN = "EFFECT_VERB_CHOSEN"
#: One statement says read, another says write.
CONTRADICTED = "EFFECT_VERB_CONTRADICTED"
#: A stated read at the address of a GraphQL server: its document says what it does.
GRAPHQL_BY_GET = "EFFECT_GRAPHQL_DOCUMENT"
_GRAPHQL_ADDRESS = re.compile(
    r"^\s*[A-Z]+\s+[^\s?]*(?:graphql|gql)/?(?:\?\S*)?\s*$", re.IGNORECASE | re.MULTILINE
)


@dataclass(frozen=True)
class OperationVerb:
    """The stated HTTP verb of an operation and, when it does not settle it, why."""

    #: The strictest stated verb; ``None`` when no statement settles it.
    verb: str | None = None
    #: The reason code of an effect that is not settled, else empty.
    reason: str = ""


def _defining_class(client_cls: type, name: str) -> type | None:
    """The class in ``client_cls``'s MRO that actually defines attribute ``name``."""
    for klass in client_cls.__mro__:
        if name in klass.__dict__:
            return klass
    return None


def _is_base_infra_class_name(name: str) -> bool:
    """Whether a class name follows the fleet's base-infra naming convention.

    Two conventions coexist across the connector fleet for the class holding
    auth/pagination/retry machinery (never a real API operation): a suffix
    (``ApiBase``) and a prefix (``BaseApiClient``). A leading underscore (a
    module-private class) is ignored before matching.
    """
    core = name.lstrip("_")
    return core.endswith("Base") or core.startswith("Base")


def _domain_methods(client_cls: type) -> dict[str, type]:
    """Public domain methods of ``client_cls`` mapped to their defining class.

    Excludes private names, anything inherited from ``object``, and
    base-infrastructure methods.
    """
    methods: dict[str, type] = {}
    for name in dir(client_cls):
        if name.startswith("_"):
            continue
        attr = getattr(client_cls, name, None)
        if not callable(attr) or isinstance(attr, type):
            continue
        owner = _defining_class(client_cls, name)
        if owner is None or owner is object:
            continue
        if _is_base_infra_class_name(owner.__name__):
            continue
        methods[name] = owner
    return methods


def _camel_to_snake(name: str) -> str:
    s = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)
    return re.sub(r"\W+", "_", s).strip("_").lower()


def _derive_domains(owners: dict[str, type]) -> dict[str, str]:
    """Map each method to a snake_case domain tag from its defining class name.

    Strips the longest common prefix shared by the domain classes (the
    service prefix) so e.g. ``DemoApiItems``/``DemoApiUsers`` -> ``items``/``users``.
    """
    class_names = sorted({owner.__name__ for owner in owners.values()})
    common = ""
    if len(class_names) > 1:
        common = os.path.commonprefix(class_names)
        ref = class_names[0]
        k = len(common)
        while k > 0 and not ref[k : k + 1].isupper():
            k -= 1
        common = ref[:k]
    domains: dict[str, str] = {}
    for method, owner in owners.items():
        remainder = owner.__name__[len(common) :] if common else owner.__name__
        domains[method] = _camel_to_snake(remainder) or _camel_to_snake(owner.__name__)
    return domains


def _tool_name(method_name: str, prefix: str) -> str:
    """Avoid a doubled prefix when the method is already named with it."""
    if method_name == prefix or method_name.startswith(f"{prefix}_"):
        return method_name
    return f"{prefix}_{method_name}"


def top_package(value: Any) -> str:
    """The top package a function or class is defined in."""
    return str(getattr(value, "__module__", "") or "").partition(".")[0]


def verb_word(field: Any) -> str:
    """The verb of ``DELETE /path`` or ``delete``: the first word in capitals."""
    return str(field).strip().partition(" ")[0].upper()


def _statements(
    method: Callable[..., Any], operation: Mapping[str, Any] | None
) -> list[list[str]]:
    """The verbs each source states: manifest, method attribute and docstring."""
    fields = ((operation or {}).get("http"), getattr(method, "__http_method__", None))
    found = [[verb_word(field)] for field in fields if field]
    text = inspect.getdoc(method) or ""
    lines = _DOC_VERB.findall(text)
    for line in _DOC_METHOD.findall(text):
        lines += re.findall(r"\b[A-Z]{2,}\b", line)
    return [*found, lines] if lines else found


def _caller_chooses_verb(
    method: Callable[..., Any],
    operation: Mapping[str, Any] | None,
    asked_about: Collection[str] = (),
) -> bool:
    """Whether an argument of the operation can name the HTTP method.

    An argument in ``asked_about`` is declared to be part of a question.
    """
    names = {
        str(entry.get(key, "")).casefold()
        for entry in (operation or {}).get("parameters") or []
        if isinstance(entry, Mapping)
        for key in ("name", "python_name")
    }
    naming = VERB_PARAMETERS - set(asked_about)
    if names & naming:
        return True
    try:
        parameters = inspect.signature(method).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.name.casefold() in naming
        or str(parameter.default).upper() in _HTTP_METHODS
        or _QUOTED_WRITE.search(str(parameter.annotation)) is not None
        for parameter in parameters
    )


def resolve_verb(
    method: Callable[..., Any],
    operation: Mapping[str, Any] | None = None,
    *,
    asked_about: Collection[str] = (),
) -> OperationVerb:
    """The verb the connector states for an operation, and why it may not settle it.

    Only statements count: the manifest ``http`` field, an ``__http_method__``
    attribute and the ``VERB /path`` and ``Method: VERB`` lines of the docstring. Neither the name nor
    the source of the method says anything (SCION-CONNECTOR-CONTROL-R960.6). The
    strictest statement counts, and doubt never gives a read.
    """
    sources = [
        # The strictest verb of one source; a word nobody knows comes before a read.
        min(verbs, key=_strictness)
        for verbs in _statements(method, operation)
    ]
    if not sources:
        return OperationVerb(None, NOT_STATED)
    verb = min(sources, key=_strictness)
    if verb in WRITE_VERBS:
        mixed = any(source in READ_VERBS for source in sources)
        return OperationVerb(verb, CONTRADICTED if mixed else "")
    if verb not in READ_VERBS:
        return OperationVerb(None, VERB_UNKNOWN)
    stated = ((operation or {}).get("http"), getattr(method, "__http_method__", None))
    texts = [*(str(each) for each in stated if each), inspect.getdoc(method) or ""]
    if verb != "QUERY" and any(map(_GRAPHQL_ADDRESS.search, texts)):
        return OperationVerb(None, GRAPHQL_BY_GET)
    if _caller_chooses_verb(method, operation, asked_about):
        return OperationVerb(None, VERB_CHOSEN)
    return OperationVerb(verb)


def operation_words(
    tool_name: str, method: Callable[..., Any], operation: Mapping[str, Any]
) -> list[str]:
    """What an operation says about itself: names, addresses and its first sentence."""
    text = inspect.getdoc(method) or ""
    summary = str(operation.get("summary") or "")
    addresses = [line for line in text.splitlines() if re.search(r"(^|\s)/\S", line)]
    said = [tool_name, method.__name__, summary, text.partition(".")[0], *addresses]
    said += [str(operation.get(key) or "") for key in ("http", "path")]
    try:
        source = inspect.getsource(method)
    except (OSError, TypeError):
        source = "override"
    if re.search(r"method.?override", source, re.IGNORECASE):
        # A header by which one method carries another one.
        said.append("override")
    return said


def _strictness(verb: str) -> int:
    if verb in WRITE_VERBS:
        return WRITE_VERBS.index(verb)
    return len(WRITE_VERBS) + (verb in READ_VERBS)


def operation_verb(
    method: Callable[..., Any], operation: Mapping[str, Any] | None = None
) -> str | None:
    """The HTTP verb an operation states, or ``None`` when no statement settles it.

    See :func:`resolve_verb`.
    """
    return resolve_verb(method, operation).verb


def _manifest_index(
    manifest: list[dict[str, Any]] | None,
) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for entry in manifest or []:
        method = entry.get("method")
        if not method:
            raise ValueError("every manifest entry must name its client 'method'")
        if method in index:
            raise ValueError(f"duplicate manifest entry for method {method!r}")
        index[str(method)] = entry
    return index


def operation_tool_names(
    client_cls: type, *, prefix: str, manifest: list[dict[str, Any]] | None = None
) -> dict[str, str]:
    """``{method: tool_name}`` for every operation :func:`register_method_tools` serves."""
    operations = _manifest_index(manifest)
    return {
        method_name: _tool_name(
            str(operations.get(method_name, {}).get("name") or method_name), prefix
        )
        for method_name in _domain_methods(client_cls)
    }
