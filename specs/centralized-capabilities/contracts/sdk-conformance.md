# SDK conformance gate contract

Provider: pipelines PIPE-GATES-R013
Consumer: scion-sdk SCION-CENTRALIZED-CAPABILITIES-R058.4

## Wire shape

The pipelines gate `sdk-conformance` reads a consumer `pyproject.toml` and holds a table of the packages each SDK extra carries. A direct requirement on a table package is a finding that names the extra to use.

## Refusal codes

The finding text is `declares '<requirement>' directly; depend on scion-sdk[<extra>]`.

## Authoritative types

The extras and their pins are defined here by `SCION-CENTRALIZED-CAPABILITIES-R058.1`; the gate and its table are defined by `PIPE-GATES-R013` in pipelines.

## Test vectors

`tests/test_agents_extras.py::test_no_other_section_pins_the_stack` holds the SDK-side check; the pipelines tests `tests/hooks/test_sdk_conformance.py` hold the consumer cases.
