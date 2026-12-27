# Connector servers

## Building a server

`scion_sdk.mcp.server.create_mcp_server(name, *, version, ...)` parses
the standard command line, refuses unsafe exposure, configures authentication,
and returns `(args, mcp, middlewares)`. The caller adds the middlewares.

| Argument | Purpose |
|---|---|
| `version` | reported to clients; required |
| `content` | a `ConnectorContent` to serve as MCP primitives |
| `server_registry` | a `ServerRegistry` whose lease the server renews while it runs |
| `credential_resolver` | resolves secret references in authentication flags |

Every server gets a `GET /health` route, per-caller rate limiting, and error
handling that never returns tracebacks.

## Declared connectors

A connector package declares a `Connector` value and calls
`scion_sdk.run()`; the SDK builds the server above from it. Anything
the server does beyond the plain bootstrap is a typed `Connector` field, applied
through fastmcp's own API:

| Field | Applied as |
|---|---|
| `tool_registry` | `(tag, toggle_setting, registrar)` entries, used instead of `tools` |
| `action_tools`, `action_prefixes` | registrars whose action-routed tools are served one typed tool per action, named `<prefix>_<action>` |
| `inline_tools` | functions or fastmcp `Tool` values, added with `FastMCP.add_tool` |
| `routes` | `Route(path, handler, methods, name)`, added with `FastMCP.custom_route`; never `/health` or `/ready` |
| `readiness` | an async probe returning `Readiness(ready, detail)`, served at `GET /ready` (200 or 503) |
| `extra_registrations` | callables that receive a `RegistrationContext(server, name, version, settings, client_factory, auth)` |
| `content_root` | a package-relative directory holding `skills/`, `prompts/`, `ontology/` and `connectors/` |

A container that reads a reference-only configuration directory declares it in
`pyproject.toml`. The shared container renderer adds a read-only bind mount. The
conformance plugin checks the table against `CONFIG_MOUNTS_SCHEMA` from
`scion_sdk.config_mounts`:

```toml
[[tool.pipelines.container.config_mounts]]
source = "${CONNECTOR_CONFIG_DIR:?set-CONNECTOR_CONFIG_DIR}"
target = "/etc/connector"
```

## Change subscriptions

Every server built by `create_mcp_server` serves `subscriptions/listen`, so
clients such as the connector-sync runner learn about changes without polling.
`scion_sdk.mcp.change_events` publishes them:

| Function | Publishes |
|---|---|
| `announce_content_changed(mcp)` | the tool, prompt and resource lists changed |
| `announce_resource_updated(mcp, uri)` | the resource at `uri` was updated |
| `serve_change_subscriptions(mcp, bus=None)` | serves listen streams on a server not built by the factory; returns the bus |
| `change_bus(mcp)` | the server's bus, for a shared cross-replica implementation |

A connector that publishes `announce_resource_updated` for a data resource lets
the runner sync that resource's presets as soon as it changes.

## Network exposure

A `streamable-http` or `sse` listener outside loopback is refused unless it has
all three of: an authentication mode other than `none`, a TLS boundary (a
certificate and key, or `--tls-terminated` with `--trusted-proxy-cidrs`), and an
exact `--allowed-hosts` list.

Every server of `create_mcp_server` and `build_server` listens only with this
boundary, also when the connector calls `mcp.run(...)` itself. Another FastMCP server
gets it from `build_network_serving_config(args).fastmcp_run_kwargs()`.

An entry of `--allowed-hosts` without a port names that host at every port; an entry
with a port names only that port. There is no wildcard. A request with another Host is
answered with 400. `/health` answers every Host and every peer, because a probe comes by
address; it tells only that the server is alive. Every other path has the checks, `/ready` too: a
probe of `/ready` has to send a listed Host. The MCP endpoint cannot be at `/health`.

