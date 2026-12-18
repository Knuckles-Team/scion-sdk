"""Declare a connector's long-lived streams (SCION-CONNECTOR-CONTROL-R945.1).

A connector declares each channel as one frozen :class:`ChannelSpec` through
:func:`declare_channel`. The specs are listed under ``channels`` in
``connector://resources``, built from server code each time the resource is
read. Nothing is generated or stored.
"""

from __future__ import annotations

import weakref
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from scion_sdk.mcp.descriptors import register_declaration_section, scopes_body

__all__ = [
    "IDLE_TIMEOUT_CEILING_S",
    "MAX_MESSAGE_BYTES_CEILING",
    "REPLAY_BYTES_CEILING",
    "SECRET_BEARING_KINDS",
    "ChannelDirection",
    "ChannelFraming",
    "ChannelKind",
    "ChannelSpec",
    "OpenParam",
    "channels_body",
    "declare_channel",
    "declared_channels",
]

ChannelKind = Literal["watch", "terminal", "lsp", "dap", "task", "collab", "presence"]
ChannelDirection = Literal["client_to_host", "host_to_client", "both"]
ChannelFraming = Literal["text", "binary", "json"]

MAX_MESSAGE_BYTES_DEFAULT = 1 << 20
MAX_MESSAGE_BYTES_CEILING = 8 << 20
REPLAY_BYTES_DEFAULT = 1 << 20
REPLAY_BYTES_CEILING = 16 << 20
IDLE_TIMEOUT_DEFAULT_S = 60
IDLE_TIMEOUT_CEILING_S = 3600
#: Kinds that carry input or output a user may not want logged; they must say so.
SECRET_BEARING_KINDS: frozenset[str] = frozenset({"terminal", "lsp", "dap", "task"})


OpenParamType = Literal["string", "integer", "boolean"]
MAX_PARAM_LENGTH_CEILING = 4096


class OpenParam(BaseModel):
    """One field of the closed open-parameter schema of a channel.

    ``max_length`` bounds a string (default 256); ``minimum`` and ``maximum`` bound
    an integer. A field that does not apply to the type is refused at build.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    type: OpenParamType
    required: bool = True
    max_length: int | None = Field(default=None, gt=0, le=MAX_PARAM_LENGTH_CEILING)
    minimum: int | None = None
    maximum: int | None = None

    @model_validator(mode="after")
    def _bounds_fit_the_type(self) -> OpenParam:
        if self.type == "string" and (
            self.minimum is not None or self.maximum is not None
        ):
            raise ValueError("a string parameter is bounded by max_length")
        if self.type != "string" and self.max_length is not None:
            raise ValueError("only a string parameter has max_length")
        if self.type == "boolean" and (
            self.minimum is not None or self.maximum is not None
        ):
            raise ValueError("a boolean parameter has no bounds")
        return self


class ChannelSpec(BaseModel):
    """One declared channel. ``secret_bearing`` has no default on purpose."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: ChannelKind
    direction: ChannelDirection
    framing: ChannelFraming
    max_message_bytes: int = Field(
        default=MAX_MESSAGE_BYTES_DEFAULT, gt=0, le=MAX_MESSAGE_BYTES_CEILING
    )
    resumable: bool = True
    replay_bytes: int = Field(
        default=REPLAY_BYTES_DEFAULT, gt=0, le=REPLAY_BYTES_CEILING
    )
    idle_timeout_s: int = Field(
        default=IDLE_TIMEOUT_DEFAULT_S, gt=0, le=IDLE_TIMEOUT_CEILING_S
    )
    secret_bearing: bool
    required_scope: str = Field(min_length=1)
    open_params: tuple[OpenParam, ...] = ()

    @model_validator(mode="after")
    def _param_names_are_unique(self) -> ChannelSpec:
        names = [param.name for param in self.open_params]
        if len(set(names)) != len(names):
            raise ValueError("open_params names must be unique")
        return self

    @model_validator(mode="after")
    def _secret_kinds_say_so(self) -> ChannelSpec:
        if self.kind in SECRET_BEARING_KINDS and not self.secret_bearing:
            raise ValueError(f"a {self.kind} channel must declare secret_bearing true")
        return self


_CHANNELS: weakref.WeakKeyDictionary[Any, dict[str, ChannelSpec]] = (
    weakref.WeakKeyDictionary()
)


def declare_channel(mcp: Any, spec: ChannelSpec) -> ChannelSpec:
    """Register ``spec`` on the server; raises at server build when it cannot serve.

    The scope registry (:func:`scion_sdk.mcp.descriptors.register_operation_descriptors`)
    must be registered first, and ``required_scope`` must name one of its entries.
    A kind is declared once.
    """
    scopes = scopes_body(mcp)
    if scopes is None:
        raise ValueError("register the scope registry before declaring channels")
    if spec.required_scope not in {entry["scope"] for entry in scopes}:
        raise ValueError(
            f"channel {spec.kind} requires scope {spec.required_scope!r}, "
            "which the scope registry lacks"
        )
    declared = _CHANNELS.setdefault(mcp, {})
    if spec.kind in declared:
        raise ValueError(f"channel kind {spec.kind} is already declared")
    declared[spec.kind] = spec
    register_declaration_section(mcp, "channels", channels_body)
    return spec


def declared_channels(mcp: Any) -> tuple[ChannelSpec, ...]:
    """The specs declared on ``mcp``, ordered by kind."""
    return tuple(spec for _, spec in sorted(_CHANNELS.get(mcp, {}).items()))


def channels_body(mcp: Any) -> list[dict[str, Any]]:
    """The ``channels`` list served in ``connector://resources`` (empty when none)."""
    return [spec.model_dump(mode="json") for spec in declared_channels(mcp)]
