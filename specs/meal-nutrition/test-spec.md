# SCION-MEAL-NUTRITION — Test specification

Governing spec: [spec.md](spec.md).

## Row test entries

- `SCION-MEAL-NUTRITION-R001.1`: `tests/contract/test_shared_nutrient_key.py::test_both_venues_publish_the_shared_key` (planned; both venues' served records carry the normalized key and the join is grounded)

## Failure modes

| Row | Invalid input | Missing dependency | Concurrency or race | Partial failure | Retry and idempotency | Timeout or limit | Authz boundary | Upgrade, migration, rollback |
|---|---|---|---|---|---|---|---|---|
| `SCION-MEAL-NUTRITION-R001.1` | `SCION-MEAL-NUTRITION-R001.1` (a record without the shared key is excluded from the join and named) | n/a: one venue absent excludes it and names it; the join never half-answers | n/a: the key is immutable pack data per read | n/a: the joined answer covers both venues or names the missing side | n/a: a repeat read re-reads the same pack data | n/a: no new limit; the read rides the served connector reads | n/a: the admitted connector set gates what is read | n/a: the key vocabulary version rides the connector packs |
