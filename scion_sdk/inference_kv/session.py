"""One connector's KV session over the engine's KV listener.

The session owns no predictor and chooses no block itself: the decode loop
hands it the renditions and the attention report, and it owns the ordering
(in ``q8`` before ``k2v1-g128``), the monotonic step, the promoted set and
the session end. Every engine refusal is a typed outcome; nothing is
retried unchanged, and a transport failure leaves the promoted set exactly
as it was (no plan).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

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

#: A session token is 1 to 128 characters of ``[A-Za-z0-9._-]``.
_SESSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

#: The precisions the consumer puts, in order: ``q8`` before ``k2v1-g128``.
RENDITION_ORDER = ("q8", "k2v1-g128")
_ALL_PRECISIONS = ("q8", "k2v1-g128", "raw")

#: The closed set of engine codes a session call can surface.
KV_REFUSAL_CODES = frozenset(
    {
        "KV_PRECISION_UNSUPPORTED",
        "KV_PRECISION_UNAVAILABLE",
        "KV_PRECISION_BASE_MISSING",
        "KV_ATTENTION_REPORT_INVALID",
        "KV_ATTENTION_STEP_STALE",
        "KV_SESSION_BUDGET_EXCEEDED",
        "KV_MODEL_VERSION_MISMATCH",
    }
)

_TRANSPORT_ERRORS: tuple[type[BaseException], ...] = (OSError,)
try:  # pragma: no cover - exercised only where httpx is installed
    import httpx

    _TRANSPORT_ERRORS = (*_TRANSPORT_ERRORS, httpx.HTTPError)
except ImportError:
    pass


class KvEngineRefusal(Exception):
    """The engine refused a call with one of the codes in
    :data:`KV_REFUSAL_CODES`; the session surfaces it, never retries it."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@runtime_checkable
class KvClient(Protocol):
    """The engine client the session drives (never re-implemented here).

    The production client is
    :class:`medulla.kvcache.connector.RemoteKVConnector`; it carries the
    listener's bearer credential and the model identity headers on every
    request.
    """

    def put_rendition(self, block_hash: str, precision: str, data: bytes) -> str:
        """Store one rendition; ``"stored"`` or ``"deduplicated"``."""
        ...

    def get_rendition(self, block_hash: str, precision: str) -> bytes | None:
        """The rendition bytes, or ``None`` when the store holds none."""
        ...

    def report_attention(
        self,
        session: str,
        model_id: str,
        model_version: str,
        step: int,
        capacity_blocks: int,
        resident: Sequence[str],
        blocks: Sequence[tuple[str, float]],
    ) -> dict[str, object]:
        """``{"step": int, "promote": [hash], "demote": [hash]}``."""
        ...

    def end_session(self, session: str) -> None:
        """End the session and clear its tally."""
        ...


@dataclass(frozen=True)
class PromotionPlan:
    """The engine's answer: a step and the lists it applies."""

    step: int
    promote: tuple[str, ...]
    demote: tuple[str, ...]


@dataclass(frozen=True)
class RenditionPut:
    """One rendition put: its disposition, a refusal, or a transport loss."""

    disposition: str = ""
    refusal: str = ""
    transport_failed: bool = False


@dataclass(frozen=True)
class RenditionGet:
    """One rendition read: the bytes, a refusal, or a transport loss."""

    data: bytes | None = None
    refusal: str = ""
    transport_failed: bool = False


@dataclass(frozen=True)
class AttentionReport:
    """One attention report: the applied plan, a refusal, or no plan."""

    plan: PromotionPlan | None = None
    refusal: str = ""
    transport_failed: bool = False


@dataclass(frozen=True)
class SessionEnd:
    """The session end: whether the listener cleared its tally."""

    ended: bool = False
    refusal: str = ""
    transport_failed: bool = False


