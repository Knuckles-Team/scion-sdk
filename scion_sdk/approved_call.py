"""What the serving gate knows about the running call (SCION-CONNECTOR-CONTROL-R994).

It stands outside the MCP package because a function that pays must ask it, also in an
installation without MCP. Outside a served call nothing is approved.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from scion_sdk.exceptions import RefusalError

__all__ = [
    "current_approver",
    "gate_admitted",
    "gate_scope",
    "payment_scope",
    "require_approved_payment",
]

_gate_approver: ContextVar[str | None] = ContextVar("scion_approval_gate", default=None)
_gate_payment: ContextVar[bool] = ContextVar("scion_payment_declared", default=False)


def gate_admitted() -> bool:
    """Whether the serving gate already redeemed this call's approval."""
    return _gate_approver.get() is not None


def current_approver() -> str | None:
    """The principal that approved the call being served, or ``None`` when none did.

    A service that must refuse an approval its own caller gave compares this with
    the actor it runs as.
    """
    return _gate_approver.get()


@contextmanager
def gate_scope(approver: str) -> Iterator[None]:
    """Within the block, this call's approval counts as redeemed by the serving gate."""
    token = _gate_approver.set(approver)
    try:
        yield
    finally:
        _gate_approver.reset(token)


@contextmanager
def payment_scope(declared: bool) -> Iterator[None]:
    """Within the block, the call that is served says that it moves money, or not."""
    token = _gate_payment.set(declared)
    try:
        yield
    finally:
        _gate_payment.reset(token)


def require_approved_payment() -> None:
    """Refuse a payment that no person approved as a payment.

    Every function that pays calls this first. It asks for two things: the serving
    gate redeemed an approval for the running call, and the tool of that call names
    ``money`` in its consequences, so that the person saw what they agreed to. The
    name of a tool and the word of the code around it count for nothing.

    Raises:
        RefusalError: ``approval_required`` or ``money_not_declared``.
    """
    if not gate_admitted():
        raise RefusalError(
            "approval_required", "a payment runs only in a call that a person approved"
        )
    if not _gate_payment.get():
        raise RefusalError(
            "money_not_declared",
            "the tool that pays does not name money in its consequences",
        )
