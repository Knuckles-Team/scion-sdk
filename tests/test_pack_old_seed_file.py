"""The single seed file of an older release is kept, not refused (R936.8)."""

from __future__ import annotations

import logging

import pytest

from scion_sdk.artifacts import pack
from scion_sdk.artifacts.pack import (
    _check_seed_total,
    _entry_content,
    _entry_kind,
    _note_old_seed_files,
)
from scion_sdk.artifacts.seed_shape import (
    check_seed_tools,
    is_old_seed_file,
    seed_parts,
)
from scion_sdk.contracts import CapturedArtifact, ServerIdentity
from scion_sdk.manifest.seed_graph import SeedGraphError
from scion_sdk.ontology_namespaces import CORE_NAMESPACE
from scion_sdk.ports.errors import MalformedArtifactError

SERVER = ServerIdentity(name="demo", version="1.0.0")
#: A tool without a name and a category, which a seed part must not hold.
BARE_TOOL = f"<https://example.test/t> a <{CORE_NAMESPACE}Tool> ."


def _entry(uri: str, body: str = BARE_TOOL) -> CapturedArtifact:
    return CapturedArtifact(
        kind="resource",
        uri=uri,
        name=uri,
        media_type="text/turtle",
        body=body,
        server=SERVER,
    )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R936.8")
def test_the_old_seed_file_is_a_document_of_the_pack(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = _entry("seed://demo/seed.ttl")
    monkeypatch.setattr(pack, "seed_max_total_bytes", lambda: 1)
    part = _entry("seed://demo/catalog.ttl")
    assert seed_parts([entry, part]) == [part]
    check_seed_tools([entry])
    _check_seed_total([entry])
    with pytest.raises(MalformedArtifactError, match="SEED_TOO_LARGE"):
        _check_seed_total([part])
    content = _entry_content(entry)
    assert content.kind == "resource"
    assert content.uri == "seed://demo/seed.ttl"
    assert content.body == BARE_TOOL.encode()
    with caplog.at_level(logging.WARNING):
        _note_old_seed_files([entry, part])
    (notice,) = caplog.records
    assert "seed://demo/seed.ttl" in notice.getMessage()
    assert "next release" in notice.getMessage()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R936.8")
def test_a_new_seed_name_is_still_checked() -> None:
    for uri in ("seed://demo/catalog.ttl", "seed://demo/other.ttl"):
        assert not is_old_seed_file(uri)
        assert _entry_kind(_entry(uri)) == "seed_part"
        with pytest.raises(SeedGraphError, match="SEED_SHACL_VIOLATION"):
            check_seed_tools([_entry("seed://demo/seed.ttl"), _entry(uri)])
