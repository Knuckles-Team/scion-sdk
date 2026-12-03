"""Coverage of the city manifest by a fixture fleet (SCION-CONNECTOR-CONTROL-R932).

The manifest is the one published by the city engine: ``{ version, catalogVersion,
roles, capabilities, streamKinds }``. A profile set covers it when every role has
a profile whose descriptor holds the role's anchors, and when every capability
key and stream kind of the manifest is served by some profile. A gap is a
failure of the fleet, not of the city.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = ["FleetCoverageError", "check_fleet_coverage"]

_KNOWN_VERSION = 1


class FleetCoverageError(ValueError):
    """``COVERAGE_GAP`` or ``COVERAGE_VERSION``; ``missing`` names each gap."""

    def __init__(self, code: str, missing: tuple[str, ...]) -> None:
        self.code = code
        self.missing = missing
        super().__init__(f"{code}: {', '.join(missing)}")


def check_fleet_coverage(
    manifest: Mapping[str, Any], profiles: Mapping[str, Mapping[str, Any]]
) -> None:
    """Raise ``FleetCoverageError`` naming every unserved role, key or kind.

    Args:
        manifest: The city coverage manifest.
        profiles: Each profile descriptor by role key.
    """
    version = manifest.get("version")
    if version != _KNOWN_VERSION:
        raise FleetCoverageError("COVERAGE_VERSION", (f"version:{version}",))
    missing: list[str] = []
    for role in manifest.get("roles", []):
        key = role["key"]
        descriptor = profiles.get(key)
        if descriptor is None:
            missing.append(f"role:{key}")
            continue
        missing.extend(
            f"anchor:{key}:{iri}"
            for iri in role.get("capabilityAnchors", [])
            if iri not in descriptor.get("capabilities", [])
        )
        missing.extend(
            f"anchor:{key}:{iri}"
            for iri in role.get("classAnchors", [])
            if iri not in descriptor.get("classes", [])
        )
    capabilities = {c for d in profiles.values() for c in d.get("capabilities", [])}
    streams = {s for d in profiles.values() for s in d.get("streams", [])}
    missing.extend(
        f"capability:{c['key']}"
        for c in manifest.get("capabilities", [])
        if c["key"] not in capabilities
    )
    missing.extend(
        f"stream:{kind}"
        for kind in manifest.get("streamKinds", [])
        if kind not in streams
    )
    if missing:
        raise FleetCoverageError("COVERAGE_GAP", tuple(missing))
