# Seam: skill-graph pack capture

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R938
Consumer: medulla MEDULLA-TYPED-PACKS-R700.8

## Wire shape

For each skill folder that declares `skill_type: graph`, the captured pack carries one `skill` entry (`skill://<graph>/SKILL.md`), one `skill_file` entry per supporting resource named `<graph>/<path>` with the `skill-file` URI scheme over the graph path and referencing the skill, and, when the package carries one, a `skillgraph/<graph>` `ontology` entry. The wire authority is the medulla seam contract `specs/typed-packs-and-catalog/contracts/skill-graph-pack.md`; this file names the same wire from the provider side.

## Refusal codes

A skill that does not declare `skill_type: graph` keeps the one-entry `SKILL.md` capture. A graph skill whose folder serves no `SKILL.md` resource fails the front-matter validation of the medulla import (`MEDULLA-TYPED-PACKS-R700.2`). A bundle the medulla validator refuses under the `MEDULLA-TYPED-PACKS-R700.4` codes never reaches the catalog as admitted.

## Authoritative types

`scion_sdk/artifacts/skills.py::SkillArtifactKind` and `scion_sdk/artifacts/pack.py::_entry_kind` in this repository; `PackEntryKind.SKILL_FILE` (generated mirror `medulla/generated/connector_pack.py`) and `validate_skill_file` (`crates/medulla-h-admin-schema/src/admin/connector_pack/import/skill_files.rs`) in the medulla repository.

## Test vectors

`tests/test_skill_graph_pack_capture.py::test_a_graph_pack_carries_skill_skill_file_and_ontology_entries` (planned) (L2) proves the provider capture: a connector with one graph folder yields the contract entry kinds, names and URIs. The served consumer vector is `tests/packs/test_skill_graph_pack_served.py` in the medulla repository.
