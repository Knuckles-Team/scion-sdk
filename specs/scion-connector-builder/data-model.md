# SCION-CONNECTOR-BUILDER — Data model

Governing spec: [spec.md](spec.md).

## Capability brief (SCION-CONNECTOR-BUILDER-R049)

The engine provides this document inside an approved evolution proposal. The builder reads it and stores nothing. The shape is fixed by [capability-brief.md](contracts/capability-brief.md).

| Field | Type | Rule |
|---|---|---|
| `schema_version` | integer | `1` |
| `connector` | string | Present for `connector_extend` only; names the existing connector |
| `system` | string | The external system the gap concerns |
| `operations` | list of `name`, `effect`, `purpose` | At most 20 entries; `effect` is `read` or `write` |
| `record_classes` | list of strings | The record classes the operations return |
| `use_cases` | list of strings | The use cases that failed for lack of the operations |
| `gap_ids` | list of strings | The gap records the proposal answers |

A document is at most 32 KiB. The output of `brief --proposal` is a builder brief in the existing brief schema. A value the proposal does not state carries an open mark, and `new` refuses a brief that still holds one.

## Completion report (SCION-CONNECTOR-BUILDER-R011.17)

`complete` prints its report and stores nothing.

| Line prefix | Meaning |
|---|---|
| `added:` | A file the command wrote because the repository lacked it |
| `needs a human:` | A gap the command cannot fill |
| `suggest:` | A removal the command names and does not apply |

Lines are sorted in the order of this table. A run that finds nothing to add prints `complete: nothing to add`.
