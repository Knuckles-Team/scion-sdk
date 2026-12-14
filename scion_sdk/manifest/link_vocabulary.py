"""The names a declared link edge shares with the link contracts (SCION-SOURCE-INGEST-R926.3).

An edge declaration (:class:`~scion_sdk.manifest.sources.EdgeSpec`) names a
contract and a role; :mod:`scion_sdk.links` holds the contracts themselves.
The vocabulary lives here so the declaration never imports the contracts.
"""

from __future__ import annotations

from typing import Literal

__all__ = ["HAS_LINK_KEY", "LINK_KEY_NODE_TYPE", "LinkRole"]

LinkRole = Literal["anchor", "reference", "peer"]

#: The node type of the shared key node every emitting connector mints.
LINK_KEY_NODE_TYPE = "LinkKey"
#: The relationship an anchor or a peer emits from its record to the key node.
HAS_LINK_KEY = "hasLinkKey"
