# Contract — use-case-drafts

Provider: scion-sdk SCION-CONNECTOR-BUILDER-R048.5
Consumer: root-site ORG-CATALOGUE-R021
Provider: root-site ORG-CATALOGUE-R001
Consumer: scion-sdk SCION-CONNECTOR-BUILDER-R048.5
Provider: scion-sdk SCION-CONNECTOR-BUILDER-R048.6
Consumer: root-site ORG-CATALOGUE-R022

## Wire shape

`<package>/prompts/derived/_use_cases.json` in the released wheel is canonical JSON. No repository holds it. It has these keys:

- `schema`: the text `use-case-drafts/1`.
- `generated`: always true.
- `connector`: the fleet name.
- `coverage_sha256`: the digest of the coverage table the drafts were made from.
- `use_cases`: a list of cases sorted by `id`.

A case holds `id`, `title`, `question`, `summary`, `group`, `tools`, `agents`, `steps` and `approvals` with the meaning they have in the catalogue data. A step holds `id`, `kind` (`read`, `reason` or `act`), `label`, `short`, `after`, `connector`, `tool` and `agent`. An approval holds `step`, `label`, `who` and `rules`; a rule holds `repo`, `path`, `quote` and `plain`. A draft holds no `answer`, no `availability` and no `asks`: the catalogue computes or adds them.

## Refusal codes

The producer refuses `USE_CASE_GROUP_EMPTY`. The consumer refuses a draft with its own verifier codes, for example `TOOL_UNKNOWN`, `AGENT_LACKS_TOOL` or `APPROVAL_QUOTE`.

## Authoritative types

The case keys are owned by the catalogue verifier (`use-cases/tools/verify.py` of the organization site). The wrapper keys are owned by `scion_sdk/connector_builder/use_cases.py` (new).

## Test vectors

`tests/connector_builder/test_use_case_drafts.py::test_every_group_and_every_gated_tool_is_in_a_draft` holds the producer vector.
