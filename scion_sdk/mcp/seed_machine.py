"""The seed of one server: one explicit state machine (SCION-CONNECTOR-CONTROL-R999.11).

A server has one :class:`SeedState`. :func:`seed_transition` owns every edge; a pair outside
:data:`SEED_EDGES` raises :class:`SeedTransitionRefused`. ``deferred`` is a seed whose tools may
still be registered, so its last failure is no fault yet; ``failed`` is one that the end of the
start, or a later refresh, could not build. Both serve no seed, and both can be built again.
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Any, ClassVar, Final

from scion_sdk.error_text import ErrorText, error_text
from scion_sdk.transition_refused import MachineTransitionRefused

__all__ = [
    "SEED_EDGES",
    "SeedEvent",
    "SeedState",
    "SeedTransitionRefused",
    "ServerSeed",
    "seed_transition",
]

_logger = logging.getLogger("scion_sdk.mcp.content")

type Descriptors = list[dict[str, Any]]
#: Builds the resources of a seed and its digest from the descriptors.
type SeedBuild = Callable[[Descriptors], tuple[list[Any], str]]


class SeedState(StrEnum):
    """The closed states of a server's seed."""

    NONE = "none"
    DEFERRED = "deferred"
    SERVED = "served"
    FAILED = "failed"


class SeedEvent(StrEnum):
    """The closed events."""

    DECLARED = "declared"
    BUILT = "built"
    #: A build failed while the server still registers its tools.
    NOT_BUILT_YET = "not_built_yet"
    #: A build failed with everything registered.
    NOT_BUILT = "not_built"


_S = SeedState
_E = SeedEvent

SEED_EDGES: Final[Mapping[tuple[SeedState, SeedEvent], SeedState]] = MappingProxyType(
    {
        (_S.NONE, _E.DECLARED): _S.DEFERRED,
        (_S.DEFERRED, _E.DECLARED): _S.DEFERRED,
        (_S.SERVED, _E.DECLARED): _S.SERVED,
        (_S.FAILED, _E.DECLARED): _S.DEFERRED,
        (_S.DEFERRED, _E.BUILT): _S.SERVED,
        (_S.SERVED, _E.BUILT): _S.SERVED,
        (_S.FAILED, _E.BUILT): _S.SERVED,
        (_S.DEFERRED, _E.NOT_BUILT_YET): _S.DEFERRED,
        (_S.SERVED, _E.NOT_BUILT_YET): _S.DEFERRED,
        (_S.FAILED, _E.NOT_BUILT_YET): _S.FAILED,
        (_S.DEFERRED, _E.NOT_BUILT): _S.FAILED,
        (_S.SERVED, _E.NOT_BUILT): _S.FAILED,
        (_S.FAILED, _E.NOT_BUILT): _S.FAILED,
    }
)


class SeedTransitionRefused(MachineTransitionRefused):
    """The state of the seed does not know the event."""

    code: ClassVar[str] = "SEED_TRANSITION_ILLEGAL"
    machine_name: ClassVar[str] = "connector seed"


def seed_transition(state: SeedState, event: SeedEvent) -> SeedState:
    """The state after ``event``.

    Raises:
        SeedTransitionRefused: ``state`` declares no edge for ``event``.
    """
    try:
        return SEED_EDGES[state, event]
    except KeyError:
        raise SeedTransitionRefused(state.value, event.value) from None


@dataclass(frozen=True)
class _Emission:
    """What a served seed consists of, and what it was built from."""

    digest: str
    uris: frozenset[str]
    descriptors: Descriptors


@dataclass
class ServerSeed:
    """The seed of one server; :meth:`_fire` is the only writer of the state."""

    state: SeedState = field(default=SeedState.NONE, init=False)
    #: Why the last build failed; ``None`` when it did not.
    failure: ErrorText | None = field(default=None, init=False)
    _source: Callable[[], Descriptors] = field(default=list, init=False)
    _build: SeedBuild | None = field(default=None, init=False)
    #: What is served; only in ``served``.
    _emission: _Emission | None = field(default=None, init=False)
    #: What the log and the handshake instructions name at present.
    _reported: ErrorText | None = field(default=None, init=False)

    @property
    def digest(self) -> str | None:
        """The digest of the served seed; ``None`` when none is served."""
        return self._emission.digest if self._emission else None

    def declare(self, source: Callable[[], Descriptors], build: SeedBuild) -> None:
        """Remember where the seed comes from; what is served stays until the next build."""
        self._fire(_E.DECLARED)
        self._source, self._build = source, build

    def install(self, mcp: Any, *, last: bool, again: bool = False) -> bool:
        """Build and serve the seed; say whether it is served.

        The seed is emitted again only when its descriptors changed, or when ``again`` says
        that the files of the package may have. ``last`` states that everything is
        registered, so a failure is a fault and is reported.
        """
        try:
            built, resources = self._built(again)
        except Exception as error:
            self._withdraw(mcp)
            self.failure = ErrorText(
                *(f"seed not built: {text}" for text in error_text(error))
            )
            self._fire(_E.NOT_BUILT if last else _E.NOT_BUILT_YET)
        else:
            if self.digest != built.digest:
                self._withdraw(mcp)
                for resource in resources:
                    mcp.add_resource(resource)
            self._emission, self.failure = built, None
            self._fire(_E.BUILT)
        served = self.state is _S.SERVED
        if served or last:
            self._report(mcp)
        return served

    def _fire(self, event: SeedEvent) -> None:
        self.state = seed_transition(self.state, event)

    def _built(self, again: bool) -> tuple[_Emission, list[Any]]:
        if self._build is None:
            raise SeedTransitionRefused(self.state.value, _E.BUILT.value)
        descriptors, held = self._source(), self._emission
        if held is not None and not again and held.descriptors == descriptors:
            return held, []
        resources, digest = self._build(descriptors)
        uris = frozenset(str(resource.uri) for resource in resources)
        return _Emission(digest, uris, copy.deepcopy(descriptors)), resources

    def _withdraw(self, mcp: Any) -> None:
        """Serve no seed: what was served no longer describes this server."""
        held, self._emission = self._emission, None
        for uri in held.uris if held else ():
            with suppress(KeyError):
                mcp.local_provider.remove_resource(uri)

    def _report(self, mcp: Any) -> None:
        """Make the log and the handshake instructions say what holds now, once."""
        failure, reported = self.failure, self._reported
        self._reported = failure
        if failure == reported:
            return
        parts = mcp.instructions.split("\n\n") if mcp.instructions else []
        if reported is not None:
            parts = [part for part in parts if part != reported.client]
        if failure is not None:
            _logger.error("%s", failure.log)
            parts.append(failure.client)
        mcp.instructions = "\n\n".join(parts) or None
