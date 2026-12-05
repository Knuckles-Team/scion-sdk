# SCION-INFERENCE-KV — Inference connector client for shared KV block renditions

**Requirement IDs:** SCION-INFERENCE-KV-R001.
**Owner:** scion-sdk.

## Outcome and boundary

An inference connector keeps the key-value cache blocks of a long context in the shared block store of the engine, in up to three renditions of one block, and applies the promotion plan the store answers with. The SDK owns the client side: which rendition to put and in what order, when to report attention, how to apply the plan, and what to do when the store does not answer. The store, the predictor and every refusal code belong to the engine (`MEDULLA-DURABLE-KERNEL-R083.9`); the SDK serves nothing and chooses no promotion itself.

## Architecture

```text
inference connector (decode loop)
        │  per block: put q8, then k2v1-g128
        ▼
scion_sdk/inference_kv/ (session client over the engine KV listener)
        │  per step: attention mass of every block of the session
        ▼
engine answers a plan: promote, demote
        │
        ▼
connector applies the plan; a failed report keeps the current promoted set
```

1. The client puts the `q8` rendition of a block before its `k2v1-g128` rendition, because the engine refuses a low-bit put without the `q8` copy.
2. The client reports the attention mass of every block of a session in token order, with a step that never decreases, and applies the `promote` and `demote` lists it gets back.
3. A transport failure or a timeout is no plan: the connector keeps its current promoted set and reports again at the next step.
4. The client ends a session explicitly so the engine clears its tally.

## Evidence and completion

Row SCION-INFERENCE-KV-R001 is proven by its bound test, which replays the engine's served vector through the client. The contract with the engine is `contracts/kv-renditions-and-promotion.md`.

## User Scenarios & Testing

### User Story 1 - Apply attention-guided promotion (Priority: P1)

An inference connector author runs a long context and wants the blocks that attention uses held at higher precision, without writing a predictor. The client puts renditions, reports attention and applies the plan.

**Acceptance Scenarios**:

1. **Given** a session with blocks stored as `q8` and `k2v1-g128`, **When** the connector reports attention for a step, **Then** the client applies the returned `promote` and `demote` lists and the next read of a promoted block serves `q8`.
2. **Given** a store that does not answer, **When** the connector reports attention, **Then** the client returns no plan and the promoted set is unchanged.

### Edge Cases

- Refusal: a low-bit put before the `q8` put surfaces `KV_PRECISION_BASE_MISSING` and the client sends `q8` first on retry.
- Refusal: a stale step surfaces `KV_ATTENTION_STEP_STALE` and the client does not resend the same step.

## Requirements

- **FR-001**: Rendition puts, attention reports and plan application. Rows: SCION-INFERENCE-KV-R001.

## Success Criteria

- **SC-001**: The served vector of the engine replays through the client with the promoted blocks read back as `q8`. Rows: SCION-INFERENCE-KV-R001.
- **SC-002**: A transport failure changes no promoted block in 100% of cases. Rows: SCION-INFERENCE-KV-R001.

## Assumptions

- The engine owns the store, the predictor and the refusal codes; this spec owns only the client side.
- Tests run offline against the engine's client and a local stand-in listener after `uv sync`; no private service is required.

## Build contract

Gates: the repository pre-commit hooks (`pre-commit run --all-files -c .config/pre-commit.yaml`) and the bound test named by the row. No scanner gaming and no duplicate implementation.

## Production caller chain

The row names its caller chain from the entry point to the owner and the effect boundary.

## Cross-repo seams

- Block renditions and promotion: `SCION-INFERENCE-KV-R001`, provider `MEDULLA-DURABLE-KERNEL-R083.9`; see [contracts/kv-renditions-and-promotion.md](contracts/kv-renditions-and-promotion.md).
