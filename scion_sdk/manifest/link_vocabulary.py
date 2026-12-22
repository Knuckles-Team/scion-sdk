"""The names a declared link edge shares with the link contracts (SCION-SOURCE-INGEST-R926.3).

An edge declaration (:class:`~scion_sdk.manifest.sources.EdgeSpec`) names a
contract and a role; :mod:`scion_sdk.links` holds the contracts themselves.
The vocabulary lives here so the declaration never imports the contracts.
"""

from __future__ import annotations

from typing import Literal

__all__ = [
    "HAS_LINK_KEY",
    "LINK_KEY_NODE_TYPE",
    "PEER_KEY_RELATIONSHIPS",
    "LinkRole",
]

LinkRole = Literal["anchor", "reference", "peer"]

#: The node type of the shared key node every emitting connector mints.
LINK_KEY_NODE_TYPE = "LinkKey"
#: The relationship an anchor emits from its record to the key node, and a peer of a
#: contract that derives no property between its peers.
HAS_LINK_KEY = "hasLinkKey"
#: The relationships the peers of the other peer contracts emit, one per contract. Each
#: is a core sub-property of ``hasLinkKey``, so a shared key derives the property of its
#: own contract only.
PEER_KEY_RELATIONSHIPS = frozenset(
    {"hasHostKey", "hasHostnameKey", "hasMediaKey", "hasDeviceKey", "hasAliasKey"}
)
