"""Extract the operation surface of an API (SCION-CONNECTOR-BUILDER-R015.1 to R015.3).

The extractor reads an OpenAPI 3 document, or a recorded operation list, and returns
one `Operation` per API operation in document order. The renderer in
`scaffold_surface.py` turns that list into one `Api` method per operation. Nothing
here sends a request or writes a file.

A recorded operation list is a JSON array of objects with the keys `name`, `method`,
`path`, and optionally `summary`, `query`, `body`, `fixed`, `destructive` and
`consequences`. An entry
of `query` or `body` is `name`, `name:type`, `name?:type` or `name!:type`: a query argument
is optional unless its name ends in `!`, and a body argument is required unless its name
ends in `?`. `fixed` maps the fields the operation always sends to their constant values;
they are never arguments. `consequences`, in an OpenAPI document `x-consequences`, is the
list of what a call can lead to (SCION-CONNECTOR-CONTROL-R943.1), written by a person.
"""

from __future__ import annotations

import keyword
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = [
    "DESTRUCTIVE_TOKENS",
    "METHODS",
    "SurfaceError",
    "extract_openapi",
    "extract_recorded",
    "load_surface",
    "undefined_names",
]

METHODS = ("get", "head", "post", "put", "patch", "delete")
READ_METHODS = ("GET", "HEAD")
# Name tokens the SDK treats as destructive (`scion_sdk.mcp.action_dispatch`); a test keeps the two equal.
DESTRUCTIVE_TOKENS = frozenset(
    {
        "cancel",
        "deactivate",
        "delete",
        "destroy",
        "drop",
        "disable",
        "erase",
        "exec",
        "invite",
        "kill",
        "publish",
        "prune",
        "purge",
        "remove",
        "restart",
        "restore",
        "revoke",
        "rollback",
        "send",
        "sign",
        "terminate",
        "truncate",
        "unassign",
        "uninstall",
        "wipe",
    }
)
#: The response media types an operation may document, and the decoder each selects.
_MEDIA = {"application/json": "json", "text/csv": "csv", "text/plain": "text"}
_SCALAR_TYPES = ("str", "int", "float", "bool")
_PLACEHOLDER = re.compile(r"\{([^{}]+)\}")
_PYTHON_TYPES = {
    "string": "str",
    "integer": "int",
    "number": "float",
    "boolean": "bool",
    "array": "list[Any]",
    "object": "dict[str, Any]",
}
_MAX_REF_DEPTH = 8


class SurfaceError(ValueError):
    """The surface cannot be generated; `code` is a stable refusal code."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        super().__init__(f"{code}: {detail}" if detail else code)


@dataclass(frozen=True)
class Param:
    """One argument of an operation: its Python name, wire name, type and place."""

    name: str
    wire: str
    type: str
    required: bool
    place: str  # path, query or body
    description: str = ""  # the first sentence the description gives, on one line
    enum: tuple[Any, ...] = ()  # the only values the system accepts
    minimum: float | None = None
    maximum: float | None = None
    example: Any = None  # a value the description states, for the live check


@dataclass(frozen=True)
class Operation:
    """One API operation."""

    name: str
    method: str
    path: str
    summary: str
    params: tuple[Param, ...]
    destructive: bool = False
    body_as_object: bool = (
        False  # the body is one `body` argument, not one argument per property
    )
    fixed: tuple[tuple[str, Any], ...] = ()  # body fields the operation always sends
    media: str = "json"  # the documented response media type: json, csv or text
    columns: tuple[tuple[str, str], ...] = ()  # the typed columns of a csv reply
    guards: tuple[
        dict[str, Any], ...
    ] = ()  # declarative argument guards checked before any request
    header: tuple[
        tuple[str, Any], ...
    ] = ()  # where a csv reply's header row is: skip, match, stop
    consequences: tuple[str, ...] | None = (
        None  # what a person stated that a call can lead to; nothing is stated by itself
    )
    response: dict[str, Any] | None = None  # the schema of the answer of a success
    request_type: str = ""  # the media type of the body, when it is not JSON
    response_type: str = ""  # the media type of the answer, when it is not JSON
    tags: tuple[str, ...] = ()
    unsent: tuple[str, ...] = ()  # header and cookie arguments that no client sends

    @property
    def risk(self) -> str:
        """The risk class the verb and the name set: read, write or destructive, as the SDK serves it."""
        if (
            self.destructive
            or self.method == "DELETE"
            or DESTRUCTIVE_TOKENS & set(self.name.split("_"))
        ):
            return "destructive"
        return "read" if self.method in READ_METHODS else "write"

    @property
    def resource(self) -> str:
        """The first static path segment: the group the operation belongs to."""
        segments = [
            s for s in self.path.split("/") if s and not _PLACEHOLDER.fullmatch(s)
        ]
        segments = [s for s in segments if not re.fullmatch(r"v\d+(\.\d+)*", s)]
        return snake(segments[0]) if segments else "root"


def snake(text: str) -> str:
    """A lower-case Python identifier fragment from camelCase, kebab-case or dotted text."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", text)
    return re.sub(r"[^a-z0-9]+", "_", spaced.lower()).strip("_")