The typed configuration enforces exact Host and browser/WebSocket Origin
allowlists, a bounded request body with a read timeout, and the immediate-peer
CIDR for TLS-stop ingress. Its Uvicorn policy disables forwarded-header
trust and bounds concurrency, listen backlog, keepalive, graceful shutdown, and
the incomplete HTTP-event buffer. Direct TLS certificate and key paths are
validated before the listener starts.

| Bound | Default | Setting / flag |
|---|---:|---|
| request body | 4 MiB | `MCP_MAX_REQUEST_BYTES` / `--max-request-bytes` |
| body read timeout | 30 s | `MCP_REQUEST_BODY_TIMEOUT_SECONDS` / `--request-body-timeout-seconds` |
| concurrent connections | 128 | `MCP_MAX_CONNECTIONS` / `--max-connections` |
| listen backlog | 256 | `MCP_LISTEN_BACKLOG` / `--listen-backlog` |
| keepalive timeout | 5 s | `MCP_KEEPALIVE_TIMEOUT_SECONDS` / `--keepalive-timeout-seconds` |
| graceful shutdown | 15 s | `MCP_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS` / `--graceful-shutdown-timeout-seconds` |

Invalid values refuse startup; they never fall back to an unbounded listener.

### The key of the host

A host that starts a connector on a local port can demand that nobody else on the
machine calls it. It makes a key for each start and hands it over in the environment
variable `MCP_LISTENER_KEY` (32 to 256 characters of `A-Z`, `a-z`, `0-9`, `_` and `-`).
Each request then needs the key in the header `X-Scion-Listener-Key`; without it, or
with another one, the answer is 401 `LISTENER_KEY_REFUSED`. A value in another form
refuses the start with `LISTENER_KEY_INVALID`. There is no command line option.

- The header ends at the check: no tool sees it, and no proxy sends it to an upstream.
- `http_app()` refuses when the host gave a key, because only `run()` asks for it. A
  connector that is mounted in another FastMCP server is served by that server: neither
  the key nor the settings above apply there, so that server needs its own boundary.
- `/health` needs no key. It tells only `status` and, for recorded answers,
  `fixture_mode`. Every other path needs it, `/ready` too.
- The connector reads the key once and removes it from its environment, so its tools
  and the processes that it starts do not get it. It is never logged.
- It changes no identity: `Authorization`, scopes, confirmation and approval work as
  without it. Host and Origin are checked first.
- Without the variable nothing changes. `stdio` has no listener and needs no
  key; it only removes the variable.
- It stops other users and closed sandboxes on the machine. It does not stop a process
  of the same user, which can read the environment or the memory of the connector.

The names are public in `scion_sdk.mcp.listener_key`.

### The voucher of the host for an approved call

A destructive tool runs only with an approval. A connector redeems it at the issuer that
`CONNECTOR_APPROVAL_URL` names. A host that starts the connector itself can vouch for the
approval instead, on `stdio` too and without an identity provider. Both share a secret in
`CONNECTOR_APPROVAL_VOUCHER_KEY`: the form of the listener key, but another value. The
connector takes it out of its environment at the start.

The host signs one voucher for each approved call and sends it in `_meta` of the
`tools/call`:

```python
from scion_sdk.mcp.approval_voucher import VOUCHER_META_KEY, issue_voucher

meta = {VOUCHER_META_KEY: issue_voucher(key, connector="demo-mcp", tool=tool, ...)}
```

- `arguments` are the arguments of the call exactly as they are sent. A default that the
  tool adds is not part of them.
- `connector` is the name of the connector, or `CONNECTOR_APPROVAL_CONNECTOR` when the
  host knows it under another one.
