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
        "connector_version": "2",
        "cursor_policy_iri": "policy:demo-cursor",
        "nested": {"Item.owner": NestedMapping("Person", "ownedBy")},
    }
    fields.update(over)
    return IngestBinding(**fields)  # type: ignore[arg-type]


PACK_READER = ("source:ingest", "blob:write", "agent:pack-read")
HEAD = AcceptedContract("2", "3")


class _Engine(SinkBackedEngine):
    """The shared stand-in, as an identity that may read the pack head."""

    def __init__(
        self,
        head: AcceptedContract | None,
        scopes: tuple[str, ...] = PACK_READER,
    ) -> None:
        super().__init__(head, scopes)
        self.refuse: str | None = None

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
    engine = _Engine(HEAD)
    await KnowledgeIngest(engine).submit(_binding(), _changes())
    assert len(engine.requests) == 1


@pytest.mark.spec("SCION-SOURCE-INGEST-R017.4")
async def test_refusals_keep_checkpoint() -> None:
    cases = (
        (
            _binding(),
            None,
            "expected an accepted pack of demo-mcp 2, the engine has none",
        ),
        (_binding(), AcceptedContract("9", "3"), "the engine holds version '9'"),
        (_binding(), AcceptedContract("2", "9"), "revision '3' is not accepted"),
        (_binding(contract_digest=DIGEST), HEAD, "remove the argument"),
    )
    for binding, head, found in cases:
        engine = _Engine(head)
        with pytest.raises(ContractNotAcceptedError, match=found):
            await KnowledgeIngest(engine).submit(binding, _changes())
        assert engine.requests == []
    engine = _Engine(HEAD)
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


@pytest.mark.spec("SCION-SOURCE-INGEST-R017.4")
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R978")
async def test_without_the_pack_scope_the_engine_judges_at_the_write(
    caplog: pytest.LogCaptureFixture,
) -> None:
    engine = _Engine(None, ("source:ingest", "blob:write"))
    caplog.set_level("DEBUG", logger="scion_sdk.ingest.contract")
    with pytest.raises(ContractNotAcceptedError, match="the engine has none"):
        await KnowledgeIngest(engine).submit(_binding(), _changes())
    (record,) = [r for r in caplog.records if "not checked" in r.getMessage()]
    assert record.levelname == "DEBUG" and "agent:pack-read" in record.getMessage()


@pytest.mark.parametrize(
    ("refusal", "message"),
    [
        (
            "UNKNOWN_MAPPING_REFERENCE: the declaration has no mapping with that key",
            "has no mapping for a record type",
        ),
        (
            "SOURCE_SCHEMA_FIELD_UNKNOWN: strict mapping does not select colour",
            "does not map the field colour",
        ),
    ],
)
async def test_a_refused_write_names_the_pack(refusal: str, message: str) -> None:
    engine = _Engine(HEAD)
    engine.refuse = refusal
    with pytest.raises(ContractNotAcceptedError, match=message):
        await KnowledgeIngest(engine).submit(_binding(), _changes())


@pytest.mark.spec("SCION-SOURCE-INGEST-R017.5")
async def test_report_matches_engine_receipt() -> None:
    engine = _Engine(HEAD)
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
    with pytest.raises(IngestError, match="different contract digests"):
        contract_evidence(
            _binding(), receipt.model_copy(update={"mappings": [mapping, wrong]})
        )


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
    engine = _Engine(HEAD)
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
    engine = _Engine(HEAD)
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
