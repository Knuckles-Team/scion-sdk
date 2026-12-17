# Seam: shared nutrient key between the recipe and fitness venues

Provider: scion-sdk SCION-MEAL-NUTRITION-R001.1
Consumer: medulla MEDULLA-CQ-XSRC-R014
Consumer: mealie-mcp CONN-MEALIE-MCP-CONNECTOR-CONTENT-R005
Consumer: wger-agent CONN-WGER-AGENT-CONNECTOR-CONTENT-R005

## Wire shape

The shared nutrient key is declared once (`SCION-MEAL-NUTRITION-R001.1`): the recipe connector publishes its recipes and meals on the normalized key (`CONN-MEALIE-MCP-CONNECTOR-CONTENT-R005`), the fitness connector publishes its nutrition targets on the same key (`CONN-WGER-AGENT-CONNECTOR-CONTENT-R005`), and the engine reads both sides through the admitted connectors and answers the joined question (`MEDULLA-CQ-XSRC-R014`). The two connectors stay separate upstreams; the key is the only link and no side writes to a venue.

## Refusal codes

No new codes on this seam: a record without the shared key is excluded from the join and named; the join grounding and unknown-question refusals are the engine's (`MEDULLA-CQ-XSRC-R004.6`, `MEDULLA-CQ-XSRC-R008.4`).

## Authoritative types

The nutrient key vocabulary is scion-sdk's declaration; the served record sets are each connector's; the join grounding is the approved equivalence edges the engine reads.

## Test vectors

`tests/contract/test_shared_nutrient_key.py::test_both_venues_publish_the_shared_key` proves the declaration; the engine proves the served question in its cross-source suite.
