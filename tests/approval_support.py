"""Short names over the SDK's approval test verifier, for this repository's own tests."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from scion_sdk.testing.approval import (
    ApprovalTestVerifier,
    installed_approval_verifier,
    issue_approval,
)

TestVerifier = ApprovalTestVerifier
verifier_installed = installed_approval_verifier


def issue(
    tool: str, arguments: Mapping[str, Any] | None, caller: str, **options: Any
) -> str:
    """The reference for one call by ``caller``, from the installed test verifier."""
    if caller in {"alice", "system"}:
        options.setdefault("tenant", "t1")  # the tenant of this repo's test actor
    return issue_approval(tool, arguments, caller=caller, **options)
