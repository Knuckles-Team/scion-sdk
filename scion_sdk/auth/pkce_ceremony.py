"""The sign-in ceremony is one explicit machine (SCION-CONNECTOR-CONTROL-R945).

One ceremony is one run of :class:`~scion_sdk.auth.pkce.PkceAuthManager`. Its status
changes only through :func:`transition`::

    ISSUED -claim-> CLAIMED -deliver-> DELIVERED -exchange-> EXCHANGED -persist-> AUTHENTICATED
    ISSUED, CLAIMED, DELIVERED, EXCHANGED -refuse-> REFUSED
    ISSUED, CLAIMED, DELIVERED, EXCHANGED -lapse-> EXPIRED

``AUTHENTICATED``, ``REFUSED`` and ``EXPIRED`` are terminal. ``exchange`` is applied
before the provider is called, and only from ``DELIVERED``, so a ceremony redeems
its code at most once and never after it left ``DELIVERED``. The status names the
ceremony and nothing else: no state holds a code, verifier or token.
"""

from __future__ import annotations

from enum import StrEnum

__all__ = ["CeremonyRefused", "CeremonyStatus", "transition"]


class CeremonyStatus(StrEnum):
    """The closed statuses of one sign-in ceremony."""

    ISSUED = "issued"
    CLAIMED = "claimed"
    DELIVERED = "delivered"
    EXCHANGED = "exchanged"
    AUTHENTICATED = "authenticated"
    REFUSED = "refused"
    EXPIRED = "expired"


_LIVE = (
    CeremonyStatus.ISSUED,
    CeremonyStatus.CLAIMED,
    CeremonyStatus.DELIVERED,
    CeremonyStatus.EXCHANGED,
)
_EDGES: dict[tuple[CeremonyStatus, str], CeremonyStatus] = {
    (CeremonyStatus.ISSUED, "claim"): CeremonyStatus.CLAIMED,
    (CeremonyStatus.CLAIMED, "deliver"): CeremonyStatus.DELIVERED,
    (CeremonyStatus.DELIVERED, "exchange"): CeremonyStatus.EXCHANGED,
    (CeremonyStatus.EXCHANGED, "persist"): CeremonyStatus.AUTHENTICATED,
    **{(status, "refuse"): CeremonyStatus.REFUSED for status in _LIVE},
    **{(status, "lapse"): CeremonyStatus.EXPIRED for status in _LIVE},
}


class CeremonyRefused(Exception):
    """An event does not apply to the ceremony's status (``ceremony_transition_refused``)."""

    code = "ceremony_transition_refused"

    def __init__(self, status: CeremonyStatus, event: str) -> None:
        super().__init__(f"{self.code}: {event} from {status.value}")
        self.status = status
        self.event = event


def transition(status: CeremonyStatus, event: str) -> CeremonyStatus:
    """The one function that moves a ceremony; any pair not in the table refuses."""
    try:
        return _EDGES[(status, event)]
    except KeyError:
        raise CeremonyRefused(status, event) from None
