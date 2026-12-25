"""The pack that a released connector brings along, as one file of its wheel.

The file is built once, at the release. A reader needs no start of the server and no
build: it checks the bytes and has the pack (SCION-CONNECTOR-CONTROL-R650.1.6). A document
is one line of JSON with everything but the archive, and then the archive as it is. The
file holds the document compressed. The digest is that of the document, so it does not
depend on the compression.
"""

from __future__ import annotations

import configparser
import gzip
import hashlib
import io
import json
import zipfile
import zlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

from scion_sdk.connector_identity import CONNECTOR_ENTRY_POINT_GROUP
from scion_sdk.pack_place import MAX_FILE_BYTES, PACK_FILE, PACK_URI
from scion_sdk.ports.sink import CapturedConnectorPack

__all__ = [
    "CONTENT_PIN",
    "MAX_DOCUMENT_BYTES",
    "MAX_FILE_BYTES",
    "PACK_FILE",
    "PACK_PIN",
    "PACK_URI",
    "DeliveredPack",
    "DeliveredPackError",
    "content_digest",
    "document_pin",
    "pack_document",
    "pack_file",
    "read_pack_document",
    "read_pack_file",
    "wheel_pack_document",
    "wheel_pack_pins",
]

#: Prefixes in the digests of a release record: the bytes, to check them, and what the
#: connector declares, to compare it with the ``content_digest`` of the engine's head.
PACK_PIN = "pack-sha256:"
CONTENT_PIN = "pack-content-sha256:"
#: The largest document a reader unpacks. A connector with 10,000 tools has 63.5 MiB; the
#: bound leaves four times that and still stops a file that unpacks without end.
MAX_DOCUMENT_BYTES = 256 << 20
#: The format of a document. Nothing else decides whether a reader takes it.
_SCHEMA = 1


class DeliveredPackError(ValueError):
    """The delivered pack can not be taken; ``code`` names why."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code


@dataclass(frozen=True)
class DeliveredPack:
    """A finished pack, and which settings its conditional tools need."""

    pack: CapturedConnectorPack
    #: Tool name to the settings without which the connector does not serve it.
    conditions: Mapping[str, Sequence[str]] = field(default_factory=dict)
    #: What built it, by distribution. This says where the pack comes from and decides
    #: nothing; it is no part of the content digest.
    made_with: Mapping[str, str] = field(default_factory=dict)
    #: The digest of the files that a content pack was made from.
    sources: str = ""


@cache
def _packs() -> TypeAdapter[CapturedConnectorPack]:
    return TypeAdapter(CapturedConnectorPack)


def pack_document(delivered: DeliveredPack) -> bytes:
    """The bytes of a finished pack; the same pack always gives the same bytes."""
    pack = delivered.pack
    head = _packs().dump_python(pack, mode="json", exclude={"archive": {"data"}})
    head["resource_uris"] = sorted(head["resource_uris"])
    lines = {
        "conditions": {t: sorted(s) for t, s in delivered.conditions.items()},
        "made_with": dict(delivered.made_with),
        "pack": head,
        "schema": _SCHEMA,
        "sources": delivered.sources,
    }
    text = json.dumps(lines, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return text.encode() + b"\n" + pack.archive.data


def read_pack_document(document: bytes) -> DeliveredPack:
    """Take a document over. Check its digest first: this reads the content only.

    Raises:
        DeliveredPackError: ``PACK_INVALID``, or ``PACK_FORMAT_UNKNOWN`` for a document
            of another format.
    """
    text, _, data = document.partition(b"\n")
    try:
        head = json.loads(text)
        if head["schema"] != _SCHEMA:
            raise DeliveredPackError(
                "PACK_FORMAT_UNKNOWN",
                f"the pack has format {head['schema']!r:.20}, this release reads {_SCHEMA}",
            )
        head["pack"]["archive"]["data"] = data
        pack = _packs().validate_python(head["pack"])
        conditions = {str(t): tuple(map(str, s)) for t, s in head["conditions"].items()}
        made_with = {str(d): str(v) for d, v in head.get("made_with", {}).items()}
        sources = str(head.get("sources", ""))
        for entry in (pack.archive.server, *pack.archive.entries):
            _check_sections(entry, data)
    except DeliveredPackError:
        raise
    except (KeyError, TypeError, AttributeError, ValueError, ValidationError):
        raise DeliveredPackError("PACK_INVALID", "the pack is not readable") from None
    return DeliveredPack(pack, conditions, made_with, sources)


def _check_sections(entry: Any, data: bytes) -> None:
    for section in (entry.body, entry.input_schema, entry.output_schema):
        if section is not None and section.offset + section.length > len(data):
            raise ValueError("a section lies outside the archive")


def document_pin(document: bytes) -> str:
    """The entry of a release record that names exactly these bytes."""
    return PACK_PIN + hashlib.sha256(document).hexdigest()


def content_digest(pack: CapturedConnectorPack) -> str:
    """What the engine's head states as ``content_digest`` for this pack."""
    # A connector serves its finished pack without the engine client (R990).
    from medulla.connector_pack import pack_content_digest

    archive = pack.archive
    return pack_content_digest(pack.connector, archive.server, archive.entries)


