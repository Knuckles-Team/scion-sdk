# Seam: instance data ships as the seed catalog

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R936
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R936.1
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R936.2
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R936.3
Consumer: medulla MEDULLA-TYPED-PACKS-R821
Consumer: medulla MEDULLA-TYPED-PACKS-R104.3
Consumer: medulla MEDULLA-TYPED-PACKS-R104
Consumer: medulla MEDULLA-TYPED-PACKS-R061
Consumer: medulla MEDULLA-TYPED-PACKS-R821.1
Consumer: medulla MEDULLA-TYPED-PACKS-R821.2
Consumer: craft-suite-api CONN-CRAFT-SUITE-API-CONNECTOR-CONTENT-R013

## Wire shape

The pack carries vocabulary in `ontology` and `shapes` entries and every typed individual in the entries `seed://identity`, `seed://catalog` and `seed://references` (`MEDULLA-TYPED-PACKS-R104`). The connector serves each non-empty part at `seed://<connector>/<part>.ttl`; the pack builder renames it to `seed://<part>`. The surface contracts of `SCION-CONNECTOR-CONTROL-R916` travel in the catalog part. A pack property used in a part carries `seed:admittedPart "<part>"`. The composed schema stays under the bound of `MEDULLA-TYPED-PACKS-R061`.

## Refusal codes

`ATTACH_PACK_SCHEMA_INSTANCE_DATA` (`MEDULLA-TYPED-PACKS-R821.1`) at build and at the engine; `seed_domain_predicate`, `seed_blank_node`, `seed_bulk_data` and `seed_too_large` for the seed parts.

## Authoritative types

`first_schema_individual` in `scion_sdk/artifacts/schema_individuals.py` and `SeedTriple` in `scion_sdk/manifest/seed_graph.py`.

## Test vectors

`tests/test_schema_individuals.py::test_the_rule_matches_the_engine_table` and `tests/test_seed_catalog_served.py::test_pack_captures_each_part_as_a_seed_entry`.
