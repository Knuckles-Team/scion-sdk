"""Read the source text of one extraction unit from the engine.

An ``Extraction`` job names a chunk node, and the engine stores the chunk's
text on that node, so the served node read answers it
(MEDULLA-INGEST-WORKER-R921.10). The unit's one atom is the chunk itself: the
answer is the atom shape ``{"atoms": [{"atom": <chunk id>, "text": <text>}]}``
that :meth:`scion_sdk.runner.ontology_extraction.UnitText.from_engine` reads.
A node that is absent or holds no text answers no atom, and the extraction
then refuses ``EXTRACTION_UNIT_EMPTY`` before any model call.
"""

from __future__ import annotations

from typing import Any

from scion_sdk.runner.release_pins import node_properties

__all__ = ["read_unit_text"]


async def read_unit_text(
    client: Any, unit: str, graph: str | None = None
) -> dict[str, Any]:
    """The atoms of ``unit``, read through the engine's served node read."""
    # spec: SCION-SOURCE-INGEST-R921.7
    from medulla.generated.graph import send_get_node_properties

    try:
        result = await send_get_node_properties(client, {"node_id": unit}, graph)
    except KeyError:
        return {"atoms": []}
    text = node_properties(result).get("text")
    if not isinstance(text, str) or not text.strip():
        return {"atoms": []}
    return {"atoms": [{"atom": unit, "text": text}]}