def _identifier(text: str, what: str) -> str:
    name = snake(text)
    if not name or name[0].isdigit() or keyword.iskeyword(name):
        name = f"{what}_{name}" if name else what
    return name


def _singular(word: str) -> str:
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _path_name(path: str, wire: str) -> str:
    """The argument name of a path placeholder; a bare `id` is named by the record it identifies."""
    name = _identifier(wire, "arg")
    if name != "id":
        return name
    before = path.split("{" + wire + "}", 1)[0]
    static_parts = [
        snake(seg)
        for seg in before.split("/")
        if seg and not seg.startswith("{") and not re.fullmatch(r"v\d+(\.\d+)*", seg)
    ]
    return f"{_singular(static_parts[-1])}_id" if static_parts else "record_id"


def _fallback_name(method: str, path: str) -> str:
    parts = [method.lower()]
    for segment in (s for s in path.split("/") if s):
        match = _PLACEHOLDER.fullmatch(segment)
        parts.append(f"by_{snake(match.group(1))}" if match else snake(segment))
    return "_".join(p for p in parts if p)


def _resolve(node: Any, document: dict[str, Any], depth: int = 0) -> Any:
    """Follow local `$ref` links; any other reference is refused."""
    while isinstance(node, dict) and "$ref" in node:
        ref = str(node["$ref"])
        if not ref.startswith("#/") or depth > _MAX_REF_DEPTH:
            raise SurfaceError("SURFACE_EXTERNAL_REF", ref)
        target: Any = document
        for part in ref[2:].split("/"):
            target = (
                target.get(part.replace("~1", "/").replace("~0", "~"))
                if isinstance(target, dict)
                else None
            )
        if target is None:
            raise SurfaceError("SURFACE_REF_UNDEFINED", ref)
        node, depth = target, depth + 1
    return node


def _schema(node: Any, document: dict[str, Any], depth: int = 0) -> dict[str, Any]:
    """The schema at ``node``. One that the document names and never defines is open.

    A published description can name a schema that its server fills in when it runs.
    Its operations are still true, so only the shape of that value is not known.
    """
    if not isinstance(node, dict) or depth > _MAX_REF_DEPTH:
        return {}
    try:
        found = _resolve(node, document)
    except SurfaceError as error:
        if error.code == "SURFACE_EXTERNAL_REF":
            raise
        return {}
    if not isinstance(found, dict):
        return {}
    for key in ("allOf", "anyOf", "oneOf"):
        parts = [_schema(p, document, depth + 1) for p in found.get(key) or []]
        parts = [p for p in parts if p.get("type") != "null"]
        if "type" not in found and (len(parts) == 1 or key == "allOf"):
            for part in parts:
                merged = {**part, **{k: v for k, v in found.items() if k != key}}
                if "properties" in part and "properties" in found:
                    merged["properties"] = {**part["properties"], **found["properties"]}
                found = merged
    return found


