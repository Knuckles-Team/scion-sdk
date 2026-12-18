"""A test verifier for the approval port, and the proofs it issues (SCION-CONNECTOR-CONTROL-R944)."""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from scion_sdk.mcp.approval import (
    ApprovalProof,
    call_digest,
    set_approval_verifier,
)

_KEY = b"test-approval-evidence-key"


def _evidence(proof: Mapping[str, Any]) -> str:
    text = "|".join(
        str(proof[name])
        for name in ("approval_id", "tool", "digest", "caller", "expires_at")
    )
    return hmac.new(_KEY, text.encode(), hashlib.sha256).hexdigest()


class TestVerifier:
    """Accepts a proof only when its evidence matches its bound fields; spends each id once."""

    __test__ = False

    def __init__(self) -> None:
        self.spent: set[str] = set()
        self.verified: list[str] = []

    async def verify(self, proof: ApprovalProof) -> bool:
        self.verified.append(proof.approval_id)
        fields = {
            "approval_id": proof.approval_id,
            "tool": proof.tool,
            "digest": proof.digest,
            "caller": proof.caller,
            "expires_at": proof.expires_at.isoformat(),
        }
        return hmac.compare_digest(proof.evidence, _evidence(fields))

    async def spend(self, approval_id: str) -> bool:
        if approval_id in self.spent:
            return False
        self.spent.add(approval_id)
        return True


def issue(
    tool: str,
    arguments: Mapping[str, Any] | None,
    caller: str,
    *,
    approval_id: str = "approval-1",
    lifetime: timedelta = timedelta(minutes=5),
    now: datetime | None = None,
) -> str:
    """The approval reference a verifier of this module accepts for exactly this call."""
    expires = (now or datetime.now(UTC)) + lifetime
    fields = {
        "approval_id": approval_id,
        "tool": tool,
        "digest": call_digest(tool, arguments),
        "caller": caller,
        "expires_at": expires.isoformat(),
    }
    return json.dumps({**fields, "evidence": _evidence(fields)})


@contextmanager
def verifier_installed() -> Iterator[TestVerifier]:
    """Install a fresh verifier for the block, and remove it after."""
    verifier = TestVerifier()
    set_approval_verifier(verifier)
    try:
        yield verifier
    finally:
        set_approval_verifier(None)
