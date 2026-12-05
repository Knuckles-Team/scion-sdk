# Seam: the portable ontology form recorded by the SDK codec

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R936.1
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R936.7
Consumer: medulla MEDULLA-CQ-DOC-R001.2
Consumer: medulla MEDULLA-CQ-DOC-R011

## Wire shape

The SDK codec converts the portable JSON or YAML document (`PortableSchema`) to OWL Turtle and back. The Turtle it produces from the portable kinship document is recorded, with the loss report. Medulla commits the recording under `tests/fixtures/doc_competency/recorded/` and imports it through `GraphSchema` `ImportOntology`.

## Refusal codes

The codec codes `ONTOLOGY_CODEC_INVALID`, `ONTOLOGY_CODEC_UNSUPPORTED` and `ONTOLOGY_CODEC_LOSSY` stay on the SDK side. The import uses the engine codes of `ImportOntology`.

## Authoritative types

`PortableSchema` in the SDK module `scion_sdk/ontology/interchange.py` (planned).

## Test vectors

`tests/ontology/test_interchange_served.py::test_portable_kinship_converts_to_turtle_with_an_empty_loss_report` (planned) in the SDK, and `tests/fixtures/doc_competency/recorded/kinship.from_portable.ttl` (planned) in medulla.
