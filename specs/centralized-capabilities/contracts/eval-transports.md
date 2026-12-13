# Eval transports seam contract

Provider: scion-sdk SCION-CENTRALIZED-CAPABILITIES-R061.1
Provider: scion-sdk SCION-CENTRALIZED-CAPABILITIES-R061.2
Consumer: meristem MERISTEM-RUN-R021.2

## Wire shape

The SDK owns the eval tool transports. The fault-injecting `Transport` of
`SCION-CENTRALIZED-CAPABILITIES-R061.1` opens a scripted session that answers errors, timeouts,
retry-limited responses and schema-invalid responses per the received fault script and records the
call log (request digest, applied fault, response digest, elapsed milliseconds); the mock
transport of `SCION-CENTRALIZED-CAPABILITIES-R061.2` answers from the golden wire-vector corpus
and the `tool_caller_facade` presents either transport with the `(server, tool, arguments,
task_id)` signature an eval harness binds through its tool-caller port. Meristem's eval mode
binds the facade through `HostPorts.tool_caller` and never builds a transport of its own; the
governed caller of the live path (bound by `specs/run/contracts/governed-tool-caller.md`) is
unchanged and no eval transport reaches a live run.

## Refusal codes

The SDK refuses with `FAULT_SCRIPT_INVALID`, `MOCK_CORPUS_INVALID` and `FIXTURE_SCHEMA_VIOLATION`
from its factories before any session opens. The scripted faults are answers, not refusals of the
transport: a `rate_limit` fault answers a retry-limited response and a `schema_invalid` fault
answers a response that violates the declared schema — meristem grades them through its own
recovery path. Meristem's refusal codes (`FAULT_SCRIPT_UNAVAILABLE`, `SANDBOX_UNAVAILABLE` and
the tool-step refusals of its run family) stay its own.

## Authoritative types

`Transport` and `McpSession` are the SDK ports (`scion_sdk/ports/`); the call-log entry type is
the SDK's, shared by the fault and mock transports and the facade. The fault script is a received
value: an ordered list keyed by tool name with the four fault kinds. The corpus vectors are the
SDK's committed fixtures. Meristem parses the call log as received values and stores none of it.

## Test vectors

- `SCION-CENTRALIZED-CAPABILITIES-R061.1` <-> `MERISTEM-RUN-R021.2`: a fixture fault script
  (timeout at call 2) drives the facade through the harness port; `tests/test_eval_harness.py::test_an_injected_timeout_is_graded_against_the_received_recovery`
  (planned) observes the recovery grade and the call log.
- `SCION-CENTRALIZED-CAPABILITIES-R061.2` <-> `MERISTEM-RUN-R021.2`: the mock answers three
  known calls from the corpus and refuses an unknown tool; the log holds one entry per call.
