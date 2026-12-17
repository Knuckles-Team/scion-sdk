# Refusal registry

Seam between the connector SDK and every repository that emits a refusal for the workspace and IDE work. Owner row: `SCION-CONNECTOR-CONTROL-R025.10`.

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R025.10
Consumer: arbora-ide IDE-PACKAGE-R002.4
Consumer: arbora ARBORA-OPS-R996.1
Consumer: workspace-connector CONN-WORKSPACE-CONNECTOR-HOST-R001
Consumer: workspace-connector CONN-WORKSPACE-CONNECTOR-PROCESSES-R001
Consumer: repository-manager RM-GOVERNANCE-R040.1
Consumer: understory UNDERSTORY-SURFACES-R020.1
Consumer: axil AXIL-CLIENT-R030.2
Consumer: overstory OVERSTORY-IDE-R001.3

## Wire shape

`scion_sdk/refusals/registry.json` is one document: `{"schema_version": 1, "rows": [<row ID prefix>...], "codes": [{"code", "owner", "emitters", "meaning", "class"}...]}`.

- `rows` holds these prefixes: `IDE-`, `CONN-WORKSPACE-CONNECTOR-`, `ARBORA-OPS-R996`, `SCION-CONNECTOR-CONTROL-R945`, `RM-GOVERNANCE-R040`, `UNDERSTORY-SURFACES-R020`, `AXIL-CLIENT-R030` and `OVERSTORY-IDE-`.
- `code` is upper-case words joined by underscores and is unique in the document.
- `owner` names one repository. Only the owner changes the entry. The owner of a code is the repository that defines it.
- `emitters` lists one or more repositories that raise the code. It may name a repository that is not the owner. It is never empty.
- `meaning` has 20 words or fewer and holds no secret.
- `class` is one of `not_found`, `denied`, `conflict`, `invalid`, `limit`, `state` or `unavailable`.

A registered refusal reaches the caller as an MCP error with the message `"<code>: <message>"` and the data `{"reason": <code>, "class": <class>}`. A code outside the registry keeps the data `{"reason": <code>}`. A platform error name that starts with `ERR_` is outside the registry. The code `PATH_ESCAPES_ROOT` is not a code: the registry entry is `PATH_ESCAPE`.

## Refusal codes

The registry holds one code of its own, `CONFIGURATION_MISSING`: a required setting is unset, and the refusal detail names the setting. It never carries the value. The command `python -m scion_sdk.refusals.conformance <specs dir>...` fails with one line per defect:

- a `Refuses:` code that no entry holds;
- a code with two entries or an entry with no owner;
- an entry with no emitter, or a `Refuses:` code in a repository that the entry does not list as an emitter;
- an entry with a class outside the set.

## Authoritative types

- `scion_sdk/refusals/registry.json` and `scion_sdk/refusals/__init__.py` (`lookup(code)`) (planned).
- `scion_sdk/refusals/conformance.py` (planned).

## Test vectors

The seed entries below are the vectors. The test fails when the registry lacks one, or holds it with another owner, emitter list or class. The registry may hold more entries.

