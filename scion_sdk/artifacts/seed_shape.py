"""The engine's tool shape, checked before a pack is written (SCION-CONNECTOR-CONTROL-R999.2).

The engine refuses a whole pack at import when one ``Tool`` of its seed has not
exactly one ``name`` and at least one ``capabilityCategory``. The builder asks
the same question, so no connector learns it only at import.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import cast

from scion_sdk.contracts import CapturedArtifact
from scion_sdk.manifest.seed_graph import SeedGraphError
from scion_sdk.ontology_namespaces import CORE_NAMESPACE

__all__ = ["check_seed_tools", "is_old_seed_file", "seed_parts"]

#: The one seed file that releases built before the seed parts serve.
_OLD_SEED_FILE = re.compile(r"^seed://[^/]+/seed\.ttl$")


def is_old_seed_file(uri: str) -> bool:
    """Whether ``uri`` is the single seed file of an older connector release."""
    return _OLD_SEED_FILE.match(uri) is not None


def seed_parts(entries: Sequence[CapturedArtifact]) -> list[CapturedArtifact]:
    """The captured seed parts; the old single file is a document, not a part."""
    return [
        entry
        for entry in entries
        if entry.kind == "resource"
        and entry.uri.startswith("seed://")
        and not is_old_seed_file(entry.uri)
    ]


_MISSHAPEN_TOOLS = f"""\
PREFIX kg: <{CORE_NAMESPACE}>
SELECT ?tool WHERE {{
  ?tool a kg:Tool .
  OPTIONAL {{ ?tool kg:name ?name }}
  OPTIONAL {{ ?tool kg:capabilityCategory ?category }}
}} GROUP BY ?tool
HAVING (COUNT(DISTINCT ?name) != 1 || COUNT(?category) = 0)
ORDER BY ?tool
"""


def check_seed_tools(entries: Sequence[CapturedArtifact]) -> None:
    """Refuse a seed with a tool the engine would not accept.

    Raises:
        SeedGraphError: ``SEED_SHACL_VIOLATION``, naming the first such tool.
    """
    import pyoxigraph

    store = pyoxigraph.Store()
    for entry in seed_parts(entries):
        store.load(entry.body, format=pyoxigraph.RdfFormat.TURTLE)
    rows = cast(pyoxigraph.QuerySolutions, store.query(_MISSHAPEN_TOOLS))
    for row in rows:
        raise SeedGraphError(
            "SEED_SHACL_VIOLATION",
            f"{row['tool'].value} needs exactly one name and a capabilityCategory",
        )
