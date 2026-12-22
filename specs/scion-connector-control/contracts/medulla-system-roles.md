# Contract — system roles and mirrored concepts

Provider: medulla MEDULLA-SRC-AUTH-R014.1
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R995.1

## Wire shape

The served contracts of a connector hold, per data location, at most one `vg:playsRole` triple and zero or more `vg:mirrorsConcept` triples. The object of the first is one `vg:SystemRole` individual of the engine vocabulary.

## Refusal codes

`DATA_LOCATION_ROLE_UNKNOWN` and `DATA_LOCATION_MIRROR_CONFLICT` at the build of the connector. The engine answers an unlisted role with the audit entry `PRECEDENCE_ROLE_UNLISTED`.

## Authoritative types

`vg:SystemRole`, `vg:playsRole` and `vg:mirrorsConcept` in `virtual_graph-v1.ttl` of the engine; `DataLocation` in `scion_sdk/surface_contracts/__init__.py`.

## Test vectors

`tests/test_surface_data_location_role.py` (planned) holds one location with a role, one with a mirror and one conflict.
