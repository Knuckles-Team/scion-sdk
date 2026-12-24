"""One connector's supervised loop: connect, cycle, follow changes, back off."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

import anyio

from scion_sdk.adapters.ocr_fragments import OcrExtractor
from scion_sdk.error_text import error_text
from scion_sdk.ingest.backoff import Backoff
from scion_sdk.ports.change_source import ChangeEvent, ChangeSource
from scion_sdk.ports.session import McpSession
from scion_sdk.ports.source_adapter import SourceAdapter
from scion_sdk.runner.credentialed_endpoint import resolve_endpoint
from scion_sdk.runner.derived_fragments import send_derived
from scion_sdk.runner.descriptors import ConnectorDescriptor
from scion_sdk.runner.errors import RunnerConfigurationError, StageCycleFailed
from scion_sdk.runner.governance import GovernanceSchedule, sync_governance
from scion_sdk.runner.health_reporting import (
    note_cycle_failure,
    note_cycle_success,
    note_stage_report,
)
from scion_sdk.runner.logs import structured
from scion_sdk.runner.ontology_extraction import (
    EngineRefusal,
    ModelCall,
    OntologySlice,
    UnitText,
    extract_facts,
)
from scion_sdk.runner.ontology_induction import OntologySample, induce
from scion_sdk.runner.plans import (
    CyclePlan,
    change_plan,
    full_plan,
    load_sync_adapters,
)
from scion_sdk.runner.provisioning import provision_content
from scion_sdk.runner.services import RunnerServices
from scion_sdk.runner.stage_runner import run_stages
from scion_sdk.runner.syncing import SyncTarget, sync_stream

__all__ = ["ConnectorWorker", "IngestEngine", "IngestJobs"]

_logger = logging.getLogger(__name__)

Adapters = Mapping[str, SourceAdapter]

#: The job kinds the cycle dispatches; the engine owns the schedule.
EXTRACTION_JOB_KIND = "Extraction"
INDUCTION_JOB_KIND = "Induction"
DERIVED_JOB_KIND = "Derived"


@runtime_checkable
class IngestEngine(Protocol):
    """The engine's job and ingest surface the cycle dispatches through.

    The engine decides: it claims the worker, hands each job, serves the
    slice, sample and receipt reads, and receives every batch. The worker
    never substitutes its own schedule and never resends a refused batch.
    """

    async def claim_ingest_job(self) -> Mapping[str, Any] | None:
        """One pending job, or ``None`` when the queue holds none."""
        ...

    async def read_ontology_slice(self, unit: str) -> Mapping[str, Any]:
        """The ``OntologySlice`` document the engine admits for one unit."""
        ...

    async def read_unit_text(self, unit: str) -> Mapping[str, Any]:
        """The unit's source text as ``{"atoms": [{"atom", "text"}]}``."""
        ...

    async def read_ontology_sample(self, scope: str) -> Mapping[str, Any]:
        """The ``OntologySample`` document for one induction scope."""
        ...

    async def read_document_receipt(self, document: str) -> Mapping[str, Any]:
        """The receipt listing the document's visual units."""
        ...

    async def read_unit_bytes(self, unit_id: str) -> bytes:
        """One visual unit's bytes."""
        ...

    async def source_ingest(self, batch: Mapping[str, Any]) -> Mapping[str, Any]:
        """One exact batch body; raise :class:`EngineRefusal` on a code."""
        ...

    async def acknowledge_ingest_job(
        self, job: Mapping[str, Any], outcome: str, detail: str = ""
    ) -> None:
        """Ack the claimed job after its body returned."""
        ...


@dataclass(frozen=True)
class IngestJobs:
    """The engine port and injected callables the ingest jobs run under.

    Args:
        engine: The engine's job and ingest surface.
        model: The injected language-model call for extraction and
            induction; the worker holds no model name of its own.
        ocr: The R908 OCR extractor for derived units; the worker adds no
            second reader.
    """

    engine: IngestEngine
    model: ModelCall
    ocr: OcrExtractor | None = None


