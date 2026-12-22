# Seam: link contracts mint the shared key nodes

Provider: scion-sdk SCION-SOURCE-INGEST-R926.22
Provider: scion-sdk SCION-SOURCE-INGEST-R926.23
Provider: scion-sdk SCION-SOURCE-INGEST-R926.24
Provider: scion-sdk SCION-SOURCE-INGEST-R926.25
Consumer: medulla MEDULLA-CQ-XSRC-R028
Consumer: medulla MEDULLA-CQ-XSRC-R031
Consumer: medulla MEDULLA-CQ-XSRC-R005.7

## Wire shape

A connector declares an edge that names a link contract, and the sync path mints the shared key node `linkkey:<contract>:<key>` (`SCION-SOURCE-INGEST-R926.3`). The registry census (`SCION-SOURCE-INGEST-R926.22`) lists each contract's derived property and emission relationship; with `shopping-item-link` (`SCION-SOURCE-INGEST-R926.23`) the registry names 17 derived properties, the 17th being `listsItem`. The engine declares the key vocabulary and the derived properties and pins the census (`MEDULLA-CQ-XSRC-R028`, `MEDULLA-CQ-XSRC-R031`). The cross-source planner plans a join only through a shared key node or an approved edge (`MEDULLA-CQ-XSRC-R005.7`).

The served connector pack carries what a link write needs. For each link edge it declares the key node's schema mapping and one object property from the record type to `LinkKey` (`SCION-SOURCE-INGEST-R926.24`). It also declares a class and a mapping for every declared record type (`SCION-SOURCE-INGEST-R926.25`).

## Refusal codes

`LINK_KEY_INVALID` refuses one edge at the connector; `LINK_ROLE_CLASS_MISMATCH` and `LINK_PROPERTY_UNDECLARED` refuse at certification. The engine's `PLAN_SCOPE_UNVERIFIED` is not repeated here.

## Authoritative types

The contract registry is `scion_sdk/links`; the census functions are `link_census` and `census_property_names` in `scion_sdk/links/contracts.py`. The engine carries the property list with this seam as the citation because it cannot import the SDK.

## Test vectors

`tests/links/test_census.py::test_the_census_names_every_shipped_derived_property` pins the list; `tests/links/test_contracts.py::test_shopping_item_two_sources_mint_one_key` proves the 17th contract; `tests/links/test_link_contracts_served.py::test_two_connectors_land_one_shared_key` proves the key node.
