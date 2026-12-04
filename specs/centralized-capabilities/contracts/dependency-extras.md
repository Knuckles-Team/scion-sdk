# Contract — dependency-extras

Provider: pipelines PIPE-GATES-R109
Consumer: scion-sdk SCION-CENTRALIZED-CAPABILITIES-R059

## Wire shape

The SDK publishes its shared packages as the `[project.optional-dependencies]` and `[project].dependencies` tables of its `pyproject.toml`. The pipelines gate holds a copy of the package-to-extra table (`pipelines_hooks/core/sdk_extras.py`) and refuses a consumer `pyproject.toml` that declares a listed package directly.

## Refusal codes

`DEP_NOT_CENTRALIZED` (commit time, naming the extra to use), and `DEP_VERSION_DIVERGED`, `DEP_NOT_NEWEST` and `DEP_EXTRAS_STALE` (the scheduled audit).

## Authoritative types

The extras are defined here, by `SCION-CENTRALIZED-CAPABILITIES-R059.1`. The refusal codes, the staged blocking date and the exception path are defined by `PIPE-GATES-R109` in pipelines.

## Test vectors

`tests/test_dependency_extras.py` holds the checks of the extras table. The pipelines tests `tests/hooks/test_centralized_dependencies.py` hold the consumer `pyproject.toml` cases.
