"""Draft a connector brief from an OpenAPI document (SCION-CONNECTOR-BUILDER-R042).

    scion-connector brief --openapi <url or file> [--name <creative-name>] [--output brief.yml]

The draft holds what the document states: the operations (one per path and
method, read through `api_surface`), the authentication it declares, a creative
name, a summary and a description. It also holds what the document cannot state,
which a person or an agent reviews before generating: the record class (a
neutral `Concept` child), and the fleet joins, whose partner connectors are
the ones of the fleet manifest that share the most words with the API's text.
The draft validates against the brief schema, so `scion-connector new` accepts
it as it stands. Only OpenAPI 3 is read: there is no GraphQL or command-line
help reader.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import yaml

from . import api_surface, scaffold_catalog, scaffold_overlap
from .api_surface import Operation, SurfaceError

__all__ = ["draft"]

_DOCUMENT_BYTES = 16 * 1024 * 1024
_WORD = re.compile(r"[a-z0-9]+")
#: The brief type name of each Python type an operation argument carries.
_BRIEF_TYPES = {
    "str": "string",
    "int": "integer",
    "float": "number",
    "bool": "boolean",
    "list[Any]": "array",
    "dict[str, Any]": "object",
}
#: The scalar types a query argument may carry.
_SCALARS = {"str", "int", "float", "bool"}
#: The core classes the drafted joins range onto, in order of preference.
_RANGES = (
    ("describedBy", "Document", "documents", "which documents describe which {thing}s"),
    ("relatedTo", "Concept", "concepts", "which {thing}s relate to which concepts"),
    ("occurredAt", "Event", "events", "which events concern which {thing}s"),
    (
        "observedBy",
        "Observation",
        "observations",
        "which observations were made of which {thing}s",
    ),
)
_STOP = frozenset(
    {
        "api",
        "the",
        "and",
        "for",
        "with",
        "service",
        "rest",
        "http",
        "openapi",
        "swagger",
        "server",
        "connector",
    }
)


def read_document(source: str) -> dict[str, Any]:
    """The OpenAPI document at a URL or in a file (JSON or YAML); a document that cannot be read refuses."""
    try:
        if source.startswith(("http://", "https://")):
            request = urllib.request.Request(
                source, headers={"User-Agent": "scion-connector"}
            )
            with urllib.request.urlopen(request, timeout=30) as reply:  # nosec B310 - http or https only, checked above
                data = reply.read(_DOCUMENT_BYTES + 1)
        else:
            data = Path(source).read_bytes()
    except (OSError, urllib.error.URLError) as error:
        raise SurfaceError("SURFACE_UNREADABLE", f"{source}: {error}") from None
    if len(data) > _DOCUMENT_BYTES:
        raise SurfaceError(
            "SURFACE_UNREADABLE", f"{source}: larger than {_DOCUMENT_BYTES} bytes"
        )
    try:
        document = yaml.safe_load(data)  # JSON is YAML
    except yaml.YAMLError as error:
        raise SurfaceError("SURFACE_UNREADABLE", f"{source}: {error}") from None
    if not isinstance(document, dict):
        raise SurfaceError(
            "SURFACE_UNREADABLE", f"{source}: expected an OpenAPI document"
        )
    return document


def _words(text: str) -> list[str]:
    return [
        word
        for word in _WORD.findall(text.lower())
        if word not in _STOP and len(word) > 2
    ]


def _creative_name(title: str) -> str:
    words = _words(title)
    return "-".join(words) if words else "api"


def _sentence(text: str, fallback: str) -> str:
    """One line ending in a full stop, with no quotation mark or backslash, between 20 and 240 characters."""
    cleaned = re.sub(r'["\\]', "", " ".join(text.split()))
    first = (
        re.split(r"(?<=[.!?])\s", cleaned, maxsplit=1)[0].rstrip(".!? ") + "."
        if cleaned
        else ""
    )
    if not 20 <= len(first) <= 240 or first.startswith("MCP connector for "):
        return fallback
    return first


def _authentication(document: dict[str, Any]) -> tuple[str, dict[str, str], str]:
    """The `auth`, its `key_param` or `key_header`, and a note for the first security scheme the SDK client supports."""
    schemes = (document.get("components") or {}).get("securitySchemes") or {}
    for name, scheme in schemes.items():
        if not isinstance(scheme, dict):
            continue
        kind = str(scheme.get("type", ""))
        if (
            kind == "http" and str(scheme.get("scheme", "")).lower() == "bearer"
        ) or kind in ("oauth2", "openIdConnect"):
            return (
                "bearer",
                {},
                f"authentication: the `{name}` scheme, sent as a bearer token",
            )
        place = scheme.get("in")
        if kind == "apiKey" and place in ("query", "header") and scheme.get("name"):
            key = "key_param" if place == "query" else "key_header"
            where = "query parameter" if place == "query" else "header"
            return (
                "api_key",
                {key: str(scheme["name"])},
                f"authentication: the `{name}` scheme, sent in the `{scheme['name']}` {where}",
            )
    note = (
        "authentication: none declared"
        if not schemes
        else "authentication: none of the declared schemes is a bearer token or an API key; declare it by hand"
    )
    return "none", {}, note


def _row(operation: Operation) -> dict[str, Any]:
    """One brief operation of an extracted operation."""
    row: dict[str, Any] = {
        "name": operation.name,
        "method": operation.method,
        "path": operation.path,
        "summary": operation.summary,
    }
    query = [
        f"{p.wire}:{_BRIEF_TYPES[p.type] if p.type in _SCALARS else 'string'}"
        for p in operation.params
        if p.place == "query"
    ]
    body = [
        f"{p.wire}{'' if p.required else '?'}:{_BRIEF_TYPES.get(p.type, 'string')}"
        for p in operation.params
        if p.place == "body"
    ]
    if query:
        row["query"] = query
    if body:
        row["body"] = body
    if operation.destructive:
        row["destructive"] = True
    if operation.consequences is not None:
        row["consequences"] = list(operation.consequences)
    return row


def _peers(text: str, workspace: Path | None) -> list[str]:
    """The two fleet connectors whose names and descriptions share the most words with `text`."""
    wanted = set(_words(text))
    scored = []
    for connector in scaffold_overlap.load_manifest(workspace):
        scored.append(
            (len(wanted & (connector.words | connector.described)), connector.name)
        )
    scored.sort(key=lambda item: (-item[0], item[1]))
    peers = [name for _, name in scored[:3]]
    if len(peers) < 2:
        raise scaffold_overlap.OverlapError(
            "OVERLAP_UNAVAILABLE",
            "the fleet manifest names fewer than two connectors to join",
        )
    return peers


def draft(
    source: str,
    name: str | None = None,
    workspace: Path | None = None,
    catalog: Path | None = None,
) -> str:
    """The brief text drafted from the OpenAPI document at `source`."""
    document = read_document(source)
    operations = api_surface.extract_openapi(document)
    info: dict[str, Any] = (
        document["info"] if isinstance(document.get("info"), dict) else {}
    )
    title = str(info.get("title") or "api")
    creative = name or _creative_name(title)
    auth, key, note = _authentication(document)
    declared = scaffold_catalog.load(catalog)
    thing = creative.replace("-", " ")
    klass = "".join(part.title() for part in creative.split("-")) + "Record"
    prefix = creative.split("-")[0].replace("-", "_")
    peers = _peers(
        " ".join(
            [
                title,
                str(info.get("description") or ""),
                *(op.summary for op in operations),
            ]
        ),
        workspace,
    )
    ranges = []
    for prop, target, noun, question in _RANGES:
        try:
            iri = declared.resolve(target)
        except scaffold_catalog.CatalogError:
            continue
        if iri.startswith(scaffold_catalog.CORE_NAMESPACE):
            ranges.append((prop, target, noun, question))
    joins = []
    for number, (prop, target, noun, question) in enumerate(ranges[:3]):
        joins.append(
            {
                "question": f"{question.format(thing=thing)}?".capitalize(),
                "connectors": [
                    peers[number % len(peers)],
                    peers[(number + 1) % len(peers)],
                ],
                "keys": f"the {thing} identifier and the {target.lower()} identifier",
                "owl": f"{prop} joins {klass} onto core:{target}",
                "shacl": f"every {thing} record names the {noun} it is joined to",
                "uql": f"MATCH (a:{klass})-[:{prop}]->(b:{target}) RETURN a.id, b.id",
                "properties": [{"name": prop, "domain": klass, "range": target}],
            }
        )
    upstream: dict[str, Any] = {"prefix": prefix, "auth": auth, **key}
    upstream.update(
        {
            "record": {"class": klass, "parent": "Concept"},
            "operations": [_row(op) for op in operations],
        }
    )
    brief = {
        "name": creative,
        "summary": _sentence(
            str(info.get("summary") or ""), f"The {title} API over MCP."
        ),
        "description": _sentence(
            str(info.get("description") or ""),
            f"Reads and writes the {title} API through its documented operations.",
        ),
        "kind": "rest",
        "upstreams": [upstream],
        "joins": joins,
    }
    header = (
        f"# Drafted from {source if source.startswith('http') else Path(source).name} by `scion-connector brief`.\n"
        f"# {note}.\n"
        f"# Review before generating: the record class ({klass}) and the joins, whose partner connectors\n"
        f"# ({', '.join(peers[:2])}) were picked by word overlap with the fleet manifest.\n"
    )
    return header + yaml.safe_dump(
        json.loads(json.dumps(brief)), sort_keys=False, width=100, allow_unicode=True
    )
