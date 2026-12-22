# Seam: the fleet rebuild for a new SDK version carries the verb effects

Provider: pipelines PIPE-RELEASE-R001.14
Provider: pipelines PIPE-RELEASE-R001.18
Provider: pipelines PIPE-RELEASE-R001.19
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R960.5
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R960.7

## Wire shape

An SDK release sends one `repository_dispatch` event of type `sdk-release` with `client_payload.sdk_version`, a released version string `MAJOR.MINOR.PATCH`. A daily run covers a lost event. The rebuild skips a connector whose image tag `<version>-sdk-scion-sdk-<sdk_version>` exists. Otherwise it builds the image with that SDK version and without a commit in the connector, and it writes no file into the package. The image build calls `scion_sdk.connector.build_server(<package>)` as its last step and without a network. A server that does not build ends the image build, so nothing is published.

## Refusal codes

- `EFFECT_VERB_UNRESOLVED`: the server of a connector with a declaration file has an unknown verb. The rebuild of that connector fails, its last published image stays in place, and the report names the connector and the code.
- The codes of `SCION-CONNECTOR-CONTROL-R960.2` stop the build in the same way.
- The rebuild also publishes nothing when the served check of `PIPE-RELEASE-R001.18` fails.

## Authoritative types

The event payload, the tag rule and the build argument are the provider's: [`connector_sdk_rebuild_pipeline.yml`](https://github.com/Knuckles-Team/pipelines/blob/main/.github/workflows/connector_sdk_rebuild_pipeline.yml). The declared exceptions are the SDK's (`SCION-CONNECTOR-CONTROL-R960.2`).

## Test vectors

The planned tests of `SCION-CONNECTOR-CONTROL-R960.5` in `tests/test_effect_migration.py`: a connector without exceptions builds with the new rule, one with a declaration file and an unknown verb does not build and is named, and one without the file builds with the mark.
