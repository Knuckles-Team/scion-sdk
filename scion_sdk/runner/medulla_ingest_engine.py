"""The production engine adapter behind the worker's ``IngestEngine`` port.

Every call goes through the generated engine client. The task-queue, slice and
sample methods go through the client's generic sender, so an engine client
that does not carry a method answers :class:`EngineMethodUnavailable` rather
than a bare ``ValueError``. An engine refusal code surfaces as
:class:`~scion_sdk.runner.ontology_extraction.EngineRefusal`.

A claimed task's ``payload_ref`` is the JSON text of its ``IngestJobEnvelope``.
The adapter answers the job mapping the worker dispatches: the envelope kind in
the worker's spelling (``extraction`` is ``Extraction``), the envelope target
under the key that kind reads (``unit``, ``scope`` or ``document``), and the
task fields the ack needs.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from medulla.client import EngineResponseError
from medulla.generated import _runtime, ingestion

from scion_sdk.runner.ontology_extraction import EXTRACTION_UNIT_EMPTY, EngineRefusal
from scion_sdk.runner.release_pins import node_properties
from scion_sdk.runner.unit_text import read_unit_text

__all__ = ["EngineMethodUnavailable", "MedullaIngestEngine"]

#: The ack outcomes the engine's ``TaskQueueAck`` accepts, by lower-case name.
_ACK_OUTCOMES = {"succeeded": "Succeeded", "failed": "Failed", "retry": "Retry"}
#: The job key each worker job kind reads its envelope target from.
_TARGET_KEYS = {"Extraction": "unit", "Induction": "scope", "Derived": "document"}
#: The engine's default ``OntologySliceRequest.max_classes``.
_SLICE_MAX_CLASSES = 32
#: The engine's default ``OntologySampleRequest`` bounds and seed.
_SAMPLE_MAX_DOCUMENTS = 20
_SAMPLE_MAX_UNITS = 200
_SAMPLE_SEED = 0


class EngineMethodUnavailable(RuntimeError):
    """The engine client carries no served method for one worker read or call."""

    def __init__(self, method: str) -> None:
        self.method = method
        super().__init__(f"engine client lacks {method}")


def _worker_kind(kind: str) -> str:
    """The worker's spelling of an envelope kind: ``skill_workflows`` is ``SkillWorkflows``."""
    return "".join(part.capitalize() for part in kind.split("_"))


def _envelope(payload_ref: str) -> dict[str, Any]:
    try:
        envelope = json.loads(payload_ref)
    except ValueError:
        return {}
    return envelope if isinstance(envelope, dict) else {}


def _job(task: Mapping[str, Any]) -> dict[str, Any]:
    """The job mapping the worker dispatches for one claimed task."""
    payload_ref = str(task.get("payload_ref", ""))
    envelope = _envelope(payload_ref)
    kind = _worker_kind(str(envelope.get("kind") or task.get("kind", "")))
    job: dict[str, Any] = {
        "task_id": str(task.get("task_id", "")),
        "queue": str(task.get("queue", "")),
        "attempt": task.get("attempt", 0),
        "lease_expires_at_ms": task.get("lease_expires_at_ms", 0),
        "payload_ref": payload_ref,
        "kind": kind,
    }
    if envelope:
        job["envelope"] = envelope
        target = str(envelope.get("target", ""))
        job["target"] = target
        key = _TARGET_KEYS.get(kind)
        if key is not None:
            job[key] = target
    return job


