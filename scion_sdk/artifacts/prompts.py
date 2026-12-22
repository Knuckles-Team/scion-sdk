"""Pack entries for served prompts: each body is the prompt's canonical blueprint."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from pathlib import Path

from scion_sdk.artifacts.annotations import _annotations_from_mcp
from scion_sdk.artifacts.common import json_object, require_kind
from scion_sdk.artifacts.prompt_blueprint import (
    blueprint_from_source,
    refusal,
    validate_prompt_blueprint,
)
from scion_sdk.artifacts.prompts_helpers import (
    _bounded_body,
    _definition,
    _prompt_uri,
    _refuse_equal_tasks,
    _served_body,
)
from scion_sdk.contracts import CapturedArtifact, ServerIdentity
from scion_sdk.http.bodies import DEFAULT_MAX_RESPONSE_BYTES
from scion_sdk.manifest.prompt_source import BLUEPRINT_META_KEY, MAX_BLUEPRINT_BYTES
from scion_sdk.ports.errors import MalformedArtifactError
from scion_sdk.ports.session import McpSession
from scion_sdk.surface_contracts import PLATFORM_PROMPTS

__all__ = ["BLUEPRINT_META_KEY", "MAX_BLUEPRINT_BYTES", "PromptArtifactKind"]

_logger = logging.getLogger(__name__)


class PromptArtifactKind:
    """Served prompts packed as canonical prompt blueprints.

    ``sources`` maps each served prompt name to the blueprint file the
    connector declares for it, for a build beside those files. The listing
    proves what is served; a served prompt with no declared file is then a
    build error naming the prompt.

    Without ``sources`` the pack is captured from a running server, and each
    body is the blueprint the server itself carries in the prompt's ``_meta``
    (:data:`BLUEPRINT_META_KEY`). A prompt whose blueprint is missing, too
    large or not canonical is left out and named in :attr:`refused`; the other
    entries are packed. There is no capture shape and no synthesized
    blueprint. The prompts every SDK server registers itself
    (``PLATFORM_PROMPTS``) are not connector content and are not packed.
    """

    kind = "prompt"

    def __init__(self, sources: Mapping[str, Path] | None = None) -> None:
        self._sources = None if sources is None else dict(sources)
        #: ``(prompt name, code)`` of each prompt the last capture left out.
        self.refused: tuple[tuple[str, str], ...] = ()

    def _uris(self, server: ServerIdentity, names: Iterable[str]) -> frozenset[str]:
        return frozenset(_prompt_uri(server, name) for name in names)

    async def list_entries(
        self, session: McpSession, server: ServerIdentity
    ) -> tuple[CapturedArtifact, ...]:
        """One blueprint entry per served prompt, bounded in aggregate.

        Raises:
            MalformedArtifactError: with ``sources``, a served prompt has no
                declared file or its file is not a canonical blueprint; in any
                case, the bodies exceed the aggregate byte bound.
        """
        prompts = [_definition(listed) for listed in await session.list_prompts()]
        served = self._sources is None
        names = (
            [prompt.name for prompt in prompts if _served_body(prompt)[0]]
            if self._sources is None
            else list(self._sources)
        )
        existing = self._uris(server, names)
        entries: list[CapturedArtifact] = []
        refused: list[tuple[str, str]] = []
        remaining = DEFAULT_MAX_RESPONSE_BYTES
        for prompt in prompts:
            sources = self._sources or {}
            if prompt.name in PLATFORM_PROMPTS and prompt.name not in sources:
                continue
            if served:
                body, code = _served_body(prompt)
                if body is None:
                    refused.append((prompt.name, code))
                    continue
            else:
                body = self._declared_body(prompt.name, server, existing, remaining)
            if len(body.encode("utf-8")) > remaining:
                raise MalformedArtifactError(
                    "MCP prompt capture exceeds the response byte bound"
                )
            entry = CapturedArtifact(
                kind=self.kind,
                uri=_prompt_uri(server, prompt.name),
                name=prompt.name,
                media_type="application/json",
                body=body,
                server=server,
                annotations=_annotations_from_mcp(prompt),
            )
            try:
                self._check(entry, existing)
            except MalformedArtifactError:
                if not served:
                    raise
                refused.append((prompt.name, "PROMPT_BLUEPRINT_INVALID"))
                continue
            remaining -= len(entry.body)
            entries.append(entry)
        _refuse_equal_tasks(entries)
        self.refused = tuple(refused)
        for name, code in self.refused:
            _logger.warning(
                "%s: prompt %r left out of the pack: %s", server.name, name, code
            )
        return tuple(entries)

    def _declared_body(
        self,
        name: str,
        server: ServerIdentity,
        existing: frozenset[str],
        limit: int,
    ) -> str:
        source = (self._sources or {}).get(name)
        if source is None:
            raise MalformedArtifactError(
                f"prompt {name!r} is served but has no blueprint source"
            )
        document = blueprint_from_source(
            name, source, connector=server.name, existing=existing
        )
        return _bounded_body(document, limit=limit)

    def validate(self, entry: CapturedArtifact) -> None:
        """Require the engine's canonical prompt blueprint, bound to its identity.

        With no ``sources``, ``extends`` cannot be resolved here; the capture
        already resolved it against the served prompts.
        """
        existing = (
            None if self._sources is None else self._uris(entry.server, self._sources)
        )
        self._check(entry, existing)

    def _check(self, entry: CapturedArtifact, existing: frozenset[str] | None) -> None:
        require_kind(entry, self.kind)
        if len(entry.body.encode("utf-8")) > DEFAULT_MAX_RESPONSE_BYTES:
            raise MalformedArtifactError(
                "MCP prompt entry exceeds the response byte bound"
            )
        document = json_object(entry)
        parent = document.get("extends")
        if existing is None:
            existing = frozenset({parent}) if isinstance(parent, str) else frozenset()
        violations = validate_prompt_blueprint(document, existing)
        if violations:
            raise refusal(entry.name, violations)
        if entry.uri != _prompt_uri(entry.server, entry.name):
            raise MalformedArtifactError(
                "MCP prompt identity differs from its server and blueprint"
            )
