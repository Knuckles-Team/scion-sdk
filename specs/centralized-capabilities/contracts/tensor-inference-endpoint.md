# Seam: tensor inference endpoint

Provider: arbora ARBORA-CAPACITY-R757
Provider: scion-sdk SCION-CENTRALIZED-CAPABILITIES-R062
Consumer: medulla MEDULLA-MODEL-SERVING-R007

## Wire shape

The served door holds the endpoint in its model registry with its capacity bounds (`ARBORA-CAPACITY-R757`). The SDK client (`SCION-CENTRALIZED-CAPABILITIES-R062`) sends one HTTP `POST` to the registry address with the header `Idempotency-Key`. The request JSON holds `artifact_digest` (64 lowercase hex), `latency_class` (`control`, `interactive` or `bulk`), `deadline_ms`, and `inputs`, each with `name`, `element_type`, `shape` and `data_b64` or `blob_ref`. The response JSON holds `artifact_digest` (the digest the endpoint actually ran), `outputs` in the same item shape and `endpoint_latency_ms`. A tensor is the blob encoding of the tensor modality; the transport adds no second tensor format. The engine checks the input signature before the call and the output signature and digest after it.

## Refusal codes

Transport side (provider, this repository): `TENSOR_TRANSPORT_TLS_REFUSED`, `TENSOR_PAYLOAD_TOO_LARGE`, `TENSOR_ENDPOINT_UNREACHABLE`, `TENSOR_DEADLINE_EXCEEDED`, `TENSOR_RESPONSE_INVALID`. The engine maps the last three to `INFER_ENDPOINT_UNREACHABLE`, `INFER_ENDPOINT_DEADLINE_EXCEEDED` and `INFER_OUTPUT_SIGNATURE_MISMATCH`; the digest comparison and `INFER_ENDPOINT_DIGEST_MISMATCH` are the engine's. Registry side: `MODEL_ENDPOINT_UNREGISTERED`, `MODEL_ENDPOINT_CAPACITY_EXCEEDED`.

## Authoritative types

The tensor blob encoding is the engine's (`Tensor::to_blob`). The client models `TensorRequest`, `TensorResponse`, `TensorInput` and `TensorOutput` are in `scion_sdk/transports/tensor.py`. Credentials stay in the registry and the client and never enter an artifact record or a log.

## Test vectors

`tests/test_tensor_client.py::test_an_infer_round_trips_tensors_under_a_deadline` holds one request, one response and one deadline overrun; the engine side keeps its own bound tests and reads the same recorded request and response.
