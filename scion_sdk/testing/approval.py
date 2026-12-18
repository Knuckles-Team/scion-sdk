"""A test verifier that issues real approval proofs through the production port (SCION-CONNECTOR-CONTROL-R944).

A connector's tests that call an approval-required or destructive tool use this: the
``approval_verifier`` fixture installs an :class:`ApprovalTestVerifier`, and
``approval_verifier.issue(tool, arguments)`` returns the ``approval_ref`` for exactly
that call. The proof is bound to the tool, the argument digest, the caller and an
expiry, and the verifier spends each identifier once, so a test exercises the same
checks production runs; nothing is bypassed.

Test-only: the class refuses to construct outside a pytest run, no setting, entry
point or environment variable selects it, and its evidence key is random per
instance, so a proof it issues verifies nowhere else.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from itertools import count
from typing import Any

from scion_sdk.identity import current_actor
from scion_sdk.mcp.approval import (
    ApprovalProof,
    approval_verifier,
    call_digest,
    set_approval_verifier,
)

__all__ = [
    "DEFAULT_APPROVER",
    "ApprovalTestVerifier",
    "installed_approval_verifier",
    "issue_approval",
]

#: The principal a test approval names unless the test says otherwise; it is never the caller.
DEFAULT_APPROVER = "test-approver"
_BOUND = ("approval_id", "tool", "digest", "caller", "expires_at")


class ApprovalTestVerifier:
    """Accepts a proof only when its evidence matches its bound fields; spends each id once."""

    __test__ = False

    def __init__(self, key: bytes | None = None) -> None:
        if "pytest" not in sys.modules:
            raise RuntimeError("the approval test verifier is for tests only")
        self._key = key or secrets.token_bytes(32)
        self._ids = count(1)
        self._salt = secrets.token_hex(4)
        self._approvers: dict[str, str] = {}
        self.spent: set[str] = set()
        self.verified: list[str] = []

    def _evidence(self, fields: Mapping[str, str]) -> str:
        text = "|".join(fields[name] for name in _BOUND)
        return hmac.new(self._key, text.encode(), hashlib.sha256).hexdigest()

    async def verify(self, proof: ApprovalProof) -> str | None:
        """The approver when the evidence is the one this instance issued for exactly these fields."""
        self.verified.append(proof.approval_id)
        fields = {
            "approval_id": proof.approval_id,
            "tool": proof.tool,
            "digest": proof.digest,
            "caller": proof.caller,
            "expires_at": proof.expires_at.isoformat(),
        }
        genuine = hmac.compare_digest(proof.evidence, self._evidence(fields))
        return (
            self._approvers.get(proof.approval_id, DEFAULT_APPROVER)
            if genuine
            else None
        )

    async def spend(self, approval_id: str) -> bool:
        """Mark the identifier spent; ``False`` when it already was."""
        if approval_id in self.spent:
            return False
        self.spent.add(approval_id)
        return True

    def issue(
        self,
        tool: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        caller: str | None = None,
        approver: str = DEFAULT_APPROVER,
        approval_id: str | None = None,
        lifetime: timedelta = timedelta(minutes=5),
        now: datetime | None = None,
    ) -> str:
        """The ``approval_ref`` for exactly this call: its tool, arguments and caller.

        ``caller`` defaults to the bound actor, which is who the served call runs as.
        """
        fields = {
            "approval_id": approval_id
            or f"test-approval-{next(self._ids)}-{self._salt}",
            "tool": tool,
            "digest": call_digest(tool, arguments),
            "caller": caller if caller is not None else current_actor().actor_id,
            "expires_at": ((now or datetime.now(UTC)) + lifetime).isoformat(),
        }
        self._approvers[fields["approval_id"]] = approver
        return json.dumps({**fields, "evidence": self._evidence(fields)})


@contextmanager
def installed_approval_verifier(
    key: bytes | None = None,
) -> Iterator[ApprovalTestVerifier]:
    """Install a fresh test verifier for the block and remove it after.

    ``key`` is for a test that serves the connector in a child process (see
    :mod:`scion_sdk.testing.approval_launch`): the same key in both processes makes the
    proofs the test issues verify in the child.
    """
    verifier = ApprovalTestVerifier(key)
    previous = approval_verifier()
    set_approval_verifier(verifier)
    try:
        yield verifier
    finally:
        set_approval_verifier(previous)


def issue_approval(
    tool: str, arguments: Mapping[str, Any] | None = None, **options: Any
) -> str:
    """:meth:`ApprovalTestVerifier.issue` on the installed test verifier."""
    verifier = approval_verifier()
    if not isinstance(verifier, ApprovalTestVerifier):
        raise RuntimeError(
            "install the test verifier first (the approval_verifier fixture)"
        )
    return verifier.issue(tool, arguments, **options)
