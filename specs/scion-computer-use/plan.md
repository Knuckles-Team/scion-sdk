# SCION-COMPUTER-USE — Implementation plan

Governing spec: [spec.md](spec.md). Rows: [requirements.md](requirements.md).

## Summary

The SDK gains one port module and one conformance module. The port holds the request, the grant, the session machine, the consent port and the state registry. A provider connector imports them and serves the session with its own tools. The second desktop action port is deleted.

## Technical Context

- **Language/Version**: Python >=3.12,<3.15
- **Primary Dependencies**: pydantic; the standard library
- **Storage**: N/A; a session lives in the memory of the provider process
- **Testing**: pytest; each bound test carries its row marker
- **Target Platform**: any host that runs a connector
- **Project Type**: library
- **Performance Goals**: takeover within 100 ms and stop within 250 ms, both measured by the conformance suite
- **Constraints**: no store, no network call and no screen access in the SDK
- **Scale/Scope**: one session per target; 64 live state ids per session

## Constitution Check

- Organization spec standard: pass. One owning spec per capability.
- Organization ecosystem boundaries: pass. Shared connector capability lives in the SDK; the screen stays in the connector.
- Organization rule on explicit state machines: pass. The session is one closed machine.
- Organization rule on secret-bearing data: pass. No type here holds a credential, a screen or typed text.

## Project Structure

```text
scion_sdk/
  ports/computer_use.py                   new: types, machine, consent, state registry
  testing/computer_use_conformance.py     new: the conformance suite
  desktop.py                              deleted
tests/
  test_computer_use_contract.py           new
  test_computer_use_conformance.py        new
  test_native_desktop_conformance.py      edited
```

## Phase 0: Research

The unknowns and their resolutions are in [research.md](research.md).

## Phase 1: Design

- **Owner.** The SDK owns the contract. A provider connector owns the screen, the prompt and the indicator.
- **Cohesion.** The five parts change together, so they share one module. The suite is separate because only tests import it.
- **Dependency direction.** Connectors import the SDK. The SDK imports no connector.
- **Interface depth.** `ConsentPort` is the only new abstraction. It has two call sites: `scion_sdk/ports/computer_use.py` (`require_consent`) and `scion_sdk/testing/computer_use_conformance.py` (the scripted person).
- **Special cases.** A disposable target records `not_applicable` as its consent, so the machine has one path.
- **State.** See `## State machine: computer-use-session` in [data-model.md](data-model.md).
- **Environment.** No setting is added.

## Phase 2: Task approach

Tasks follow the rows, producer first: types, machine, consent, state ids, suite, then the deletion.

## Complexity Tracking

none

## Build contract

- `PIPELINES_READINESS_BLOCKING=1 pipelines-hook spec` exits 0.
- `uv run pytest tests/test_computer_use_contract.py tests/test_computer_use_conformance.py -q` passes.
- Both hook stages exit 0 with no suppression.

## Production caller chain

`fleet.call` at the serving door -> the session tool of a provider connector -> `scion_sdk/ports/computer_use.py` (new) -> the provider's screen backend. The effect boundary is that backend.

## Cross-repo seams

- `SCION-COMPUTER-USE-R001.1` to `SCION-COMPUTER-USE-R001.5` serve the consumer `CONN-SYSTEMS-MANAGER-COMPUTER-USE-R013`. Contract: [contracts/computer-use-session.md](contracts/computer-use-session.md).
