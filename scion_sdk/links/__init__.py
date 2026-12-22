"""Cross-connector link contracts (SCION-SOURCE-INGEST-R926)."""

from scion_sdk.links.contracts import (
    HAS_LINK_KEY,
    LINK_CONTRACTS,
    LINK_KEY_NODE_TYPE,
    PEER_KEY_RELATIONSHIPS,
    LinkContract,
    LinkContractError,
    LinkMode,
    LinkRole,
    build_registry,
    declaration_problem,
    get_contract,
    key_node_id,
    normalize_key,
)
from scion_sdk.links.keys import (
    MAX_KEY_LENGTH,
    KeyNormalizer,
    lower_trimmed,
    make_normalizer,
    upper_trimmed,
)

__all__ = [
    "HAS_LINK_KEY",
    "LINK_CONTRACTS",
    "LINK_KEY_NODE_TYPE",
    "MAX_KEY_LENGTH",
    "PEER_KEY_RELATIONSHIPS",
    "KeyNormalizer",
    "LinkContract",
    "LinkContractError",
    "LinkMode",
    "LinkRole",
    "build_registry",
    "declaration_problem",
    "get_contract",
    "key_node_id",
    "lower_trimmed",
    "make_normalizer",
    "normalize_key",
    "upper_trimmed",
]
