# Conformance kit

Every source adapter and artifact kind passes the same checks before it may be
activated. The kit lives in `scion_sdk.testing`.

## The checks of a connector

The pytest plugin adds one test for each check to the tests of a connector. The checks run in a process of their
own with an empty environment and an empty home. Each setting that the connector's source reads has a test value
there: an address below `invalid` or a dummy secret. A fixture or a variable of your tests does not reach them.

Your own tests run in the process that you start. Start it with nothing real in reach as well: an empty
environment, a home of its own, no kubeconfig and no agent socket.

```bash
env -i PATH="$PATH" LANG=C.UTF-8 HOME="$(mktemp -d)" python -m pytest
```

A test of a connector needs no network. Where the system allows it, take the network away too:

```bash
env -i PATH="$PATH" LANG=C.UTF-8 HOME="$(mktemp -d)" \
  bwrap --dev-bind / / --unshare-net python -m pytest
```

A test that needs a variable sets it itself with a test value, for example with `monkeypatch.setenv`.

## Source adapters

`run_source_adapter_suite(adapter, sessions, malformed_sessions)` runs:

| Check | Passes when |
|---|---|
| capability descriptor | the descriptor names the adapter kind, the seam schema version and a pagination mode |
| pagination | more than one page is drained, the sweep ends exhausted, and no record id repeats |
| checkpoint resume | one page in one session plus the rest resumed in another equals an uninterrupted sweep |
| idempotent re-run | two sweeps yield identical record digests and cursors |
| malformed input rejection | a session serving malformed data makes extraction raise `MalformedSourceDataError` |
| provenance completeness | every record has complete provenance whose source URI names the record |

`sessions` and `malformed_sessions` are factories that open a fresh session per
call. The fixture behind `sessions` must serve at least two pages.

The SDK's own suite runs the kit against the `mcp_tool` adapter in every
pagination mode the fleet uses: cursor (the FreshRSS-style reader), page (the
ArchiveBox snapshot preset) and offset (a ServiceNow-style table tool).

## Artifact kinds

| Function | Checks |
|---|---|
| `check_artifact_kind(kind, sessions)` | the listing is not empty, every entry validates and maps to a record that references it, and two listings produce identical digests |
| `check_artifact_rejects_malformed(kind, entry)` | `validate` rejects a malformed entry |

## Write-back ports

`run_writeback_suite(factory)` requires a fresh scenario for each check and
proves that dry-run is side-effect free, stale base versions fail before the
transport mutates, an unverified authorization cannot write, a repeated
idempotency key cannot repeat an effect, and an uncertain outcome blocks retry
until reconciliation proves either the original effect or no effect. The
`make_writeback_fixture` reference uses only memory and never calls a vendor.

Not checked: a write-back proposal that carries no state machine and no read state
of the external record passes without a lifecycle check. The connector itself must
make sure that, for example, a submitted document is not submitted again.

## Asserting

`assert_conformant(results)` raises `ConformanceFailure` naming every failed
check.

## Approval-required tools in a connector's tests

A tool whose effect is destructive, or that an owner must approve, runs only on an approval proof bound to
that exact call (tool, argument digest, caller and expiry), checked and spent once by the verifier the host
supplies. A connector's own tests use the SDK's test verifier, not a made-up string and not a bypass:

```python
async def test_the_merge_runs_once(approval_verifier):
    reference = approval_verifier.issue("demo_merge_pull_request", {"number": 7})
    result = await client.call_tool(
        "demo_merge_pull_request",
        {"number": 7},
        meta={"arbora/approval_ref": reference},
    )
```

The `approval_verifier` fixture comes with the SDK's pytest plugin and installs the test verifier for the
test. `issue` signs a proof for the call it is given, so changing the arguments, the tool or the caller makes
the same reference refuse `approval_unbound`, and a second use refuses `approval_spent`. The test verifier
exists only under pytest and no setting selects it; production hosts supply their own through
`set_approval_verifier`, and `approval_gated_tools(server)` lists the tools that need one.

A connector that serves its real entry point as a subprocess runs it as `python -m
scion_sdk.testing.approval_launch HEXKEY package.module:function [args]`, where `HEXKEY` is the key the
test gives `installed_approval_verifier(bytes.fromhex(key))`, so proofs the test issues verify in the child. `issue(..., approver=...)`
names the approving principal (default `test-approver`); an approver equal to the caller is refused
`approval_self_approved`, unless the test adds `sole_approver_in_person=True` or `standing_approval=True`.
A test for a tool that moves money passes the latter and expects `approval_standing_moves_money`.
A tool that declares `money` and is not destructive fails the check `startup` with `MONEY_WITHOUT_APPROVAL`.
