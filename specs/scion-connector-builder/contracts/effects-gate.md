# Contract — effects-gate

Provider: pipelines PIPE-GATES-R133.1
Consumer: scion-sdk SCION-CONNECTOR-BUILDER-R015.6

## Wire shape

The gate builds the generated connector offline and reads each served tool. It accepts a write when the client method in `<pkg>/api/` carries `destructive_operation` and the tool is served with `destructiveHint` true. It accepts a read over a write verb when `declared_effects(<pkg>)` names the served tool `read`.

## Refusal codes

`WRITE_UNDECLARED`, `WRITE_NOT_SERVED_DESTRUCTIVE`, `POST_READ_UNDECLARED`, `NO_EFFECT_ANNOTATIONS` and `EFFECT_DECLARATION_INVALID`. The gate prints one line per violation and exits 1.

## Authoritative types

`pipelines_hooks/connector/effects.py` of the pipelines repository.

## Test vectors

`tests/connector_builder/test_connector_builder_api_surface.py::test_a_generated_connector_passes_the_effects_gate` (planned) runs the gate on a generated tree.