def undefined_names(document: dict[str, Any]) -> list[str]:
    """The references inside the document that point to nothing, sorted."""
    missing: set[str] = set()

    def look(node: Any) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("$ref"), str):
                try:
                    _resolve({"$ref": node["$ref"]}, document)
                except SurfaceError:
                    missing.add(node["$ref"])
            for value in node.values():
                look(value)
        elif isinstance(node, list):
            for value in node:
                look(value)

    look(document)
    return sorted(missing)


def _type_of(schema: Any, document: dict[str, Any]) -> str:
    schema = _schema(schema, document)
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), None)
    if kind is None and schema.get("enum"):
        kind = "string" if all(isinstance(v, str) for v in schema["enum"]) else None
    if kind == "array":
        # One level only: a list can hold itself.
        item = _PYTHON_TYPES.get(
            str(_schema(schema.get("items"), document).get("type")), "Any"
        )
        return f"list[{item if item in _SCALAR_TYPES else 'Any'}]"
    return _PYTHON_TYPES.get(str(kind), "Any")


def _one_line(text: Any, limit: int = 200) -> str:
    """The text on one line, cut at a sentence or a word, without its markup."""
    plain = re.sub(r"<[^>]*>|[`*]", "", str(text or ""))
    plain = " ".join(plain.replace("\\", "/").replace('"', "'").split())
    if len(plain) <= limit:
        return plain
    head = plain[:limit]
    end = head.rfind(". ")
    return head[: end + 1] if end > limit // 3 else head.rsplit(" ", 1)[0]


def _facts(
    raw: dict[str, Any], schema: Any, document: dict[str, Any]
) -> dict[str, Any]:
    """What a description states of one argument beside its type."""
    found = _schema(schema, document)

    def number(key: str) -> float | None:
        value = found.get(key)
        real = isinstance(value, int | float) and not isinstance(value, bool)
        return value if real else None

    values = found.get("enum") or []
    example = raw.get("example", found.get("example", found.get("default")))
    if example is None:
        named = raw.get("examples") or found.get("examples")
        first = next(iter(named.values()), None) if isinstance(named, dict) else None
        example = first.get("value") if isinstance(first, dict) else None
        if isinstance(named, list) and named:
            example = named[0]
    return {
        "description": _one_line(raw.get("description") or found.get("description")),
        "enum": tuple(v for v in values if isinstance(v, str | int) and v != ""),
        "minimum": number("minimum"),
        "maximum": number("maximum"),
        "example": example if isinstance(example, str | int | float | bool) else None,
    }


def _body_params(
    operation: dict[str, Any], document: dict[str, Any]
) -> tuple[list[tuple[str, str, bool, dict[str, Any]]], bool, str]:
    """(name, type, required, facts) per body property, whether the body is one opaque
    object, and its media type when that is not JSON."""
    body = _resolve(operation.get("requestBody"), document) or {}
    content = body.get("content", {}) if isinstance(body, dict) else {}
    kind, media = _json_first(content)
    if media is None or kind:
        return [], False, kind
    schema = _schema(media.get("schema", {}), document)
    properties = schema.get("properties")
    if (
        schema.get("type") not in (None, "object")
        or not isinstance(properties, dict)
        or not properties
    ):
        kind = _type_of(schema, document)
        whole = kind if kind.startswith("list") else "dict[str, Any]"
        facts = {"description": _one_line(schema.get("description"))}
        return [("body", whole, bool(body.get("required")), facts)], True, ""
    required = set(schema.get("required", []))
    return (
        [
            (
                wire,
                _type_of(prop, document),
                wire in required,
                _facts(_schema(prop, document), prop, document),
            )
            for wire, prop in properties.items()
            if not _schema(prop, document).get("readOnly")
        ],
        False,
        "",
    )


def _json_first(content: Any) -> tuple[str, Any]:
    """The JSON form of a body, else the media type it has instead."""
    if not isinstance(content, dict) or not content:
        return "", None
    for kind, media in content.items():
        name = kind.partition(";")[0].strip().lower()
        if name.endswith("json") or name == "*/*":
            return "", media if isinstance(media, dict) else {}
    kind, media = next(iter(content.items()))
    return kind.partition(";")[0].strip().lower(), media


