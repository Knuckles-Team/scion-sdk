"""The worker reads its unit's text through the served node read (R921.7)."""

from __future__ import annotations

from typing import Any

import msgpack
import pytest

from scion_sdk.runner.ontology_extraction import UnitText
from scion_sdk.runner.release_pins import node_properties
from scion_sdk.runner.unit_text import read_unit_text

CHUNK = "chunk:doc-1:0"
TEXT = "Ada Lovelace was the daughter of Lord Byron."


@pytest.mark.spec("SCION-SOURCE-INGEST-R921.7")
async def test_the_unit_text_is_the_chunk_node_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = object()
    sent: list[tuple[Any, ...]] = []
    nodes = {
        CHUNK: {"type": "Chunk", "document_id": "doc-1", "text": TEXT},
        "chunk:blank": {"type": "Chunk", "document_id": "doc-1", "text": "  "},
    }

    async def send(engine: Any, params: dict[str, Any], graph: Any) -> bytes:
        sent.append((engine, params, graph))
        if params["node_id"] == "chunk:raises":
            raise KeyError(params["node_id"])
        return msgpack.packb(nodes.get(params["node_id"], {}))

    monkeypatch.setattr("medulla.generated.graph.send_get_node_properties", send)

    document = await read_unit_text(client, CHUNK, "tenant-graph")
    assert sent[0] == (client, {"node_id": CHUNK}, "tenant-graph")
    assert document == {"atoms": [{"atom": CHUNK, "text": TEXT}]}
    assert UnitText.from_engine(CHUNK, document).atoms == ((CHUNK, TEXT),)

    # The engine answers a node read as MessagePack bytes.
    assert node_properties(msgpack.packb(nodes[CHUNK]))["text"] == TEXT
    assert node_properties(b"\xc1") == {}

    # An absent node, a blank text and an unknown id answer no atom.
    for unit in ("chunk:absent", "chunk:blank", "chunk:raises"):
        assert await read_unit_text(client, unit) == {"atoms": []}