class MedullaIngestEngine:
    """The worker's ``IngestEngine`` over one generated engine client.

    Args:
        client: The generated engine client.
        worker_id: The worker id the engine admitted.
        grant_id: The admission grant the claims run under.
        lease_ms: The lease each claim asks for, from the engine's grant.
        graph: The request graph, or ``None`` for the client's default.
    """

    def __init__(
        self,
        client: Any,
        *,
        worker_id: str,
        grant_id: str,
        lease_ms: int,
        graph: str | None = None,
    ) -> None:
        self._client = client
        self._worker_id = worker_id
        self._grant_id = grant_id
        self._lease_ms = lease_ms
        self._graph = graph

    async def _send(self, method: str, params: dict[str, Any]) -> Any:
        try:
            return await _runtime.send_by_id(self._client, method, params, self._graph)
        except ValueError as exc:
            raise EngineMethodUnavailable(method) from exc
        except EngineResponseError as exc:
            raise EngineRefusal(exc.code) from exc

    async def claim_ingest_job(self) -> Mapping[str, Any] | None:
        """One claimed task as the worker's job, or ``None`` when none is pending."""
        result = await self._send(
            "TaskQueueClaim",
            {
                "worker_id": self._worker_id,
                "grant_id": self._grant_id,
                "lease_ms": self._lease_ms,
            },
        )
        if result is None:
            return None
        task = node_properties(result)
        return _job(task) if task else None

    async def acknowledge_ingest_job(
        self, job: Mapping[str, Any], outcome: str, detail: str = ""
    ) -> None:
        """Ack the claimed task with the engine's spelling of ``outcome``."""
        ack = _ACK_OUTCOMES.get(outcome.lower())
        if ack is None:
            raise ValueError(f"unknown ack outcome {outcome!r}")
        await self._send(
            "TaskQueueAck",
            {
                "task_id": str(job.get("task_id", "")),
                "worker_id": self._worker_id,
                "outcome": ack,
                "detail": detail,
            },
        )

    async def read_unit_text(self, unit: str) -> Mapping[str, Any]:
        """The unit's atoms, read through the engine's served node read."""
        return await read_unit_text(self._client, unit, self._graph)

    async def read_ontology_slice(self, unit: str) -> Mapping[str, Any]:
        """The slice the engine admits for the unit's text.

        A unit with no served text refuses ``EXTRACTION_UNIT_EMPTY`` before
        the slice is asked.
        """
        atoms = (await self.read_unit_text(unit)).get("atoms", [])
        text = "\n".join(str(atom.get("text", "")) for atom in atoms)
        if not text:
            raise EngineRefusal(EXTRACTION_UNIT_EMPTY)
        result = await self._send(
            "OntologySlice",
            {"request": {"unit_text": text, "max_classes": _SLICE_MAX_CLASSES}},
        )
        return node_properties(result)

    async def read_ontology_sample(self, scope: str) -> Mapping[str, Any]:
        """The engine's sample for one induction scope, a container id."""
        result = await self._send(
            "OntologySample",
            {
                "request": {
                    "scope": {"container_id": scope},
                    "max_documents": _SAMPLE_MAX_DOCUMENTS,
                    "max_units": _SAMPLE_MAX_UNITS,
                    "seed": _SAMPLE_SEED,
                }
            },
        )
        return node_properties(result)

    async def read_document_receipt(self, document: str) -> Mapping[str, Any]:
        """The document's visual units, read from its ``Document`` node."""
        from medulla.generated.graph import send_get_node_properties

        try:
            properties = node_properties(
                await send_get_node_properties(
                    self._client, {"node_id": document}, self._graph
                )
            )
        except KeyError:
            properties = {}
        units = properties.get("visual_units")
        return {
            "document_id": document,
            "file_sha256": str(properties.get("source_raw_sha256", "")),
            "units": units if isinstance(units, list) else [],
        }

    async def read_unit_bytes(self, unit_id: str) -> bytes:
        """No served engine method answers a visual unit's bytes yet."""
        raise EngineMethodUnavailable("read_unit_bytes")

    async def source_ingest(self, batch: Mapping[str, Any]) -> Mapping[str, Any]:
        """Send one exact batch; an engine refusal code raises ``EngineRefusal``."""
        try:
            outcome = await ingestion.send_source_ingest(
                self._client, dict(batch), self._graph
            )
        except EngineResponseError as exc:
            raise EngineRefusal(exc.code) from exc
        if outcome.outcome != "accepted":
            # A quarantined batch committed nothing: refuse it, never report it as a receipt.
            raise EngineRefusal(f"source_quarantined:{outcome.receipt.reason.value}")
        receipt = outcome.receipt
        dump = getattr(receipt, "model_dump", None)
        return dump(mode="json") if callable(dump) else node_properties(receipt)
