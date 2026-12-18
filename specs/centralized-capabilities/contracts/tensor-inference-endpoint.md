# Tensor inference endpoint

Seam between the SDK tensor client, the registry entry that names the endpoint and the engine provider that calls it.

Provider: scion-sdk SCION-CENTRALIZED-CAPABILITIES-R062
Provider: arbora ARBORA-CAPACITY-R757
Consumer: medulla MEDULLA-MODEL-SERVING-R007

## Wire shape

- Request: artifact digest, input tensors (name, element type, shape, bytes), deadline in milliseconds and idempotency key.
- Response: the digest the service ran, output tensors in the same encoding and the service latency.

## Refusal codes

- `TENSOR_TRANSPORT_TLS_REFUSED`, `TENSOR_PAYLOAD_TOO_LARGE`, `TENSOR_DIGEST_MISMATCH`, `TENSOR_DEADLINE_EXCEEDED`, `TENSOR_SIGNATURE_MISMATCH`.

## Authoritative types

- `scion_sdk/transports/tensor_inference.py` (planned by R062).
- `arbora/core/model_registry.py` (planned by ARBORA-CAPACITY-R757) for the entry.

## Test vectors

`tests/test_tensor_inference_client.py::test_a_response_with_another_digest_is_refused` (planned); the fixture holds one request and one response.
