# Seam: KV block renditions and attention-guided promotion

Provider: medulla MEDULLA-DURABLE-KERNEL-R083.9
Consumer: scion-sdk SCION-INFERENCE-KV-R001

The engine's counterpart document is `specs/durable-graph-kernel/contracts/kv-renditions-and-promotion.md` in medulla. The client of this repository sends the requests it describes: `PUT` and `GET /kv/<hash>` with the precision header, `POST` and `DELETE /kv/attention/<session>`, and treats a transport failure or a timeout as no plan.
