"""One question about tool-use contracts, asked of an engine or of one connector.

SCION-CONNECTOR-CONTROL-R999.8: a reader names no resource address and no kind
of pack entry. With an engine it sends :data:`CONTRACT_STEPS_QUERY` to the
default graph of the served SPARQL read; without one it calls
:func:`read_surface_contracts`, which asks the same question of the served
resources.
"""

from __future__ import annotations

from typing import Any, NamedTuple, cast

from scion_sdk.ontology_namespaces import (
    CORE_NAMESPACE,
    SURFACE_CONTRACT_NAMESPACE,
)

__all__ = ["CONTRACT_STEPS_QUERY", "ContractStep", "read_surface_contracts"]

CONTRACT_STEPS_QUERY = f"""\
PREFIX sc: <{SURFACE_CONTRACT_NAMESPACE}>
PREFIX kg: <{CORE_NAMESPACE}>
SELECT ?contract ?task ?order ?tool WHERE {{
  ?contract a sc:ToolUseContract ; sc:forTask ?task ; kg:hasStep ?step .
  ?step sc:stepOrder ?order ; sc:callsTool ?tool .
}} ORDER BY ?contract ?order
"""


class ContractStep(NamedTuple):
    """One row of :data:`CONTRACT_STEPS_QUERY`."""

    contract: str
    task: str
    order: int
    tool: str


async def read_surface_contracts(client: Any) -> tuple[ContractStep, ...]:
    """The contract steps of the one connector ``client`` is connected to.

    Every served Turtle resource is read into one graph. A connector that does
    not answer raises its own error; it is never an empty result.
    """
    import pyoxigraph

    store = pyoxigraph.Store()
    for resource in await client.list_resources():
        if resource.mimeType != "text/turtle":
            continue
        for content in await client.read_resource(resource.uri):
            store.load(content.text, format=pyoxigraph.RdfFormat.TURTLE)
    return tuple(
        ContractStep(
            row["contract"].value,
            row["task"].value,
            int(row["order"].value),
            row["tool"].value,
        )
        for row in cast(pyoxigraph.QuerySolutions, store.query(CONTRACT_STEPS_QUERY))
    )
