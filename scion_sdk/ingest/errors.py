"""Errors raised by the knowledge-ingest facade."""

from __future__ import annotations

__all__ = [
    "ContractNotAcceptedError",
    "IngestConflictError",
    "IngestError",
    "IngestUnavailableError",
    "SourceQuarantinedError",
    "UndeclaredNestedValueError",
]


class IngestError(RuntimeError):
    """A change set was not committed; the message is safe to surface."""


class SourceQuarantinedError(IngestError):
    """The engine quarantined the batch: nothing was accepted and no checkpoint moved.

    Carries the engine's reason, rule and replay disposition; the restricted
    evidence stays behind its reference and is never copied into this message.
    """

    code = "source_quarantined"

    def __init__(
        self, *, reason: str, rule_id: str, replayable: bool, evidence_ref: str
    ) -> None:
        super().__init__(
            f"the engine quarantined the batch ({reason}, rule {rule_id}); "
            f"{'replayable' if replayable else 'terminal'}"
        )
        self.reason = reason
        self.rule_id = rule_id
        self.replayable = replayable
        self.evidence_ref = evidence_ref


class IngestUnavailableError(IngestError):
    """No medulla ingest channel is configured or reachable here."""


class IngestConflictError(IngestError):
    """The stream checkpoint moved concurrently and the retry budget ran out."""


class ContractNotAcceptedError(IngestError):
    """The engine has not accepted this connector's local ingest contract."""

    code = "contract_not_accepted"


class UndeclaredNestedValueError(IngestError):
    """A nested dictionary value has no declared mapping in the contract."""

    code = "undeclared_nested_value"
