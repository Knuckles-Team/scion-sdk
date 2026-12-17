# SCION-MEAL-NUTRITION — Implementation plan

Governing spec: [spec.md](spec.md). Rows: [requirements.md](requirements.md).

## Summary

The primary requirement is R001: the recipe and fitness vocabularies link over one shared nutrient key. The approach is a connector-content contract: both connectors publish their records on the normalized key, the equivalence edges ground the join, and the engine answers over it; scion-sdk owns the declaration contract, not a shared service.

## Technical Context

- **Language/Version**: Python (the SDK)
- **Primary Dependencies**: the connector packs' served records
- **Storage**: none (the contract adds no store)
- **Testing**: contract and served-record fixtures
- **Target Platform**: the SDK and the connector packs
- **Project Type**: library
- **Performance Goals**: none new
- **Constraints**: the venues stay separate upstreams
- **Scale/Scope**: two venues today; the key vocabulary generalizes

## Constitution Check

Pass: the contract adds no competing store, no shared service and no new credential; one owner, bounded scope, proven by the bound test.

## Project Structure

specs/meal-nutrition/ (this family); the connectors' pack manifests carry the declaration (their own repositories).

## Phase 0: Research

The unknowns and their resolutions are in [research.md](research.md).

## Phase 1: Design

- **Owner.** scion-sdk (the vocabulary owner)
- **Cohesion.** one contract, one key
- **Dependency direction.** connectors declare, the engine reads; no reverse edge
- **Interface depth.** one key vocabulary, both sides
- **Special cases.** a missing key excludes the record and names it
- **State.** none; the contract adds no state
- **Environment.** the admitted connector set

## Phase 2: Task approach

Tasks follow the rows, producer first.

## Complexity Tracking

none

## Build contract

PIPELINES_READINESS_BLOCKING=1 pipelines-hook spec; the repo's pre-commit and pre-push hooks.

## Production caller chain

The engine's cross-source read over the admitted connectors (the consumer side); the declaration ships in the connector packs (the producer side).

## Cross-repo seams

- The shared nutrient key seam (SCION-MEAL-NUTRITION-R001.1): the recipe and fitness connectors publish their records on the normalized key and the engine answers the joined question over it — contracts/shared-nutrient-key.md.