class KvSession:
    """One connector's KV session against the engine's KV listener.

    Args:
        client: The engine client (see :class:`KvClient`).
        session: The session token, 1 to 128 characters of
            ``[A-Za-z0-9._-]``.
        model_id: The model identity the listener records.
        model_version: The model revision the listener records.
    """

    def __init__(
        self, client: KvClient, session: str, model_id: str, model_version: str
    ) -> None:
        if not _SESSION_RE.match(session):
            raise ValueError("a session token is 1 to 128 characters of [A-Za-z0-9._-]")
        if not model_id or not model_version:
            raise ValueError("a KV session names its model identity")
        self._client = client
        self._session = session
        self._model_id = model_id
        self._model_version = model_version
        self._promoted: frozenset[str] = frozenset()
        self._last_step: int | None = None

    @property
    def session(self) -> str:
        """The session token this session serves."""
        return self._session

    @property
    def promoted(self) -> frozenset[str]:
        """The block hashes promoted so far; a transport failure keeps it."""
        return self._promoted

    def put_rendition(
        self, block_hash: str, precision: str, data: bytes
    ) -> RenditionPut:
        """Store one rendition of ``block_hash`` at ``precision``."""
        if precision not in _ALL_PRECISIONS:
            return RenditionPut(refusal="KV_PRECISION_UNSUPPORTED")
        if not _safe_block(block_hash):
            return RenditionPut(refusal="KV_ATTENTION_REPORT_INVALID")
        try:
            disposition = self._client.put_rendition(block_hash, precision, data)
        except KvEngineRefusal as exc:
            return RenditionPut(refusal=exc.code)
        except _TRANSPORT_ERRORS:
            return RenditionPut(transport_failed=True)
        return RenditionPut(disposition=disposition)

    def store_block(
        self, block_hash: str, q8: bytes, k2v1_g128: bytes
    ) -> tuple[RenditionPut, RenditionPut]:
        """Put the ``q8`` rendition before the ``k2v1-g128`` rendition.

        When the base put does not store, the second put is not attempted:
        the listener would refuse it with ``KV_PRECISION_BASE_MISSING`` and
        the session surfaces that code instead of retrying anything.
        """
        renditions = {RENDITION_ORDER[0]: q8, RENDITION_ORDER[1]: k2v1_g128}
        outcomes: list[RenditionPut] = []
        for precision in RENDITION_ORDER:
            outcome = self.put_rendition(block_hash, precision, renditions[precision])
            outcomes.append(outcome)
            if outcome.refusal or outcome.transport_failed:
                break
        while len(outcomes) < len(RENDITION_ORDER):
            outcomes.append(RenditionPut(refusal="KV_PRECISION_BASE_MISSING"))
        return outcomes[0], outcomes[1]

    def get_rendition(self, block_hash: str, precision: str) -> RenditionGet:
        """Read one rendition; a store miss is ``None``, not a refusal."""
        if precision not in _ALL_PRECISIONS:
            return RenditionGet(refusal="KV_PRECISION_UNSUPPORTED")
        if not _safe_block(block_hash):
            return RenditionGet(refusal="KV_ATTENTION_REPORT_INVALID")
        try:
            data = self._client.get_rendition(block_hash, precision)
        except KvEngineRefusal as exc:
            return RenditionGet(refusal=exc.code)
        except _TRANSPORT_ERRORS:
            return RenditionGet(transport_failed=True)
        return RenditionGet(data=data)

    def report_attention(
        self,
        step: int,
        capacity_blocks: int,
        resident: Sequence[str],
        blocks: Sequence[tuple[str, float]],
    ) -> AttentionReport:
        """Report every block's mass in token order and apply the plan.

        A step lower than the session's last step refuses with
        ``KV_ATTENTION_STEP_STALE`` without a send. A refusal or a
        transport failure is no plan: the promoted set stays as it was.
        """
        if isinstance(step, bool) or not isinstance(step, int) or step < 0:
            return AttentionReport(refusal="KV_ATTENTION_REPORT_INVALID")
        if capacity_blocks < 0:
            return AttentionReport(refusal="KV_ATTENTION_REPORT_INVALID")
        if self._last_step is not None and step < self._last_step:
            return AttentionReport(refusal="KV_ATTENTION_STEP_STALE")
        report: list[tuple[str, float]] = []
        try:
            for entry in blocks:
                block_hash, mass = entry
                if (
                    not _safe_block(block_hash)
                    or isinstance(mass, bool)
                    or not isinstance(mass, (int, float))
                    or mass < 0.0
                ):
                    return AttentionReport(refusal="KV_ATTENTION_REPORT_INVALID")
                report.append((block_hash, float(mass)))
            for block_hash in resident:
                if not _safe_block(block_hash):
                    return AttentionReport(refusal="KV_ATTENTION_REPORT_INVALID")
        except (TypeError, ValueError):
            return AttentionReport(refusal="KV_ATTENTION_REPORT_INVALID")
        try:
            answer = self._client.report_attention(
                self._session,
                self._model_id,
                self._model_version,
                step,
                capacity_blocks,
                tuple(resident),
                tuple(report),
            )
        except KvEngineRefusal as exc:
            return AttentionReport(refusal=exc.code)
        except _TRANSPORT_ERRORS:
            return AttentionReport(transport_failed=True)
        plan = _plan_of(answer)
        if plan is None:
            return AttentionReport(refusal="KV_ATTENTION_REPORT_INVALID")
        self._apply(plan)
        return AttentionReport(plan=plan)

    def end(self) -> SessionEnd:
        """End the session; the listener clears its tally."""
        try:
            self._client.end_session(self._session)
        except KvEngineRefusal as exc:
            return SessionEnd(refusal=exc.code)
        except _TRANSPORT_ERRORS:
            return SessionEnd(transport_failed=True)
        self._promoted = frozenset()
        self._last_step = None
        return SessionEnd(ended=True)

    def _apply(self, plan: PromotionPlan) -> None:
        self._promoted = (self._promoted | set(plan.promote)) - set(plan.demote)
        self._last_step = plan.step


def _safe_block(block_hash: str) -> bool:
    """A block hash is never empty and never contains ``~``."""
    return isinstance(block_hash, str) and bool(block_hash) and "~" not in block_hash


def _plan_of(answer: object) -> PromotionPlan | None:
    if not isinstance(answer, dict):
        return None
    step = answer.get("step")
    promote = answer.get("promote")
    demote = answer.get("demote")
    if (
        isinstance(step, bool)
        or not isinstance(step, int)
        or step < 0
        or not isinstance(promote, list)
        or not isinstance(demote, list)
        or not all(isinstance(item, str) for item in (*promote, *demote))
    ):
        return None
    return PromotionPlan(step=step, promote=tuple(promote), demote=tuple(demote))