def _answer(
    operation: dict[str, Any], document: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    """The schema of the answer of a success, and its media type when that is not JSON."""
    replies = operation.get("responses") or {}
    for status in sorted(replies, key=str):
        if not str(status).startswith("2"):
            continue
        reply = _resolve(replies[status], document)
        content = reply.get("content") if isinstance(reply, dict) else None
        if not content:
            continue
        kind, media = _json_first(content)
        if kind:
            return None, kind
        return _schema((media or {}).get("schema"), document) or None, ""
    return None, ""


def _params(
    path: str, operation: dict[str, Any], shared: list[Any], document: dict[str, Any]
) -> tuple[tuple[Param, ...], bool, str, tuple[str, ...]]:
    found: dict[tuple[str, str], Param] = {}
    declared = [
        _resolve(p, document) for p in [*shared, *operation.get("parameters", [])]
    ]
    unsent = []
    for raw in declared:
        if raw.get("in") not in ("path", "query"):
            unsent.append(f"{raw.get('name')}{'!' if raw.get('required') else ''}")
            continue
        place = str(raw["in"])
        found[(place, str(raw["name"]))] = Param(
            _path_name(path, str(raw["name"]))
            if place == "path"
            else _identifier(str(raw["name"]), "arg"),
            str(raw["name"]),
            _type_of(raw.get("schema", {}), document),
            place == "path" or bool(raw.get("required")),
            place,
            **_facts(raw, raw.get("schema", {}), document),
        )
    for wire in _PLACEHOLDER.findall(path):
        found.setdefault(
            ("path", wire), Param(_path_name(path, wire), wire, "str", True, "path")
        )
    body, as_object, request_type = _body_params(operation, document)
    taken = {param.name for param in found.values()}
    for wire, kind, required, facts in body:
        name = _identifier(wire, "arg")
        name = f"new_{name}" if name in taken else name
        found[("body", wire)] = Param(name, wire, kind, required, "body", **facts)
    return tuple(found.values()), as_object, request_type, tuple(unsent)


def _order(params: tuple[Param, ...]) -> tuple[Param, ...]:
    """Required arguments first (path, then the rest), optional ones after, each group in document order."""
    path = [p for p in params if p.place == "path"]
    rest = [p for p in params if p.place != "path"]
    return tuple(
        path + [p for p in rest if p.required] + [p for p in rest if not p.required]
    )


def _check_params(name: str, params: tuple[Param, ...]) -> None:
    seen: set[str] = set()
    for param in params:
        if param.name in seen or param.name in ("self", "confirm"):
            raise SurfaceError(
                "SURFACE_PARAM_COLLISION", f"{name}: argument {param.name!r}"
            )
        seen.add(param.name)
    if {"action", "params_json"} & seen:
        raise SurfaceError(
            "SURFACE_ACTION_ARGUMENT",
            f"{name} takes an `action` or `params_json` argument",
        )


def extract_openapi(document: dict[str, Any]) -> list[Operation]:
    """One operation per path and method of an OpenAPI 3 document, in document order."""
    version = str(document.get("openapi", ""))
    if not version.startswith("3."):
        raise SurfaceError(
            "SURFACE_UNSUPPORTED_VERSION", version or "no `openapi` field"
        )
    operations: list[Operation] = []
    for path, item in (document.get("paths") or {}).items():
        item = _resolve(item, document)
        if not isinstance(item, dict):
            continue
        for method in METHODS:
            raw = item.get(method)
            if not isinstance(raw, dict):
                continue
            params, as_object, request_type, unsent = _params(
                str(path), raw, item.get("parameters", []), document
            )
            name = (
                _identifier(str(raw["operationId"]), "op")
                if raw.get("operationId")
                else _fallback_name(method, str(path))
            )
            summary = " ".join(
                str(
                    raw.get("summary")
                    or raw.get("description")
                    or name.replace("_", " ")
                ).split()
            )
            response, response_type = _answer(raw, document)
            operations.append(
                Operation(
                    name,
                    method.upper(),
                    str(path),
                    summary,
                    _order(params),
                    raw.get("x-destructive") is True,
                    as_object,
                    media="text" if response_type.startswith("text/") else "json",
                    consequences=_stated_list(raw, "x-consequences"),
                    response=response,
                    request_type=request_type,
                    response_type=response_type,
                    tags=tuple(str(t) for t in raw.get("tags") or ()),
                    unsent=unsent,
                )
            )
    return _validated(operations)


def _recorded_param(entry: str, place: str) -> Param:
    """One `name`, `name:type`, `name?:type` or `name!:type` entry of a recorded operation.

    A query argument is optional unless `!` marks it required; a body argument is
    required unless `?` marks it optional.
    """
    name, _, kind = str(entry).partition(":")
    optional = name.endswith("?") or (place == "query" and not name.endswith("!"))
    wire = name.removesuffix("?").removesuffix("!")
    if kind and kind not in _PYTHON_TYPES:
        raise SurfaceError(
            "SURFACE_INVALID_OPERATION", f"{wire}: unknown type {kind!r}"
        )
    return Param(
        _identifier(wire, "arg"),
        wire,
        _PYTHON_TYPES.get(kind, "str"),
        not optional,
        place,
    )


def extract_recorded(rows: list[Any]) -> list[Operation]:
    """The operations of a recorded list (see the module text for its keys)."""
    operations = []
    for row in rows:
        if not isinstance(row, dict) or not {"name", "method", "path"} <= set(row):
            raise SurfaceError(
                "SURFACE_INVALID_OPERATION", f"needs name, method and path: {row!r}"
            )
        method, path = str(row["method"]).upper(), str(row["path"])
        if method.lower() not in METHODS or not path.startswith("/"):
            raise SurfaceError(
                "SURFACE_INVALID_OPERATION", f"{row['name']}: {method} {path}"
            )
        params = [
            Param(_path_name(path, w), w, "str", True, "path")
            for w in _PLACEHOLDER.findall(path)
        ]
        params += [_recorded_param(entry, "query") for entry in row.get("query", [])]
        params += [_recorded_param(entry, "body") for entry in row.get("body", [])]
        summary = str(row.get("summary") or str(row["name"]).replace("_", " "))
        fixed = tuple(sorted((row.get("fixed") or {}).items()))
        operations.append(
            Operation(
                _identifier(str(row["name"]), "op"),
                method,
                path,
                summary,
                _order(tuple(params)),
                row.get("destructive") is True,
                False,
                fixed,
                _MEDIA.get(str(row.get("content_type") or "application/json"), "json"),
                tuple((str(k), str(v)) for k, v in (row.get("columns") or {}).items()),
                tuple(row.get("guards") or ()),
                tuple(sorted((row.get("header") or {}).items())),
                consequences=_stated_list(row, "consequences"),
            )
        )
    return _validated(operations)


def _stated_list(row: dict[str, Any], key: str) -> tuple[str, ...] | None:
    """The list of consequences an operation states; ``None`` when it states none."""
    if key not in row:
        return None
    values = row[key]
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise SurfaceError("SURFACE_INVALID_OPERATION", f"{key} takes a list of names")
    return tuple(values)


def _validated(operations: list[Operation]) -> list[Operation]:
    if not operations:
        raise SurfaceError("SURFACE_NO_OPERATIONS", "the document lists no operation")
    seen: set[str] = set()
    for operation in operations:
        if operation.name in seen:
            raise SurfaceError("SURFACE_DUPLICATE_OPERATION", operation.name)
        if operation.name.startswith("_"):
            raise SurfaceError(
                "SURFACE_INVALID_OPERATION", f"{operation.name} is not a public name"
            )
        seen.add(operation.name)
        _check_params(operation.name, operation.params)
    return operations


def load_surface(source: str | Path) -> list[Operation]:
    """The operations of an OpenAPI document or a recorded list, from a JSON or YAML file."""
    from .description_file import read_description

    document, _ = read_description(Path(source))
    if isinstance(document, list):
        return extract_recorded(document)
    return extract_openapi(document)
