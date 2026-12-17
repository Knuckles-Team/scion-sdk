"""The SDK range a generated connector declares, read from the installed SDK.

A connector is generated against exactly one SDK, the one that runs the
generator, so its dependency range is derived from that installation and is
never typed into the builder (SCION-CONNECTOR-BUILDER-R040). The floor is the
installed release; the cap is the next minor line while the major version is 0
(a minor release may break there) and the next major version afterwards.
"""

from __future__ import annotations

import re

from scion_sdk.version import __version__

_RELEASE = re.compile(r"^(\d+)\.(\d+)\.(\d+)")


def sdk_pin(version: str = __version__) -> tuple[str, str]:
    """The `(floor, cap)` of the connector's `scion-sdk[mcp]` range for one SDK version."""
    match = _RELEASE.match(version)
    if match is None:
        raise ValueError(
            f"the installed SDK version {version!r} is not a release number"
        )
    major, minor, patch = (int(part) for part in match.groups())
    cap = f"0.{minor + 1}" if major == 0 else str(major + 1)
    return f"{major}.{minor}.{patch}", cap
