# Refusal registry

Seam between the connector SDK and every repository that emits a refusal for the workspace and IDE work. Owner row: `SCION-CONNECTOR-CONTROL-R025.10`.

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R025.10
Consumer: arbora-ide IDE-PACKAGE-R002.4
Consumer: arbora ARBORA-OPS-R996.1
Consumer: repository-manager RM-WORKSPACE-HOST-R001
Consumer: repository-manager RM-WORKSPACE-PROCESSES-R001
Consumer: repository-manager RM-GOVERNANCE-R040.1
Consumer: understory UNDERSTORY-SURFACES-R020.1
Consumer: axil AXIL-CLIENT-R030.2
Consumer: overstory OVERSTORY-IDE-R001.3

## Wire shape

`scion_sdk/refusals/registry.json` is one document: `{"schema_version": 1, "rows": [<row ID prefix>...], "codes": [{"code", "owner", "emitters", "meaning", "class"}...]}`.

- `rows` holds these prefixes: `IDE-`, `RM-WORKSPACE-`, `ARBORA-OPS-R996`, `SCION-CONNECTOR-CONTROL-R945`, `RM-GOVERNANCE-R040`, `UNDERSTORY-SURFACES-R020`, `AXIL-CLIENT-R030` and `OVERSTORY-IDE-`.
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

- `scion_sdk/refusals/registry.json` and `scion_sdk/refusals/__init__.py` (`lookup(code)`, `load_registry()`).
- `scion_sdk/refusals/conformance.py` (`check(specs_dirs)`, `main`). The repository of a row comes from its ID prefix (`ARBORA-` arbora, `AXIL-` axil, `IDE-` arbora-ide, `MEDULLA-` medulla, `OVERSTORY-` overstory, `RM-` repository-manager, `SCION-` scion-sdk, `UNDERSTORY-` understory and the others of the ecosystem boundaries table), never from a directory name. It reads every `*.md` under each specs dir and takes the codes after `Refuses:` up to the end of that sentence.

## Test vectors

The seed entries below are the vectors. The test fails when the registry lacks one, or holds it with another owner, emitter list or class. The registry may hold more entries.

