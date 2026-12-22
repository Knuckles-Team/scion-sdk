# Seam: the effect tables travel with the SDK rebuild

Provider: pipelines PIPE-RELEASE-R001.14
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R960.5

## Wire shape

An SDK release sends one `repository_dispatch` event of type `sdk-release` with `client_payload.sdk_version`, a released version string. `connector_sdk_rebuild_pipeline.yml` resolves that version (input, payload, then the package index), skips a connector whose image tag `<version>-sdk-scion-sdk-<sdk_version>` exists, and otherwise calls `container_pipeline.yml` with `sdk_version`, which reaches the image build as the build argument `SDK_VERSION`. The build regenerates `effect_table.yml` from the connector's API description and stamps `sdk_version` in the table with the same value. No commit is made in a connector. A connector without a table keeps none: an absent file is an empty table.

## Refusal codes

Raised by the SDK loader, never translated by the rebuild: `EFFECT_TABLE_SDK_MISMATCH` when the table's `sdk_version` differs from the installed SDK version. The other loader codes are those of `SCION-CONNECTOR-CONTROL-R960.2`. A refused table fails the image build and the previous image stays published.

## Authoritative types

The dispatch payload, the tag rule and the build argument are the provider's (`connector_sdk_rebuild_pipeline.yml` and `container_pipeline.yml`). The table schema is the SDK's (`SCION-CONNECTOR-CONTROL-R960.2`, new: `scion_sdk/mcp/effect_table.py`).

## Test vectors

The consumer vectors are the planned tests of `SCION-CONNECTOR-CONTROL-R960.5` in `tests/test_effect_migration.py`: a table stamped with another SDK version is refused with `EFFECT_TABLE_SDK_MISMATCH`, a connector without a table changes only where the verb rule moves an operation, and two rebuilds of one description give one digest.
