# Seam: the core property of the acting agent

Provider: medulla MEDULLA-ORCH-VOCAB-R002.6
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R961.9

## Wire shape

The core ontology declares `:actsWithTool` as a subproperty of `:usesTool` with range `:Tool` and no domain. The surface-contract vocabulary declares `sc:actsWithTool` as a subproperty of it. The core catalog of the SDK holds the IRI after the engine release that adds it.

## Refusal codes

None. A pack term with no core parent fails the SDK's own roll-up test.

## Authoritative types

`crates/medulla-core/ontology/orchestration-v1.ttl` of the engine owns the property.

## Test vectors

`tests/test_agent_coverage.py::test_the_agent_properties_roll_up_to_core` holds the consumer vector.