| Code | Owner | Emitters | Class | Meaning |
|---|---|---|---|---|
| `BUFFER_STATE_ILLEGAL` | scion-sdk | arbora-ide | state | The editor buffer state does not allow this event. |
| `CAPABILITY_ABSENT` | scion-sdk | arbora, arbora-ide, overstory, repository-manager | unavailable | The host or source does not offer this capability. |
| `CHANGESET_INVALID` | arbora | arbora, medulla | invalid | The changeset failed its shape or digest check. |
| `CHANNEL_BACKPRESSURE` | scion-sdk | arbora, arbora-ide, scion-sdk | limit | The channel queue is full. |
| `CHANNEL_KIND_UNKNOWN` | scion-sdk | arbora, arbora-ide, overstory, repository-manager, scion-sdk | invalid | The connector did not declare the channel kind. |
| `CHANNEL_LIMIT` | arbora | arbora, arbora-ide, repository-manager | limit | The principal or workspace holds the most channels allowed. |
| `CHANNEL_MESSAGE_TOO_LARGE` | scion-sdk | arbora, arbora-ide, repository-manager, scion-sdk | limit | A message exceeds the channel's maximum size. |
| `CHANNEL_OPEN_PARAMS_INVALID` | scion-sdk | arbora, arbora-ide, repository-manager, scion-sdk | invalid | The channel open parameters failed the declared schema. |
| `CHANNEL_RESUME_EXPIRED` | scion-sdk | arbora, arbora-ide, repository-manager, scion-sdk | unavailable | The resume window or replay ring no longer holds the sequence. |
| `CHANNEL_STATE_ILLEGAL` | scion-sdk | arbora, arbora-ide, overstory, scion-sdk | state | The channel state does not allow this event. |
| `CHECK_RESULT_INVALID` | repository-manager | repository-manager | invalid | A check result failed its shape check. |
| `CLIENT_UNAVAILABLE` | scion-sdk | arbora, axil, repository-manager, scion-sdk | unavailable | The client or connector did not answer. |
| `CONFIGURATION_MISSING` | scion-sdk | arbora | unavailable | A required setting is unset, and the refusal detail names the setting. |
| `CONFIRMATION_REQUIRED` | arbora | arbora, overstory | denied | The operation needs a confirmed plan before it runs. |
| `CONFIRM_STATE_ILLEGAL` | scion-sdk | arbora-ide | state | The confirmation state does not allow this event. |
| `CONTEXT_STATE_ILLEGAL` | scion-sdk | arbora-ide | state | The context state does not allow this event. |
| `CONTEXT_TOO_LARGE` | arbora | arbora, arbora-ide, overstory | limit | The context exceeds its size limit. |
| `CONTEXT_WITHHELD` | arbora | arbora, arbora-ide, overstory | denied | Policy withholds part of the context. |
| `DIRECTORY_STATE_ILLEGAL` | scion-sdk | arbora-ide | state | The directory listing state does not allow this event. |
| `DRAFT_NOT_FOUND` | arbora | arbora, arbora-ide, medulla | not_found | The draft changeset does not exist for this principal. |
| `DRAFT_STATE_ILLEGAL` | arbora | arbora, arbora-ide, medulla | state | The draft state does not allow this event. |
| `ENVIRONMENT_UNRESOLVED` | repository-manager | arbora, arbora-ide, repository-manager | invalid | The declared environment could not be resolved. |
| `FILE_CONFLICT` | arbora | arbora, arbora-ide, overstory, repository-manager | conflict | The file changed since the caller's revision. |
| `FILE_NOT_FOUND` | arbora | arbora, arbora-ide, repository-manager | not_found | The file does not exist. |
| `FILE_TOO_LARGE` | arbora | arbora, arbora-ide, repository-manager | limit | The file exceeds the size limit. |
| `GIT_WRITE_STATE_ILLEGAL` | scion-sdk | repository-manager | state | The git write state does not allow this event. |
| `HOST_CONTRACT_UNSUPPORTED` | arbora-ide | arbora, arbora-ide, overstory | invalid | The host expects another major version of the host contract. |
| `HOST_ORIGIN_REFUSED` | arbora-ide | arbora-ide, understory | denied | The embed page loaded from an origin the host did not declare. |
| `HUNK_STALE` | arbora | arbora, arbora-ide, medulla, repository-manager | conflict | The hunk no longer applies to the current file. |
| `HUNK_STATE_ILLEGAL` | scion-sdk | arbora-ide | state | The hunk review state does not allow this event. |
| `INVALID_ARGUMENT` | arbora | arbora, medulla, scion-sdk | invalid | A parameter is missing or malformed. |
| `LANE_QUOTA_EXCEEDED` | repository-manager | repository-manager | limit | The checkout lane quota is used up. |
| `MOUNT_STATE_ILLEGAL` | scion-sdk | arbora-ide | state | The mount state does not allow this event. |
| `NOT_FOUND` | arbora | arbora, medulla | not_found | A legacy file operation found no target. |
| `NO_CREDENTIAL` | understory | understory | denied | The device holds no credential for this call. |
| `OFFLINE_CONFLICT` | arbora-ide | arbora-ide, understory | conflict | An offline edit conflicts with the server revision. |
| `OFFLINE_STATE_ILLEGAL` | scion-sdk | arbora-ide | state | The offline queue state does not allow this event. |
| `OP_NOT_ALLOWED` | arbora-ide | overstory | denied | The host allow list does not list the operation. |
| `PACK_DIGEST_MISMATCH` | arbora | arbora, medulla | invalid | The tool pack digest differs from the admitted digest. |
| `PACK_NOT_ADMITTED` | arbora | arbora, repository-manager | denied | The tool pack is not admitted. |
| `PAGE_STATE_ILLEGAL` | scion-sdk | overstory | state | The page state does not allow this event. |
| `PATH_ESCAPE` | arbora | arbora, arbora-ide, repository-manager | denied | The path leaves the workspace root. |
| `PATH_NOT_REVIEWED` | repository-manager | arbora, repository-manager | conflict | The change touches a path that no accepted hunk covers. |
| `PATH_READ_DENIED` | arbora | arbora, medulla, repository-manager | denied | Policy forbids reading this path. |
| `PATH_WRITE_DENIED` | arbora | arbora, arbora-ide, medulla, repository-manager | denied | Policy forbids writing this path. |
| `PAYLOAD_TOO_LARGE` | arbora | arbora | limit | A legacy file operation received a body above its limit. |
| `PORT_LIMIT` | repository-manager | arbora, repository-manager | limit | The workspace holds the most forwarded ports allowed. |
| `PORT_NOT_FORWARDED` | repository-manager | arbora, arbora-ide, repository-manager | not_found | The port is not forwarded for this workspace. |
| `PREVIEW_ORIGIN_REFUSED` | arbora | arbora, arbora-ide | denied | The preview origin is not allowed. |
| `RECORD_INVALID` | arbora-ide | arbora, arbora-ide | invalid | A response failed its closed record schema. |
| `RELAY_STATE_ILLEGAL` | scion-sdk | repository-manager | state | The relay process state does not allow this event. |
| `REVISION_NOT_ON_CHAIN` | arbora | arbora, medulla, repository-manager | invalid | The revision is not on the recorded chain. |
| `SCOPE_REQUIRED` | arbora | arbora, overstory | denied | The call needs a scope the principal lacks. |
| `SEARCH_LIMIT` | repository-manager | arbora, arbora-ide, repository-manager | limit | The search exceeded its result or time limit. |
| `SECRET_REFERENCE_UNRESOLVED` | repository-manager | arbora, repository-manager | invalid | A secret reference did not resolve. |
| `SHELL_CAPABILITY_ABSENT` | arbora-ide | arbora-ide, understory | unavailable | The host shell did not declare this native capability. |
| `SOURCE_CONFLICT` | arbora | arbora, medulla, repository-manager | conflict | The source revision no longer matches the caller's revision. |
| `SURFACE_ORIGIN_REFUSED` | understory | understory | denied | The web surface origin is not allowed. |
| `TASK_LIMIT` | repository-manager | arbora, repository-manager | limit | The workspace holds the most tasks allowed. |
| `TASK_STATE_ILLEGAL` | scion-sdk | repository-manager | state | The task state does not allow this event. |
| `TERMINAL_ELEVATION_REQUIRED` | arbora | arbora, arbora-ide, overstory | denied | The terminal needs an approved elevation first. |
| `TERMINAL_FRAME_INVALID` | repository-manager | repository-manager | invalid | A terminal frame failed its shape check. |
| `TERMINAL_LIMIT` | repository-manager | arbora-ide, repository-manager | limit | The workspace holds the most terminals allowed. |
| `TERMINAL_PANEL_STATE_ILLEGAL` | scion-sdk | arbora-ide | state | The terminal panel session state does not allow this event. |
| `TERMINAL_STATE_ILLEGAL` | scion-sdk | repository-manager | state | The host terminal state does not allow this event. |
| `TOOL_NOT_ADMITTED` | arbora | arbora-ide, repository-manager | denied | The tool pack entry is not admitted for this workspace. |
| `TRUST_FLOW_STATE_ILLEGAL` | scion-sdk | overstory | state | The trust flow state does not allow this event. |
| `UNAVAILABLE_OFFLINE` | arbora-ide | arbora-ide | unavailable | The feature needs a durable store or a network. |
| `UPSTREAM_LICENCE_REFUSED` | arbora-ide | arbora-ide | denied | A part's licence is not on the allowed list. |
| `UPSTREAM_NOTICE_MISSING` | arbora-ide | arbora-ide | invalid | A shipped part has no licence notice. |
| `UPSTREAM_TIER_VIOLATION` | arbora-ide | arbora-ide | invalid | A part sits in the wrong tier for how it is used. |
| `UPSTREAM_TYPE_LEAKED` | arbora-ide | arbora-ide | invalid | A part's type appears in an exported signature. |
| `UPSTREAM_UNREGISTERED` | arbora-ide | arbora-ide | invalid | A shipped part has no registry entry. |
| `VCS_GATES_FAILED` | repository-manager | arbora, repository-manager | conflict | The version control gates failed on the change. |
| `WATCH_OVERFLOW` | repository-manager | arbora-ide, repository-manager | limit | The change feed lost events and the caller must list again. |
| `WORKSPACE_ANONYMOUS_REFUSED` | arbora | arbora, arbora-ide, overstory | denied | An anonymous caller asked for a workspace operation. |
| `WORKSPACE_FORBIDDEN` | arbora | arbora, arbora-ide, overstory, repository-manager | denied | The principal lacks the role or scope for this workspace. |
| `WORKSPACE_LOCATION_UNREACHABLE` | arbora | arbora, axil, overstory, repository-manager | unavailable | The host of the workspace location did not answer. |
| `WORKSPACE_NOT_FOUND` | arbora | arbora, arbora-ide, medulla, overstory, repository-manager | not_found | The workspace does not exist or belongs to another tenant. |
| `WORKSPACE_STATE_ILLEGAL` | scion-sdk | arbora, medulla, repository-manager | state | The workspace lifecycle does not allow this event now. |
| `WORKSPACE_TRUST_REQUIRED` | arbora | arbora, arbora-ide, overstory, repository-manager | denied | The workspace is not yet trusted for this action. |
| `WORKSPACE_TRUST_STATE_ILLEGAL` | scion-sdk | repository-manager | state | The workspace trust state does not allow this event. |
| `WRITE_CONFLICT` | arbora | medulla | conflict | A legacy file write met a newer revision. |
