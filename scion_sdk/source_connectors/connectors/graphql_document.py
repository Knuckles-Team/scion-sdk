"""Profile-driven GraphQL document ingestion with a zero-PII persistence gate.

The connector is intentionally source-neutral. Production callers provide only
a neutral ``source_alias``, a secret-backed ``profile_ref``, an operation name,
and variables. The resolved profile (endpoint, headers, query documents, and
field mappings) remains process-local and is never copied into document
metadata, checkpoints, logs, or traces.

Mapped entities leave the connector as governed changes: an upsert is a
:class:`~scion_sdk.ingest.model.Entity` whose properties carry the
source ACL, classification, retention and legal hold; a removal is a
:class:`~scion_sdk.ingest.model.Withdrawal`. Install the ``graphql``
extra for the query parser.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from scion_sdk.access_notice import (
    note_restricted_without_list,
    note_unconfigured_access,
)
from scion_sdk.credentials.resolution import resolve_secret_reference
from scion_sdk.data_prep.classification import DataClassification
from scion_sdk.privacy import PersistencePrivacyGuard
from scion_sdk.tls.errors import TransportSecurityError
from scion_sdk.tls.resolve import resolve_tls_profile

from .._http_client import _read_bounded
from ..base import (
    CheckpointedBatch,
    ConnectorCheckpoint,
    ExternalAccess,
    LoadConnector,
    PollConnector,
    SourceDocument,
)
from ..http_safety import (
    configured_source_http_policy,
    require_safe_source_url,
)
from ..registry import register_source
from ._graphql_base import (
    _DEFAULT_ENTITY_TYPES,
    _ENTITY_KINDS,
    _ERROR_CODE_RE,
    _FIELD_PATH_RE,
    _MAPPING_KEYS,
    _MAX_PROFILE_BYTES,
    _OPERATION_RE,
    _SECRET_REF_RE,
    GraphQLDocumentError,
    _reject_json_constant,
)
from ._graphql_change import GovernedChange, GraphQLHierarchyBatch, _governed_change
from ._graphql_errors import _errors_are_allowlisted
from ._graphql_paths import _dig, _dig_many, _is_invalid_next_cursor
from ._graphql_profile_conn import (
    _validate_endpoint,
    _validate_headers,
    _validate_profile_shape,
)
from ._graphql_profile_gov import _validate_discovery, _validate_governance
from ._graphql_profile_map import _validate_snapshot_policy_and_mappings
from ._graphql_profile_op import (
    _validate_fallbacks,
    _validate_identity_and_limits,
    _validate_operation_paths_and_query,
    _validate_pagination,
    _validate_partial_errors,
    _validate_read_bound,
)
from ._graphql_query import (
    _validate_query_document,
)
from ._graphql_render import _DocumentRenderer, _Governance
from ._graphql_response import _bounded_transport_payload
from ._graphql_settings import (
    _access_from_config,
    _bounded_int,
    _cfg_float,
    _cfg_int,
    _parse_configured_tls,
)
from ._graphql_snapshot import _SnapshotReconciler
from ._graphql_values import (
    _classification,
    _digest,
    _policy_values,
    _private_digest,
    _safe_alias,
    _safe_entity_type,
    _validate_governance_classification,
)


@dataclass(frozen=True)
class _GraphQLDocumentLimits:
    """Bounded numeric limits parsed from ``configure(**config)``."""

    max_documents: int
    max_sections: int
    max_content_chars: int
    max_response_bytes: int
    max_total_response_bytes: int
    max_entities: int
    max_pages: int
    page_size: int
    max_hierarchy_depth: int
    max_fallbacks: int
    timeout_seconds: float

    @classmethod
    def from_config(cls, config: Mapping[str, Any]) -> _GraphQLDocumentLimits:
        return cls(
            max_documents=_cfg_int(config, "max_documents", 100),
            max_sections=_cfg_int(config, "max_sections", 500),
            max_content_chars=_cfg_int(config, "max_content_chars", 2_000_000),
            max_response_bytes=_cfg_int(config, "max_response_bytes", 10_000_000),
            max_total_response_bytes=_cfg_int(
                config, "max_total_response_bytes", 25_000_000
            ),
            max_entities=_cfg_int(config, "max_entities", 2_000),
            max_pages=_cfg_int(config, "max_pages", 25),
            page_size=_cfg_int(config, "page_size", 100),
            max_hierarchy_depth=_cfg_int(config, "max_hierarchy_depth", 12),
            max_fallbacks=_cfg_int(config, "max_fallbacks", 2),
            timeout_seconds=_cfg_float(config, "timeout_seconds", 30.0),
        )


@dataclass
class _HierarchyBatchSetup:
    """Output of ``_hierarchy_batch_context`` -- one bundled param instead of 7."""

    identity_key: str
    governance: tuple[
        ExternalAccess,
        DataClassification,
        str | None,
        bool,
        str,
        str,
        str,
    ]
    profile_digest: str
    governance_digest: str
    max_entities: int
    max_documents: int
    max_depth: int


@dataclass
class _HierarchyPrepContext:
    """Per-``kind`` context shared while preparing hierarchy-batch entities."""

    kind: str
    mapping: dict[str, Any]
    identity_key: str
    profile_digest: str
    governance_digest: str
    governance: tuple[
        ExternalAccess,
        DataClassification,
        str | None,
        bool,
        str,
        str,
        str,
    ]


@dataclass
class _EnvelopeContext:
    """Fields shared while turning prepared entities into ``GovernedChange``s."""

    identity_key: str
    known_node_ids: set[str]
    profile_digest: str
    fetch_diagnostics: dict[str, int]
    tenant: str
    schema: str
    mapping_version: str
    access: ExternalAccess
    classification: DataClassification
    retention: str | None
    legal_hold: bool


@dataclass(frozen=True)
class _BatchBase:
    identity_key: str
    governance: Any
    profile_digest: str
    governance_digest: str


@dataclass(frozen=True)
class _LinkContext:
    """The per-entity inputs every relationship builder needs."""

    identity_key: str
    mapping: dict[str, Any]
    record: dict[str, Any]
    source: str
    known_ids: set[str]


@dataclass(frozen=True)
class _BatchInputs:
    """One fetched read: the profile, operation, roots and checkpoint to batch."""

    profile: dict[str, Any]
    operation: dict[str, Any]
    roots: list[Any]
    fetch_diagnostics: dict[str, int]
    checkpoint: ConnectorCheckpoint | None

    def snapshot_flags(self) -> dict[str, bool]:
        return {
            "snapshot_authoritative": bool(
                self.operation.get("snapshot_authoritative", False)
            ),
            "allow_empty_snapshot": bool(
                self.operation.get("allow_empty_snapshot", False)
            ),
        }


@register_source("graphql_document")
class GraphQLDocumentConnector(LoadConnector, PollConnector):
    """Ingest mapped GraphQL responses as governed ``SourceDocument`` objects.

    Required runtime config:

    ``source_alias``
        Stable, non-personal source identifier.
    ``profile_ref``
        ``vault://``/``env://``/engine-secret reference resolving to JSON with
        ``endpoint``, optional ``headers``, ``identity_hmac_key``, and
        ``operations``.
    ``operation``
        Name of one profile operation. An operation contains ``query``,
        ``root_path``, ``id_path``, ``title_path``, and optional document
        mapping fields.

    Inline profiles are accepted only with an injected transport, which keeps
    deterministic unit tests offline while preventing production callers from
    putting endpoints or credentials in MCP arguments.
    """

    provider = "GraphQL"

    def configure(self, **config: Any) -> None:
        source_alias = str(config.get("source_alias") or "")
        operation = str(config.get("operation") or "")
        variables = config.get("variables")
        profile_ref = str(config.get("profile_ref") or "")
        access = config.get("access")
        limits = _GraphQLDocumentLimits.from_config(config)
        dry_run = bool(config.get("dry_run", False))
        profile = config.get("profile")
        profile_resolver = config.get("profile_resolver")
        transport = config.get("transport")
        privacy_guard = config.get("privacy_guard")

        self._configure_identity(
            source_alias, operation, profile_ref, profile, transport
        )
        self._configure_variables_and_access(variables, access)
        self._configure_limits(limits)
        self._configure_runtime(
            dry_run=dry_run,
            profile=profile,
            profile_resolver=profile_resolver,
            transport=transport,
            privacy_guard=privacy_guard,
        )

    def _configure_identity(
        self,
        source_alias: str,
        operation: str,
        profile_ref: str,
        profile: Any,
        transport: Any,
    ) -> None:
        self.source_alias = _safe_alias(source_alias, label="source_alias")
        self.operation = str(operation or "").strip().lower()
        if not _OPERATION_RE.fullmatch(self.operation):
            raise ValueError("operation must be a neutral lowercase identifier")
        if not profile_ref and not (
            isinstance(profile, dict) and transport is not None
        ):
            raise ValueError(
                "graphql_document requires a secret-backed profile_ref; "
                "inline profiles are test-only with an injected transport"
            )
        self.profile_ref = str(profile_ref or "")
        if self.profile_ref and not _SECRET_REF_RE.fullmatch(self.profile_ref):
            raise ValueError(
                "profile_ref must use a supported runtime secret-reference scheme"
            )

    def _configure_variables_and_access(self, variables: Any, access: Any) -> None:
        self.variables = dict(variables or {})
        try:
            variables_size = len(
                json.dumps(
                    self.variables,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode("utf-8")
            )
        except (TypeError, ValueError, RecursionError):
            raise ValueError("GraphQL variables must be JSON serializable") from None
        if variables_size > 1_000_000:
            raise ValueError("GraphQL variables exceed the configured bound")
        self.external_access = _access_from_config(access)

    def _configure_limits(self, limits: _GraphQLDocumentLimits) -> None:
        self.max_documents = max(1, min(limits.max_documents, 10_000))
        self.max_sections = max(1, min(limits.max_sections, 10_000))
        self.max_content_chars = max(1_024, min(limits.max_content_chars, 20_000_000))
        self.max_response_bytes = max(1_024, min(limits.max_response_bytes, 50_000_000))
        self.max_total_response_bytes = max(
            self.max_response_bytes,
            min(limits.max_total_response_bytes, 100_000_000),
        )
        self.max_entities = max(1, min(limits.max_entities, 10_000))
        self.max_pages = max(1, min(limits.max_pages, 100))
        self.page_size = max(1, min(limits.page_size, 1_000))
        self.max_hierarchy_depth = max(1, min(limits.max_hierarchy_depth, 32))
        self.max_fallbacks = max(0, min(limits.max_fallbacks, 3))
        self.timeout_seconds = max(1.0, min(limits.timeout_seconds, 120.0))

    def _configure_runtime(
        self,
        *,
        dry_run: bool,
        profile: Any,
        profile_resolver: Any,
        transport: Any,
        privacy_guard: Any,
    ) -> None:
        self.dry_run = dry_run
        self._inline_profile = dict(profile) if isinstance(profile, dict) else None
        self._profile_resolver = profile_resolver
        self._transport = transport
        self._resolved_tls: Any | None = None
        self._privacy = (
            privacy_guard
            if isinstance(privacy_guard, PersistencePrivacyGuard)
            else PersistencePrivacyGuard()
        )
        self.last_envelopes: list[GovernedChange] = []
        self.last_plan: dict[str, Any] | None = None

    def _resolve_profile(self) -> dict[str, Any]:
        profile = self._load_profile_document()
        _validate_endpoint(profile)
        headers, operations = _validate_profile_shape(profile)
        _validate_headers(headers)
        op = self._select_operation(operations)
        validated_query = _validate_operation_paths_and_query(op)
        _validate_identity_and_limits(profile)
        pagination = _validate_pagination(op, validated_query)
        _validate_read_bound(op, validated_query, pagination)
        _validate_partial_errors(op)
        _validate_fallbacks(op)
        mappings = _validate_snapshot_policy_and_mappings(op)
        _validate_governance(profile, mappings)
        _validate_discovery(profile)
        return profile

    def _load_profile_document(self) -> dict[str, Any]:
        if self._inline_profile is not None:
            return dict(self._inline_profile)
        resolver = self._profile_resolver
        if resolver is None:
            resolver = resolve_secret_reference
        try:
            raw = resolver(self.profile_ref)
        except Exception as exc:
            raise GraphQLDocumentError(
                f"GraphQL profile resolution failed ({type(exc).__name__})"
            ) from None
        if (
            not isinstance(raw, str)
            or not raw
            or len(raw.encode("utf-8")) > _MAX_PROFILE_BYTES
        ):
            raise GraphQLDocumentError("GraphQL profile could not be resolved")
        try:
            parsed = json.loads(raw, parse_constant=_reject_json_constant)
        except (TypeError, ValueError, RecursionError):
            raise GraphQLDocumentError("GraphQL profile is not valid JSON") from None
        if not isinstance(parsed, dict):
            raise GraphQLDocumentError("GraphQL profile must be a JSON object")
        return parsed

    def _select_operation(self, operations: dict[str, Any]) -> dict[str, Any]:
        op = operations.get(self.operation)
        if not isinstance(op, dict):
            raise GraphQLDocumentError("Requested GraphQL operation is not configured")
        return op

    def _transport_security(self, profile: dict[str, Any]) -> Any:
        """Resolve a runtime-only TLS profile without exposing it downstream."""
        if self._resolved_tls is not None:
            return self._resolved_tls
        configured = profile.get("transport_security", profile.get("tls"))
        profile_name, profile_ref, inline = _parse_configured_tls(configured)
        profile_name = str(profile.get("tls_profile") or "").strip() or profile_name
        profile_ref = str(profile.get("tls_profile_ref") or "").strip() or profile_ref
        try:
            self._resolved_tls = resolve_tls_profile(
                "GRAPHQL_DOCUMENT",
                profile_name=profile_name,
                profile_ref=profile_ref,
                profile=inline,
            )
        except TransportSecurityError:
            raise GraphQLDocumentError(
                "GraphQL transport security profile is invalid"
            ) from None
        # HTTPX receives an already-loaded SSLContext, so secret-backed files
        # need not remain on disk for the lifetime of this connector.
        self._resolved_tls.cleanup()
        return self._resolved_tls

    def _effective_limit(
        self,
        profile: dict[str, Any],
        key: str,
        configured: int,
        *,
        minimum: int,
        maximum: int,
    ) -> int:
        limits = profile.get("limits") or {}
        profile_value = _bounded_int(
            limits.get(key),
            default=configured,
            minimum=minimum,
            maximum=maximum,
        )
        return min(configured, profile_value)

    def _resolve_governance_access(
        self, value: dict[str, Any], profile: dict[str, Any]
    ) -> ExternalAccess:
        access = _access_from_config(value.get("access", profile.get("access")))
        if value.get("access") is None and profile.get("access") is None:
            return self.external_access
        return access

    def _governance(
        self, profile: dict[str, Any]
    ) -> tuple[ExternalAccess, DataClassification, str | None, bool, str, str, str]:
        value = profile.get("governance") or {}
        access = self._resolve_governance_access(value, profile)
        classification = _classification(value.get("classification"))
        if access == ExternalAccess():
            if classification.value in ("confidential", "restricted"):
                note_restricted_without_list("graphql_document")
                access = ExternalAccess.quarantined()
            else:
                note_unconfigured_access("graphql_document.access")
        _validate_governance_classification(classification, access)
        retention = str(value.get("retention") or "").strip() or None
        legal_hold = value.get("legal_hold", False)
        tenant = str(value.get("tenant") or "").strip().lower()
        schema_version = str(value.get("schema_version") or "1")
        mapping_version = str(value.get("ontology_mapping_version") or "1")
        return (
            access,
            classification,
            retention,
            legal_hold,
            tenant,
            schema_version,
            mapping_version,
        )

    def _post(
        self,
        profile: dict[str, Any],
        query: str,
        variables: dict[str, Any],
    ) -> tuple[dict[str, Any], int]:
        endpoint = str(profile["endpoint"])
        try:
            policy = configured_source_http_policy()
            require_safe_source_url(
                endpoint,
                allowed_private_hosts=policy["allowed_private_hosts"],
                resolve_dns=self._transport is None,
            )
            response_bound = min(
                self.max_response_bytes,
                int(policy["max_bytes"]),
            )
        except Exception as exc:
            raise GraphQLDocumentError(
                f"GraphQL endpoint is not permitted ({type(exc).__name__})"
            ) from None
        headers = dict(profile.get("headers") or {})
        request_options: dict[str, Any] = {
            "headers": {str(k): str(v) for k, v in headers.items()},
            "json": {"query": query, "variables": variables},
            "timeout": self.timeout_seconds,
        }
        try:
            if self._transport is not None:
                response = self._transport.post(endpoint, **request_options)
                response.raise_for_status()
                payload, response_size = _bounded_transport_payload(
                    response, response_bound
                )
            else:
                tls = self._transport_security(profile)
                with httpx.Client(
                    timeout=self.timeout_seconds,
                    follow_redirects=False,
                    **tls.httpx_kwargs(),
                ) as client:
                    with client.stream(
                        "POST",
                        endpoint,
                        headers=request_options["headers"],
                        json=request_options["json"],
                    ) as response:
                        response.raise_for_status()
                        raw_payload = _read_bounded(response, response_bound)
                    payload = json.loads(
                        raw_payload, parse_constant=_reject_json_constant
                    )
        except Exception as exc:
            if isinstance(exc, GraphQLDocumentError):
                raise
            raise GraphQLDocumentError(
                f"GraphQL request failed ({type(exc).__name__})"
            ) from None
        if not isinstance(payload, dict):
            raise GraphQLDocumentError("GraphQL response is not an object")
        if self._transport is None:
            response_size = len(raw_payload)
        return payload, response_size

    def execute(
        self, document: str, variables: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        """Execute one bounded discovery read through the configured transport.

        This is the transport-neutral callable consumed by graph discovery
        adapters. It is disabled unless the secret-backed source profile opts in;
        introspection additionally requires ``allow_introspection``. The query,
        endpoint, headers, TLS material, and response never enter checkpoints or
        connector diagnostics.
        """
        profile = self._resolve_profile()
        policy = profile.get("discovery") or {}
        if not isinstance(policy, Mapping) or not bool(policy.get("enabled", False)):
            raise GraphQLDocumentError("GraphQL discovery is not enabled")
        query = _validate_query_document(
            document,
            allow_introspection=bool(policy.get("allow_introspection", False)),
        )
        payload, _size = self._post(profile, query, dict(variables or {}))
        if payload.get("errors"):
            raise GraphQLDocumentError("GraphQL discovery source returned an error")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise GraphQLDocumentError("GraphQL discovery response has no data object")
        return {"data": data}

    def _page_data(
        self,
        *,
        profile: dict[str, Any],
        operation: dict[str, Any],
        variables: dict[str, Any],
    ) -> tuple[dict[str, Any], int, int, int]:
        """Read one page with bounded, allowlisted optional-field recovery."""
        query = _validate_query_document(operation.get("query"))
        payload, response_size = self._post(profile, query, variables)
        fallback_count = 0
        fallbacks = operation.get("optional_field_fallbacks") or []
        for fallback in fallbacks[: self.max_fallbacks]:
            errors = payload.get("errors")
            if not errors:
                break
            codes = _policy_values(
                fallback.get("codes"), label="fallback code", pattern=_ERROR_CODE_RE
            )
            paths = _policy_values(
                fallback.get("paths"), label="fallback path", pattern=_FIELD_PATH_RE
            )
            if not _errors_are_allowlisted(errors, codes=codes, paths=paths):
                break
            payload, size = self._post(
                profile,
                _validate_query_document(fallback.get("query")),
                variables,
            )
            response_size += size
            fallback_count += 1

        errors = payload.get("errors")
        partial_count = 0
        if errors:
            partial = operation.get("partial_errors") or {}
            codes = _policy_values(
                partial.get("codes"),
                label="partial-error code",
                pattern=_ERROR_CODE_RE,
            )
            paths = _policy_values(
                partial.get("paths"),
                label="partial-error path",
                pattern=_FIELD_PATH_RE,
            )
            if not _errors_are_allowlisted(errors, codes=codes, paths=paths):
                # Error messages can echo variables, paths, or upstream identities.
                raise GraphQLDocumentError("GraphQL source returned an error")
            partial_count = len(errors)

        data = payload.get("data")
        if not isinstance(data, dict):
            raise GraphQLDocumentError("GraphQL response has no data object")
        return data, response_size, fallback_count, partial_count

    def _page_variables(
        self,
        pagination: Any,
        read_bound: Any,
        page_size: int,
        cursor: str | None,
    ) -> dict[str, Any]:
        variables = dict(self.variables)
        if isinstance(pagination, dict):
            variables[str(pagination["page_size_variable"])] = page_size
            variables[str(pagination["cursor_variable"])] = cursor
        elif isinstance(read_bound, dict):
            variables[str(read_bound["variable"])] = min(
                page_size, int(read_bound["maximum"])
            )
        return variables

    def _next_page_cursor(
        self,
        data: Any,
        pagination: dict[str, Any],
        seen_cursors: set[str],
        page_index: int,
        max_pages: int,
    ) -> str | None:
        has_more = _dig(data, str(pagination["has_more_path"]), False)
        if not isinstance(has_more, bool):
            raise GraphQLDocumentError(
                "GraphQL pagination continuation flag is not boolean"
            )
        if not has_more:
            return None
        next_cursor = _dig(data, str(pagination["next_cursor_path"]))
        if not isinstance(next_cursor, str):
            raise GraphQLDocumentError(
                "GraphQL pagination returned an invalid continuation"
            )
        next_cursor_text = next_cursor
        if _is_invalid_next_cursor(next_cursor_text, seen_cursors):
            raise GraphQLDocumentError(
                "GraphQL pagination returned an invalid continuation"
            )
        if page_index + 1 >= max_pages:
            raise GraphQLDocumentError(
                "GraphQL pagination exceeds the configured page bound"
            )
        seen_cursors.add(next_cursor_text)
        return next_cursor_text

    def _fetch_roots(
        self, profile: dict[str, Any], operation: dict[str, Any]
    ) -> tuple[list[Any], dict[str, int]]:
        """Fetch all configured pages with strict response and cursor bounds."""
        pagination = operation.get("pagination")
        read_bound = operation.get("read_bound")
        max_pages = self._effective_limit(
            profile, "max_pages", self.max_pages, minimum=1, maximum=100
        )
        page_size = self._effective_limit(
            profile, "page_size", self.page_size, minimum=1, maximum=1_000
        )
        max_total_bytes = self._effective_limit(
            profile,
            "max_total_response_bytes",
            self.max_total_response_bytes,
            minimum=1_024,
            maximum=100_000_000,
        )
        roots: list[Any] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        total_bytes = 0
        fallbacks = 0
        partial_errors = 0

        for page_index in range(max_pages):
            variables = self._page_variables(pagination, read_bound, page_size, cursor)
            data, response_size, page_fallbacks, page_partial = self._page_data(
                profile=profile,
                operation=operation,
                variables=variables,
            )
            total_bytes += response_size
            if total_bytes > max_total_bytes:
                raise GraphQLDocumentError(
                    "GraphQL responses exceed the configured total bound"
                )
            fallbacks += page_fallbacks
            partial_errors += page_partial
            roots.append(_dig(data, str(operation["root_path"])))

            if not isinstance(pagination, dict):
                break
            cursor = self._next_page_cursor(
                data, pagination, seen_cursors, page_index, max_pages
            )
            if cursor is None:
                break

        return roots, {
            "pages": len(roots),
            "response_bytes": total_bytes,
            "fallbacks": fallbacks,
            "partial_errors": partial_errors,
        }

    def _render_document(
        self,
        record: dict[str, Any],
        operation: dict[str, Any],
        identity_key: str,
        *,
        profile_digest: str = "",
        entity_id: str | None = None,
        governance: _Governance | None = None,
    ) -> SourceDocument | None:
        renderer = _DocumentRenderer(
            privacy=self._privacy,
            max_sections=self.max_sections,
            max_content_chars=self.max_content_chars,
            source_alias=self.source_alias,
            operation=self.operation,
            external_access=self.external_access,
        )
        return renderer.render_document(
            record,
            operation,
            identity_key,
            profile_digest=profile_digest,
            entity_id=entity_id,
            governance=governance,
        )

    @staticmethod
    def _mapping_for(operation: dict[str, Any], kind: str) -> dict[str, Any] | None:
        mappings = operation.get("mappings")
        if not isinstance(mappings, dict):
            return None
        for key in _MAPPING_KEYS[kind]:
            value = mappings.get(key)
            if isinstance(value, dict):
                return value
        return None

    def _mapping_flat_records(
        self,
        seeds: list[Any],
        mapping: dict[str, Any],
        limit: int,
    ) -> tuple[list[tuple[dict[str, Any], Any | None, int]], int]:
        parent_path = str(mapping.get("parent_id_path") or "")
        records: list[tuple[dict[str, Any], Any | None, int]] = []
        truncated = 0
        for seed in seeds:
            if not isinstance(seed, dict):
                continue
            if len(records) >= limit:
                truncated += 1
                continue
            parent = _dig(seed, parent_path) if parent_path else None
            records.append((seed, parent, 0))
        return records, truncated

    def _hierarchy_step(
        self,
        record: dict[str, Any],
        children_path: str,
        id_path: str,
        depth: int,
        max_depth: int,
    ) -> tuple[list[tuple[dict[str, Any], Any, int]], int]:
        """Returns (pushable child stack entries, extra-truncated count)."""
        children = [
            child
            for child in _dig_many(record, children_path)
            if isinstance(child, dict)
        ]
        if not children:
            return [], 0
        if depth + 1 >= max_depth:
            return [], len(children)
        raw_id = _dig(record, id_path)
        pushable = [(child, raw_id, depth + 1) for child in reversed(children)]
        return pushable, 0

    def _mapping_hierarchy_records(
        self,
        seeds: list[Any],
        children_path: str,
        id_path: str,
        limit: int,
        max_depth: int,
    ) -> tuple[list[tuple[dict[str, Any], Any | None, int]], int]:
        records: list[tuple[dict[str, Any], Any | None, int]] = []
        truncated = 0
        stack: list[tuple[dict[str, Any], Any | None, int]] = [
            (seed, None, 0) for seed in reversed(seeds) if isinstance(seed, dict)
        ]
        while stack:
            record, parent, depth = stack.pop()
            if len(records) >= limit:
                truncated += 1
                continue
            records.append((record, parent, depth))
            pushable, extra_truncated = self._hierarchy_step(
                record, children_path, id_path, depth, max_depth
            )
            stack.extend(pushable)
            truncated += extra_truncated
        return records, truncated

    def _mapping_records(
        self,
        roots: list[Any],
        *,
        kind: str,
        mapping: dict[str, Any],
        limit: int,
        max_depth: int,
    ) -> tuple[list[tuple[dict[str, Any], Any | None, int]], int]:
        records_path = str(mapping.get("records_path") or "")
        children_path = str(mapping.get("children_path") or "")
        id_path = str(mapping.get("id_path") or "id")
        records: list[tuple[dict[str, Any], Any | None, int]] = []
        truncated = 0

        for root in roots:
            seeds = _dig_many(root, records_path)
            remaining = limit - len(records)
            if kind != "hierarchy" or not children_path:
                new_records, new_truncated = self._mapping_flat_records(
                    seeds, mapping, remaining
                )
            else:
                new_records, new_truncated = self._mapping_hierarchy_records(
                    seeds, children_path, id_path, remaining, max_depth
                )
            records.extend(new_records)
            truncated += new_truncated
        return records, truncated

    def _entity_node_id(
        self, identity_key: str, *, kind: str, raw_id: Any
    ) -> tuple[str, str]:
        opaque = _private_digest(
            identity_key,
            self.source_alias,
            self.operation,
            kind,
            str(raw_id),
        )
        if kind == "document":
            node_id = (
                "doc:graphql_document:"
                f"{hashlib.sha256(opaque.encode('utf-8')).hexdigest()[:24]}"
            )
        else:
            node_id = f"external:{self.source_alias}:{kind}:{opaque[:32]}"
        return opaque, node_id

    def _selected_properties(
        self, record: dict[str, Any], mapping: dict[str, Any]
    ) -> tuple[dict[str, Any], int, tuple[str, ...]]:
        properties_path = str(mapping.get("properties_path") or "")
        source = _dig(record, properties_path, {}) if properties_path else record
        if not isinstance(source, Mapping):
            source = {}
        selected = {
            str(path): _dig(source, str(path))
            for path in mapping.get("property_allowlist") or []
        }
        clean, report = self._privacy.sanitize(selected)
        if not isinstance(clean, dict):
            clean = {}
        return clean, report.redactions, report.detected_types

    def _target_node_id(
        self,
        identity_key: str,
        *,
        kind: str,
        raw_id: Any,
        known_ids: set[str],
    ) -> str | None:
        if raw_id in (None, ""):
            return None
        _opaque, target = self._entity_node_id(identity_key, kind=kind, raw_id=raw_id)
        return target if target in known_ids else None

    def _parent_link(self, ctx: _LinkContext, parent_raw: Any) -> dict[str, Any] | None:
        mapping, record, source = ctx.mapping, ctx.record, ctx.source
        parent_path = str(mapping.get("parent_id_path") or "")
        if parent_raw in (None, "") and parent_path:
            parent_raw = _dig(record, parent_path)
        if parent_raw in (None, ""):
            return None
        parent_kind = str(mapping.get("parent_kind") or "hierarchy").lower()
        if parent_kind not in _ENTITY_KINDS:
            parent_kind = "hierarchy"
        target = self._target_node_id(
            ctx.identity_key,
            kind=parent_kind,
            raw_id=parent_raw,
            known_ids=ctx.known_ids,
        )
        if not target:
            return None
        return {
            "source": source,
            "target": target,
            "type": _safe_entity_type(
                mapping.get("parent_relation"), fallback="PART_OF"
            ),
        }

    def _application_link(self, ctx: _LinkContext) -> dict[str, Any] | None:
        mapping = ctx.mapping
        application_path = str(mapping.get("application_id_path") or "")
        if not application_path:
            return None
        target = self._target_node_id(
            ctx.identity_key,
            kind="application",
            raw_id=_dig(ctx.record, application_path),
            known_ids=ctx.known_ids,
        )
        if not target:
            return None
        return {
            "source": ctx.source,
            "target": target,
            "type": _safe_entity_type(
                mapping.get("application_relation"),
                fallback="DESCRIBES_APPLICATION",
            ),
        }

    def _dependency_link(self, ctx: _LinkContext) -> dict[str, Any] | None:
        mapping = ctx.mapping
        dependency_source = self._application_endpoint(ctx, "source_id_path")
        dependency_target = self._application_endpoint(ctx, "target_id_path")
        if not (dependency_source and dependency_target):
            return None
        return {
            "source": dependency_source,
            "target": dependency_target,
            "type": _safe_entity_type(
                mapping.get("dependency_relation"),
                fallback="DEPENDS_ON",
            ),
            "evidence": ctx.source,
        }

    def _application_endpoint(self, ctx: _LinkContext, path_key: str) -> str | None:
        path = str(ctx.mapping.get(path_key) or "")
        return self._target_node_id(
            ctx.identity_key,
            kind="application",
            raw_id=_dig(ctx.record, path) if path else None,
            known_ids=ctx.known_ids,
        )

    def _entity_links(
        self,
        *,
        identity_key: str,
        item: dict[str, Any],
        known_ids: set[str],
    ) -> list[dict[str, Any]]:
        kind = str(item["kind"])
        mapping = item["mapping"]
        record = item["record"]
        source = str(item["node_id"])
        links: list[dict[str, Any]] = []

        ctx = _LinkContext(identity_key, mapping, record, source, known_ids)
        parent_link = self._parent_link(ctx, item.get("parent_raw"))
        if parent_link is not None:
            links.append(parent_link)

        application_link = self._application_link(ctx)
        if application_link is not None:
            links.append(application_link)

        if kind == "dependency":
            dependency_link = self._dependency_link(ctx)
            if dependency_link is not None:
                links.append(dependency_link)
        return links

    def _checkpoint_batch(self, **batch: Any) -> GraphQLHierarchyBatch:
        reconciler = _SnapshotReconciler(
            source_alias=self.source_alias,
            operation=self.operation,
            max_entities=self.max_entities,
            max_documents=self.max_documents,
        )
        return reconciler.reconcile(**batch)

    def _batch_base(
        self, profile: dict[str, Any], operation: dict[str, Any]
    ) -> _BatchBase:
        """Identity key, governance tuple and the profile/governance digests."""
        governance = self._governance(profile)
        governance_digest = _digest(
            governance[0].model_dump(mode="json"),
            governance[1].value,
            governance[2:],
        )
        return _BatchBase(
            identity_key=str(profile["identity_hmac_key"]),
            governance=governance,
            profile_digest=_digest(operation),
            governance_digest=governance_digest,
        )

    def _document_batch(
        self,
        inputs: _BatchInputs,
    ) -> GraphQLHierarchyBatch:
        profile, operation = inputs.profile, inputs.operation
        base = self._batch_base(profile, operation)
        identity_key, governance = base.identity_key, base.governance
        profile_digest, governance_digest = base.profile_digest, base.governance_digest
        max_documents = self._effective_limit(
            profile,
            "max_documents",
            self.max_documents,
            minimum=1,
            maximum=10_000,
        )
        records: list[dict[str, Any]] = []
        for root in inputs.roots:
            values = root if isinstance(root, list) else [root]
            records.extend(value for value in values if isinstance(value, dict))
        documents: list[SourceDocument] = []
        envelopes: list[GovernedChange] = []
        versions: dict[str, str] = {}
        invalid_records = 0
        for record in records[:max_documents]:
            raw_id = _dig(record, str(operation.get("id_path") or "id"))
            if raw_id in (None, ""):
                invalid_records += 1
                continue
            opaque, node_id = self._entity_node_id(
                identity_key, kind="document", raw_id=raw_id
            )
            document = self._render_document(
                record,
                operation,
                identity_key,
                profile_digest=profile_digest,
                entity_id=node_id,
                governance=governance,
            )
            if document is None:
                invalid_records += 1
                continue
            version = _digest(
                str(document.updated_at or _digest(document.text)),
                profile_digest,
                governance_digest,
            )
            document.updated_at = version
            versions[node_id] = version
            payload = {
                "id": node_id,
                "type": "Document",
                "title": document.title,
                "doc_type": document.doc_type,
                "content_digest": document.metadata["content_digest"],
                "source_alias": self.source_alias,
                "source_kind": "graphql",
                "embedding_handoff": True,
            }
            (
                access,
                classification,
                retention,
                legal_hold,
                tenant,
                schema,
                mapping,
            ) = governance
            envelopes.append(
                _governed_change(
                    tenant=tenant,
                    source_instance=self.source_alias,
                    source_object_id=node_id,
                    source_version=version,
                    schema_version=schema,
                    ontology_mapping_version=mapping,
                    typed_payload=payload,
                    source_acl=access,
                    classification=classification,
                    retention=retention,
                    legal_hold=legal_hold,
                    provenance={
                        "profile_digest": profile_digest,
                        "privacy_gate": True,
                        "identity_scheme": "hmac-sha256",
                    },
                    checkpoint=version,
                )
            )
            documents.append(document)
            del opaque
        return self._checkpoint_batch(
            documents=documents,
            envelopes=envelopes,
            versions=versions,
            checkpoint=inputs.checkpoint,
            profile_digest=profile_digest,
            diagnostics={
                **inputs.fetch_diagnostics,
                "truncated": max(0, len(records) - max_documents),
                "invalid_records": invalid_records,
            },
            governance=governance,
            **inputs.snapshot_flags(),
        )

    def _hierarchy_batch_context(
        self, profile: dict[str, Any], operation: dict[str, Any]
    ) -> _HierarchyBatchSetup:
        base = self._batch_base(profile, operation)
        identity_key, governance = base.identity_key, base.governance
        profile_digest, governance_digest = base.profile_digest, base.governance_digest
        max_entities = self._effective_limit(
            profile,
            "max_entities",
            self.max_entities,
            minimum=1,
            maximum=10_000,
        )
        max_documents = self._effective_limit(
            profile,
            "max_documents",
            self.max_documents,
            minimum=1,
            maximum=10_000,
        )
        max_depth = self._effective_limit(
            profile,
            "max_hierarchy_depth",
            self.max_hierarchy_depth,
            minimum=1,
            maximum=32,
        )
        return _HierarchyBatchSetup(
            identity_key=identity_key,
            governance=governance,
            profile_digest=profile_digest,
            governance_digest=governance_digest,
            max_entities=max_entities,
            max_documents=max_documents,
            max_depth=max_depth,
        )

    def _prepare_one_entity(
        self,
        record: dict[str, Any],
        parent_raw: Any,
        depth: int,
        ctx: _HierarchyPrepContext,
        known_node_ids: set[str],
    ) -> tuple[dict[str, Any] | None, int, int, set[str]]:
        """Returns (prepared item or None, invalid-delta, redactions-delta, detected types)."""
        kind = ctx.kind
        mapping = ctx.mapping
        identity_key = ctx.identity_key
        raw_id = _dig(record, str(mapping.get("id_path") or "id"))
        if raw_id in (None, ""):
            return None, 1, 0, set()
        opaque, node_id = self._entity_node_id(identity_key, kind=kind, raw_id=raw_id)
        if node_id in known_node_ids:
            return None, 0, 0, set()
        properties, redactions, detected = self._selected_properties(record, mapping)
        entity_type = _safe_entity_type(
            mapping.get("entity_type"), fallback=_DEFAULT_ENTITY_TYPES[kind]
        )
        payload: dict[str, Any] = {
            "id": node_id,
            "type": entity_type,
            "source_alias": self.source_alias,
            "source_kind": "graphql",
            "entity_kind": kind,
            **properties,
        }
        document: SourceDocument | None = None
        if kind == "document":
            document = self._render_document(
                record,
                mapping,
                identity_key,
                profile_digest=ctx.profile_digest,
                entity_id=node_id,
                governance=ctx.governance,
            )
            if document is None:
                return None, 1, redactions, set(detected)
            payload.update(
                {
                    "title": document.title,
                    "doc_type": document.doc_type,
                    "content_digest": document.metadata["content_digest"],
                    "embedding_handoff": True,
                }
            )
        version_path = str(mapping.get("version_path") or "")
        raw_version = _dig(record, version_path) if version_path else None
        version = _private_digest(
            identity_key,
            self.source_alias,
            self.operation,
            kind,
            str(raw_id),
            str(raw_version or ""),
            _digest(payload),
            ctx.profile_digest,
            ctx.governance_digest,
        )
        if document is not None:
            document.updated_at = version
        item = {
            "kind": kind,
            "raw_id": raw_id,
            "opaque": opaque,
            "node_id": node_id,
            "version": version,
            "record": record,
            "mapping": mapping,
            "parent_raw": parent_raw,
            "depth": depth,
            "payload": payload,
            "document": document,
        }
        return item, 0, redactions, set(detected)

    def _prepare_entities(
        self, roots: list[Any], operation: dict[str, Any], setup: _HierarchyBatchSetup
    ) -> tuple[list[dict[str, Any]], set[str], set[str], int, int, int]:
        """Returns (prepared, known_node_ids, privacy_types, privacy_redactions,
        truncated, invalid_records)."""
        prepared: list[dict[str, Any]] = []
        known_node_ids: set[str] = set()
        privacy_types: set[str] = set()
        privacy_redactions = 0
        truncated = 0
        invalid_records = 0

        for kind in _ENTITY_KINDS:
            mapping = self._mapping_for(operation, kind)
            if mapping is None:
                continue
            remaining = max(0, setup.max_entities - len(prepared))
            if kind == "document":
                remaining = min(remaining, setup.max_documents)
            if remaining == 0:
                truncated += 1
                continue
            records, mapping_truncated = self._mapping_records(
                roots,
                kind=kind,
                mapping=mapping,
                limit=remaining,
                max_depth=setup.max_depth,
            )
            truncated += mapping_truncated
            ctx = _HierarchyPrepContext(
                kind=kind,
                mapping=mapping,
                identity_key=setup.identity_key,
                profile_digest=setup.profile_digest,
                governance_digest=setup.governance_digest,
                governance=setup.governance,
            )
            for record, parent_raw, depth in records:
                item, invalid_delta, redactions_delta, detected = (
                    self._prepare_one_entity(
                        record, parent_raw, depth, ctx, known_node_ids
                    )
                )
                invalid_records += invalid_delta
                privacy_redactions += redactions_delta
                privacy_types.update(detected)
                if item is not None:
                    known_node_ids.add(str(item["node_id"]))
                    prepared.append(item)

        return (
            prepared,
            known_node_ids,
            privacy_types,
            privacy_redactions,
            truncated,
            invalid_records,
        )

    def _build_envelope(
        self, item: dict[str, Any], ctx: _EnvelopeContext
    ) -> tuple[GovernedChange, SourceDocument | None]:
        links = self._entity_links(
            identity_key=ctx.identity_key, item=item, known_ids=ctx.known_node_ids
        )
        payload = dict(item["payload"])
        if links:
            payload["_links"] = links
        node_id = str(item["node_id"])
        version = str(item["version"])
        document = item.get("document")
        envelope = _governed_change(
            tenant=ctx.tenant,
            source_instance=self.source_alias,
            source_object_id=node_id,
            source_version=version,
            schema_version=ctx.schema,
            ontology_mapping_version=ctx.mapping_version,
            typed_payload=payload,
            source_acl=ctx.access,
            classification=ctx.classification,
            retention=ctx.retention,
            legal_hold=ctx.legal_hold,
            provenance={
                "profile_digest": ctx.profile_digest,
                "privacy_gate": True,
                "identity_scheme": "hmac-sha256",
                "pages": ctx.fetch_diagnostics.get("pages", 0),
                "fallbacks": ctx.fetch_diagnostics.get("fallbacks", 0),
                "partial_errors": ctx.fetch_diagnostics.get("partial_errors", 0),
            },
            checkpoint=version,
        )
        returned_document = document if isinstance(document, SourceDocument) else None
        return envelope, returned_document

    def _build_envelopes(
        self, prepared: list[dict[str, Any]], ctx: _EnvelopeContext
    ) -> tuple[list[GovernedChange], list[SourceDocument], dict[str, str]]:
        envelopes: list[GovernedChange] = []
        documents: list[SourceDocument] = []
        versions: dict[str, str] = {}
        for item in prepared:
            envelope, document = self._build_envelope(item, ctx)
            node_id = str(item["node_id"])
            versions[node_id] = str(item["version"])
            if document is not None:
                documents.append(document)
            envelopes.append(envelope)
        return envelopes, documents, versions

    def _hierarchy_batch(
        self,
        inputs: _BatchInputs,
    ) -> GraphQLHierarchyBatch:
        profile, operation = inputs.profile, inputs.operation
        setup = self._hierarchy_batch_context(profile, operation)

        (
            prepared,
            known_node_ids,
            privacy_types,
            privacy_redactions,
            truncated,
            invalid_records,
        ) = self._prepare_entities(inputs.roots, operation, setup)

        (
            access,
            classification,
            retention,
            legal_hold,
            tenant,
            schema,
            mapping_version,
        ) = setup.governance
        envelope_ctx = _EnvelopeContext(
            identity_key=setup.identity_key,
            known_node_ids=known_node_ids,
            profile_digest=setup.profile_digest,
            fetch_diagnostics=inputs.fetch_diagnostics,
            tenant=tenant,
            schema=schema,
            mapping_version=mapping_version,
            access=access,
            classification=classification,
            retention=retention,
            legal_hold=legal_hold,
        )
        envelopes, documents, versions = self._build_envelopes(prepared, envelope_ctx)

        return self._checkpoint_batch(
            documents=documents,
            envelopes=envelopes,
            versions=versions,
            checkpoint=inputs.checkpoint,
            profile_digest=setup.profile_digest,
            diagnostics={
                **inputs.fetch_diagnostics,
                "truncated": truncated,
                "invalid_records": invalid_records,
                "privacy_redactions": privacy_redactions,
                "privacy_detected_types": sorted(privacy_types),
                "entity_counts": {
                    kind: sum(1 for item in prepared if item["kind"] == kind)
                    for kind in _ENTITY_KINDS
                    if any(item["kind"] == kind for item in prepared)
                },
            },
            governance=setup.governance,
            **inputs.snapshot_flags(),
        )

    def _build_batch(
        self, checkpoint: ConnectorCheckpoint | None = None
    ) -> GraphQLHierarchyBatch:
        profile = self._resolve_profile()
        operation = profile["operations"][self.operation]
        roots, diagnostics = self._fetch_roots(profile, operation)
        inputs = _BatchInputs(profile, operation, roots, diagnostics, checkpoint)
        if isinstance(operation.get("mappings"), dict):
            return self._hierarchy_batch(inputs)
        return self._document_batch(inputs)

    def _documents(self) -> list[SourceDocument]:
        batch = self._build_batch()
        self.last_envelopes = list(batch.envelopes)
        self.last_checkpoint = batch.checkpoint
        return list(batch.documents)

    def health_check(self) -> bool:
        try:
            self._resolve_profile()
            return True
        except Exception:
            return False

    def load(self) -> Iterator[SourceDocument]:
        if self.dry_run:
            self.plan()
            return
        yield from self._documents()

    def load_envelopes(self) -> Iterator[GovernedChange]:
        """Yield governed mapped entities for the authoritative write boundary."""
        if self.dry_run:
            self.plan()
            return
        batch = self._build_batch()
        self.last_envelopes = list(batch.envelopes)
        self.last_checkpoint = batch.checkpoint
        yield from batch.envelopes

    def _plan_report(self, batch: GraphQLHierarchyBatch) -> dict[str, Any]:
        self.last_envelopes = []
        self.last_checkpoint = batch.checkpoint
        diagnostics = dict(batch.diagnostics)
        report = {
            "status": "planned",
            "dry_run": True,
            "source_alias": self.source_alias,
            "operation": self.operation,
            "profile_digest": batch.checkpoint.state.get("profile_digest"),
            "checkpoint_digest": batch.checkpoint.watermark,
            "counts": {
                "entities": diagnostics.get("entities", 0),
                "documents": diagnostics.get("documents", 0),
                "changed_entities": diagnostics.get("changed_entities", 0),
                "changed_documents": diagnostics.get("changed_documents", 0),
                "pages": diagnostics.get("pages", 0),
                "fallbacks": diagnostics.get("fallbacks", 0),
                "partial_errors": diagnostics.get("partial_errors", 0),
                "truncated": diagnostics.get("truncated", 0),
                "invalid_records": diagnostics.get("invalid_records", 0),
                "tombstones": diagnostics.get("tombstones", 0),
            },
            "entity_counts": diagnostics.get("entity_counts", {}),
            "privacy": {
                "redactions": diagnostics.get("privacy_redactions", 0),
                "detected_types": diagnostics.get("privacy_detected_types", []),
            },
        }
        self.last_plan = report
        return report

    def plan(self, checkpoint: ConnectorCheckpoint | None = None) -> dict[str, Any]:
        """Fetch and map without returning persistable content or identities."""
        return self._plan_report(self._build_batch(checkpoint))

    def poll(self, checkpoint: ConnectorCheckpoint | None = None) -> CheckpointedBatch:
        batch = self._build_batch(checkpoint)
        self.last_checkpoint = batch.checkpoint
        if self.dry_run:
            self._plan_report(batch)
            self.last_envelopes = []
            documents: list[SourceDocument] = []
        else:
            self.last_envelopes = list(batch.envelopes)
            documents = list(batch.documents)
        return CheckpointedBatch(
            documents=documents,
            checkpoint=batch.checkpoint,
        )

    def poll_envelopes(
        self, checkpoint: ConnectorCheckpoint | None = None
    ) -> GraphQLHierarchyBatch:
        """Return the same delta checkpoint with governed entity envelopes."""
        batch = self._build_batch(checkpoint)
        self.last_checkpoint = batch.checkpoint
        if self.dry_run:
            self._plan_report(batch)
            self.last_envelopes = []
            return GraphQLHierarchyBatch(
                checkpoint=batch.checkpoint, diagnostics=batch.diagnostics
            )
        self.last_envelopes = list(batch.envelopes)
        return batch
