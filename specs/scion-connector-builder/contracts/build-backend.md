# Seam: build backend and connector release

Provider: scion-sdk SCION-CONNECTOR-BUILDER-R061.1
Provider: pipelines PIPE-RELEASE-R019.1
Provider: pipelines PIPE-RELEASE-R034.6
Consumer: scion-sdk SCION-CONNECTOR-BUILDER-R061.2
Consumer: pipelines PIPE-RELEASE-R019.4

## Wire shape

A connector declares `[build-system]` with `requires = ["cambium-build>=1,<2"]` and `build-backend = "cambium_build"`. The release writes the version and the `Source`, `Commit` and `Tag` URLs into the static `[project]` table before the build. The backend copies them into the metadata and changes none. The wheel readiness check reads the finished wheel and allows the package of the connector entry point as the only top-level package.

## Refusal codes

- `BUILD_CONNECTOR_UNDECLARED`, `BUILD_PACKAGE_MISSING`, `BUILD_PRIVATE_FILE`, `BUILD_FILE_UNSUPPORTED`: the file list cannot be made.
- `BUILD_PROJECT_INVALID`, `BUILD_DYNAMIC_FIELD`, `BUILD_FOREIGN_TABLE`: the project table is not static or not valid.
- `WHEEL_STRAY_TOP_LEVEL`, `WHEEL_PACKAGE_MISSING`, `WHEEL_CONNECTOR_UNDECLARED`: the independent check of pipelines refuses the wheel.

A build refusal exits with status 1, prints the code and the key or file, and writes no archive.

## Authoritative types

`packages/cambium-build/src/cambium_build/__init__.py` (new) holds the hooks. [`pipelines_hooks/release/readiness.py`](https://github.com/Knuckles-Team/pipelines/blob/main/pipelines_hooks/release/readiness.py) holds the independent check.

## Test vectors

`packages/cambium-build/tests/test_backend.py` (new) builds the fixture trees and reads the wheels.
