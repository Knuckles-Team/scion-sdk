"""Where a connector keeps its finished pack, and which resources describe it.

SCION-CONNECTOR-CONTROL-R650.1.6 and R650.1.7.
"""

from __future__ import annotations

__all__ = [
    "MAX_FILE_BYTES",
    "PACK_FILE",
    "PACK_SCHEMES",
    "PACK_URI",
    "SERVER_URIS",
    "describes_connector",
]

#: The file in the package folder of a connector, and the resource that serves it.
PACK_FILE = "connector_pack.gz"
PACK_URI = "connector://pack"
#: The largest file a server serves.
MAX_FILE_BYTES = 16 << 20

#: The closed list of what a pack holds, with ``connector://resources``. A ``data://``
#: address gives the declared contract of a source; its rows come from an operation.
PACK_SCHEMES = frozenset(
    {"ontology", "shapes", "model-profile", "a2a-card", "data", "seed", "ui"}
)
#: What a server says about itself; no part of its pack.
SERVER_URIS = frozenset({"connector://status", "connector://release", PACK_URI})


def describes_connector(uri: str) -> bool:
    """Whether the address describes the connector itself and is no content of it."""
    scheme, separator, _ = uri.partition("://")
    if uri in SERVER_URIS or uri == "connector://resources":
        return True
    return bool(separator) and scheme in PACK_SCHEMES
