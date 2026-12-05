# Test specification: inference connector KV client

Governing spec: [spec.md](spec.md).

| ID | Setup | Required assertion |
|---|---|---|
| IK-01 | A session of four blocks against a local stand-in for the KV listener. | Each block's `q8` put precedes its `k2v1-g128` put; a reversed order is refused with `KV_PRECISION_BASE_MISSING` and the client sends `q8` first on retry. |
| IK-02 | An attention report of four blocks in token order, then the engine's plan. | The client applies `promote` and `demote`, and a read of a promoted block returns the `q8` rendition. |
| IK-03 | A report whose step is lower than the last step. | The client surfaces `KV_ATTENTION_STEP_STALE` and does not resend the step. |
| IK-04 | The listener closes the connection or times out during a report. | The client returns no plan and the promoted set is unchanged. |

## Row proof index

| Row | Proof |
|---|---|
| `SCION-INFERENCE-KV-R001` | Test: `tests/inference_kv/test_session_served.py::test_attention_report_applies_the_plan_and_a_transport_failure_keeps_the_promoted_set` (planned, L3). |
