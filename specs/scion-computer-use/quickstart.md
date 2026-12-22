# SCION-COMPUTER-USE — Quickstart

## Scenario for SCION-COMPUTER-USE-R001.1

1. Build a `SessionRequest` for an attended host with the scope `view`.
2. Let the scripted person grant consent. The session is `active`.
3. Send a click. It refuses `SESSION_SCOPE_EXCEEDED`.
4. Let the person move the mouse. The session is `human_control`.

```text
uv run pytest tests/test_computer_use_contract.py tests/test_computer_use_conformance.py -q
```

Both test files are planned; the owning change adds them.
