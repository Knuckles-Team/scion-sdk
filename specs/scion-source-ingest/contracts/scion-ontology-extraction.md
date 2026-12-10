# Seam: ontology-guided extraction and derived text from the SDK worker

Provider: medulla MEDULLA-INGEST-WORKER-R913.5
Provider: medulla MEDULLA-INGEST-WORKER-R921.1
Provider: medulla MEDULLA-INGEST-WORKER-R922.3
Provider: medulla MEDULLA-INGEST-WORKER-R002.11
Provider: medulla MEDULLA-INGEST-WORKER-R002.14
Provider: medulla MEDULLA-INGEST-WORKER-R921.10
Provider: medulla MEDULLA-INGEST-WORKER-R913.1
Provider: medulla MEDULLA-DURABLE-KERNEL-R072
Consumer: scion-sdk SCION-SOURCE-INGEST-R921.1
Consumer: scion-sdk SCION-SOURCE-INGEST-R921.3
Consumer: scion-sdk SCION-SOURCE-INGEST-R921.7
Consumer: scion-sdk SCION-SOURCE-INGEST-R921.8
Consumer: scion-sdk SCION-SOURCE-INGEST-R922.2
Consumer: scion-sdk SCION-SOURCE-INGEST-R923.1

## Wire shape

The worker claims an `Extraction` job, reads `OntologySlice` (labels, comments, shape constraints, `slice_digest`) and the unit's text (`{"atoms": [{"atom", "text"}]}`, the atom shape of `OntologySample`), and builds its prompt from the slice and those atoms. Each fact it sends is an `ExtractedFact` whose `evidence.source_ref` is one of the served atom ids and whose `start < end` lie inside that atom's text; the unit-text read is the open assumption A-1 of the spec. It sends `SourceIngest` kind `facts` whose extension is `{"facts": {"header": FactBatchHeader{admission: ontology, provenance: ExtractionProvenance{extractor, model_id, model_revision, prompt_digest, slice_digest}, drain_id, staging}, "facts": [ExtractedFact]}}`; there is no leading header element among the facts. Every claim cites its atom and span. For each visual unit listed in a receipt, it sends kind `derived_fragments` with `DerivedFragmentBatch{document_id, file_sha256, items}`. For induction, it reads `OntologySample` and sends kind `proposals` with `sample_id` set. The language model call stays in the worker; validation, reasoning and admission stay in the engine.

## Refusal codes

`EXTRACTION_PROVENANCE_MISSING`, `ONTOLOGY_NOT_ADMITTED`, `EXTRACTION_UNIT_EMPTY` (worker-side: no served atom), `DERIVED_DOCUMENT_UNKNOWN`, `DERIVED_UNIT_UNKNOWN`, `DERIVED_PROVENANCE_MISSING`, `SAMPLE_UNKNOWN` and `SOURCE_BATCH_KIND_MISMATCH`.

## Authoritative types

`FactBatchHeader`, `FactBatch`, `ExtractedFact`, `AdmissionMode`, `StagingTarget` and `ExtractionProvenance` in `crates/medulla-ingestion-types/src/extracted_fact.rs`; `FactsBody` in `crates/medulla-source-types/src/source_ingestion/batch_kind.rs`; `DerivedFragmentBatch` in `crates/medulla-source-types/src/source_ingestion/batch_kind.rs`; `OntologySlice` and `OntologySliceRequest` in `crates/medulla-protocol-types/src/protocol/method/method_11.rs`.

## Test vectors

The recorded batches under `tests/fixtures/doc_competency/recorded/` in medulla and the Rust round-trip vectors beside `FactBatch`.
