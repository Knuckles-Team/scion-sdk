"""Connector configuration: the one sanctioned environment accessor.

Extracted from ``agent_utilities.core._env.setting`` and the connector-relevant
part of ``agent_utilities.core.config.load_config``. The agent-plane parts of
AU's ``AgentConfig`` (model registries, messaging, engine topology, retired-key
migration) stay behind.

Rules this module enforces:

* Connector code reads process configuration only through :func:`setting`.
* :func:`load_config` projects one JSON document into the process environment;
  an explicitly set environment variable always wins over the file.
* A credential-shaped key (``*_SECRET``, ``*_PASSWORD``, ``*_TOKEN``,
  ``*_API_KEY``, ``*_PRIVATE_KEY``) in the file must hold a secret *reference*
  (``env://`` or ``openbao://``), never a value. References are resolved at the
  composition root through :mod:`scion_sdk.credentials`.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from scion_sdk.config_git import (
    _repository_git_environment as _repository_git_environment,
)
from scion_sdk.utilities import to_boolean, to_dict, to_list

__all__ = [
    "CONFIG_FILE_SETTING",
    "AgentConfig",
    "AuthConfigSection",
    "ConfigurationError",
    "LimitsConfigSection",
    "TransportConfigSection",
    "agent_config",
    "config_file_path",
    "csv_values",
    "load_config",
    "read_document",
    "setting",
]

#: Environment variable naming an explicit configuration document.
CONFIG_FILE_SETTING = "CONNECTOR_CONFIG_FILE"

_CREDENTIAL_SUFFIXES = ("_SECRET", "_PASSWORD", "_TOKEN", "_API_KEY", "_PRIVATE_KEY")
_REFERENCE_SCHEMES = ("env://", "openbao://")
_MAX_CONFIG_BYTES = 1024 * 1024
_MAX_VALUE_BYTES = 32 * 1024
# Order matters: bool is a subclass of int.
_CASTS: tuple[tuple[type, Callable[[str], Any]], ...] = (
    (bool, to_boolean),
    (int, int),
    (float, float),
    (list, to_list),
    (dict, to_dict),
)

_load_lock = threading.Lock()
_loaded_from: Path | None = None


class ConfigurationError(RuntimeError):
    """The configuration document is unreadable or violates the secret policy.

    Messages name the offending key but never its value.
    """


def setting(
    key: str, default: Any = None, cast: Callable[[str], Any] | None = None
) -> Any:
    """Read one configuration value from the environment at call time.

    Args:
        key: Environment variable name.
        default: Returned when the variable is unset or empty, and when the
            cast rejects the raw value.
        cast: Coercion applied to the raw string. When omitted it is inferred
            from ``type(default)``: ``bool`` uses
            :func:`~scion_sdk.utilities.to_boolean`, ``int``/``float``
            use the builtin, ``list``/``dict`` parse JSON or comma lists, and
            anything else returns the raw string.
    """
    raw = os.environ.get(key)
    if raw is None or raw == "":
        return default
    converter = cast or _inferred_cast(default)
    try:
        return converter(raw)
    except (TypeError, ValueError):
        return default


def _inferred_cast(default: Any) -> Callable[[str], Any]:
    for kind, caster in _CASTS:
        if isinstance(default, kind):
            return caster
    return str


def csv_values(raw: object) -> list[str]:
    """Split a comma-separated value into trimmed, non-empty parts."""
    return [part.strip() for part in str(raw or "").split(",") if part.strip()]


def config_file_path() -> Path:
    """Return the configuration document path this process would load.

    ``CONNECTOR_CONFIG_FILE`` wins; otherwise
    ``$XDG_CONFIG_HOME/scion-sdk/config.json`` (``~/.config`` when
    ``XDG_CONFIG_HOME`` is unset).
    """
    explicit = setting(CONFIG_FILE_SETTING)
    if explicit:
        return Path(explicit).expanduser()
    base = setting("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "scion-sdk" / "config.json"


def load_config(path: Path | None = None, *, reload: bool = False) -> Path | None:
    """Project the configuration document into ``os.environ``.

    Values are applied only for keys not already set in the environment. A
    missing document is not an error; an unreadable or invalid one is.

    Returns:
        The path that was loaded, or ``None`` when no document exists.

    Raises:
        ConfigurationError: the document is unreadable, is not a flat JSON
            object of scalars, or stores a credential value instead of a
            reference.
    """
    global _loaded_from
    target = path if path is not None else config_file_path()
    with _load_lock:
        if _loaded_from == target and not reload:
            return target
        if not target.is_file():
            return None
        for key, value in read_document(target).items():
            os.environ.setdefault(key, value)
        _loaded_from = target
        return target


def read_document(target: Path) -> dict[str, str]:
    """The settings of one JSON file as text, exactly as :func:`load_config` sets them.

    Raises:
        ConfigurationError: the file is missing, too large, no flat JSON object, or
            holds a credential in place of a reference.
    """
    try:
        payload = target.read_bytes()
    except OSError as exc:
        raise ConfigurationError("configuration document is unreadable") from exc
    if len(payload) > _MAX_CONFIG_BYTES:
        raise ConfigurationError("configuration document is too large")
    try:
        parsed = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ConfigurationError("configuration document is not valid JSON") from exc
    if not isinstance(parsed, Mapping):
        raise ConfigurationError("configuration document must be a JSON object")
    return {
        str(key): _validated_value(str(key), value) for key, value in parsed.items()
    }


def _validated_value(key: str, value: object) -> str:
    if isinstance(value, bool):
        rendered = "true" if value else "false"
    elif isinstance(value, str | int | float):
        rendered = str(value)
    else:
        raise ConfigurationError(f"configuration key {key} must hold a scalar value")
    if len(rendered.encode("utf-8")) > _MAX_VALUE_BYTES or "\x00" in rendered:
        raise ConfigurationError(f"configuration key {key} holds an invalid value")
    if key.upper().endswith(_CREDENTIAL_SUFFIXES) and not rendered.startswith(
        _REFERENCE_SCHEMES
    ):
        raise ConfigurationError(
            f"configuration key {key} must hold an env:// or openbao:// secret "
            "reference, not a credential value"
        )
    return rendered


@dataclass(frozen=True)
class AuthConfigSection:
    """Structured auth settings a connector reads instead of ad hoc ``setting()`` calls."""

    token_url: str = ""
    client_id: str = ""


@dataclass(frozen=True)
class TransportConfigSection:
    """Structured transport settings."""

    timeout_seconds: float = 30.0
    allow_plaintext: bool = False

    def __post_init__(self) -> None:
        if self.timeout_seconds <= 0:
            raise ConfigurationError("transport.timeout_seconds must be positive")


@dataclass(frozen=True)
class LimitsConfigSection:
    """Structured connection-pool limits."""

    max_connections: int = 100
    max_keepalive_connections: int = 20

    def __post_init__(self) -> None:
        if self.max_connections <= 0 or self.max_keepalive_connections <= 0:
            raise ConfigurationError("limits.* must be positive")
        if self.max_keepalive_connections > self.max_connections:
            raise ConfigurationError(
                "limits.max_keepalive_connections must not exceed max_connections"
            )


@dataclass(frozen=True)
class AgentConfig:
    """Validated, structured configuration grouped into named sections.

    Reads related settings once, at construction, instead of re-parsing
    individual :func:`setting` calls at each use site. Use :func:`agent_config`
    for the process-wide singleton; construct directly only in tests.
    """

    auth: AuthConfigSection = field(default_factory=AuthConfigSection)
    transport: TransportConfigSection = field(default_factory=TransportConfigSection)
    limits: LimitsConfigSection = field(default_factory=LimitsConfigSection)


_agent_config_lock = threading.Lock()
_agent_config: AgentConfig | None = None


def agent_config(*, reload: bool = False) -> AgentConfig:
    """The process-wide :class:`AgentConfig` singleton, built from :func:`setting`.

    The same validated instance is returned across call sites until
    ``reload`` is set.

    Raises:
        ConfigurationError: the environment holds an invalid combination of
            settings (see each section's validation).
    """
    global _agent_config
    with _agent_config_lock:
        if _agent_config is not None and not reload:
            return _agent_config
        _agent_config = AgentConfig(
            auth=AuthConfigSection(
                token_url=setting("CONNECTOR_AUTH_TOKEN_URL", ""),
                client_id=setting("CONNECTOR_AUTH_CLIENT_ID", ""),
            ),
            transport=TransportConfigSection(
                timeout_seconds=setting("CONNECTOR_TRANSPORT_TIMEOUT_SECONDS", 30.0),
                allow_plaintext=setting("CONNECTOR_TRANSPORT_ALLOW_PLAINTEXT", False),
            ),
            limits=LimitsConfigSection(
                max_connections=setting("CONNECTOR_LIMITS_MAX_CONNECTIONS", 100),
                max_keepalive_connections=setting(
                    "CONNECTOR_LIMITS_MAX_KEEPALIVE_CONNECTIONS", 20
                ),
            ),
        )
        return _agent_config
