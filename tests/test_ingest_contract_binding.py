"""Ingest under an engine-accepted contract (fake engine)."""

from __future__ import annotations

import pytest
from ingest_fakes import SinkBackedEngine
from medulla.generated.source_ingestion import (
    SourceMappingKind,
    SourceMappingReceipt,
)

from scion_sdk.ingest import (
    AcceptedContract,
    ChangeSet,
    ContractEvidence,
    ContractNotAcceptedError,
    ContractSource,
    Entity,
    IngestBinding,
    IngestError,
    KnowledgeIngest,
    NestedMapping,
    UndeclaredNestedValueError,
    contract_evidence,
)
from scion_sdk.ingest.contract import ContractTransport, require_accepted
from scion_sdk.ingest.request import build_request

DIGEST = "a" * 64
IRI = "contract:demo-mcp"
MAPPING_ITEM = "connector:demo-mcp#mappings/Item"


def _binding(**over: object) -> IngestBinding:
    fields: dict[str, object] = {
        "connector": "demo-mcp",
        "stream": "demo",
        "contract_iri": IRI,
        "contract_revision": "3",
        "contract_digest": DIGEST,
        "cursor_policy_iri": "policy:demo-cursor",
        "nested": {"Item.owner": NestedMapping("Person", "ownedBy")},
    }
    fields.update(over)
    return IngestBinding(**fields)  # type: ignore[arg-type]


class _Engine(SinkBackedEngine):
    """Fake engine: an in-memory sink plus the accepted-contract read."""

    def __init__(self, accepted: AcceptedContract | None) -> None:
        super().__init__()
        self.accepted = accepted
        self.refuse: str | None = None

    async def accepted_contract(self, connector: str) -> AcceptedContract | None:
        return self.accepted

    def _gate(self) -> None:
        if self.refuse:
            raise RuntimeError(self.refuse)

    async def store_blob(self, data: bytes) -> str:
        return "0" * 64


