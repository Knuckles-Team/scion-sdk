"""Tools that run without a question and show the field of a secret.

The name of a tool can hide what its answer holds: a tool that lists the keys of a trial
gives them away. So this check reads the fields of the answer
(SCION-CONNECTOR-CONTROL-R960.26). It uses the list by which the server masks an answer.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from typing import Any

import yaml

from scion_sdk.plain_places import PlainPlaces
from scion_sdk.privacy_rules import field_name
from scion_sdk.secret_names import (
    KEY_HOLDERS,
    is_certain_secret,
    is_secret_field,
    is_secret_list,
)
from scion_sdk.tool_labels import needs_approval

__all__ = [
    "KEY_HOLDER_OPEN",
    "SECRET_IN_READ",
    "answer_fields",
    "open_answers",
    "published_answers",
    "secret_answers",
    "stated_requests",
    "unknown_answers",
]

SECRET_IN_READ = "SECRET_IN_READ"  # nosec B105 # the code of a finding
#: The answer is open, and the record is of a kind that holds keys.
KEY_HOLDER_OPEN = "KEY_HOLDER_OPEN"
_HOLDER = re.compile(rf"(?:{'|'.join(KEY_HOLDERS)})(?![a-z])", re.IGNORECASE)
_HOLDS_NONE = frozenset({"boolean", "integer", "null", "number", "object"})
_HOLE = re.compile(r"\{[^{}]*\}")
#: Stands for the method in the key of an answer that is found by its operation.
_BY_NAME = "operationId"
_STATED = re.compile(r"\b(GET|HEAD|POST|PUT|PATCH|DELETE):? (/[^\s:,`)]+)")
_METHODS = frozenset({"get", "head", "post", "put", "patch", "delete"})

#: The fields of an answer, by the method and the address of its request.
type Answers = dict[tuple[str, str], dict[str, bool]]
#: The method and the address of what each tool sends.
type Requests = Mapping[str, Iterable[tuple[str, str]]]


def _target(root: Any, reference: str) -> Any:
    """What a local reference of ``root`` points to, or nothing."""
    found = root
    for part in reference.removeprefix("#/").split("/"):
        name = part.replace("~1", "/").replace("~0", "~")
        found = found.get(name) if isinstance(found, Mapping) else None
    return found


def _types(schema: Mapping[str, Any]) -> set[str]:
    said = schema.get("type")
    found = {said} if isinstance(said, str) else {*(said or ())}
    for form in ("anyOf", "oneOf", "allOf"):
        for part in schema.get(form) or ():
            if isinstance(part, Mapping):
                # An unknown part may hold a text.
                found |= _types(part) or {"unknown"}
    return found


def _may_hold_a_text(schema: Any, root: Any) -> bool:
    if not isinstance(schema, Mapping):
        return schema is not False
    if schema.get("x-redacted"):
        return False
    if isinstance(reference := schema.get("$ref"), str):
        target = _target(root, reference)
        return not isinstance(target, Mapping) or bool(
            (_types(target) or {"unknown"}) - _HOLDS_NONE
        )
    return bool((_types(schema) or {"unknown"}) - _HOLDS_NONE)


def _holds_secrets(name: str, schema: Any, root: Any) -> bool:
    """Whether a map under the plural of a secret can hold one: ``passwords``.

    The server hides such a map unless it only counts, as ``tokens`` does.
    """
    if (
        not is_secret_list(name)
        or is_certain_secret(name)
        or not isinstance(schema, Mapping)
    ):
        return False
    if isinstance(reference := schema.get("$ref"), str):
        schema = _target(root, reference)
    if not isinstance(schema, Mapping):
        return True
    if any(
        _holds_secrets(name, part, root)
        for form in ("anyOf", "oneOf", "allOf")
        for part in schema.get(form) or ()
    ):
        return True
    if "object" not in _types(schema):
        return False
    inner = schema.get("properties") or {}
    more = schema.get("additionalProperties", not inner)
    return more is True or any(
        bool((_types(part) or {"unknown"}) - (_HOLDS_NONE - {"object"}))
        for part in (*inner.values(), *([more] if more else []))
        if isinstance(part, Mapping)
    )


def answer_fields(schema: Any, root: Any = None) -> dict[str, bool]:
    """Each field of an answer at any depth, and whether it may hold a text."""
    root = schema if root is None else root
    found: dict[str, bool] = {}
    waiting, followed = [schema], set()
    while waiting:
        each = waiting.pop()
        if isinstance(each, list):
            waiting += each
            continue
        if not isinstance(each, Mapping):
            continue
        reference = each.get("$ref")
        if isinstance(reference, str) and reference not in followed:
            followed.add(reference)
            waiting.append(_target(root, reference))
        properties = each.get("properties")
        if isinstance(properties, Mapping):
            for name, field in properties.items():
                holds = _may_hold_a_text(field, root)
                holds = holds or _holds_secrets(field_name(name), field, root)
                found[str(name)] = found.get(str(name), False) or holds
            waiting += properties.values()
        waiting += [
            each[part]
            for part in ("items", "additionalProperties", "anyOf", "oneOf", "allOf")
            if part in each
        ]
    return found


def _document(path: Path) -> Any:
    text = path.read_text(encoding="utf-8", errors="replace")
    if '"paths"' not in text and "\npaths:" not in text:
        return None
    try:
        if path.suffix == ".json":
            return json.loads(text)
        return yaml.safe_load(text)
    except (ValueError, yaml.YAMLError):
        return None


def _bare(address: str) -> str:
    return _HOLE.sub("{}", address.partition("?")[0]).rstrip("/")


def published_answers(package_dir: Path | str) -> Answers:
    """The fields of each good answer that a shipped API description names."""
    found: Answers = {}
    for path in sorted(Path(package_dir).rglob("*")):
        if path.suffix not in {".json", ".yaml", ".yml"} or not path.is_file():
            continue
        document = _document(path)
        paths = document.get("paths") if isinstance(document, Mapping) else None
        for address, operations in paths.items() if isinstance(paths, Mapping) else ():
            for method, operation in (
                operations.items() if isinstance(operations, Mapping) else ()
            ):
                if method not in _METHODS or not isinstance(operation, Mapping):
                    continue
                fields = found.setdefault((method.upper(), _bare(str(address))), {})
                for schema in _good_answers(operation, document):
                    for name, holds in answer_fields(schema, document).items():
                        fields[name] = fields.get(name, False) or holds
                if named := field_name(operation.get("operationId") or ""):
                    found[_BY_NAME, named] = fields
    return found


def _good_answers(operation: Mapping[str, Any], root: Any) -> Iterable[Any]:
    responses = operation.get("responses")
    for status, answer in responses.items() if isinstance(responses, Mapping) else ():
        if not str(status).startswith("2") or not isinstance(answer, Mapping):
            continue
        if isinstance(reference := answer.get("$ref"), str):
            answer = _target(root, reference)
            if not isinstance(answer, Mapping):
                continue
        if "schema" in answer:
            yield answer["schema"]
        content = answer.get("content")
        for form in content.values() if isinstance(content, Mapping) else ():
            if isinstance(form, Mapping) and "schema" in form:
                yield form["schema"]


def _named(tool: str, published: Answers) -> dict[str, bool]:
    """The fields of the operation whose name ends the name of the tool."""
    parts = field_name(tool).split("_")
    for start in range(len(parts)):
        # One word such as ``list`` is the name of no single operation.
        if start < len(parts) - 1 and (
            fields := published.get((_BY_NAME, "_".join(parts[start:])))
        ):
            return fields
    return {}


def _published(request: tuple[str, str], published: Answers) -> dict[str, bool]:
    """The fields of the description whose address ends the request, the longest first."""
    # A tool that runs without a question and states no method was proven to read.
    method, address = request[0] or "GET", _bare(request[1])
    fitting = [
        path
        for verb, path in published
        if verb == method and path and (address == path or address.endswith(path))
    ]
    return published[method, max(fitting, key=len)] if fitting else {}


def _is_open(tool: Any) -> bool:
    """Whether the answer can hold a field that its schema does not name."""
    schema = getattr(tool, "output_schema", None) or {}
    return not answer_fields(schema) or '"additionalProperties": true' in json.dumps(
        schema
    )


def _described(tool: Any, requests: Requests, published: Answers) -> dict[str, bool]:
    """The fields that the shipped description names for the requests of a tool."""
    found: dict[str, bool] = {}
    for request in requests.get(tool.name, ()):
        for name, holds in _published(request, published).items() if request[1] else ():
            found[name] = found.get(name, False) or holds
    return found or _named(str(tool.name), published)


def _fields(tool: Any, requests: Requests, published: Answers) -> dict[str, bool]:
    found = answer_fields(getattr(tool, "output_schema", None) or {})
    if not _is_open(tool):
        return found  # The tool gives named fields only, whatever its system sends.
    return _described(tool, requests, published) | found


def stated_requests(tools: Iterable[Any]) -> dict[str, list[tuple[str, str]]]:
    """The method and the address that the text of a tool states."""
    return {
        str(tool.name): _STATED.findall(str(tool.description or "")) for tool in tools
    }


def _runs(tools: Iterable[Any]) -> list[Any]:
    return [tool for tool in tools if not needs_approval(tool)]


def secret_answers(
    tools: Iterable[Any],
    requests: Requests | None = None,
    published: Answers | None = None,
    plain: Mapping[str, Collection[str] | PlainPlaces] | None = None,
) -> list[str]:
    """What a tool that runs without a question shows of a secret, one line for each.

    ``SECRET_IN_READ tool: field`` names a field. ``KEY_HOLDER_OPEN tool: record`` names
    a record that is known to hold keys and whose fields the answer leaves open.
    ``requests`` holds the method and the address of what each tool sends, and ``plain``
    the harmless identifiers that the connector states for each tool (``PLAIN_FIELDS``
    and ``PLAIN_TYPES``). A field that is plain at one place only is named.
    """
    found = []
    for tool in _runs(tools):
        fields = _fields(tool, requests or {}, published or {})
        stated = PlainPlaces.of((plain or {}).get(tool.name, ()))
        found += [
            f"{SECRET_IN_READ} {tool.name}: {name}"
            for name, holds in fields.items()
            if holds
            and is_secret_field(field_name(name))
            and field_name(name) not in stated.names
            and name not in stated.shown_names
        ]
        said = [tool.name, *(each[1] for each in (requests or {}).get(tool.name, ()))]
        if _is_open(tool) and (record := _HOLDER.search(" ".join(said))):
            found.append(f"{KEY_HOLDER_OPEN} {tool.name}: {record.group().casefold()}")
    return sorted(found)


def unknown_answers(
    tools: Iterable[Any],
    requests: Requests | None = None,
    published: Answers | None = None,
) -> list[str]:
    """Each tool that runs without a question and whose fields nobody can know."""
    return sorted(
        str(tool.name)
        for tool in _runs(tools)
        if not _fields(tool, requests or {}, published or {})
    )


def _record(address: str) -> str:
    """The kind of record of an address: ``/v2/jobs/{id}`` and ``/v2/jobs`` are one."""
    parts = [part for part in _bare(address).split("/") if part and "{" not in part]
    return "/".join(parts)


def open_answers(
    tools: Iterable[Any],
    requests: Requests | None = None,
    published: Answers | None = None,
) -> dict[str, str]:
    """Each running tool with an open answer whose system is known to hold keys.

    The connector itself tells it: another tool takes a secret as an argument, or the
    shipped description names one. The text says for which record; ``system`` stands for
    another record than that of the tool.
    """
    tools, asked = list(tools), requests or {}
    holding: dict[str, str] = {}
    for tool in tools:
        schema = getattr(tool, "parameters", None) or getattr(
            tool, "input_schema", None
        )
        taken = answer_fields(schema or {}) | _described(tool, asked, published or {})
        named = [
            name
            for name, holds in sorted(taken.items())
            if holds and is_secret_field(field_name(name))
        ]
        for name in named:
            for _, address in asked.get(tool.name, ()) or [("", "")]:
                holding.setdefault(_record(address), name)
    if not holding:
        return {}
    found = {}
    for tool in _runs(tools):
        if not _is_open(tool) or _described(tool, asked, published or {}):
            continue
        records = [_record(each[1]) for each in asked.get(tool.name, ()) if each[1]]
        same = next((record for record in records if record in holding), None)
        found[str(tool.name)] = f"{same}: {holding[same]}" if same else "system"
    return dict(sorted(found.items()))