| Code | Owner | Emitters | Class | Meaning |
|---|---|---|---|---|
| `CAPABILITY_ABSENT` | scion-sdk | arbora, workspace-connector | unavailable | The host or source does not offer this capability. |
| `CHANGESET_INVALID` | arbora | arbora, medulla | invalid | The changeset failed its shape or digest check. |
| `CHANNEL_BACKPRESSURE` | scion-sdk | arbora, arbora-ide, scion-sdk | limit | The channel queue is full. |
| `CHANNEL_KIND_UNKNOWN` | scion-sdk | arbora, arbora-ide, overstory, scion-sdk, workspace-connector | invalid | The connector did not declare the channel kind. |
| `CHANNEL_LIMIT` | arbora | arbora, arbora-ide, workspace-connector | limit | The principal or workspace holds the most channels allowed. |
| `CHANNEL_MESSAGE_TOO_LARGE` | scion-sdk | arbora, arbora-ide, scion-sdk, workspace-connector | limit | A message exceeds the channel's maximum size. |
| `CHANNEL_RESUME_EXPIRED` | scion-sdk | arbora, arbora-ide, scion-sdk, workspace-connector | unavailable | The resume window or replay ring no longer holds the sequence. |
| `CHANNEL_STATE_ILLEGAL` | scion-sdk | arbora, arbora-ide, overstory, scion-sdk | state | The channel state does not allow this event. |
| `CHECK_RESULT_INVALID` | workspace-connector | workspace-connector | invalid | A check result failed its shape check. |
| `CLIENT_UNAVAILABLE` | scion-sdk | arbora, axil, scion-sdk, workspace-connector | unavailable | The client or connector did not answer. |
| `CONFIGURATION_MISSING` | scion-sdk | arbora | unavailable | A required setting is unset, and the refusal detail names the setting. |
| `CONFIRMATION_REQUIRED` | arbora | arbora, overstory | denied | The operation needs a confirmed plan before it runs. |
| `CONTEXT_TOO_LARGE` | arbora | arbora, arbora-ide, overstory | limit | The context exceeds its size limit. |
| `CONTEXT_WITHHELD` | arbora | arbora, arbora-ide, overstory | denied | Policy withholds part of the context. |
| `DRAFT_NOT_FOUND` | arbora | arbora, arbora-ide, medulla | not_found | The draft changeset does not exist for this principal. |
| `DRAFT_STATE_ILLEGAL` | arbora | arbora, arbora-ide, medulla | state | The draft state does not allow this event. |
| `ENVIRONMENT_UNRESOLVED` | workspace-connector | arbora, arbora-ide, workspace-connector | invalid | The declared environment could not be resolved. |
| `FILE_CONFLICT` | arbora | arbora, arbora-ide, overstory, workspace-connector | conflict | The file changed since the caller's revision. |
| `FILE_NOT_FOUND` | arbora | arbora, arbora-ide, workspace-connector | not_found | The file does not exist. |
| `FILE_TOO_LARGE` | arbora | arbora, arbora-ide, workspace-connector | limit | The file exceeds the size limit. |
| `HOST_CONTRACT_UNSUPPORTED` | arbora-ide | arbora, arbora-ide, overstory | invalid | The host expects another major version of the host contract. |
| `HOST_ORIGIN_REFUSED` | arbora-ide | arbora-ide, understory | denied | The embed page loaded from an origin the host did not declare. |
| `HUNK_STALE` | arbora | arbora, arbora-ide, medulla, repository-manager | conflict | The hunk no longer applies to the current file. |
| `INVALID_ARGUMENT` | arbora | arbora, medulla, scion-sdk | invalid | A parameter is missing or malformed. |
| `LANE_QUOTA_EXCEEDED` | repository-manager | repository-manager | limit | The checkout lane quota is used up. |
| `NOT_FOUND` | arbora | arbora, medulla | not_found | A legacy file operation found no target. |
| `NO_CREDENTIAL` | understory | understory | denied | The device holds no credential for this call. |
| `OFFLINE_CONFLICT` | arbora-ide | arbora-ide, understory | conflict | An offline edit conflicts with the server revision. |
| `OP_NOT_ALLOWED` | arbora-ide | overstory | denied | The host allow list does not list the operation. |
| `PACK_DIGEST_MISMATCH` | arbora | arbora, medulla | invalid | The tool pack digest differs from the admitted digest. |
| `PACK_NOT_ADMITTED` | arbora | arbora, workspace-connector | denied | The tool pack is not admitted. |
| `PATH_ESCAPE` | arbora | arbora, arbora-ide, repository-manager, workspace-connector | denied | The path leaves the workspace root. |
| `PATH_NOT_REVIEWED` | repository-manager | arbora, repository-manager | conflict | The change touches a path that no accepted hunk covers. |
| `PATH_READ_DENIED` | arbora | arbora, medulla, workspace-connector | denied | Policy forbids reading this path. |
| `PATH_WRITE_DENIED` | arbora | arbora, arbora-ide, medulla, workspace-connector | denied | Policy forbids writing this path. |
| `PAYLOAD_TOO_LARGE` | arbora | arbora | limit | A legacy file operation received a body above its limit. |
| `PORT_LIMIT` | workspace-connector | arbora, workspace-connector | limit | The workspace holds the most forwarded ports allowed. |
| `PORT_NOT_FORWARDED` | workspace-connector | arbora, arbora-ide, workspace-connector | not_found | The port is not forwarded for this workspace. |
| `PREVIEW_ORIGIN_REFUSED` | arbora | arbora, arbora-ide | denied | The preview origin is not allowed. |
| `RECORD_INVALID` | arbora-ide | arbora, arbora-ide | invalid | A response failed its closed record schema. |
| `REVISION_NOT_ON_CHAIN` | arbora | arbora, medulla, workspace-connector | invalid | The revision is not on the recorded chain. |
| `SCOPE_REQUIRED` | arbora | arbora, overstory | denied | The call needs a scope the principal lacks. |
| `SEARCH_LIMIT` | workspace-connector | arbora, arbora-ide, workspace-connector | limit | The search exceeded its result or time limit. |
| `SECRET_REFERENCE_UNRESOLVED` | workspace-connector | arbora, workspace-connector | invalid | A secret reference did not resolve. |
| `SHELL_CAPABILITY_ABSENT` | arbora-ide | arbora-ide, understory | unavailable | The host shell did not declare this native capability. |
| `SOURCE_CONFLICT` | arbora | arbora, medulla, workspace-connector | conflict | The source revision no longer matches the caller's revision. |
| `SURFACE_ORIGIN_REFUSED` | understory | understory | denied | The web surface origin is not allowed. |
| `TASK_LIMIT` | workspace-connector | arbora, workspace-connector | limit | The workspace holds the most tasks allowed. |
| `TERMINAL_ELEVATION_REQUIRED` | arbora | arbora, arbora-ide, overstory | denied | The terminal needs an approved elevation first. |
| `TERMINAL_FRAME_INVALID` | workspace-connector | workspace-connector | invalid | A terminal frame failed its shape check. |
| `TERMINAL_LIMIT` | workspace-connector | arbora-ide, workspace-connector | limit | The workspace holds the most terminals allowed. |
| `TOOL_NOT_ADMITTED` | arbora | arbora-ide, workspace-connector | denied | The tool pack entry is not admitted for this workspace. |
| `UNAVAILABLE_OFFLINE` | arbora-ide | arbora-ide | unavailable | The feature needs a durable store or a network. |
| `UPSTREAM_LICENCE_REFUSED` | arbora-ide | arbora-ide | denied | A part's licence is not on the allowed list. |
| `UPSTREAM_NOTICE_MISSING` | arbora-ide | arbora-ide | invalid | A shipped part has no licence notice. |
| `UPSTREAM_TIER_VIOLATION` | arbora-ide | arbora-ide | invalid | A part sits in the wrong tier for how it is used. |
| `UPSTREAM_TYPE_LEAKED` | arbora-ide | arbora-ide | invalid | A part's type appears in an exported signature. |
| `UPSTREAM_UNREGISTERED` | arbora-ide | arbora-ide | invalid | A shipped part has no registry entry. |
| `VCS_GATES_FAILED` | repository-manager | arbora, repository-manager | conflict | The version control gates failed on the change. |
| `WATCH_OVERFLOW` | workspace-connector | arbora-ide, workspace-connector | limit | The change feed lost events and the caller must list again. |
| `WORKSPACE_ANONYMOUS_REFUSED` | arbora | arbora, arbora-ide, overstory | denied | An anonymous caller asked for a workspace operation. |
| `WORKSPACE_FORBIDDEN` | arbora | arbora, arbora-ide, overstory, repository-manager, workspace-connector | denied | The principal lacks the role or scope for this workspace. |
| `WORKSPACE_LOCATION_UNREACHABLE` | arbora | arbora, axil, overstory, repository-manager, workspace-connector | unavailable | The host of the workspace location did not answer. |
| `WORKSPACE_NOT_FOUND` | arbora | arbora, arbora-ide, medulla, overstory, repository-manager, workspace-connector | not_found | The workspace does not exist or belongs to another tenant. |
| `WORKSPACE_STATE_ILLEGAL` | arbora | arbora, medulla, repository-manager, workspace-connector | state | The workspace lifecycle does not allow this event now. |
| `WORKSPACE_TRUST_REQUIRED` | arbora | arbora, arbora-ide, overstory, workspace-connector | denied | The workspace is not yet trusted for this action. |
| `WRITE_CONFLICT` | arbora | medulla | conflict | A legacy file write met a newer revision. |
