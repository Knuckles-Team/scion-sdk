"""Ingest under an engine-accepted contract.

The engine owns acceptance (``MEDULLA-TYPED-PACKS-R101``) and judges every batch
against the mappings it accepted. Before a batch the SDK checks, where its
identity may read it, that an accepted pack head exists for this connector and
this connector version; this only gives an earlier, clearer message. The run evidence names the digest of the engine's own
receipt.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from medulla.generated.source_ingestion import SourceIngestionReceipt

from scion_sdk.ingest.errors import ContractNotAcceptedError, IngestError
from scion_sdk.ingest.model import IngestBinding

__all__ = [
    "AcceptedContract",
    "ContractEvidence",
    "ContractTransport",
    "contract_evidence",
    "require_accepted",
]

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class AcceptedContract:
    """What the engine reports as accepted for one connector."""

    version: str
    revision: str = ""
    #: Why this identity could not read the head; the engine then judges at the write.
    not_checked: str = ""


@runtime_checkable
class ContractTransport(Protocol):
    """An ingest transport that can read the engine's accepted contract."""

    async def accepted_contract(self, connector: str) -> AcceptedContract | None:
        """The accepted contract, or ``None`` when the engine has none."""
        ...


@dataclass(frozen=True)
class ContractEvidence:
    """The contract one batch ran under, matched to the engine receipt."""

    iri: str
    revision: str
    digest: str
    mapping_digests: tuple[str, ...]
    receipt_id: str


async def require_accepted(transport: object, binding: IngestBinding) -> None:
    """Refuse with ``contract_not_accepted`` unless an accepted head fits.

    The refusal names what was expected and what was found.
    """
    if binding.contract_digest:
        raise ContractNotAcceptedError(
            f"contract_not_accepted: {binding.connector} passes a contract digest; "
            "no digest is taken since scion-sdk 0.18.0, remove the argument"
        )
    if not isinstance(transport, ContractTransport):
        raise ContractNotAcceptedError(
            "contract_not_accepted: the transport cannot read the accepted contract"
        )
    accepted = await transport.accepted_contract(binding.connector)
    if accepted is not None and accepted.not_checked:
        _LOG.debug(
            "accepted pack of %s not checked: %s",
            binding.connector,
            accepted.not_checked,
        )
        return
    expected = binding.connector_version
    named = _pack_name(binding)
    if accepted is None:
        raise ContractNotAcceptedError(_no_pack(binding))
    if expected and accepted.version != expected:
        raise ContractNotAcceptedError(
            f"contract_not_accepted: expected an accepted pack of {named}, "
            f"the engine holds version {accepted.version!r}"
        )
    if (
        binding.contract_revision
        and accepted.revision
        and accepted.revision != binding.contract_revision
    ):
        raise ContractNotAcceptedError(
            f"contract_not_accepted: revision {binding.contract_revision!r} "
            f"is not accepted ({accepted.revision!r})"
        )


def _pack_name(binding: IngestBinding) -> str:
    return f"{binding.connector} {binding.connector_version}".strip()


def _no_pack(binding: IngestBinding) -> str:
    return (
        f"contract_not_accepted: expected an accepted pack of {_pack_name(binding)}, "
        "the engine has none"
    )


def _write_refusal(
    binding: IngestBinding, error: BaseException
) -> ContractNotAcceptedError | None:
    """The engine's refusal of a write that the accepted pack does not allow.

    The message is the one the check before the batch gives. It keeps the
    engine's code.
    """
    refusal = str(error)
    named = _pack_name(binding)
    if "UNKNOWN_MAPPING_REFERENCE" in refusal and "no imported pack" in refusal:
        message = _no_pack(binding)
    elif "UNKNOWN_MAPPING_REFERENCE" in refusal:
        message = (
            f"contract_not_accepted: the accepted pack of {named} has no mapping "
            "for a record type of this batch"
        )
    elif "SOURCE_SCHEMA_FIELD_UNKNOWN" in refusal:
        field = refusal.rsplit(" ", 1)[-1]
        message = (
            f"contract_not_accepted: the accepted pack of {named} does not map "
            f"the field {field}"
        )
    else:
        return None
    code = refusal.split(":", 1)[0]
    return ContractNotAcceptedError(f"{message} ({code})")


def contract_evidence(
    binding: IngestBinding, receipt: SourceIngestionReceipt
) -> ContractEvidence:
    """Name the contract for one batch; it must match the engine's receipt."""
    prefix = f"connector:{binding.connector}#mappings/"
    digests = []
    packs = {str(mapping.connector_pack_content_digest) for mapping in receipt.mappings}
    if len(packs) > 1:
        raise IngestError("receipt mappings name different contract digests")
    for mapping in receipt.mappings:
        reference = str(mapping.mapping_reference)
        if not reference.startswith(prefix) or reference == prefix:
            raise IngestError(
                "UNKNOWN_MAPPING_SCHEME: receipt mapping "
                f"{reference!r} is not {prefix}<record type>"
            )
        digests.append(str(mapping.mapping_digest))
    return ContractEvidence(
        iri=binding.contract_iri,
        revision=binding.contract_revision,
        digest=packs.pop() if packs else "",
        mapping_digests=tuple(digests),
        receipt_id=receipt.receipt_id,
    )
