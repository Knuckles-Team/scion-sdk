# Seam: instance data ships as the seed catalog

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R999
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R999.1
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R999.2
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R999.3
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R999.4
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R999.7
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R999.8
Consumer: medulla MEDULLA-TYPED-PACKS-R823
Consumer: medulla MEDULLA-TYPED-PACKS-R823.1
Consumer: medulla MEDULLA-TYPED-PACKS-R823.2
Consumer: medulla MEDULLA-TYPED-PACKS-R823.6
Consumer: medulla MEDULLA-TYPED-PACKS-R104.2
Consumer: medulla MEDULLA-TYPED-PACKS-R104.3
Consumer: medulla MEDULLA-TYPED-PACKS-R061.1

## Wire shape

The pack holds vocabulary in its `ontology` and `shapes` entries. Every typed individual is in the entries `seed://identity`, `seed://catalog` and `seed://references`; a split part has the entries `seed://<part>/<n>`. The tool-use contracts are in the catalog part. Each `kg:Tool` individual has exactly one `kg:name` and at least one `kg:capabilityCategory`. A property of the pack that a part uses carries `seed:admittedPart "<part>"`.

Contracts are read at one place: the default graph of the served SPARQL read of the engine. This query lists the contracts of every pack the caller may see, with their steps in order, for both pack forms:

```sparql
SELECT ?contract ?task ?order ?tool WHERE {
  ?contract a sc:ToolUseContract ; sc:forTask ?task ; kg:hasStep ?step .
  ?step sc:stepOrder ?order ; sc:callsTool ?tool .
} ORDER BY ?contract ?order
```

A caller without an engine uses `read_surface_contracts` of the SDK. No reader depends on the address of a resource or on the kind of a pack entry.

## Refusal codes

A schema over its bound is reported with its size by the pack build and refuses nothing, the engine leaves its projection out; `ATTACH_PACK_SCHEMA_INSTANCE_DATA` is reported by the pack build and refuses nothing before SCION-CONNECTOR-CONTROL-R999.9; `SEED_TOO_LARGE` for a seed over its bounds; `SEED_SHACL_VIOLATION` from the engine for a seed that breaks a core shape; `SEED_DOMAIN_PREDICATE`, `SEED_BLANK_NODE`, `SEED_NOT_TURTLE` and `SEED_BULK_DATA` for a seed file.

## Authoritative types

`SeedTriple` and `SeedGraphDeclaration` in `scion_sdk/manifest/seed_graph.py`; `ToolUseContract` in `scion_sdk/surface_contracts/__init__.py`; `SchemaIndividual` in `scion_sdk/artifacts/schema_individuals.py`.

## Test vectors

`tests/test_schema_individuals.py::test_the_rule_matches_the_engine_table` and `tests/test_seed_catalog_served.py::test_contracts_have_one_answer_in_both_pack_forms`.
