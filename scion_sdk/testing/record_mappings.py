"""The record types a connector sends and the mapping each one needs.

The engine takes a record only under a schema mapping of the accepted pack and
refuses the whole batch otherwise (``UNKNOWN_MAPPING_REFERENCE``). It reads a record
of a document class as a document and refuses it without a field mapped to ``body`` or
``content_ref``. Both faults show only when the connector first sends such a record, so
this module finds them in the source (SCION-SOURCE-INGEST-R926.27).
"""

from __future__ import annotations

import ast
import importlib
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from scion_sdk.ingest.live_declaration import load_declaration
from scion_sdk.ingest.model import IngestBinding
from scion_sdk.ingest.record_classes import documents_without_text

__all__ = [
    "carried_record_types",
    "record_faults",
    "sent_record_types",
]

_RecordTypes = dict[str, str]
_CARRIERS = {
    "Document": "document_type",
    "MediaAsset": "media_type",
    "document": "document_type",
    "documents": "document_type",
    "media": "media_type",
}
_SDK = "scion_sdk.ingest"


def _bindings(modules: Iterable[Any]) -> list[IngestBinding]:
    """The bindings that these modules hold."""
    found = []
    for module in modules:
        for value in list(vars(module).values()):
            for each in (
                value,
                getattr(value, "binding", None),
                getattr(value, "document_binding", None),
            ):
                if isinstance(each, IngestBinding):
                    found.append(each)
    return found


def _carried(tree: ast.Module) -> set[str]:
    """``document_type`` and ``media_type`` when the module sends such records."""
    imported = {
        alias.asname or alias.name: alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and str(node.module).startswith(_SDK)
        for alias in node.names
    }
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            found.add(_CARRIERS.get(imported.get(func.id, ""), ""))
        elif isinstance(func, ast.Attribute) and imported:
            carried = _CARRIERS.get(func.attr, "")
            if carried and not func.attr[0].isupper():
                found.add(carried)
    return found - {""}


def _named(tree: ast.Module) -> set[str]:
    """The record types that a module writes out as a ``node_type``."""
    values: list[ast.expr] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            pairs = zip(node.keys, node.values, strict=True)
            values += [v for k, v in pairs if getattr(k, "value", "") == "node_type"]
        elif isinstance(node, ast.keyword) and node.arg == "node_type":
            values.append(node.value)
    return {
        each.value
        for each in values
        if isinstance(each, ast.Constant) and isinstance(each.value, str)
    }


def sent_record_types(package: str, root: Path) -> _RecordTypes:
    """Each record type that the source of ``package`` sends, with the file that does."""
    return {name: where for name, (where, _) in _sent(package, root).items()}


def carried_record_types(package: str, root: Path) -> _RecordTypes:
    """The types of the records that the SDK forms: ``document`` or ``media``.

    A document or a media file is sent under the type that its binding names.
    """
    return {name: kind for name, (_, kind) in _sent(package, root).items() if kind}


def _sent(package: str, root: Path) -> dict[str, tuple[str, str]]:
    found: dict[str, tuple[str, str]] = {}
    for path in sorted(root.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "node_type" not in text and _SDK not in text:
            continue
        tree = ast.parse(text)
        where = path.relative_to(root.parent).as_posix()
        kinds = _carried(tree)
        bindings: list[IngestBinding] = []
        if kinds:
            # A module that sends documents or media may be loaded on first use only.
            own = importlib.import_module(_module(path, root, package))
            loaded = [
                module
                for name, module in list(sys.modules.items())
                if name.partition(".")[0] == package
            ]
            bindings = _bindings([own]) or _bindings(loaded)
        for carried in sorted(kinds):
            kind = carried.removesuffix("_type")
            names = {getattr(each, carried) for each in bindings}
            for name in sorted(names or {getattr(IngestBinding, carried)}):
                found[name] = (where, kind)
        for name in sorted(_named(tree)):
            found.setdefault(name, (where, ""))
    return found


def _module(path: Path, root: Path, package: str) -> str:
    parts = path.relative_to(root).with_suffix("").parts
    return ".".join((package, *(each for each in parts if each != "__init__")))


def record_faults(package: str, root: Path) -> list[str]:
    """The record types whose every record the engine refuses, with the reason."""
    sent = sent_record_types(package, root)
    if not sent and not (root / "connector_sources.py").is_file():
        return []
    declaration = load_declaration(package)
    # The records of a declared source are sent as well, by the sync of the SDK.
    for source in declaration.sources:
        where = f"the source {source.source_id}"
        sent.setdefault(source.record_type, where)
    ontologies = [
        path.read_text(encoding="utf-8")
        for path in sorted((root / "ontology").glob("*.ttl"))
    ]
    unreadable = set(documents_without_text(declaration, ontologies))
    faults = []
    for name, where in sorted(sent.items()):
        if name not in declaration.schema_mappings and not any(
            source.record_type == name
            and source.source_id in declaration.source_mappings
            for source in declaration.sources
        ):
            faults.append(f"{where} sends records of {name}, which has no mapping")
        elif name in unreadable:
            faults.append(
                f"{where} sends records of {name}, a document that maps no field to "
                "body or content_ref"
            )
    return faults
