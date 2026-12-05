# SCION-INFERENCE-KV — Implementation plan

Governing spec: [spec.md](spec.md). Rows: [requirements.md](requirements.md).

## Summary

Delivery phase: P1

This plan covers the one active row of SCION-INFERENCE-KV. It is part of the current release train: the current medulla release depends on it (`MEDULLA-DURABLE-KERNEL-R083.9`).

## Technical Context

- **Language/Version**: Python 3.14 (floor 3.12)
- **Primary Dependencies**: the engine client package that carries `RemoteKVConnector`, pinned in pyproject.toml
- **Storage**: N/A (the engine holds the blocks; the SDK holds the session's promoted set in memory)
- **Testing**: pytest with spec markers; the row names its test as path::name
- **Target Platform**: Linux containers and developer workstations
- **Project Type**: library
- **Performance Goals**: a report adds no more than one round trip per decode step
- **Constraints**: no private data in the repository; the engine owns the predictor
- **Scale/Scope**: 1 active row

## Constitution Check

- R-I The SDK owns connector contracts and transports: pass. The client is implemented here once.
- R-II The public API is tested and reachable: pass. The row names a test and a production caller.
- R-III The engine graph contract is external: pass. The wire contract is read from the engine's contract document.

## Project Structure

```text
scion_sdk/inference_kv/   new package, session client
tests/inference_kv/       new tests
specs/scion-inference-kv/ this spec
```

## Phase 0: Research

no unknowns

## Phase 1: Design

- **Owner:** This spec family: the row names the module that implements it (`scion_sdk/inference_kv/session.py`); the predictor stays with the engine.
- **Cohesion:** One client path: order the renditions, report attention, apply the plan, end the session.
- **Dependency direction:** `scion_sdk/inference_kv/` depends on the engine client; the engine never imports the SDK.
- **Interface depth:** Shallow: one public class, `KvSession`, and tests reach the rule only through it.
- **Special cases:** A transport failure or a timeout is no plan; a refused report is never resent unchanged.
- **State:** The session holds the last step and the promoted set in memory only; a restarted session starts empty and the engine's tally decides.
- **Environment:** The module carries no credentials in code; the listener credential comes from the connector's configuration.

1. Add `scion_sdk/inference_kv/session.py` with `KvSession`, which wraps the engine client and orders the puts, numbers the steps and applies the plan.
2. Treat a transport failure as no plan.

- Decision: the predictor stays in the engine. Rejected alternative: a client-side predictor. It splits the choice between two owners and cannot see the other sessions' pressure on the store.

## Phase 2: Task approach

The row `SCION-INFERENCE-KV-R001` is part of the current release train: the current medulla release depends on it. tasks.md lists one task per row.

## Complexity Tracking

none

## Build contract

The row names its test. The repository pre-commit and pre-push hooks and the pull request gates apply. No row may use a suppression or a ratchet.

## Production caller chain

The row names its caller chain from the entry point to the owner and the effect boundary.

## Cross-repo seams

- Block renditions and promotion, provider `MEDULLA-DURABLE-KERNEL-R083.9`; see [contracts/kv-renditions-and-promotion.md](contracts/kv-renditions-and-promotion.md).
