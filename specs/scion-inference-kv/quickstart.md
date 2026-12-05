# SCION-INFERENCE-KV quickstart

Run the served proof of the row below from a fresh checkout after `uv sync`.

- SCION-INFERENCE-KV-R001: `PYTHONNOUSERSITE=1 uv run pytest tests/inference_kv/test_session_served.py::test_attention_report_applies_the_plan_and_a_transport_failure_keeps_the_promoted_set -q`