- `verdict` holds the facts that an issuer answers, and the same rules apply to them.
  For the person at the machine, `own_approval` and `sole_approver_in_person` are true.
  When nobody looked at the call, see [below](#a-standing-approval).
- A voucher counts once. It has to arrive within its lifetime, at most 60 seconds; the
  call itself may take longer. Sign it when the connector is connected: one from before
  the start of the process is refused, because a restart forgets which ones were used.
- A refusal has a code for its reason (`approval_voucher_...`) and `stage:
  before_effect`: the call has not begun, and the host may send it with a new voucher.
- A present voucher decides alone. When it is refused, no issuer is asked. Without a
  voucher nothing changes.
- The voucher answers the question of the SDK whether the call may run. No argument of the
  call does: a tool has no `confirm`. The answer of a client to a question is no approval
  either. In an approved call a tool can still ask about something it found. The answer continues the accepted call once, also after the lifetime of the
  voucher.
- A tool that states no effect needs an approval like a destructive one. A server with a
  tool that takes its approval as an argument does not start.
- A tool gets the voucher neither as an argument nor in its request `_meta`. No upstream
  gets it, and it is never logged. The raw body of the HTTP request and private fields of
  the server library still hold it; it is used up before the tool runs.

Who has the key can approve every call of this connector. The tenant and the actor are
signed, but not compared with the caller: whoever holds an unused voucher can spend it
within its time, on that one call and without any further right. Each copy of a
connector behind one address remembers only its own vouchers, so somebody who copies a
voucher could use it once with each copy while it lives. A connector on another host
needs a correct clock; 5 seconds of difference are allowed.

### A standing approval

A host may let a person approve calls beforehand, for a time. Nobody looks at the single
call then. An issuer or a voucher must say so with `standing_approval: true` in its
verdict, and never with `sole_approver_in_person`. The `person` who gave the approval is
named as always.

- Both facts together are refused `approval_contradictory`. An issuer that does not send
  the new one says no, and an own approval is then refused `approval_self_approved`.
- A tool that moves money or places orders takes no standing approval, whatever the issuer
  says: `approval_standing_moves_money`. The connector states that with `money` in the
  table `CONSEQUENCES` of its `connector_contracts` module. The refusal also holds when
  another tool calls it. **A tool without an entry in that table is not recognised here.**
  Then only the rule of the host protects it, so state the consequences of every tool that
  pays, transfers or orders. When the class of a tool depends on the call
  (`effect_by_call`), `money` counts there too, and so does a class that is unknown.
- GraphQL sends a query and a mutation by the same HTTP method, so the document decides. A
  tool that takes a document carries `@graphql_effect(document="query")`, is declared
  destructive and declares its consequences. A document of queries then runs as a read, and
  every other one asks. Send it with the `GraphQLClient` of the SDK: it refuses an operation
  that the call was not judged by (`graphql_not_judged`), and a mutation in a call that only
  reads (`graphql_not_a_read`). A fixed query in the code of the connector needs no reason:
  `scion-connector verbs --write` reads it and states `QUERY /graphql`.
- A tool that declares `money` must also be declared destructive. Otherwise nobody would be
  asked, so the server refuses to start with `MONEY_WITHOUT_APPROVAL` and the name of the
  tool. A tool of another server, or one that is registered later, is left out of the list
  and refused at the call; the other tools stay as they are. The log names it once, and
  `connector://status` names it in `tools_not_served`. An unknown word in
  `scion/consequences` counts as `money` here.
- `CONNECTOR_APPROVAL_ACCEPT_STANDING=false` refuses every standing approval of the
  connector with `approval_standing_not_accepted`. Any value that is no plain yes does so.
  Empty means unset, as for every setting, and unset accepts them.
- **The issuer decides who may approve like that.** The connector does not check that the
  tenant has one person only, nor which clients may use such an approval: it accepts one
  for the call of a service or of a delegate too.
- An issuer consumes an approval before it answers, so a refused one is used up.
- The receipt of the call, in the answer and in the log, says under `approval_basis` what
  the approval rests on: `another_person`, `sole_approver_in_person` or
  `standing_approval`.

## Authentication

| `--auth-type` | Needs |
|---|---|
| `static` | `--static-tokens-ref` naming a JSON token map |
| `jwt` | `--token-issuer`, `--token-audience`, and a JWKS URI, public key, or `--token-secret-ref` for HMAC; comma lists configure multiple realms |
| `oauth-proxy` | upstream endpoints, client id, `--oauth-upstream-client-secret-ref`, base URL and JWT settings |
| `oidc-proxy` | `--oidc-config-url`, client id, `--oidc-client-secret-ref`, base URL and token audience |
| `remote-oauth` | authorization servers, base URL and JWT settings |

An unknown mode is an error, never an unauthenticated server. With
`--public-base-url`, JWT servers publish RFC 9728 protected-resource metadata.

## Tool surface

`register_tool_surface(mcp, service=..., client_cls=Api, get_client=...)`
registers one MCP tool per API operation: one per public method of the client
class, named `<prefix>_<operation>`. A fleet gateway scales the catalog through
lazy `find` and load. The SDK tags every tool `gated`, and the gateway reveals it on demand.

| Tool property | Source |
|---|---|
| Name | `<prefix>_<method>`; `prefix` is `tool_prefix` or the service name without `-mcp`/`-agent`/`-api`/`-server` |
| Input schema | the OpenAPI operation manifest (`manifest=`), else the method signature and type hints |
| Description | the manifest summary, else the docstring |
| Annotations | the HTTP method the connector states, never the name or the source: GET, HEAD, OPTIONS, PROPFIND and REPORT are reads; DELETE is destructive; POST, PUT and PATCH ask until `EFFECTS` says `write` and `PLAIN_WRITES` says why nothing is lost. When a word or an argument speaks against it, the entry names what the person has weighed: `{"why": "...", "considered": ["status"]}`. A write also states `CONSEQUENCES`, an empty list when none applies; the release check asks for it. An operation that deletes, sends, pays, gives access or carries another method always asks. State it in the manifest (`http`), as `__http_method__`, or as a `GET /path` line in the docstring. A tool that states none, or whose caller can choose the method, asks and carries `effect_unresolved`. `scion-connector check` refuses two statements that differ. A POST that only reads needs `read_operation` with its source |

### Fields that only look like a secret

The server masks every field with the name of a secret. When a system calls an identifier
its token, state the tool, the field and the reason in `connector_contracts`. The mask and the check
of answers read this table:

```python
PLAIN_FIELDS = {"get_file": {"file_token": "the identifier of a file; it opens nothing"}}
```

Only the token of a record can be stated, such as a file, an item or an order. A bare `token`,
the token of a user or a job, a password, a key, credentials and a webhook cannot, and a value in the
form of a known secret is masked all the same. `scion-connector check` prints each entry.

When the tools are generated from a published API description, state no fields. The
description gives an identifier and a credential different types, so state the types:

```python
PLAIN_TYPES = {"FileToken": "the primary key of a file; it opens nothing"}
```

The server finds the fields. A field is readable only where the answer schema of the tool
refers to a stated type; an unknown field, a text without a type and every other type stay
masked. A type whose name or description speaks of a credential, a session, a key or another
thing that a value opens (`ApiToken`, `DeployToken`, `MfaToken`) does not count, and a field such
as `password`, `api_key` or `access_token` stays masked whatever its type. The field also stays
masked under `if` and `then`, beside `patternProperties`, and in a union where another form does
not name it; write `"additionalProperties": false` in a form that never holds it. Give each tool
a name of its own: two tools with one name show nothing, and the release stops. The check prints each place, and it fails for a type that no answer refers to, such
as one that the service has renamed. Use `PLAIN_FIELDS` only for an identifier that the
description leaves without a type, with the full path to it:

```python
PLAIN_FIELDS = {"get_job": {"jobs[].result.file_token": "the file that the job made"}}
```

Whenever the answer schema of a tool names its fields, an entry is such a path. The check
names a path that the answer does not have or that has a type, and counts the entries.

The release of a connector stops when a tool that runs without a question shows a secret.
Let the tool ask, or return named fields.

### Move to a new SDK

`scion-connector move [repo]` makes every change that needs no decision and names the rest.
Run it with the new SDK installed, look at the diff and settle each line of the report:

| Part of the report | What to do |
|---|---|
| changed | nothing; a second run changes nothing |
| asks, not proven to read | leave it, or read the code and state the read as below |
| asks, effect not stated | read the code at the place the line names, and state `read`, `write` with its reason, or `destructive` |
| declared as a read, not proven | look once whether the statement still holds |
| to decide | a failed check, a record type without a schema mapping, or a test of the old behaviour |

It never declares a read. It raises the range of the SDK in `pyproject.toml` and
`requirements.txt` and leaves the version of the connector alone. Then, in this order:

1. Resolve the project in an empty environment (`uv lock`, then `uv sync --locked`). A
   move is not done before this works: an override or an old dependency shows only here.
2. Run the tests as the [conformance kit](conformance-kit.md) describes, without the
   variables and the home of your session.
3. When a test says that the pack does not declare an ingested field, keep the output
   and run `scion-connector move --tested <file>`: it declares each field that was sent.

### Which tools read

`scion-connector verbs --write` follows each client method to its last request and states
the method in the docstring. One rule decides:

| What the operation does | Answer |
|---|---|
| sends only GET or HEAD, and neither the name, the end of the address nor a value that it sends says an action | reads |
| can send another method, or names an action in a GET | asks |
| cannot be followed, or a caller chooses the address | asks |

A search by POST or a computation without a request also reads, but the rule cannot see
that. State it in `connector_contracts.py`, with one word of why and the digest that
`scion-connector check` prints:

```python
EFFECTS = {"crm_find": "read"}
REVIEWED_READS = {"crm_find": ("search", "0123456789ab")}
```

A change of the code or of a request it reaches makes the review void, and the check fails
until somebody has read it again. The check also fails for a read whose description says
that it creates, deletes or starts something, and for every read of a password, a secret,
an API key or a recovery code: such a tool asks, and no review changes that.

An argument called `verb` or `method` makes a tool ask, because a caller could choose the
method. When it is only part of the question, say so: `VERB_ARGUMENTS = {"crm_can_i":
{"verb": "the action the permission question is about"}}`.

A tool that pushes records into the graph is a `write` and does not ask, when its source
shows that it submits only the connector's own records and calls only reads. The check
refuses the declaration otherwise (`INGEST_NOT_PROVEN`) and names what else the tool does.

**What the rule cannot find:** a GET that changes something and says so in no name, address
or description. Three things still protect there: the rights of the credential in the other
system, the log of every call, and the lists of tools for money, credentials and sharing,
which ask whatever the method is. Give a connector a credential with no more rights than it needs.

Registrars (`tools_module`, `tool_registry` or `registrars`) add the tools that
are not client-method wrappers, such as ingest tools; each honours a
`<TAG>TOOL` setting. With a client, the SDK splits a registrar tool that routes
an `action` string into one typed tool per action. An action that an operation
tool serves stays with that tool. `register_action_tools(mcp, entries, prefixes=...)`
splits action tools with or without a client. `action_dispatch=True` keeps them
whole for compatibility. No environment mode selects the surface. A destructive
operation runs only with a redeemed approval and refuses with `approval_required` without one.

## Visibility

`MCP_ENABLED_TOOLS`, `MCP_DISABLED_TOOLS`, `MCP_ENABLED_TAGS` and
`MCP_DISABLED_TAGS` set the server policy. HTTP clients may narrow it with query
parameters or `x-mcp-*` headers, never widen it. A malformed filter exposes
no tool, prompt or content.

The lists apply to tools, prompts, skills and resources alike. With
`MCP_ENABLED_TOOLS=one_tool` a connector shows that tool and nothing else, unless the list
names it too. What describes the connector itself is always served, because a host reads it
before it knows a tool: `connector://release`, `connector://pack`, `connector://resources`,
`connector://status`, and the ontology, shapes, seed and declared source contracts that the
SDK registers for the connector. A resource that the connector registers itself is hidden
like any other, also under `data://`, `ui://` or `ontology://`. The description may name
tools that the list hides; they still cannot be called.

## Platform read and search fallback

A connector passes a `PlatformFallback` to `create_mcp_server`. It may register
the same tools through a `register_tool_surface` registrar. The host binds an
authenticated actor for each call. It supplies an authorizer, certified backend
admission, and named retry policies. Network hosts use `VerifiedScopeAuthorizer`
to match the token subject, tenant, and scope. Missing identity or denied
authorization refuses before an outbound call. The host validates continuations.
Each continuation stays pinned to its original backend.

`PlatformHttpBackend` uses pinned governed egress. It performs one HTTP attempt
per call. The fallback client owns the retry budget and total deadline. Status
is a short-lived observation scoped to the caller and capability. It is not a
grant. A refused platform result cannot advance source synchronization.

## Caller identity

A connector never binds an actor at startup. Call `scion_sdk.identity.current_actor()`
inside a tool and it resolves the caller per request. There is one resolution path for
every transport: the factory installs the same `ActorBindingMiddleware` on stdio and
HTTP, and the transport only supplies the credential.

| mode | how it is started | actor |
|---|---|---|
| stdio | `--transport stdio`, an in-process client, startup, background work | `SYSTEM_ACTOR` (every resource) |
| no-auth HTTP | `--transport streamable-http --auth-type none` (explicit) | `SYSTEM_ACTOR` (every resource) |
| authenticated HTTP | any other `--auth-type` | the token's subject, tenant, roles and groups |

`--auth-type none` must be chosen explicitly; with the auth type unset the factory
refuses to serve HTTP. On a non-loopback address a no-auth listener logs one warning
and serves: run it only behind a boundary such as arbora. With an auth provider, a
request without a token gets HTTP 401. A token that names no tenant claim is in its
issuer's tenant.

Grant a principal capabilities through config, not code: its IdP roles and groups, or
`CONNECTOR_PRINCIPAL_GRANTS`, for example `7f1c2b9e=ssh:*;0a4d11c7=ssh:nas`. A
principal matches only the `sub` of the token; for a service account, write the `sub` of
that account. The client in `client_id` or `azp` is no principal, because each person who
signs in through it carries it. A user name, a mail address and a name can change hands, so
they give no right either. The start logs one warning for each entry, and one more when an
entry equals the client or the user name of a caller.

On Windows, a file inside a configured directory is checked and then opened in two steps,
because the platform has no open relative to a directory handle. Who can write to that
directory can exchange the file between the two steps. This is a known limit: give nobody
else write access to these directories, or run the connector on Linux or macOS.

### Entitlements

`scion_sdk.entitlements` decides which resources an actor may reach. A role or group
`<namespace>:<resource>` grants one resource (`ssh:lab`), `<namespace>:*` grants the
namespace, and `admin` or `system` grants everything. `identity_scoped_resources`
lists the entitled subset. `require_entitled(namespace, resource)` refuses with an
`EntitlementError` that names the cause and never a secret:

| reason | meaning |
|---|---|
| `anonymous_caller` | no token reached a server with auth configured |
| `authentication_required` | the actor has no verified identity |
| `tenant_required` | the identity names no tenant |
| `not_entitled` | `not entitled to <namespace>:<resource>` |

The factory installs `ActorBindingMiddleware`. The middleware turns identity refusals,
entitlement refusals included, into typed JSON-RPC `-32000` errors whose message starts
with the reason. An authenticated caller without the entitlement is always denied.
Use `use_actor(...)` only as an explicit override in tests or embedding code.
A connector removes any `use_actor(SYSTEM_ACTOR)` bootstrap.
