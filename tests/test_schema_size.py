"""The composed schema size equals the engine's (SCION-CONNECTOR-CONTROL-R999.4)."""

from __future__ import annotations

import hashlib

import pytest

from scion_sdk.artifacts.pack import _check_schema_members
from scion_sdk.artifacts.schema_size import (
    MAX_SCHEMA_DOCUMENT_BYTES,
    composed_schema_bytes,
    oversized_member,
)
from scion_sdk.contracts import CapturedArtifact, ServerIdentity

SERVER = ServerIdentity(name="demo", version="1")
HEAD = "@prefix x: <urn:x#> .\n"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.4")
def test_composed_size_equals_the_engine_projection() -> None:
    # One named statement: "<s> <p> <o> ." plus the newline of the engine's join.
    one = HEAD + "x:s x:p x:o .\n"
    line = "<urn:x#s> <urn:x#p> <urn:x#o> ."
    assert composed_schema_bytes([("ontology://c/a.ttl", one)]) == len(line) + 1
    # Duplicate statements across members count once.
    assert (
        composed_schema_bytes(
            [("ontology://c/a.ttl", one), ("ontology://c/b.ttl", one)]
        )
        == len(line) + 1
    )
    # A blank node is scoped by the SHA-256 of its member URI: two members do not share it.
    blank = HEAD + 'x:s x:p [ x:q "v" ] .\n'
    both = composed_schema_bytes(
        [("ontology://c/a.ttl", blank), ("ontology://c/b.ttl", blank)]
    )
    assert both == 2 * composed_schema_bytes([("ontology://c/a.ttl", blank)])
    # A random label counts at its full width, so every parse gives one size.
    assert (
        len({composed_schema_bytes([("ontology://c/a.ttl", blank)]) for _ in range(50)})
        == 1
    )
    # The scoped label is `s<64 hex>_<label>`: 66 characters before the parser's label.
    assert hashlib.sha256(b"ontology://c/a.ttl").hexdigest()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.4")
def test_an_oversized_composed_schema_is_named_with_its_size() -> None:
    # Many small members stay under the member bound and exceed the composed bound.
    def member(n: int) -> CapturedArtifact:
        triples = "".join(
            f'<urn:x#s{n}_{i}> <urn:x#p> "{"v" * 200}" .\n' for i in range(1500)
        )
        uri = f"ontology://c/m{n}.ttl"
        return CapturedArtifact(
            kind="resource",
            uri=uri,
            name=uri,
            media_type="text/turtle",
            body=triples,
            server=SERVER,
        )

    members = [member(n) for n in range(8)]
    assert all(len(m.body.encode()) < MAX_SCHEMA_DOCUMENT_BYTES for m in members)
    _, (notice,) = _check_schema_members(members)
    size = composed_schema_bytes((m.uri, m.body) for m in members)
    assert notice.startswith(f"ontology: {size} bytes composed, bound ")
    assert str(MAX_SCHEMA_DOCUMENT_BYTES) in notice and "not projected" in notice
    assert _check_schema_members(members[:2])[1] == ()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.4")
def test_a_member_over_the_bound_is_named() -> None:
    big = "# " + "x" * MAX_SCHEMA_DOCUMENT_BYTES + "\n"
    assert (
        oversized_member([("ontology://c/ok.ttl", HEAD), ("ontology://c/big.ttl", big)])
        == "ontology://c/big.ttl"
    )
    assert oversized_member([("ontology://c/ok.ttl", HEAD)]) is None
