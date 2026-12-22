# Seam: preparation step of the fleet propagation

Provider: repository-manager RM-RELEASE-R009
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R961.8
Provider: repository-manager RM-RELEASE-R015
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R961.8

## Wire shape

The propagation configuration declares `prepare` as an argv. The propagation runs it in the worktree of each dependent whose source changes, before the relock. For a connector the argv is `scion-connector agents --migrate .`. Exit 0 with or without changed files continues the row. The changed files join the version-bump commit.

## Refusal codes

Exit 2 with `refused: <CODE>: <detail>` or exit 1 with findings fails that dependent and no other.

## Authoritative types

The configuration schema belongs to repository-manager. The command belongs to `SCION-CONNECTOR-BUILDER-R048.8`.

## Test vectors

`tests/test_agent_coverage_migration.py::test_the_command_brings_an_older_connector_forward_and_repeats_with_no_change` holds the consumer vector.
