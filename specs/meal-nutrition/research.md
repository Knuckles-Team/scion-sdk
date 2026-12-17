# SCION-MEAL-NUTRITION — Research

## Grounding

- Existing row: SCION-MEAL-NUTRITION-R001.
- Caller: MEDULLA-CQ-XSRC-R014 (the engine's cross-source read that answers over the key)

## Assumptions

- A-1: The two venues stay separate upstreams and the shared key is the only link. Status: decided D-1. Decision: the key contract lives in scion-sdk as the vocabulary owner.

## Decisions

- D-1: The shared-key contract is filed here rather than as a shared nutrition service, because the venues are independent products with different upstreams; the rejected alternative was a shared upstream, which would couple two separate products.

## Gap sweep

- crud: n/a: the contract adds no storage; the key is connector content
- consumers: `SCION-MEAL-NUTRITION-R001.1` (the engine reads both sides through the admitted connectors)
- config: n/a: no new setting; the key rides the pack manifest
- docs: n/a: the contract file documents the seam
- observability: n/a: the served connector reads carry the join
- security-privacy: n/a: no new credential and no data leaves a venue
- performance: n/a: no new hot path; the join is the engine's query cost
- deploy: n/a: no new deployable; the key ships in the connector packs
- non-goals: `SCION-MEAL-NUTRITION-R001` (the venues stay separate upstreams; no shared service)

## Contradictions

- same-repo: none found
- cross-repo-index: none found locally; spec-id-index could not run (the GitHub API rate limit) and the SCION-MEAL-NUTRITION prefix is new in this repository
- constitution: none found
- ecosystem-boundaries: none found

## Alternatives

- A shared nutrition upstream service. Rejected: it would couple two independent products; the shared key keeps them separate and linkable.

## Review

- Author: oc/usecase-reconciliation lane (agent)
- Reviewer: the orchestrator (no second author exists in this lane; spec-red-team runs at review)
- R-1: The rollup names the child contract; the child row carries the test and the exclusion case. Closed by: SCION-MEAL-NUTRITION-R001.1
