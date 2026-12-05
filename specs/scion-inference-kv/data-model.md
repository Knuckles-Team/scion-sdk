# SCION-INFERENCE-KV — Data model

This spec adds one in-memory record, in `scion_sdk/inference_kv/session.py`.

| Record | Fields | Closed sets |
|---|---|---|
| `KvSession` | session token, model id, model version, last step, promoted set | precision: `raw`, `q8`, `k2v1-g128` |
