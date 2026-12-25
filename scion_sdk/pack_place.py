"""Where a connector keeps and serves its finished pack (SCION-CONNECTOR-CONTROL-R650.1.6)."""

from __future__ import annotations

__all__ = ["MAX_FILE_BYTES", "PACK_FILE", "PACK_URI"]

#: The file in the package folder of a connector, and the resource that serves it.
PACK_FILE = "connector_pack.gz"
PACK_URI = "connector://pack"
#: The largest file a server serves.
MAX_FILE_BYTES = 16 << 20
