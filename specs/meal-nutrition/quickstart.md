# SCION-MEAL-NUTRITION quickstart

Run the served proof of the rows below from a fresh checkout after `uv sync`. Each command is a scenario that exercises the row through its production entry point.

- SCION-MEAL-NUTRITION-R001.1: `PYTHONNOUSERSITE=1 uv run pytest tests/contract/test_shared_nutrient_key.py::test_both_venues_publish_the_shared_key -q` (planned test; the two venues' served records carry the normalized key and the join is grounded)
