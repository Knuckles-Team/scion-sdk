# SCION-MEAL-NUTRITION — Meal nutrition

Owner: scion-sdk. Cross-repo IDs: none.

## Delivery mapping

Component: the shared nutrient-key contract between the recipe and fitness connector vocabularies
Part: sdk.ingest — Source Ingest

## User Scenarios & Testing

### User Story 1 - Meal nutrition (Priority: P1)

As the owner, I ask which meals meet my nutrition targets for plan P and get the answer over both venues' records, because the recipe and fitness vocabularies share one nutrient key.

**Acceptance Scenarios**:

1. **Given** both connectors admitted with their records on the shared key, **When** the engine answers the plan question, **Then** the answer joins meals and nutrition targets over the shared key.

### Edge Cases

- A record without the shared key is excluded from the join and named; the answer never half-joins.

## Requirements

- **FR-001**: The recipe and fitness connector record sets carry one normalized nutrient key, and the join is grounded by approved equivalence edges. Rows: `SCION-MEAL-NUTRITION-R001`.

## Success Criteria

- **SC-001**: The joined answer covers both venues' records with zero ungrounded keys. Rows: `SCION-MEAL-NUTRITION-R001`.

## Assumptions

- The two venues stay separate upstreams; the shared key is the only link.
