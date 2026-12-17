# Seam: pack link-key declaration

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R941
Consumer: medulla MEDULLA-CQ-XSRC-R005.7

## Wire shape

A connector pack declares its join keys in the pack manifest (`SCION-CONNECTOR-CONTROL-R941`): the source names which record fields are join keys. The engine's cross-source planner uses the declaration instead of guessing across undeclared keys (`MEDULLA-CQ-XSRC-R005.7`). The declaration ships with the pack and is checked by certification.

## Refusal codes

No new codes on this seam: the planner's own refusals (the codes `MEDULLA-CQ-XSRC-R005.7` carries) fire when a planned join crosses a key neither source declares.

## Authoritative types

The declared keys are the pack manifest's connector content; the planner's key vocabulary is the engine's.

## Test vectors

`tests/contract/test_pack_link_key_declaration.py::test_a_pack_declares_its_join_keys` proves the declaration; the engine proves the planned join in its cross-source suite.