def pack_file(document: bytes) -> bytes:
    """The document as it lies in the wheel.

    Raises:
        DeliveredPackError: ``PACK_TOO_LARGE``.
    """
    packed = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=packed, mtime=0) as writer:
        writer.write(document)
    size = packed.tell()
    if size > MAX_FILE_BYTES or len(document) > MAX_DOCUMENT_BYTES:
        raise DeliveredPackError(
            "PACK_TOO_LARGE",
            f"{len(document)} bytes, {size} compressed; the bounds are "
            f"{MAX_DOCUMENT_BYTES} and {MAX_FILE_BYTES}",
        )
    return packed.getvalue()


def read_pack_file(packed: bytes) -> bytes:
    """The document of a file, unpacked up to the bound and no further.

    Raises:
        DeliveredPackError: ``PACK_TOO_LARGE`` or ``PACK_INVALID``.
    """
    if len(packed) > MAX_FILE_BYTES:
        raise DeliveredPackError("PACK_TOO_LARGE", f"{len(packed)} bytes compressed")
    reader = zlib.decompressobj(wbits=31)
    try:
        document = reader.decompress(packed, MAX_DOCUMENT_BYTES + 1)
    except zlib.error:
        raise DeliveredPackError("PACK_INVALID", "the file is not readable") from None
    if len(document) > MAX_DOCUMENT_BYTES:
        raise DeliveredPackError("PACK_TOO_LARGE", f"over {MAX_DOCUMENT_BYTES} bytes")
    if not reader.eof or reader.unused_data:
        raise DeliveredPackError("PACK_INVALID", "the file is cut off or has a tail")
    return document


def _declared_connectors(archive: zipfile.ZipFile) -> list[str]:
    """The names of the connectors that a wheel declares."""
    declared = configparser.ConfigParser(delimiters=("=",), interpolation=None)
    declared.optionxform = str  # type: ignore[assignment,method-assign]
    for name in archive.namelist():
        if name.endswith(".dist-info/entry_points.txt") and name.count("/") == 1:
            declared.read_string(archive.read(name).decode("utf-8"))
    group = CONNECTOR_ENTRY_POINT_GROUP
    return list(declared[group]) if group in declared else []


def _require_owner(document: bytes, declared: Sequence[str]) -> None:
    """The digest proves the bytes and not whose they are, so the wheel has to say it."""
    connector = read_pack_document(document).pack.connector
    if connector not in declared:
        raise DeliveredPackError(
            "PACK_OWNER_MISMATCH",
            f"the pack is of {connector!r}, the wheel declares {list(declared)}",
        )


def wheel_pack_document(wheel: Path) -> bytes | None:
    """The document in a wheel; ``None`` when the wheel brings no pack.

    Raises:
        DeliveredPackError: ``PACK_INVALID``, ``PACK_TOO_LARGE``, or
            ``PACK_OWNER_MISMATCH`` for the pack of a connector that the wheel does
            not declare.
    """
    try:
        with zipfile.ZipFile(wheel) as archive:
            found = [
                item
                for item in archive.infolist()
                if item.filename.endswith(f"/{PACK_FILE}")
            ]
            if not found:
                return None
            if len(found) > 1:
                raise DeliveredPackError("PACK_INVALID", "the wheel holds two packs")
            if found[0].file_size > MAX_FILE_BYTES:
                raise DeliveredPackError("PACK_TOO_LARGE", f"{found[0].file_size}")
            document = read_pack_file(archive.read(found[0]))
            _require_owner(document, _declared_connectors(archive))
            return document
    except (
        OSError,
        UnicodeDecodeError,
        configparser.Error,
        zipfile.BadZipFile,
        zlib.error,
    ):
        raise DeliveredPackError("PACK_INVALID", "the wheel is unreadable") from None


def wheel_pack_pins(wheel: Path) -> tuple[str, ...]:
    """The entries that a release record gets for the pack of its wheel, if there is one."""
    document = wheel_pack_document(wheel)
    if document is None:
        return ()
    pack = read_pack_document(document).pack
    return document_pin(document), CONTENT_PIN + content_digest(pack)