class ConnectorWorker:
    """Serves one connector over one MCP session at a time.

    Args:
        descriptor: The connector to serve.
        services: The shared ports and settings.
        limiter: Bounds how many connector cycles run at once, runner-wide.
    """

    def __init__(
        self,
        descriptor: ConnectorDescriptor,
        services: RunnerServices,
        limiter: anyio.CapacityLimiter,
        clock: Callable[[], datetime] | None = None,
        ingest: IngestJobs | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._descriptor = descriptor
        self._services = services
        self._limiter = limiter
        self._ingest = ingest
        settings = services.settings
        self._backoff = Backoff(
            settings.backoff_initial_seconds, settings.backoff_max_seconds
        )
        self._resource_uris: frozenset[str] = frozenset()
        self._governance = GovernanceSchedule(descriptor.permission_sync_interval_s)

    async def run_once(self) -> bool:
        """Connect and run one full cycle; ``False`` when it failed (logged)."""
        name = self._descriptor.connector
        try:
            await self._connect(follow=False)
        except Exception as exc:
            note_cycle_failure(self._services.health, name, next_retry_seconds=None)
            _logger.error(
                "connector %s failed: %s",
                name,
                exc,
                extra=structured("connector_failed", name, error=str(exc)),
            )
            return False
        return True

    async def serve(self) -> None:
        """Serve until cancelled, reconnecting with backoff after any failure."""
        name = self._descriptor.connector
        while True:
            try:
                await self._connect(follow=True)
            except Exception as exc:
                delay = self._backoff.next_delay()
                note_cycle_failure(
                    self._services.health, name, next_retry_seconds=delay
                )
                _logger.error(
                    "connector %s failed, retrying in %.1fs: %s",
                    name,
                    delay,
                    exc,
                    extra=structured(
                        "connector_failed", name, error=str(exc), retry_in=delay
                    ),
                )
                await anyio.sleep(delay)

    async def _connect(self, *, follow: bool) -> None:
        endpoint = await resolve_endpoint(self._services, self._descriptor)
        async with self._services.transport.session(endpoint) as session:
            adapters = await load_sync_adapters(
                self._descriptor, session, policy=self._services.source_adapter_policy
            )
            await self._cycle(session, adapters, full_plan(self._descriptor, adapters))
            self._backoff.reset()
            if follow:
                await self._follow(session, adapters)

    async def _follow(self, session: McpSession, adapters: Adapters) -> None:
        watched = await self._watch(session, None)
        while True:
            changes = await self._wait(session)
            plan = (
                change_plan(self._descriptor, changes, self._resource_uris)
                if changes
                else full_plan(self._descriptor, adapters)
            )
            await self._cycle(session, adapters, plan)
            watched = await self._watch(session, watched)

    async def _watch(
        self, session: McpSession, watched: frozenset[str] | None
    ) -> frozenset[str] | None:
        wanted = self._resource_uris | frozenset(self._descriptor.data_resources)
        if not isinstance(session, ChangeSource) or wanted == watched:
            return watched
        listening = await session.watch(sorted(wanted))
        name = self._descriptor.connector
        _logger.info(
            "connector %s follows changes by %s",
            name,
            "subscriptions/listen" if listening else "notifications and schedule",
            extra=structured(
                "change_subscription", name, listening=listening, resources=len(wanted)
            ),
        )
        return wanted

    async def _wait(self, session: McpSession) -> frozenset[ChangeEvent]:
        interval = self._descriptor.interval_seconds
        if not isinstance(session, ChangeSource):
            await anyio.sleep(interval)
            return frozenset()
        with anyio.move_on_after(interval):
            return await session.next_changes()
        return frozenset()

    async def _cycle(
        self, session: McpSession, adapters: Adapters, plan: CyclePlan
    ) -> None:
        async with self._limiter:
            if plan.provision:
                await self._provision(session)
            for preset in sorted(plan.presets):
                await self._sync(session, adapters[preset])
            if plan.stages:
                await self._stages(session, adapters, plan)
            if self._ingest is not None:
                await self._ingest_jobs()
            await self._govern()
        note_cycle_success(self._services.health, self._descriptor.connector)

    async def _ingest_jobs(self) -> None:
        """Claim and dispatch the engine's ingest jobs until the queue drains.

        The engine owns the schedule and the retry: a refused batch is never
        resent unchanged, and every claimed job is acked after its body
        returned.
        """
        ingest = self._ingest
        if ingest is None:  # pragma: no cover - the caller checks first
            return
        while True:
            job = await ingest.engine.claim_ingest_job()
            if job is None:
                return
            outcome, detail = await self._ingest_job_outcome(job)
            await ingest.engine.acknowledge_ingest_job(job, outcome, detail)

    async def _ingest_job_outcome(self, job: Mapping[str, Any]) -> tuple[str, str]:
        """Run one claimed job; the ack outcome and its detail."""
        ingest = self._ingest
        if ingest is None:  # pragma: no cover - the caller checks first
            return "failed", "the worker holds no ingest port"
        kind = str(job.get("kind", ""))
        try:
            if kind == EXTRACTION_JOB_KIND:
                return await self._extraction_job(job)
            if kind == INDUCTION_JOB_KIND:
                return await self._induction_job(job)
            if kind == DERIVED_JOB_KIND:
                return await self._derived_job(job)
        except EngineRefusal as exc:
            return "failed", exc.code
        except Exception as exc:
            text = error_text(exc)
            _logger.error("ingest job failed: %s", text.log)
            return "failed", text.client
        return "failed", f"no handler for job kind {kind!r}"

    async def _extraction_job(self, job: Mapping[str, Any]) -> tuple[str, str]:
        ingest = self._ingest
        if ingest is None:  # pragma: no cover - the caller checks first
            return "failed", "the worker holds no ingest port"
        unit = str(job.get("unit", ""))
        document = await ingest.engine.read_ontology_slice(unit)
        slice = OntologySlice.from_engine(document)
        text = UnitText.from_engine(unit, await ingest.engine.read_unit_text(unit))
        outcome = await extract_facts(
            connector=self._descriptor.connector,
            ontology_slice=slice,
            unit=text,
            model=ingest.model,
            send=ingest.engine,
            extractor=str(job.get("extractor", "")),
            model_id=str(job.get("model_id", "")),
            model_revision=str(job.get("model_revision", "")),
            drain_id=str(job.get("drain_id", "")),
            staging=str(job.get("staging", "")),
        )
        if outcome.refusal:
            return "failed", outcome.refusal
        return "succeeded", ""

    async def _induction_job(self, job: Mapping[str, Any]) -> tuple[str, str]:
        ingest = self._ingest
        if ingest is None:  # pragma: no cover - the caller checks first
            return "failed", "the worker holds no ingest port"
        scope = str(job.get("scope", ""))
        document = await ingest.engine.read_ontology_sample(scope)
        sample = OntologySample.from_engine(document)
        outcome = await induce(
            connector=self._descriptor.connector,
            sample=sample,
            model=ingest.model,
            send=ingest.engine,
        )
        if outcome.refusal:
            return "failed", outcome.refusal
        return "succeeded", ""

    async def _derived_job(self, job: Mapping[str, Any]) -> tuple[str, str]:
        ingest = self._ingest
        if ingest is None:  # pragma: no cover - the caller checks first
            return "failed", "the worker holds no ingest port"
        if ingest.ocr is None:
            raise RunnerConfigurationError(
                "the worker holds no OCR extractor for a derived job"
            )
        document = str(job.get("document", ""))
        receipt = await ingest.engine.read_document_receipt(document)
        outcome = await send_derived(
            connector=self._descriptor.connector,
            receipt=receipt,
            read_unit=ingest.engine.read_unit_bytes,
            ocr=ingest.ocr,
            model_id=str(job.get("model_id", "")),
            model_revision=str(job.get("model_revision", "")),
            send=ingest.engine,
        )
        if outcome.refusal:
            return "failed", outcome.refusal
        return "succeeded", ""

    async def _govern(self) -> None:
        sources = self._services.governance or {}
        source = sources.get(self._descriptor.connector)
        if source is not None:
            await sync_governance(
                source,
                self._services.sink,
                self._clock(),
                self._governance,
                connector=self._descriptor.connector,
            )

    async def _stages(
        self, session: McpSession, adapters: Adapters, plan: CyclePlan
    ) -> None:
        descriptor, services = self._descriptor, self._services
        target = SyncTarget(
            connector=descriptor.connector,
            sink=services.sink,
            max_pages=descriptor.max_pages_per_cycle,
            empty_authoritative_approval=descriptor.empty_authoritative_approval
            or None,
            tenant=descriptor.tenant,
            stages=plan.stages,
        )
        report = await run_stages(target, session, adapters, run_id=uuid.uuid4().hex)
        note_stage_report(services.health, descriptor.connector, report)
        if not report.succeeded:
            raise StageCycleFailed(descriptor.connector)

    async def _provision(self, session: McpSession) -> None:
        name, services = self._descriptor.connector, self._services
        outcome = await provision_content(
            session,
            connector=name,
            kinds=services.kinds,
            sink=services.sink,
            pins=services.release_pins,
        )
        self._resource_uris = outcome.resource_uris
        event = "pack_imported" if outcome.changed else "pack_unchanged"
        _logger.info(
            "connector %s %s %s",
            name,
            event,
            outcome.pack_digest,
            extra=structured(
                event, name, pack_digest=outcome.pack_digest, imported=outcome.imported
            ),
        )

    async def _sync(self, session: McpSession, adapter: SourceAdapter) -> None:
        descriptor, services = self._descriptor, self._services
        target = SyncTarget.configured(
            descriptor.connector,
            services.sink,
            descriptor.max_pages_per_cycle,
            descriptor.empty_authoritative_approval,
        )
        outcome = await sync_stream(session, adapter, target)
        _logger.info(
            "connector %s synced %s: %d pages, %d records, %d accepted",
            descriptor.connector,
            outcome.stream,
            outcome.pages,
            outcome.records,
            outcome.accepted,
            extra=structured(
                "stream_synced",
                descriptor.connector,
                stream=outcome.stream,
                pages=outcome.pages,
                records=outcome.records,
                accepted=outcome.accepted,
                exhausted=outcome.exhausted,
            ),
        )
