"""The inference connector's KV session: renditions, attention, promotion.

SCION-CONNECTOR-CONTROL-R937. A connector stores the ``q8`` rendition of a
block before its ``k2v1-g128`` rendition, reports the attention mass of
every block of the session in token order with a step that never decreases,
applies the ``promote`` and ``demote`` lists of the answer, and ends the
session when it finishes. The engine client
(:class:`~medulla.kvcache.connector.RemoteKVConnector`) is imported, never
re-implemented: this package drives it through the :class:`KvClient` seam.

The engine codes ``KV_PRECISION_UNSUPPORTED``,
``KV_PRECISION_UNAVAILABLE``, ``KV_PRECISION_BASE_MISSING``,
``KV_ATTENTION_REPORT_INVALID``, ``KV_ATTENTION_STEP_STALE``,
``KV_SESSION_BUDGET_EXCEEDED`` and ``KV_MODEL_VERSION_MISMATCH`` surface as
typed outcomes and are never retried unchanged. A transport failure or a
timeout is no plan: the session keeps its current promoted set. The client
holds no predictor and chooses no block itself.
"""

from __future__ import annotations

from scion_sdk.inference_kv.session import (
    KV_REFUSAL_CODES,
    RENDITION_ORDER,
    AttentionReport,
    KvClient,
    KvEngineRefusal,
    KvSession,
    PromotionPlan,
    RenditionGet,
    RenditionPut,
    SessionEnd,
)

__all__ = [
    "KV_REFUSAL_CODES",
    "RENDITION_ORDER",
    "AttentionReport",
    "KvClient",
    "KvEngineRefusal",
    "KvSession",
    "PromotionPlan",
    "RenditionGet",
    "RenditionPut",
    "SessionEnd",
]
