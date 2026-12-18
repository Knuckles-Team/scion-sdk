# Host inventory service endpoint seam contract

Provider: arbora ARBORA-DEPLOY-R604.1
Provider: arbora ARBORA-DEPLOY-R604.3
Consumer: scion-sdk SCION-SOURCE-INGEST-R006.21.1

## Wire shape

The record is one item of a host `services` list in the host inventory file. The platform writes it, and the SDK `infra` extractor reads it.

| Field | Type | Meaning |
|---|---|---|
| `name` | string | Unique within its host |
| `kind` | string | Marks an endpoint entry, for example `embedder` |
| `state` | string | One of `planned`, `deploying`, `serving`, `draining` or `retired` |
| `state_since` | ISO date | The date of the last edge |
| `role` | string, optional | `primary` or `fallback` |
| `endpoint` | URL, optional | The address while the entry serves |

The extractor emits one `Service` entity with the id `service:<host>/<name>`. It holds `kind`, `lifecycle_state`, `state_since`, `role` and `endpoint`, plus a `RUNS_ON` relationship to `server:<host>`.

## Refusal codes

None on the consumer side. The extractor copies values unchanged. The platform reports rule codes such as `ROLE_NOT_SERVING` and `STATE_UNKNOWN` (`ARBORA-DEPLOY-R604.3`).

## Authoritative types

- arbora `arbora/core/service_endpoints.py` (planned): `EndpointState`, `EndpointRole`, `ENDPOINT_EDGES`.
- [`scion_sdk/vendor_extractors/infra.py`](https://github.com/Knuckles-Team/scion-sdk/blob/main/scion_sdk/vendor_extractors/infra.py): `extract`.

## Test vectors

- [`tests/test_vendor_extractors_archer_infra_a2a.py`](https://github.com/Knuckles-Team/scion-sdk/blob/main/tests/test_vendor_extractors_archer_infra_a2a.py)::`test_infra_extract_maps_host_service_endpoint_entries` (planned).