def _changes() -> ChangeSet:
    return ChangeSet(
        entities=(Entity("i:1", "Item", {"name": "x", "owner": {"name": "ann"}}),)
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R017.1")
def test_binding_carries_contract_iri() -> None:
    binding = _binding()
    assert (binding.contract_iri, binding.contract_revision) == (IRI, "3")
    request = build_request(
        binding, ChangeSet(entities=(Entity("i:1", "Item"),)), previous=None
    )
    assert request.records[0].mapping_reference == MAPPING_ITEM
    with pytest.raises(ValueError):
        _binding(contract_iri="contract:other")


@pytest.mark.spec("SCION-SOURCE-INGEST-R017.2")
def test_nested_values_become_relationships() -> None:
    request = build_request(_binding(), _changes(), previous=None)
    by_id = {r.record_id: r for r in request.records}
    assert by_id["i:1"].payload == {"name": "x"}
    assert by_id["i:1/owner"].payload == {"name": "ann"}
    assert [r.relation_reference for r in request.relationships] == [
        "connector:demo-mcp#relations/Item/ownedBy"
    ]
    assert request.provider_checkpoint.position["cursor_policy"] == "policy:demo-cursor"


@pytest.mark.spec("SCION-SOURCE-INGEST-R017.3")
async def test_submit_checks_accepted_contract() -> None:
    engine = _Engine(AcceptedContract(DIGEST, "3"))
    await KnowledgeIngest(engine).submit(_binding(), _changes())
    assert len(engine.requests) == 1


@pytest.mark.spec("SCION-SOURCE-INGEST-R017.4")
async def test_refusals_keep_checkpoint() -> None:
    for accepted in (None, AcceptedContract("b" * 64), AcceptedContract(DIGEST, "9")):
        engine = _Engine(accepted)
        with pytest.raises(ContractNotAcceptedError, match="contract_not_accepted"):
            await KnowledgeIngest(engine).submit(_binding(), _changes())
        assert engine.requests == []
    engine = _Engine(AcceptedContract(DIGEST, "3"))
    bare = _binding(nested={})
    with pytest.raises(UndeclaredNestedValueError, match="undeclared_nested_value"):
        await KnowledgeIngest(engine).submit(bare, _changes())
    assert engine.requests == []
    for code in ("UNKNOWN_MAPPING_REFERENCE", "CURSOR_POLICY_VIOLATION"):
        engine.refuse = f"{code}: nope"
        with pytest.raises(IngestError, match=code):
            await KnowledgeIngest(engine).submit(_binding(), _changes())
    status = await engine.source_status("demo-mcp", "demo")
    assert status.accepted_checkpoint is None


@pytest.mark.spec("SCION-SOURCE-INGEST-R017.5")
async def test_report_matches_engine_receipt() -> None:
    engine = _Engine(AcceptedContract(DIGEST, "3"))
    receipt = await KnowledgeIngest(engine).submit(_binding(), _changes())
    catalog = _catalog()
    mapping = SourceMappingReceipt(
        catalog=catalog,
        connector_pack_content_digest=DIGEST,
        kind=SourceMappingKind.ENTITY,
        mapping_digest="c" * 64,
        mapping_reference=MAPPING_ITEM,
    )
    bound = receipt.model_copy(update={"mappings": [mapping]})
    evidence = contract_evidence(_binding(), bound)
    assert (evidence.iri, evidence.revision, evidence.digest) == (IRI, "3", DIGEST)
    assert evidence.mapping_digests == ("c" * 64,)
    wrong = mapping.model_copy(update={"connector_pack_content_digest": "d" * 64})
    with pytest.raises(IngestError):
        contract_evidence(_binding(), receipt.model_copy(update={"mappings": [wrong]}))


def _catalog():  # type: ignore[no-untyped-def]
    from medulla.generated._shared import McpCatalogSnapshotBinding

    return McpCatalogSnapshotBinding(
        authorization_scope_digest="e" * 64,
        catalog_generation=1,
        child_connection_generation=1,
        configuration_revision=1,
        snapshot_digest="f" * 64,
    )


async def test_transport_protocol_and_evidence_type() -> None:
    engine = _Engine(AcceptedContract(DIGEST, "3"))
    assert isinstance(engine, ContractTransport)
    await require_accepted(engine, _binding())
    with pytest.raises(ContractNotAcceptedError):
        await require_accepted(object(), _binding())
    assert ContractEvidence.__name__ == "ContractEvidence"


@pytest.mark.spec("SCION-SOURCE-INGEST-R017.7")
def test_binding_without_a_contract_is_refused() -> None:
    for blank in ("", " "):
        with pytest.raises(ValueError, match="contract_iri is required"):
            _binding(contract_iri=blank)
        with pytest.raises(ValueError, match="contract_digest is required"):
            _binding(contract_digest=blank)
        with pytest.raises(ValueError, match="needs its digest"):
            ContractSource(digest=blank)
    with pytest.raises(TypeError):
        IngestBinding(connector="demo-mcp", stream="s")  # type: ignore[call-arg]
    request = build_request(_binding(), _changes(), previous=None)
    assert all(
        record.mapping_reference.startswith("connector:demo-mcp#mappings/")
        for record in request.records
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R017.1")
async def test_evidence_accepts_the_pack_scheme_and_refuses_the_contract_scheme() -> (
    None
):
    assert _binding().mapping_reference("Item") == MAPPING_ITEM
    engine = _Engine(AcceptedContract(DIGEST, "3"))
    receipt = await KnowledgeIngest(engine).submit(_binding(), _changes())

    def with_reference(reference: str):  # type: ignore[no-untyped-def]
        mapping = SourceMappingReceipt(
            catalog=_catalog(),
            connector_pack_content_digest=DIGEST,
            kind=SourceMappingKind.ENTITY,
            mapping_digest="c" * 64,
            mapping_reference=reference,
        )
        return receipt.model_copy(update={"mappings": [mapping]})

    accepted = contract_evidence(_binding(), with_reference(MAPPING_ITEM))
    assert accepted.mapping_digests == ("c" * 64,)
    for stale in (f"{IRI}#Item", "connector:demo-mcp", "connector:demo-mcp#mappings/"):
        with pytest.raises(IngestError, match="UNKNOWN_MAPPING_SCHEME"):
            contract_evidence(_binding(), with_reference(stale))
