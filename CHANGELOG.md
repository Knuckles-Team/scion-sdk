# Changelog

## 0.18.0

### Changed

- **Action needed: write the `sub` of the service account** in `CONNECTOR_PRINCIPAL_GRANTS`. An entry matches only the `sub` of a token; `client_id`, `azp` and `preferred_username` no longer give a right, because a person can carry them. The start logs a warning for each entry (SCION-CONNECTOR-CONTROL-R025.12).
- A connector states in `PLAIN_FIELDS`, by tool and field, which field named like a secret holds a harmless identifier, with the reason; the mask and the check of answers read this one table. Where the answer has a schema, the entry is a full path to a text without a type. A known secret stays masked there too (SCION-CONNECTOR-CONTROL-R025.7.8).
- A connector that is generated from an API description states in `PLAIN_TYPES` which types of the description are the keys of records. The server shows a field only where the answer schema refers to such a type; a credential, a bare text and an unknown field stay masked. The check names a type that no answer refers to. A field such as `password` or `access_token` stays masked whatever its type, and so does one whose form depends on a condition, a pattern or an open form of a union. Two tools with one name show nothing, and the release stops with `PLAIN_TOOL_TWICE` (SCION-CONNECTOR-CONTROL-R025.7.10).
- Only a tool that the SDK registered itself is trusted without a check of its effect. The tag `operation`, a module name and metadata on a tool written by hand count for nothing (SCION-CONNECTOR-CONTROL-R960.28).
- Texts in a list and a map under the plural of a secret name (`api_keys`, `tokens`, `passwords`) are masked at every depth, except the labels of an entry. `jwt`, `otp`, `pwd`, `cookies`, `secret_id`, `secret_text`, `private_key_pem`, `webhook_urls` and numbered names such as `api_key_1` count as secret names (SCION-CONNECTOR-CONTROL-R025.7.2).
- `connector-release-pack` stops with `SECRET_IN_READ` when a tool that runs without a question shows a secret (SCION-CONNECTOR-CONTROL-R960.26).
- A broken server package refuses to name the caller with `actor_unknown`; it returned the system actor (SCION-CONNECTOR-CONTROL-R025.11).
- A connector whose composed ontology is over 2 MiB does not build its pack (`PACK_SCHEMA_TOO_LARGE`); the build only warned (SCION-CONNECTOR-CONTROL-R999.4).
- The release check names each write without a list in `CONSEQUENCES`, and `scion-connector check` prints how many tools are read, change, other write and single (SCION-CONNECTOR-CONTROL-R960.27).
- A POST, PUT or PATCH has no stated effect until a person states one, and asks until then; it was listed as destructive. A plain write runs without a question when `EFFECTS` says `write`, `PLAIN_WRITES` says why nothing is lost, and nothing in the operation speaks against it. A `write` from before this rule asks until its reason is given (SCION-CONNECTOR-CONTROL-R960.15).
- An entry of `PLAIN_WRITES` can name the words and arguments that a person has weighed: `{"why": reason, "considered": ["status"]}`. What deletes, sends, pays, gives access or carries another method asks whatever the entry says (SCION-CONNECTOR-CONTROL-R960.15).
- `scion_sdk.testing.judged_effect` gives the effect of a served tool to a check that has read its code (SCION-CONNECTOR-CONTROL-R960.17).
- A tool that was written by hand and is stated as a write needs its reason in `PLAIN_WRITES` too, and a bare hint states no write. Without that the tool asks (SCION-CONNECTOR-CONTROL-R960.15).
- An entry of `EFFECTS`, `CONSEQUENCES`, `PLAIN_WRITES`, `SENSITIVE` or `VERB_ARGUMENTS` that names no served tool stops the start with `ENTRY_NAMES_NO_TOOL` (SCION-CONNECTOR-CONTROL-R960.21).
- `scion_sdk.connector_builder.tool_requests` follows the code of a tool that was written by hand to every request and names the first call that it cannot follow (SCION-CONNECTOR-CONTROL-R960.22).
- A list that follows the next page of the answer, or keeps the page number in its model, is proven to read (SCION-CONNECTOR-CONTROL-R960.12).
- The verb of an operation of a generated client, as of Kubernetes, is read from its source (SCION-CONNECTOR-CONTROL-R960.12).
- The place of a word decides whether a GET names an action: `delete_rule`, `/reset` and `createcategory` ask, `get_start_form` reads. A word of a secret and an address where a person signs in ask at any place (SCION-CONNECTOR-CONTROL-R960.12).
- A GET is no proven read when the caller gives the beginning of its address or names the action in a field of a request model, when a session can change the method, when it goes to a GraphQL address without `GraphQLClient`, or when a request stands behind an operator or `__getattr__` (SCION-CONNECTOR-CONTROL-R960.12).
- An entry of `EFFECTS` settles a tool whose author gave only a bare hint; such a tool went on asking. `meta={"effect": "write"}` on a tool written by hand states no write (SCION-CONNECTOR-CONTROL-R960.15).
- A wrong `CONNECTOR_ANSWER_CHARACTERS` stops the start; it turned the answer of a finished write into an error (SCION-CONNECTOR-CONTROL-R984.3).
- A thread that outlives its call sends no GraphQL mutation (SCION-CONNECTOR-CONTROL-R960.18).
- A `value` beside `type: password` is masked, a tool that answers with JSON as text has the same masked text in both forms of its answer, and a path with `..;` is refused (SCION-CONNECTOR-CONTROL-R025.7, R965).
- `scion_sdk.connector_builder.tool_requests.reads_stated_as_changes` and `scion-connector move` name each tool that asks as a change although every request that it can make is a read (SCION-CONNECTOR-CONTROL-R960.23).
- An agent no longer asks a person for a tool that is proven to read: `scion-connector move` takes the entry out of `approval_required`, unless `approval_reasons` says why it stays (SCION-CONNECTOR-CONTROL-R960.24).
- `scion-connector move` refuses with `SURFACE_NOT_WHOLE` when the connector serves fewer tools than its contracts, locations and agents name, and gives the library that is missing (SCION-CONNECTOR-CONTROL-R960.25).
- `scion-connector move` takes a confirm guard out only where the served tool is proven to ask without it, and changes nothing when a tool would run that did not run before (SCION-CONNECTOR-BUILDER-R062.8).
- An answer to the model has at most 100,000 characters (`CONNECTOR_ANSWER_CHARACTERS`). A longer list is cut between records; the field `answer_part` says how many of how many. A read with a list takes `answer_from` and `answer_fields` (SCION-CONNECTOR-CONTROL-R984.3).
- A client is built in a worker thread within 10 seconds, and a connection has a limit of 5 seconds of its own. A system that never answers no longer holds the other callers (SCION-CONNECTOR-CONTROL-R984.4).
- A client that sends GraphQL documents itself calls `require_judged_operation`; `graphql_documents` names the documents of a tool that takes none from its caller (SCION-CONNECTOR-CONTROL-R960.18).
- `graphql_effect` lets the parsed document decide a GraphQL call: a query runs without a question, and a mutation, a subscription or a document that is not certain asks. `GraphQLClient` sends only the operation that the call was judged by, and no mutation in a call that reads (SCION-CONNECTOR-CONTROL-R960.18).
- `scion-connector verbs` and `move` read a fixed GraphQL document in the code of a connector and state its query as `QUERY /graphql` (SCION-CONNECTOR-CONTROL-R960.19).
- `scion-connector check` counts the asking tools by reason and names each unstated one (SCION-CONNECTOR-CONTROL-R960.16).
- `scion-connector move` takes out an argument by which the caller confirms its own call, where only a refusal uses it, and names every other one with its place. It no longer declares a tool destructive that asks because nobody states its effect: the report names its method, the reason, the file and the line (SCION-CONNECTOR-BUILDER-R062.7).
- The proof of an ingest tool knows a short list of harmless forms and doubts every other one. An answer that is declared as `Any` or as a container without its content is not proven (SCION-CONNECTOR-CONTROL-R960.13).
- `scion-connector move` lowers no ingest tool that the connector states as destructive in any place: table, hint, metadata, consequence, decorator, prompt or contract (SCION-CONNECTOR-CONTROL-R960.13).
- A function with `destructive_operation` asks also behind a mounted server, a namespace or another tool name. A bare hint does not settle a tool that is named for destroying something: state its effect in `EFFECTS` (SCION-CONNECTOR-CONTROL-R045.8.1).
- A server with a tool that takes its approval as an argument does not start; the error names each such argument (SCION-CONNECTOR-CONTROL-R994.4).
- An HTTP 404 after a call was sent to an upstream refuses with `INDETERMINATE`, because the call may have run (SCION-CONNECTOR-CONTROL-R914.15).
- A question that an upstream server asks begins with the namespace of that server. The gate decides the call before it is sent, so the answer is only an input to that server (SCION-CONNECTOR-CONTROL-R914.10).
- The answer of a client to a question is never an approval. `guard_destructive`, `dispatch_async` and
  `ctx_confirm_destructive` refuse a call without a redeemed approval with `approval_required`; they returned a
  cancelled payload or asked (SCION-CONNECTOR-CONTROL-R994.2).
- Each payment function refuses outside an approved call of a tool that declares `money` (SCION-CONNECTOR-CONTROL-R994.3).
- The check of a connector names a tool that writes to the graph beside its job, a wait without a maximum and a log tool that does not say so (SCION-CONNECTOR-CONTROL-R978.1, R984.2, R995.4).
- A read ends with `SCION_TOOL_DEADLINE_SECONDS` and refuses with `deadline_exceeded`; a change is never cut.
- `SENSITIVE` in `connector_contracts` states what the answer of a tool can hold, and becomes a label.
- An action-routed tool with a closed type is split into exactly the actions of the type (SCION-CONNECTOR-CONTROL-R020.12).
- An ingest tool says that a record it sends again replaces the stored one.
- A generated argument keeps the type, the closed values, the limits and the first sentence of its description. A description that is split over files is read as one document; nothing is fetched (SCION-CONNECTOR-BUILDER-R015.7, R015.8).
- A read of a generated connector that is answered with a web page or a markup document refuses with `UNREADABLE_ANSWER` and names the content type. It was returned as data.
- The answer of a tool holds at most 3 MiB. A read over the bound names the arguments that ask for less. `Connector(max_answer_bytes=...)` lowers the bound.
- `client_factory(default_url=...)` gives a public service its address, so its connector answers without a setting.
- The secret filter removes the value of a command-line option with a secret name.
- `scion_sdk.tool_labels`, the `tools` artifact kind and the `scion-connector` command line load without the `mcp`
  extra (SCION-CONNECTOR-CONTROL-R014.17).
- The refusal of a tool that states no effect says `because` `unstated` (SCION-CONNECTOR-CONTROL-R994).
- The builder writes the consequences that an API description (`x-consequences`), a recorded operation or a brief
  (`consequences`) states, and derives none (SCION-CONNECTOR-CONTROL-R994.1).
- A first use of the ingest service without an engine names the missing setting (SCION-CONNECTOR-CONTROL-R978).
- The release stops when the consequence table is not where the last release had it
  (SCION-CONNECTOR-CONTROL-R974.2).
- An operation that hands on headers or open keyword arguments of its caller is no proven read
  (SCION-CONNECTOR-CONTROL-R960.12).
- `refused: true` with a code, each result type of the SDK that says `refused` or `failed`, and an object with nothing
  but the fields of a refusal get the error mark, also as JSON text; any other record is data (SCION-CONNECTOR-CONTROL-R967.1).
- An address with a key, a token or a password in a parameter stops the release (SCION-CONNECTOR-CONTROL-R074.10).
- A recorded answer shape names every object under `look_at` whose members are all empty or differ from record to
  record (SCION-CONNECTOR-CONTROL-R021.1).
- A changed or removed tool of an upstream is refused also when each principal has its own process
  (SCION-CONNECTOR-CONTROL-R914.14).
- A lost, broken or half answer of an upstream, and an HTTP error, refuse with `INDETERMINATE` too, once the call
  was sent (SCION-CONNECTOR-CONTROL-R914.15).
- `scion-connector move` lowers no effect that a connector states, and names such a tool to a person. The proof of
  an ingest tool accepts a call, an item write, a deletion or an attribute only on an object that the source proves
  to be data (SCION-CONNECTOR-CONTROL-R960.13). The command runs the code of the connector with an empty
  environment and a home of its own (SCION-CONNECTOR-BUILDER-R062.7).
- **Breaking:** nothing that the caller writes into a call is an approval. No tool of the SDK has a `confirm`
  argument any more, and `ctx_confirm_destructive`, `guard_destructive`, `guard_dispatch` and `dispatch_async` take
  none. An approval that the gate redeemed for the call answers the question of the SDK. `confirm_this_call` asks it
  for a tool of a connector. A tool that states no effect needs an approval until its effect is stated, and so does
  a function with `destructive_operation` that was registered by hand. `enterprise_operation` is destructive and
  names `money`. `WalletConfirmation` has no `confirmed_by`. The conformance checks refuse a tool with such an
  argument, and a paying tool that does not name `money` (SCION-CONNECTOR-CONTROL-R994, R994.1).
- An answer that says it was refused or has failed carries the error mark and a reason. A connector whose tool
  returns only an `error` key fails its conformance tests (SCION-CONNECTOR-CONTROL-R967.1).
- An invoice that was handed over and then failed is `effect_unknown`, never `unauthorized`
  (SCION-CONNECTOR-CONTROL-R967.1).
- No release has an address with a credential or a path of the host (SCION-CONNECTOR-CONTROL-R074.10).
- The oldest supported FastMCP is 4.2.10.
- An effect that nobody stated is no fact any more: the pack holds `effect_unresolved` and no `side_effects`,
  and the tool still asks (SCION-CONNECTOR-CONTROL-R045.8.1).
- A data location names declared classes. A bare name means the connector's own class, or a core class that a
  person reviewed for this location; any other name is not written and is a finding
  (SCION-CONNECTOR-CONTROL-R916.11).
- A page of a list is cut by its bytes only, at most 4 MiB. The form of each tool is made once, so a full
  reading of 10,000 tools costs a server a fraction of the processor time (SCION-CONNECTOR-CONTROL-R915).
- The patterns of an agent also match the tools that a connector declares for an upstream
  (SCION-CONNECTOR-CONTROL-R914.14).
- `connector-release-pack` and the conformance checks of a connector refuse a tool, a skill or a resource
  that no agent has, and a name in an agent that is not served. `connector-agent-coverage` lists each one
  with its repair, and `--use-cases` compares a published catalogue with the packs
  (SCION-CONNECTOR-CONTROL-R961.2, R961.10).
- An agent definition may name a group, such as `items_*`. The server and the pack hold the exact names, and
  the destructive tools of the group ask a person (SCION-CONNECTOR-BUILDER-R048.1).
- An `UpstreamDecl` may state its tools in `declared_tools`. The server then lists them from its first moment,
  also while the upstream starts or is absent, and the release pack holds them. The upstream starts by itself; a
  call waits for it at most `SCION_UPSTREAMS_WARMUP_WAIT_S` seconds (20). A tool that the running upstream no
  longer serves as declared is refused before it is sent. When every enabled upstream has a list, only
  `registry_status` is served of the registry tools (SCION-CONNECTOR-CONTROL-R914.14).
- A call that was sent to an upstream and got no answer in time refuses with `INDETERMINATE` and says that it may
  have run (SCION-CONNECTOR-CONTROL-R914.15).
- The seed of a server is an explicit state machine (`none`, `deferred`, `served`, `failed`); an event that
  a state does not know is refused with `SEED_TRANSITION_ILLEGAL` (SCION-CONNECTOR-CONTROL-R999.11). A
  `Readiness` holds one lifecycle state, and `ready` follows from it: read `state` in place of
  `lifecycle_state`, which stays the argument (SCION-CONNECTOR-CONTROL-R917.4).
- `connector-release-pack` refuses a pack that names a retired ontology address, and says what replaced it
  (SCION-CONNECTOR-CONTROL-R939.1).
- `connector-release-pack TREE --content` builds the finished pack of a package of skills, prompts and
  ontologies, and `read_content_pack` reads and checks it. A host builds no such pack at its start any more.
  Name `content_pack.*` in the package data, run the command before the wheel is built, and then with the
  wheel in place of the tree. A pack names the versions it was made with; they decide nothing, and an unknown
  format of a pack is refused with `PACK_FORMAT_UNKNOWN` (SCION-CONNECTOR-CONTROL-R650.1.8).
- **Breaking:** the access list of a source now travels in the record member
  `_governance`, the one the engine reads. A configured list is applied as
  configured: after the next import only the listed readers, and the engine's
  system identity, read those records. A read role is the role name as the engine
  holds it (`idm:<role>` for a role from the identity store) and a user is the
  bare agent id, so check every list before you upgrade. A source without a list
  sends none, and its status and one warning name the `access` setting. A source
  that calls a record confidential or restricted and names no reader is
  quarantined; grant `marking:connector-unconfigured-acl` to who may read it.
  The `rest`, `rss`, `web`, `arxiv`, `database` and `mcp_package` sources take an
  `access` setting but have no path that carries it to the engine yet; their
  status says that it is not applied. `retention` and `legal_hold` are not sent
  to the engine (SCION-CONNECTOR-CONTROL-R014.15).
- **Breaking:** an operation tool takes its effect only from what the connector
  states: `http` in the manifest, `__http_method__`, or a `GET /path` or
  `Method: GET` line in the docstring. The name and the source of a method count no more. GET, HEAD,
  OPTIONS, PROPFIND and REPORT are reads; POST, PUT, PATCH and DELETE are destructive and ask. An
  operation that states nothing, or whose caller can choose the HTTP method, asks
  and carries `effect_unresolved`. `EFFECTS` never lowers a stated write, an
  unknown verb or a chosen one, and of two tables the strictest entry counts. A
  tool that asks states an output type that its refusal fits. An
  `enterprise_operation` that writes asks too.
  A read-only mark that a connector sets afterwards does not count for such a tool.
  `scion-connector check` refuses two statements that differ. State the verbs of a
  connector before you rebuild it (SCION-CONNECTOR-CONTROL-R960.6).
- **Breaking:** an approval is read only from the request meta `arbora/approval_ref`; no tool takes an `approval_ref`
  argument any more. A proof now names the tenant and the connector registration, and the verifier port is one step,
  `ApprovalVerifier.redeem`. A connector process gets a verifier from its `CONNECTOR_APPROVAL_*` settings; without
  them its destructive tools refuse and name the settings (SCION-CONNECTOR-CONTROL-R986).
- **Breaking:** a connector that takes 0.18 needs an approval verifier: its process gets one from
  the `CONNECTOR_APPROVAL_*` settings, and a host can install its own with `set_approval_verifier`.
  Without one, every call of a tool marked destructive refuses (`approval_required`, or
  `approval_verifier_unconfigured` when the call carries a reference). No argument of the
  call replaces an approval, and neither does `SCION_ALLOW_DESTRUCTIVE`. A `dry_run` argument waives
  nothing by itself. Only an operation that declares it honours a dry run previews without approval
  or confirmation: `destructive_operation(honours_dry_run=True)` on a client method, or
  `destructive_actions(..., honours_dry_run=(...))` for named actions of a routed tool. The tool
  must be a function of the serving process (not proxied, mounted or rewritten) that takes no
  further arguments or `params_json`, and the value must be the boolean `true`. `dry_run` and
  `dryRun` are part of the approval digest; `false` binds like an absent argument only for an
  honoured argument that defaults to `False` (`call_digest(..., default_false_previews=...)`)
  (SCION-CONNECTOR-CONTROL-R935).
- `httpx` is required below 1.0. An installation that allows pre-releases got a
  1.0 development release that the SDK cannot import (SCION-QUALITY-RELEASE-R022).
- `CONNECTOR_READERS` names who may read the records a connector sends without a
  list of their own: entries as the engine holds them (`idm:<role>`,
  `group:<id>`, `usr:<id>`), comma separated, or `everybody`. Without
  `CONNECTOR_READERS` nothing changes, except that the sync runner quarantines a
  raw source record that carries `_governance`, with or without the setting. Do
  not pass raw source data with that key to `entity_from_record` or
  `document_from_record`. A changed value reaches a record when it is sent again. An
  incremental sync skips unchanged records, so run each source once with
  `SourceSyncRunner.sync(spec, mode="full")` after you change it
  (SCION-CONNECTOR-CONTROL-R014.35).
- A connector release that serves the single seed file `seed://<name>/seed.ttl`
  still imports: the file is kept as a document of the pack and is not imported as
  a seed (SCION-CONNECTOR-CONTROL-R936.8).
- The connector builder gives each ontology class the one catalog parent that fits
  it. Before, it added `core:Concept`, which contradicts most other parents.
- A generated README opens with the description of the brief, names the systems the
  connector calls and says that it is not affiliated with them. An upstream states
  its name in `system`. No text names an API after the connector any more.
- A brief marks a query argument that the system needs with `!`, as in `query!`.
  Every query argument was optional before.
- The README of a connector that has no released version installs it from the
  repository, not by a package name that is not published yet.
- Tool-use contracts and other instance data ship as the seed graph of a
  connector pack (`seed://<part>`), no longer as `contracts.ttl` in the ontology.
  An individual in an ontology or shapes member is named by the build and the
  release check.
  The served engine must be medulla 3.3.6 or later: a shape that names a node
  with `sh:targetNode` judges a seed part only when the part describes that node
  as a subject.
  The text of a seed part uses prefixes and names each subject once, so it is much
  smaller with the same statements. A connector that builds its own pack stops when
  one document is larger than the 2 MiB the engine takes, and names the document and
  its size (SCION-CONNECTOR-CONTROL-R999.10).
- A connector starts faster: the engine client and the OAuth proxies load on first
  use.
- The approval issuer's answer must carry `own_approval`. The dispatcher is named
  by `CONNECTOR_APPROVAL_DISPATCHER_ISSUER`, `_TENANT` and
  `CONNECTOR_APPROVAL_DISPATCHER`, and the client-credentials grant needs
  `CONNECTOR_APPROVAL_AUDIENCE`.
- Connectors that relied on a dry run running without approval must add the declaration when they move to 0.18. Known to
  honour it: arr-mcp `request_album`, objectstore-mcp `delete_objects_by_prefix`, emerald-exchange
  `wallet_operation_apply`, and repository-manager `bump_version`, `bulk_bump`, `update_dependency` and `xdist_apply`.
  Until then their dry runs need an approval.
- The medulla floor is 3.3.6, the engine release the shipped core catalog is for, and every call site follows the 3.3.6 client: a
  submission answers a tagged outcome, so a quarantined batch raises `SourceQuarantinedError` (reason, rule, replay disposition; the
  evidence stays behind its reference) and never returns a receipt or moves a checkpoint; an identifier enumeration is sent as the
  engine's typed pages with its digest; a governed approval must be proposed under the change's own tenant; a pack preflight reads
  the typed validation report (SCION-SOURCE-INGEST-R004.47, R805.2).
- A source batch extension is a typed model, an index file outcome reports its `verdict`, and a pack import receipt carries
  the content digest.
- A generated source reads its typed tool by arguments (`params_style` args).
- The FastMCP skills provider is imported from `fastmcp.skills.provider`.
- A tool is named by a prompt only as a whole word.

### Added

- `scion-connector verbs` states the HTTP method of each operation that the source proves, and `scion-connector move`
  moves a connector to this SDK and names what a person has to decide (SCION-CONNECTOR-CONTROL-R960.12,
  SCION-CONNECTOR-BUILDER-R062.7).
- A connector's own tests name the record types and values that the engine would refuse
  (SCION-SOURCE-INGEST-R926.27).
- One table states the consequences of the operations of a system. A connector adds to a row and never takes
  away; a release that takes `money` away stops until a person confirms it (SCION-CONNECTOR-CONTROL-R974.2).
- `plain_arguments` names an argument that only sounds like a secret, so that a person who approves sees it. A
  secret path wins. An empty `secret_arguments` says that a person looked (SCION-CONNECTOR-CONTROL-R987.1).
- An agent gets the `data://` and `ui://` resources of the tools that it has (SCION-CONNECTOR-CONTROL-R961.11).
- `scion_sdk.ontology.answer_shape` keeps the field names, types and nesting of recorded answers and never a
  value (SCION-CONNECTOR-CONTROL-R021.1).
- Effects and consequences appear as MCP tags and as `labels` in the pack: `reads`, `money`, `not declared`.
  They come from the declaration only and give no right (SCION-CONNECTOR-CONTROL-R974.1).
- `KvSourceCheckpoints` takes `shared=False`: a host then keeps its source checkpoints in the scope of its
  own identity. The default stays the shared scope (SCION-SOURCE-INGEST-R004.21).
- `McpTransport(http_client=...)` takes a function that builds the HTTP client of its sessions, for a host
  with rules of its own about where a request may go. Without it nothing changes
  (SCION-CONNECTOR-CONTROL-R780.17).
- Hosts read a configuration document with `scion_sdk.config.read_document` and the digests of a release record with
  `scion_sdk.runner.release_pins.release_digests`. `scion_sdk.pack_place.PACK_SCHEMES` lists the resource schemes of a
  pack.
- Each tool of the fixture fleet states its effect, and eight roles have a tool that changes something, so a host can
  show a call that runs and one that waits for an approval (SCION-CONNECTOR-CONTROL-R932.2).
- A host that starts a connector itself can vouch for an approved call, on `stdio` too and without an identity provider:
  both share `CONNECTOR_APPROVAL_VOUCHER_KEY`, and the host sends a signed voucher with the call
  (`scion_sdk.mcp.approval_voucher`, SCION-CONNECTOR-CONTROL-R986.1).
- An issuer or a host can say that a call has a standing approval: `ApprovalVerdict.standing_approval`, nobody
  looked at this call and a person approved such calls beforehand. It lets the caller's own approval pass, as
  `sole_approver_in_person` does; both together are refused `approval_contradictory`. A tool that declares the
  consequence `money` refuses it (`approval_standing_moves_money`), and must be destructive: otherwise the server
  does not start (`MONEY_WITHOUT_APPROVAL`). An operator turns it off with
  `CONNECTOR_APPROVAL_ACCEPT_STANDING=false`. The receipt names what an approval rests on (`approval_basis`)
  (SCION-CONNECTOR-CONTROL-R986.4).
- A released connector brings its finished pack along, so a host builds nothing when it takes the connector in.
  `connector-release-pack TREE` builds it before the wheel, in a closed process without network and settings, and writes
  `connector_pack.gz` into the package; `--check` compares it with a second build. The server serves the file as
  `connector://pack`. `connector-release-digest` prints two more entries for the release record: the digest of the pack's
  bytes and its content digest, the one that the engine states. A connector gets its pack with its next release
  (SCION-CONNECTOR-CONTROL-R650.1.6). A wheel with the pack of a connector that it does not declare is refused.
- `scripts/pin_engine_release.py` moves every place that names the engine release
  to one version, and `--check` compares them.
- A method-tool manifest entry can say `"output": "vendor"`: the answer is the
  vendor's own and has no schema. The declaration reaches the tool metadata and
  the pack; the method must return plain JSON, no `result_coercer` or secret
  field may be declared, and an answer over 1 MiB after secret filtering is
  reported as an error after the call ran.
- The SDK's own ontology classes ship SHACL shapes generated from the ontology files (`python -m scion_sdk.ontology.shapes`),
  and `render_state_machine_shapes` and the scaffold give a generated machine ontology its shapes (SCION-CONNECTOR-CONTROL-R948).
- The connector builder moves into the SDK: the `scion-connector` command (`new`, `scaffold`, `regenerate`, `check`,
  `readme`, `brief`, `tool`, `name`) behind the optional `builder` extra, and the `connector-builder` skill shipped
  with the package (SCION-CONNECTOR-BUILDER).
- A connector states what its front page says in typed code: `PROFILE = ConnectorProfile(...)` in
  `<package>/connector_declaration.py` holds the sentence, three questions, one example call, the purposes and the
  settings. The README is rendered from it and the served tools, names every tool that changes or removes data, and
  `check` and the generated suite refuse a README that drifts (SCION-CONNECTOR-BUILDER-R047).
- A connector declares the effect of each hand-written tool (`EFFECTS` in `connector_contracts.py`); a dispatch call
  takes the effect of what is inside it, a declaration beats the verb, and a served tool with no declared effect fails
  certification (SCION-CONNECTOR-CONTROL-R941, R942, R943).
- Every generated connector declares what it provides (`DECLARATION`), ships a certification test and a lock file, and
  passes every contract validator on every repository `check` runs against.
- A tool can declare secret arguments, with `secret_arguments_meta` or the manifest key `secret_arguments`; their
  values are masked in answers, errors and logs, and the captured tool body names them
  (SCION-CONNECTOR-CONTROL-R987).
- A manifest entry can declare a POST that only reads with `read_operation`, the vendor's source for it; the tool is
  then served read-only (SCION-CONNECTOR-CONTROL-R988).

### Security

- TLS, host, origin, proxy and size settings of a connector now apply to its listener, also when the connector calls
  `mcp.run(...)` itself. Check your own list before the update (SCION-CONNECTOR-CONTROL-R025.3.1):
  - An entry of `MCP_ALLOWED_HOSTS` without a port names the host at every port, an entry with a port only that port;
    another Host gets 400.
  - `/health` answers every Host. `/ready` does not: a probe by address gets 400 there, so it has to send a listed Host.
    The MCP endpoint cannot be at `/health`.
  - With `MCP_ALLOWED_ORIGINS` or on a loopback address, a browser origin that is not listed gets 403. An exposed
    listener without that list warns, and release 0.19.0 will refuse there too.
  - A proxy has to be in `MCP_TRUSTED_PROXY_CIDRS`.
  - A certificate that does not fit its key refuses the start. A server that was built for `stdio` refuses to listen on
    a port: pass `--transport` when it is built.
- A host can demand a key of everybody who calls the connector that it started: `MCP_LISTENER_KEY` in the environment,
  `X-Scion-Listener-Key` in each request (SCION-CONNECTOR-CONTROL-R025.3.2).
- A confirmation answer counts once. The question carries a random one-use value, and the digest of
  the action and its arguments stays in the serving process. A connector that restarts, or a replica
  that did not ask, asks again (SCION-CONNECTOR-CONTROL-R026.1).
- The gates judge the tool that dispatch runs, also under a hashed backend name with a version. The
  `mcp` extra needs `fastmcp>=4.2.9,<5` for it, and a test fails when an upgrade separates the two
  (SCION-CONNECTOR-CONTROL-R944.2).
- A call gate fails closed. A tool lookup that raises counts as destructive, a tool the gate does
  not find is not dispatched, and the approval, acting-user and redaction gates judge the version
  and the hashed backend name that run (SCION-CONNECTOR-CONTROL-R944.2).
- An approval for an effect-gated call is a structured proof bound to that exact call (tool,
  argument digest, caller and expiry), checked and spent once by the verifier. Any other value is
  refused `approval_unbound`, and with no verifier configured the call is refused
  `approval_verifier_unconfigured` (SCION-CONNECTOR-CONTROL-R944).
- An anonymous caller never redeems an approval (`approval_caller_anonymous`), and a tool reached without the serving gate
  refuses `approval_gate_required` instead of redeeming for itself, so a proof binds the served tool name on the one path.
- The verifier port returns the approver principal; an approval the caller gave themselves is refused `approval_self_approved`.
  The `approval_verifier` pytest fixture (`scion_sdk.testing.approval`) issues bound proofs for a connector's own tests.
- The browser sign-in ceremony is an explicit machine: a code is exchanged at most once and never after its deadline
  (SCION-CONNECTOR-CONTROL-R945). A source checkpoint has typed states and its cursor moves only with a committed batch
  (SCION-SOURCE-INGEST-R929).
- An argument error names the tool, the argument and the kind of fault, never a value, in the answer
  and in the log (SCION-CONNECTOR-CONTROL-R983).
- A connector that proxies an upstream server removes from everything the upstream sends the
  metadata this SDK and its callers act on. Each upstream tool needs an approval unless the
  connector's own effect table states that it reads or writes; the upstream's own hints do not lower
  that (SCION-CONNECTOR-CONTROL-R985).
- Text masking also hides `AWS_SECRET_ACCESS_KEY=…`, `SECRET_KEY`, `AccountKey`,
  encryption, signing and master keys, `PGPASSWORD`, and the password of an address
  without a user, such as `redis://:…@host`; a whole private key block; joined names
  such as `accessToken`; and quoted values with spaces or escaped quotes
  (SCION-CONNECTOR-CONTROL-R975).
- An approval admits one execution only. The SDK's own confirmation question
  is answered on the same proof; a tool's own request for more input after an
  approved call is refused with `approval_continuation_refused`.
- A tool's own argument named `confirm` is covered by the approval like any other.
- Request metadata under `arbora/`, and `scion/approval`, is not visible to
  a tool or forwarded to a proxied server.
- Served answers hide more values by name: webhook addresses, stream, registration, license and encryption keys, PSK,
  TOTP and recovery codes, `pass`, and the `value` beside a secret `name`. `session`, `salt` and `hash` are hidden only
  where a connector marks them `Redacted`. Notification addresses, known webhook paths and secret query values are
  hidden in addresses (SCION-CONNECTOR-CONTROL-R975).
- A client reads the text only of an error that was written for it. A failed
  resource, prompt, listing or seed answers with a closed code, or with the
  model, the field and the error type; the record of a failed ingest job holds
  the same. The names of the declaration go to the log, and no value goes to
  either. Raise `ResourceError`, `PromptError`,
  `RefusalError` or an error of the class `WrittenForClient` for words a client
  shall read. The error messages of tools do not change
  (SCION-CONNECTOR-CONTROL-R999.12).

### Fixed

- The documentation names the known limit of file access on Windows: a file is checked and opened in two steps (SCION-CONNECTOR-CONTROL-R034.1).
- One list of secret names (`scion_sdk/secret_names.py`) serves the fields of an answer, the texts and the checks. Newly masked: signing, master, encryption, account, deploy and host config keys, `authorization_header`, `passcode`, plurals such as `api_keys`, `data`, `content` and `text` beside a field that names a secret, header pairs, the keys of a push subscription and signed links with `tempauth` or `sign`.
- A tool that runs without a question and shows the field of a secret, or an open record that holds keys, fails the release check `secret_answers`.
- A whole part of an address that is an action asks wherever it stands, and the name of a tool counts for secrets like the name of its method.
- A connector with a tool list (`MCP_ENABLED_TOOLS` and the like) can be onboarded. The list hid the release and the
  description of the connector, too (SCION-CONNECTOR-CONTROL-R650.1.7).
- The census of environment reads, which each start of a host runs, takes half the time (SCION-CONNECTOR-CONTROL-R053.2).
- MCP sessions over HTTP read the file of the trusted authorities once for a process and again when it changes. Each
  session read it before, also for a plain address (SCION-CONNECTOR-CONTROL-R780.16).
- A connector whose declared source names a tool that is registered late serves
  its seed. The seed is built when everything is registered. A build that fails
  is logged as an error and named in the connector status and the handshake, and
  the conformance check `seed_served` refuses it, as it refuses declared
  contracts without a seed catalog. No pack is built from it. After a failed
  build no older seed stays served, and a build that succeeds later takes the message back. A record class
  that the SDK derives no longer stops the seed, also when its name differs from
  a declared class only in case or underscores (SCION-CONNECTOR-CONTROL-R999.11).
- The Requests session takes an own certificate authority, key headers, proxy
  variables and, by a named setting that the connector status shows,
  unverified certificates.
- The Requests session follows a redirect only to the same scheme, host and
  port, so a key header or a request body does not reach another host.
- A generated REST client does not read a redirect as data. It refuses and
  names the target host; a write answered with 301, 302 or 303 is reported as
  sent, so that nobody repeats it blindly.
- `scion-connector check` reports, and `connector-release-digest` refuses, a
  class whose parents the engine holds disjoint (`CONTRADICTORY_PARENTS`), an
  individual that its properties put into two disjoint classes
  (`CONTRADICTORY_INDIVIDUAL`), an own `LinkKey` class (`OWN_LINK_KEY`), a stated
  component id, revision, digest or lifecycle (`STAMPED_PROPERTY`) and an
  approval (`APPROVAL_CLAIM`), and a file that is no Turtle (`NOT_TURTLE`). The
  release reads the shapes files too, and it refuses a stated link edge whose
  record type maps to a class that does not exist (`LINK_VOCABULARY_CONFLICT`).
  The new conformance check `pack_ontology` runs with the connector's own tests
  (SCION-CONNECTOR-CONTROL-R999.16).
- The conformance check `approval_path` no longer fails a connector whose tool
  states an output schema with required fields, or takes an argument of more than
  one type (SCION-CONNECTOR-CONTROL-R980).
- A connector server no longer serves these statements, because the engine
  refused the whole pack for one of them. Of two disjoint parents the one that
  says the most stays, and a parent of a classification, a marking, consent,
  personal data or a secret is never left out. An own `LinkKey` becomes the core
  class, a shape that targets it is left out (`OWN_LINK_KEY_SHAPE`), and so is the
  rest. The log names each change once. An individual in two disjoint classes is
  not repaired. An approval comes only from an operator, never from a pack
  (SCION-CONNECTOR-CONTROL-R999.15).
- An output schema over 64 KiB is listed with its references instead of written
  out, and no listed output schema refers to another document. Pinned tool
  schemas of a connector with such an output have to be generated again
  (SCION-CONNECTOR-CONTROL-R999.17).
- A schema mapping with `datatypes` is imported, and a page of an app gets a
  content schema, so both kinds of pack are accepted
  (SCION-CONNECTOR-CONTROL-R999.19, SCION-CONNECTOR-CONTROL-R999.20).
- A pack build reads Turtle without building an RDF graph and takes less than
  half of the time (SCION-CONNECTOR-CONTROL-R999.18).
- A server start names each declared document kind that maps no field to a text,
  because the engine refuses its records.
- The A2A client reads a task whose optional fields are `null`.
- An A2A send is reported as refused only for answers that prove nothing was
  started. A secret or personal field name in camel case is recognised when a
  field mapping is derived.
- A pack build reads only packaged resources. Any other resource of the server
  is named and left unread, and no longer refuses the pack.
- A server name with a space or another special character no longer makes pack
  addresses the engine refuses. A prompt task is derived from the prompt name
  where the file has no slug, and two names that give one task are refused.
- `A2AClient.send` takes an optional `message_id`, and a failed result states
  whether the message was not sent, refused, ended without an answer or unknown.
- The A2A client no longer waits inside `message/send`, sends an idempotency key
  and reads a reply that arrives as an artifact.
- A connector with tool-use contracts is no longer refused at import: each tool
  in the seed catalog has its name and a capability category, the build checks
  this, and `read_surface_contracts` answers one query with and without an engine.
- The contract of a declared connector can be read back by a SPARQL query after
  import. A declaration states at most one privacy class and one cursor kind; without a
  privacy class its contract is not readable, and
  `feature` nodes are not yet readable by a query.
- A connector pack stored by an older engine can be imported again: when the pack
  head cannot be decoded, the sink imports with no expected head.
- The wheel and the sdist name their source repository, commit and tag in their metadata, so Arbora can record the
  release; the build fails when a link is missing or names another commit (SCION-QUALITY-RELEASE-R009).
- A release publishes only the bytes that were tested: the workflow builds again and compares (SCION-QUALITY-RELEASE-R010).
- A host can pack a running connector's prompts again. The connector serves the blueprint of each of its prompt files
  in the prompt's `_meta`; a prompt without one is left out and named in `refused_prompts`, and the rest is packed
  (SCION-CONNECTOR-CONTROL-R970). A connector must be built on 0.18.0 for its prompts to be packed.
- `scion_sdk.http.paths.join_url(base, path)` gives a URL with the base's scheme, host and port that lies below the
  base path, or refuses `INVALID_ARGUMENT`; `path_segment(value)` gives exactly one path segment. A connector that
  joins with `urljoin` is not covered by the path check until it uses `join_url` (SCION-CONNECTOR-CONTROL-R972).
- A tool can declare a class function (`effect_by_call`): a read or write call of a destructive tool then needs no
  approval. A tool declares its consequences (`CONSEQUENCES`, or meta `scion/consequences`); any consequence of a call
  needs an approval, and so does a destructive step inside a call that was judged lower (SCION-CONNECTOR-CONTROL-R973,
  R974).
- A refusal that a tool raised reached the caller of a served connector as plain text. It now keeps its code. Only a
  refusal that promises that nothing happened is a protocol error with `stage` `before_effect` (the gate, or a tool
  through `refuse_untouched`); any other refusal of a call above read is an error result with `reason` and
  `scion/effect`. A preview states `read`. The connector test kit runs a connector's own server over HTTP through the
  approval path (SCION-CONNECTOR-CONTROL-R980).
- A package beside a connector, such as its tests, is not taken for the connector any more
  (SCION-CONNECTOR-CONTROL-R019.1).
- The conformance checks of a connector run in one process of their own. It starts with an empty environment, an empty
  home and test values for the settings that the connector reads, so no real address and no real secret is in reach.
  Before, a check ran in the test process: code in a hook of a connector could reach the backend that the caller's
  environment named. A connector's fixtures and variables no longer act on the checks. A Python connection, a name
  lookup and a new process are refused there as well. A connector that wraps its operation tools fails the check, and
  nothing is called (SCION-CONNECTOR-CONTROL-R980).
- `build_path` encodes `/`, `?`, `#` and `%` in a value as data instead of refusing them; build each path from a literal
  template with it. `join_url` also refuses `?` in a path (use `params`), and `follow_link` follows a next-page link on
  the same host (SCION-CONNECTOR-CONTROL-R966, R972). A built path starts with exactly one slash and keeps `:`
  and `@` as written.
- A request address with a `#` is refused like a dot segment, and `join_url` refuses it too: a `#` from an argument
  would cut off the rest of the address. A `?` from an argument is only kept out by building the path with
  `build_path`, which now takes `{+name}` for a value whose slashes are real (SCION-CONNECTOR-CONTROL-R965, R966).
- `params_json` may no longer repeat a typed argument of its tool; the call is refused `INVALID_ARGUMENT` naming the
  key (SCION-CONNECTOR-CONTROL-R971).
- Ingest through `connect_ingest` works again; update from 0.17.1. A binding with a contract was
  refused since 0.9.0, and every binding since 0.12.0, because the transport had no tenant and the
  check before the batch could not run. Run a full ingest once to bring in what was missed
  (SCION-CONNECTOR-CONTROL-R978).
- A connector no longer passes a contract digest; a binding that does is refused. The check before a batch compares the
  connector version where the identity may read the pack head; the engine judges the records at the write
  (SCION-CONNECTOR-CONTROL-R978).
- A field that the pack does not declare is not stored by the engine unless `strict_schema` is set. The receipt and the
  sync report now count such fields by name, a warning names them, and the connector test plugin fails on one
  (SCION-CONNECTOR-CONTROL-R978).
- A prompt `task` that is missing or not a slug is derived from the prompt name (SCION-CONNECTOR-CONTROL-R023).
- A resource derived from a tool with no ontology class no longer stops the pack; it gets no access contract and is
  named in `unmapped_resources` (SCION-CONNECTOR-CONTROL-R979).
- Mapping references are `connector:<connector>#mappings/<record type>`, the form the engine resolves.
- A tool that calls tools of its own server is no longer refused with `recovery_unavailable` on the second inner call.
  It runs under the approval and confirmation of the client's call and asks for neither again; a payment is still asked.
  An inner tool that declares more than the client's tool (destructive, or an owner approval) is refused before it runs
  (SCION-CONNECTOR-CONTROL-R969).
- HTTP 409 and 412 are the refusal `CONFLICT`, no longer `UPSTREAM_UNAVAILABLE`: repeating a conflicting write is
  wrong (SCION-CONNECTOR-CONTROL-R940).
- A `requests` session passed to `ResolvedTLSProfile.configure_requests_session` refuses a request path with a dot
  segment too (SCION-CONNECTOR-CONTROL-R965).
- Every client the SDK builds refuses, with `INVALID_ARGUMENT` and before it sends, a request path with a dot segment,
  also percent-encoded, encoded twice or written with a backslash. The query is not read, and a `?` that came from a
  value cannot be told apart, so build such paths with `scion_sdk.http.paths.build_path`, which makes one escaped
  segment of each value (SCION-CONNECTOR-CONTROL-R965, R966).
- A generated tool always has a result for a call that ran: an answer of another shape is carried as `result`, and an
  answer that cannot be shaped after a write says the call was sent (SCION-CONNECTOR-CONTROL-R967).
- A generated REST connector escapes each path argument, returns list, scalar and text answers, and produces the
  refusal codes its contracts declare; its tests drive the client it is served with
  (SCION-CONNECTOR-BUILDER-R051, R052, R053).
- `scion-connector check` also runs the repository's tests and the fleet effect gate, and fails when the gate is not
  installed (SCION-CONNECTOR-BUILDER-R054).
- A brief can send an API key in a header, `key_header` (SCION-CONNECTOR-BUILDER-R055).
- A base install, without the `mcp` extra, starts pytest again: the SDK's pytest plugin imported the MCP package when it
  loaded, so every test run failed. The `tools` artifact kind and `scion-connector --help` load without the extra too
  (SCION-CONNECTOR-CONTROL-R014.17).
- A generated connector passes the connector effect gate: every operation or command that is not a read carries
  `@destructive_operation` and is served destructive, the client classes are declared under `<package>/api/`, `EFFECTS`
  states `read` for every read, and the wrapped connector's refusal tool returns a typed model
  (SCION-CONNECTOR-BUILDER-R015.3).
- `--regenerate` never overwrites a hand-filed file of the generated `api` package: `api/__init__.py` stays as filed,
  and a hand-filed client module or `api.py` refuses with `REGENERATE_HAND_FILED`
  (SCION-CONNECTOR-BUILDER-R036).
- `scripts/release_build.sh <commit> <out-dir>` builds the wheel and sdist from `git archive <commit>` and
  `scripts/check_distribution_files.py` fails a distribution that holds an untracked file such as bytecode
  (SCION-QUALITY-RELEASE-R008).
- The routed test site takes a `clock`, and `check_web_source` takes `arrival_times`, so a connector checks request spacing
  on the virtual clock its rate limiter uses (SCION-SOURCE-INGEST-R005.40.2).
- A peer edge of `workload-inventory-link`, `network-edge-link`, `media-library-link`, `robot-device-link` and
  `identity-alias-links` emits its contract's own relationship (`hasHostKey`, `hasHostnameKey`, `hasMediaKey`,
  `hasDeviceKey`, `hasAliasKey`) instead of `hasLinkKey`, so a shared key derives the property of its own contract only. A
  declaration that still names `hasLinkKey` for such a peer is refused; needs medulla 3.3.6 (SCION-SOURCE-INGEST-R926.3).
- `EngineCompute.select_algorithms` reads the engine's typed SPARQL result (variables and typed terms) instead of an
  untyped list of dicts, so ontology-driven algorithm selection works against the 3.3.6 client (SCION-CONNECTOR-CONTROL-R014.23).
- The routed test server stamps a request when its connection arrives, so the web-source conformance spacing check does
  not depend on handler thread scheduling (SCION-SOURCE-INGEST-R005.40.2).
- The engine capability check names what the medulla 3.3.6 client exports, so it no longer refuses `DescribeContract`,
  `VerifySourceQueryApproval` and `MeetingTranscriptRevision`, which the engine serves (SCION-CONNECTOR-CONTROL-R045.13).
- A `SKILL.md` nested under a skill's folder (a scaffold template in its assets) is no longer captured as a skill of its own, so a
  pack of such a skill builds.
- The shipped core catalog is regenerated for the medulla 3.3.6 engine (1583 classes, 914 properties) and records the medulla commit it
  was read from, so connectors are validated against the ontology the engine loads. `scripts/gen_core_catalog.py` follows the moved
  schema-sources crate and takes `--rev` and `--release`.
- The SDK's own ontology pack no longer has orphan classes: the access-contract classes extend `Specification` and the lifecycle
  guards (and generated guards) extend `Policy`, so the engine accepts the pack at provisioning (SCION-CONNECTOR-BUILDER-R011.8).
- A schema over the engine's bound no longer stops a pack build. The captured
  pack names it with its size in `unprojected_schemas` (SCION-CONNECTOR-CONTROL-R999.4).
- A merge method without `owner_approval_required` no longer stops the start. Its
  tool needs the owner's approval, and `scion-connector check` refuses it.

## 0.17.1

### Fixed

- A connector that declares a link contract edge serves its `connector://resources` declaration again: the resource
  re-validates only the fields the declaration set, so a contract edge no longer carries its default target fields
  (SCION-SOURCE-INGEST-R926.3).
- Each link contract accepts the record types connectors actually declare, matched exactly and case-sensitively
  (SCION-SOURCE-INGEST-R926.1).
- No key is minted from a value that names no real thing: a URL without a network host, a loopback or unspecified
  address, a placeholder word, an all-zero hardware address or digest, or a no-reply mailbox refuses that one edge
  with `LINK_KEY_INVALID` (SCION-SOURCE-INGEST-R926.7).
- `person_key` strips a `mailto:` scheme (SCION-SOURCE-INGEST-R926.13).

### Changed

- `repository_key` keys only an `owner/name` path on a host listed in `LINK_FORGE_HOSTS`; with no hosts configured
  it mints no repository key (SCION-SOURCE-INGEST-R926.14).
- An incident id that is not a shared change-management number is namespaced by its emitting system,
  `incident:<system>:<id>`, through the new contract-edge `key_namespace` (SCION-SOURCE-INGEST-R926.5).

### Added

- An edge path selects one list entry by a field: `field[key=value].leaf` (SCION-SOURCE-INGEST-R926.3).

## 0.17.0

### Added

- Cross-connector link contracts: `scion_sdk.links` (`LinkContract`, `LINK_CONTRACTS`, `get_contract`,
  `normalize_key`, `make_normalizer`) and the 16 shipped contracts with their key functions and recorded
  fixture pairs (SCION-SOURCE-INGEST-R926.1 to R926.20).
- `EdgeSpec.contract` and `EdgeSpec.role` mint the shared `linkkey:<contract>:<key>` node; certification reports
  `link_edges` verdicts; a source report counts refused link keys (`link_refusals`, `link_refusal_samples`)
  (SCION-SOURCE-INGEST-R926.3, R926.4, R926.21).
- The core catalog's object properties (`declared_properties`, `resolve_property`) and the generated core
  catalog for connector parent selection.
- The Kerberos SPNEGO Negotiate auth helper (SCION-CONNECTOR-CONTROL-R028.4.1).

### Changed

- The connector client built by `client_factory` raises a stable refusal on an error status after its retries:
  429 `RATE_LIMITED`, 400 and 422 `INVALID_ARGUMENT`, 401 and 403 `UNAUTHORIZED`, other statuses `UPSTREAM_UNAVAILABLE`,
  timeouts `TIMEOUT` (SCION-CONNECTOR-CONTROL-R940). A connector that read an error reply as data now receives the
  refusal; one that maps declared error statuses must catch `HttpStatusError`.
- A source's `id_field` is read as a dotted path, and each source keeps its own field map; sources of one record
  type that disagree no longer share a record-type mapping, so a reference to that type refuses
  (SCION-SOURCE-INGEST-R927, R928).

### Fixed

- A GraphQL mutation retries only with a caller idempotency key.
- The extraction worker reads the unit's text and the engine's slice through the engine client.

## 0.16.0

### Added

- `scion_sdk.exceptions.RefusalError(reason, message)`: a connector raises its declared refusal and the caller
  receives the stable code, `"<reason>: <message>"` and `data={"reason": <reason>}`, not a plain
  `-32602 Invalid params` (SCION-CONNECTOR-CONTROL-R025.9).
- Runner jobs for ontology extraction, derived text and induction (SCION-SOURCE-INGEST-R921, R922, R923).
- A portable ontology schema codec with closed refusal codes (SCION-CONNECTOR-CONTROL-R936).
- The inference KV session applies the engine's promotion plan (SCION-CONNECTOR-CONTROL-R937).
- Signing-key rotation envelopes and a FIPS 204-class post-quantum transition window
  (SCION-CONNECTOR-CONTROL-R901.7, R901.8).
- The geospatial live-feed family: records, hint resolution, and its honesty and ethics refusals
  (SCION-SOURCE-INGEST-R018, R018.1).

### Fixed

- The extraction prompt carries the unit's source text, and a fact is kept only when it cites a span of that
  text (SCION-SOURCE-INGEST-R921.1, R921.3).
- The geospatial contract carries the seam's wire shape, refusals and owners.
- The signing rotation and post-quantum environment reads are declared.

## 0.15.1

### Changed

- The base install requires `httpx>=0.29.0` again. 0.15.0 held the floor at 0.28.1 because the arbora consumer
  installed a Telegram client that capped `httpx` below 0.29; arbora now takes `httpx` through `scion-sdk`, so
  the hold and its dependency exception are gone.

## 0.15.0

### Added

- The `agents` and `acp` extras pin the pydantic-ai stack once, and capability extras (`workspace`,
  `validation`, `system`, `terminal`, `graph`, `browser`, `media`, `observability`, `testing`,
  `testing-randomized`, `lint`, `release`, `docs`, `dataframes`) declare every shared dependency once at its
  newest release (SCION-CENTRALIZED-CAPABILITIES-R058, R059).
- Every fixture-fleet profile serves the scion-sdk release evidence (SCION-CONNECTOR-CONTROL-R932.1).

### Changed

- External dependency floors lift to the latest releases. `yfinance` stays below 1.8, which needs a `cffi`
  that `ccxt` excludes; the hold is recorded under the dependency exceptions of the centralized-capabilities
  research.
- The pinned import graph and its provenance are re-recorded for the new lock.

### Fixed

- The changelog carries the 0.14.2 section its version bump lacked, and the recorded import graph matches the
  lock again.

## 0.14.2

### Fixed

- A declared record class decides redaction before a field subject, so a web page entity keeps its location
  fields redacted while an unclassified endpoint record keeps its endpoint URL.
- Person names are classified by the owning record's semantic type, and organizational and infrastructure URLs
  stay unredacted.
- A dry-run preview of a destructive tool needs no approval.

## 0.14.1

### Fixed

- A connector served over a network transport with an auth provider no longer refuses to start. The build-time
  secret-redaction scan listed tools through the served-security middleware and was refused as an anonymous
  caller (`access denied: authenticated identity is required`); it now reads the tool list directly.
- The call ledger keys a request by tenant, session and request id. A JSON-RPC id is only unique within one
  client's session, so a second session's first call was refused with `recovery_unavailable`.
- Secret redaction keeps a typed refusal an error (`is_error`) and passes an input-required confirmation round
  trip (`InputRequiredToolResult`) through untouched, so a client that can confirm is asked and the call resumes.

## 0.14.0

### Added

- `scion_sdk.machine`: one helper links a connector record to the machine it describes.
  `observes_machine(record_id, kind, raw)` builds the `observes` relationship to the key anchor of a
  machine key (`uuid`, `serial`, `bmc` or `host`); `machine_key_anchor` returns the anchor id the engine
  derives; `OBSERVES_RELATION` declares the relation on a connector resource; `MachineKeyRefused`
  carries the kind and the reason (`malformed`, `placeholder` or `empty`) of a refused key
  (SCION-CENTRALIZED-CAPABILITIES-R057). The anchor id is derived by the engine wheel's
  `machine_key_ref`, never recomputed in the SDK.

## 0.13.2

### Fixed

- The runner reads a release's pinned digests from the `release_record` text property the engine's
  `RecordRelease` stores. It read a top-level `artifact_digests` property the engine never writes, so
  every recorded release refused with `RELEASE_PIN_MISSING`. It also decodes the MessagePack bytes the engine
  answers a node read with (SCION-CONNECTOR-CONTROL-R650.1.4).

## 0.13.1

### Fixed

- The wheel content digest ignores `uv_cache.json`, an installer file `uv` writes into `.dist-info`. A connector
  installed with `uv` reported a different digest from its wheel, so the runner refused it with
  `RELEASE_DIGEST_MISMATCH` (SCION-CONNECTOR-CONTROL-R650.2).

## 0.13.0

### Changed

- Connector releases are no longer key-signed. A connector serves the content digest of the wheel it
  runs from at `connector://release`, and the runner refuses it unless that digest is among the digests
  the release pipeline recorded in the engine's sealed release record (SCION-CONNECTOR-CONTROL-R650).
  The refusal codes are `RELEASE_DIGEST_UNREPORTED`, `RELEASE_EVIDENCE_INVALID`,
  `RELEASE_PIN_UNAVAILABLE`, `RELEASE_PIN_MISSING` and `RELEASE_DIGEST_MISMATCH`.
- `connector-release-digest` replaces `connector-release-sign`. `default_services` takes
  `release_pins` and otherwise reads the pins through the verified engine client.

### Removed

- The release signing, key lock and identity modules, `RunnerSettings.release_lock`, and the
  `release.json` file a signed wheel carried. There is no compatibility path.

## 0.12.1

### Fixed

- `rdflib` is a base dependency. The Linked Data client is exported from `scion_sdk.transports` and used
  by ingest, so a base install failed to import them without the `integrity` extra, and the release
  consumer gate failed on every pinned consumer. The `integrity` extra remains. 0.12.0 was tagged but
  never published.

## 0.12.0

### Added

- Host service and log provider interface: `HostServiceProvider`, the closed `HOST_SERVICE_ADAPTERS`
  table for Linux, macOS and Windows, and `HostServiceError` with redacted log lines
  (SCION-CENTRALIZED-CAPABILITIES-R056).
- Transport clients for Linked Data resources, SPARQL, entity reconciliation and an approved SQL client,
  with engine verification at every boundary.
- Connector control: environment declarations exported from a static census, the connector pack
  contract authored as Turtle, the connector seed graph served with digest metadata, operation
  descriptors and the scope registry in the handshake, caller-scoped tool context and call receipts,
  a registry of admitted connector transports, and a fleet census receipt.
- Runner and adapters: paper intake dispatch with citation edges, harness-session sync over the
  approved manifest, validated media tags, EVM trade log decoding, a delta repository index, and
  signed release verification with component health.
- Write-back: wallet prepare-then-sign with proof evidence, and wallet-proof sinks that verify an
  envelope through the engine trust record.
- Scoped credential provider boundary and a PKCE auth manager.

### Changed

- The MCP tool contract fingerprints use the SDK-owned labels `scion-sdk:mcp-tool-contract` and
  `scion-sdk:mcp-tool-contract-compat` (SCION-CONNECTOR-CONTROL-R067.3). Recorded pins are recomputed;
  the fleet recertifies against them.
- The rollout command moved to the testing layer.

### Fixed

- The agent card derives its streaming capability from the wired storage.
- Unauthenticated MCP calls run in the anonymous tenant scope.

## 0.11.3

### Fixed

- The condensed-tool finding no longer flags an upstream request body field named `action` that is a
  tagged union: object variants plus a unit variant serialized as a bare string. A union with any
  object variant is a payload, not an operation selector; local `$ref`s in the tool schema are
  resolved first. A scalar `action`, or a union of scalars, is still a condensed tool
  (SCION-CONNECTOR-CONTROL-R916.4).

## 0.11.2

### Fixed

- A connector pack's prompt entries are canonical prompt blueprints, which the engine requires
  (MEDULLA-DECISION-ENGINE-R814.8). Each entry is the connector's declared blueprint file, read by the
  loader the serving path uses, with `schema_version`, `task`, `type` and `source` completed from
  provenance when the file omits them (SCION-CONNECTOR-CONTROL-R023).
- The pack build refuses a served prompt that has no declared blueprint file, a capture-shaped body and
  any file that breaks a blueprint rule, naming the prompt and the field paths. The old capture document
  is removed with no compatibility path (SCION-CONNECTOR-CONTROL-R024).

## 0.11.1

### Fixed

- The condensed-tool finding looks for an `action` that selects an operation (a string or enum);
  an `action` that is the upstream API's own object payload no longer counts as routing
  (SCION-CONNECTOR-CONTROL-R916.4).
- A `connector_sources` entry may name a tool the connector declares in `UPSTREAM_TOOLS`: the
  declaration builder and the conformance `connector_sources` check now accept the declared
  upstream names next to the registered tools, so a proxy connector no longer fails with
  "declares unknown tool" (SCION-CONNECTOR-CONTROL-R916.9).
- The rendered surface contracts are written with prefixed names and served in self-contained
  shards (`contracts.ttl`, `contracts-2.ttl`, ...) of at most 1.5 MB, so a connector with hundreds
  of tools stays under the connector pack's 2 MiB body bound (SCION-CONNECTOR-CONTROL-R916.3).

## 0.11.0

### Changed

- Every vocabulary the SDK publishes now lives under one ontology base, defined once in
  `scion_sdk.ontology_namespaces`. Consumers derive their namespace constants from that
  module instead of hand-typing IRIs. The namespaces changed, so this is a minor release.
- The release consumer gate keeps a consumer's scion-sdk extras when it installs the candidate
  wheel, and records real-run evidence.

### Added

- `UpstreamTool` and the `UPSTREAM_TOOLS` tuple in a connector's contracts module: a proxy
  connector declares the tools its upstream serves, and the surface check treats each as
  served and validates its name, description, input schema and destructive flag
  (SCION-CONNECTOR-CONTROL-R916.9).

## 0.10.2

### Added

- `scion_sdk.mcp.destructive`: the one destructive-operation declaration and guard. A
  hand-written action-routed tool declares its destructive actions with
  `destructive_actions(*actions)`; each becomes a per-action tool with the MCP
  `destructiveHint` annotation and the standard `confirm` argument, and a call is refused
  unless the live caller confirmed it. `SCION_ALLOW_DESTRUCTIVE` is the single operator
  setting for unattended use. A served client method declares itself with
  `destructive_operation` (SCION-CONNECTOR-CONTROL-R930).

## 0.10.1

### Added

- A GraphQL query error now carries a closed `category` (`not_found`, `forbidden`,
  `invalid_input`, `conflict`, `server_error` or `unknown`) and an `error_count` on
  `GraphQLExecutionError` and its `payload()`. The category comes from `extensions.code`,
  else the HTTP status, else an optional connector-supplied `error_classifier` on
  `GraphQLClient`. Server message text is still never returned or logged
  (SCION-CENTRALIZED-CAPABILITIES-R006.6).

## 0.10.0

### Added

- `scion_sdk.connector_lifecycle`: the connector lifecycle as one explicit state machine
  (`Unconfigured`, `CredentialsPending`, `Warming`, `Ready`, `Degraded`, `Backoff`,
  `Stopped`) with one `transition` function and the typed `LifecycleTransitionRefused`
  (SCION-CONNECTOR-CONTROL-R917.1, R917.2, R917.5).
- `CircuitBreaker` in `scion_sdk.resilience`: `Closed`, `Open` and `HalfOpen`, a typed
  `CircuitOpen` before any network call, and `RetryPolicy(breaker=...)`
  (SCION-CONNECTOR-CONTROL-R918).
- `scion_sdk.state_machine`: `StateMachineDescriptor`, `next_state`,
  `StateTransitionRefused` and `render_state_machine_turtle` for connectors that declare the
  lifecycle of an external record (SCION-GOVERNED-WRITEBACK-R007.1, R007.2, R007.4).
- `WebSocketStreamAdapter.state` with `retry()`; `StreamTransitionRefused`
  (SCION-REPOSITORY-TRANSPORT-R008).

### Changed

- Breaking, hard cutover (`SCION-CENTRALIZED-CAPABILITIES-R045`): `create_http_client` and `create_async_http_client` are one `build_http_client(options, async_=False)`; `configure_oauth_proxy` and `configure_oidc_proxy` are one `configure_proxy(inputs, flow)`; the four repeated write-back sink `_run` bodies are a `passes` table run by `run_sink`. The old names are removed with no alias; update imports.
- Breaking, hard cutover (`SCION-CENTRALIZED-CAPABILITIES-R046`): the layered unit moves ship with no alias. One line per unit, old path to new path; update imports:
  - `scion_sdk.credentials.provider_profile` → `scion_sdk.auth.provider_profile`.
  - `scion_sdk.credentials.source` → `scion_sdk.auth.source_credentials`.
  - `scion_sdk.testing.successor_parity` → `scion_sdk.certify.successor_parity`.
  - `scion_sdk.certify.rollout` → `scion_sdk.testing.rollout`.
  - `scion_sdk.certify.pack_cli` → `scion_sdk.testing.pack_cli` (never released under the old path).
  - `scion_sdk._connector_decl` → `scion_sdk.connector._decl`.
  - `scion_sdk._connector_serve` → `scion_sdk.connector._serve`.
  - `scion_sdk._connector_metadata` → `scion_sdk.connector_identity._metadata`.
  - `scion_sdk._contract_fields` → `scion_sdk.contract_fields`.
  - `scion_sdk.data_prep._classification` → `scion_sdk.data_prep.classification`.
  - `scion_sdk.ports.decide_runner` → `scion_sdk.decide.runner`.
  - `scion_sdk._embedding_providers` → `scion_sdk.embeddings._providers`.
  - `scion_sdk._extras` → `scion_sdk.extras`.
  - `scion_sdk._lock_unavailable` → `scion_sdk.file_lock._unavailable`.
  - `scion_sdk._file_lock_windows` → `scion_sdk.file_lock._windows`.
  - `scion_sdk.http._bounded_provider` → `scion_sdk.http.bounded_provider`.
  - `scion_sdk.http.support` → `scion_sdk.httpsupport.api_client`.
  - `scion_sdk.http.support_mixins` → `scion_sdk.httpsupport.api_client_mixins`.
  - `scion_sdk.http.support_rate` → `scion_sdk.httpsupport.api_client_rate`.
  - `scion_sdk.runner.backoff` → `scion_sdk.ingest.backoff`.
  - `scion_sdk.ingest._stream_checkpoint` → `scion_sdk.ingest.stream_checkpoint`.
  - `scion_sdk.certify.fingerprints` → `scion_sdk.manifest.fingerprints`.
  - `scion_sdk.ingest.for_each` → `scion_sdk.manifest.for_each`.
  - `scion_sdk.artifacts.resource_derivation` → `scion_sdk.manifest.resource_derivation`.
  - `scion_sdk.artifacts.resource_descriptor` → `scion_sdk.manifest.resource_descriptor`.
  - `scion_sdk.artifacts.resource_descriptor_model` → `scion_sdk.manifest.resource_descriptor_model`.
  - `scion_sdk.ingest.sources` → `scion_sdk.manifest.sources`.
  - `scion_sdk._platform_paths` → `scion_sdk.paths._platform`.
  - `scion_sdk._payment_guard` → `scion_sdk.payments._guard`.
  - `scion_sdk._payment_models` → `scion_sdk.payments._models`.
  - `scion_sdk.writeback.models` → `scion_sdk.ports.writeback_models`.
  - `scion_sdk._privacy_urls` → `scion_sdk.privacy._urls`.
  - `scion_sdk.ports.connector_registry` → `scion_sdk.runner.connector_registry`.
  - `scion_sdk._stream_bus` → `scion_sdk.streaming._bus`.
  - `scion_sdk._stream_types` → `scion_sdk.streaming._types`.
  - `scion_sdk._stream_websocket` → `scion_sdk.streaming._websocket`.
  - `scion_sdk._surface_agents` → `scion_sdk.surface_contracts._agents`.
  - `scion_sdk._surface_complete` → `scion_sdk.testing.surface_draft`.
  - `scion_sdk._turtle` → `scion_sdk.turtle_reader`.
  - `scion_sdk._utc_records` → `scion_sdk.utc_records`.
  - `scion_sdk._version` → `scion_sdk.version`.
  - `scion_sdk.mcp._dispatched_tool` → `scion_sdk.mcp.dispatch_lookup` (in 0.18.0; the private module was never released).
- `connector_tool` and `triage_event` in the decide helpers are one
  `bounded_choice(question_id, ...)` (SCION-CENTRALIZED-CAPABILITIES-R046).
- The surface-drafting command is `python -m scion_sdk.testing.surface_draft complete <package>`; the old `python -m scion_sdk._surface_complete` form is gone (SCION-CENTRALIZED-CAPABILITIES-R046).
- `ConnectorHealth.lifecycle_state` replaces `credentials_ok`; `/health/ready` answers 200 only
  when every connector is `Ready`, so a connector that has not proven a cycle is not ready.
- `WebSocketStreamAdapter.connect` outside `Idle`, `listen` outside `Open` and a second
  `disconnect` raise `StreamTransitionRefused`.

## 0.9.1

### Fixed

- The standard error handler no longer turns a typed refusal into `-32603 Internal error`.
  A `ToolError` a tool raised on purpose, a `PermissionError` subclass, and an exception that
  names an integer `code` and a string `reason` reach the caller with their message and code;
  only an unexpected exception is an internal error (SCION-CONNECTOR-CONTROL-R025.8).

## 0.9.0

### Added

- `scion_sdk.surface_contracts`: tool-use contracts, surface links, data locations and
  business roles declared in `connector_contracts.py`, served as
  `ontology://<connector>/contracts.ttl` with a vocabulary whose classes extend core
  classes (SCION-CONNECTOR-CONTROL-R916.1 to R916.3).
- `surface_findings` and `python -m scion_sdk.testing.surface_check <package>`; the
  conformance plugin runs the new `surface_complete` check in every connector
  (SCION-CONNECTOR-CONTROL-R916.4, R916.5).
- `python -m scion_sdk.surface_contracts complete <package> [--write]` drafts the
  missing contracts, links, locations, roles and prompts of an existing connector
  (SCION-CONNECTOR-CONTROL-R916.7).
- Prompts carry an `agent` definition in their served meta and are validated by
  `prompt_agent_findings` (SCION-CONNECTOR-CONTROL-R916.8).

### Changed

- Every connector now needs a complete surface declaration to pass conformance.

## 0.8.2

### Fixed

- A bound exchange no longer appends its staging trees to a sandbox side whose flag is
  `None`; 0.8.1 refused such a declaration at load (SCION-CONNECTOR-CONTROL-R914.13).

## 0.8.1

### Fixed

- `SandboxRoots` flag names may be `None` for an upstream whose CLI has no root flags;
  the loader passes none, and roots on a flagless side refuse with
  `UPSTREAM_DECL_INVALID` (SCION-CONNECTOR-CONTROL-R914.2).

## 0.8.0

### Added

- `scion_sdk.storage`: one storage backend protocol with S3-compatible, two hosted
  cloud object stores, local filesystem and a new WebDAV backend; a store registry
  whose credentials are secret references only; endpoints pass the egress guard.
  Extras `storage-s3`, `storage-gcs`, `storage-azure`
  (SCION-CENTRALIZED-CAPABILITIES-R042).
- `scion_sdk.exchange`: the artifact exchange. Per-run staging directories, inputs
  from `exchange://<sink>/<key>` or `https` URLs, outputs published to every
  configured sink with signed URLs, MCP resource links and `scion/artifacts`
  metadata in tool results, size limits, retention and optional lineage records
  (SCION-CENTRALIZED-CAPABILITIES-R043).
- `UpstreamDecl.exchange`: a declared upstream runs each call through the exchange
  (SCION-CONNECTOR-CONTROL-R914.13).

## 0.7.1

### Added

- A connector can declare upstream MCP servers as data and serve them behind its own
  server: namespaced `<namespace>_<tool>` proxies, fail-closed stdio roots, credentials
  and TLS by reference only, pooled lifecycle with a restart circuit (#589).

## Unreleased

### Changed

- The SDK requires `medulla>=3.3.5,<4.0.0` and follows its client contracts. The in-memory
  conformance sink builds `SourceIngestionReceipt` with `classes`, `governance`, `report`
  and `stream_object_id`.

### Fixed

- A destructive tool called by a client that did not advertise elicitation no longer
  fails the call at the protocol level ("Elicitation not supported", surfaced by hosts
  as "failed to connect"). Every destructive generated tool takes an explicit
  `confirm` flag, `dispatch_async` and `ctx_confirm_destructive` take the same flag, and
  an unconfirmed call from such a client returns a named refusal that points at
  `confirm=true`. Works with or without authentication, on stdio and HTTP
  (SCION-CONNECTOR-CONTROL-R026.1).

## 0.6.4

### Fixed

- The SDK is Windows-portable. `library_state.file_lock` uses the shared
  `scion_sdk.file_lock` primitives instead of a module-level `import fcntl`; the OAuth
  token store no longer needs `os.fchmod`, `O_NOFOLLOW` or `O_NONBLOCK` (it refuses
  symlinks by path check instead); TLS runtime roots fall back to the login name when
  `os.getuid` is missing; paper artifact and bookmark reads fall back from `dir_fd` to
  resolve-confine-refuse-symlink via the new `scion_sdk.adapters.safe_dir`
  (SCION-CONNECTOR-CONTROL-R034.1).

## 0.6.3

### Fixed

- The MCP rate limiter runs after the actor binding and keys on the bound actor, so
  stdio and every HTTP mode share one middleware stack and one identity decision. The
  trusted local principal (`SYSTEM_ACTOR`: stdio, in-process, `--auth-type none`) is not
  throttled; other principals keep 10 requests/s, burst 20, each in their own bucket
  (SCION-CONNECTOR-CONTROL-R025.6).
- New `scion_sdk.privacy.sanitize_tool_response` redacts only secrets from tool results
  and errors and keeps local paths visible; connectors use it instead of
  `sanitize_for_persistence` for responses (SCION-CONNECTOR-CONTROL-R025.7).

## 0.6.2

### Fixed

- `--auth-type none` (or `AUTH_TYPE=none`) over streamable HTTP starts and serves, on
  loopback or any address; a non-loopback listener logs one warning. Every request is
  `SYSTEM_ACTOR`, the same principal as stdio. An unset auth type still refuses HTTP
  (SCION-CONNECTOR-CONTROL-R025.3).
- One token-to-actor resolution (`actor_binding.token_actor`) serves both the request
  binding and the served security profile. A token without a tenant claim is in its
  issuer's tenant, so an IdP client-credentials token is no longer refused with an
  opaque `access denied`; refusals now read `access denied: <reason>`
  (SCION-CONNECTOR-CONTROL-R025.2, R014.18).
- `CONNECTOR_PRINCIPAL_GRANTS` entitles a token principal by config
  (SCION-CONNECTOR-CONTROL-R025).

## 0.6.1

### Fixed

- A server started with `--auth-type none` binds `SYSTEM_ACTOR` to every HTTP request,
  the same as stdio, so a no-auth deployment behind a gateway reaches its resources
  again. `ANONYMOUS_ACTOR` stays for a tokenless request to a server with auth
  configured. The auth mode comes from the network serving config
  (SCION-CONNECTOR-CONTROL-R025.3).
- Entitlement refusals name their cause: `anonymous_caller`, `authentication_required`,
  `tenant_required` or `not entitled to <namespace>:<resource>`. New
  `scion_sdk.entitlements.require_entitled` raises `EntitlementError` with that reason
  (SCION-CONNECTOR-CONTROL-R025).

## 0.6.0

### Changed

- **Breaking (0.6.0):** the import package moves from `agent_connector_sdk`
  to `scion_sdk`. Each entry-point group now starts with `scion_sdk.`. The pytest plugin
  is `scion_sdk.testing.plugin`. The pyproject table is `[tool.scion_sdk]`. The bundled
  skill is `scion-sdk-development`. Config lives in `$XDG_CONFIG_HOME/scion-sdk`.
  No alias module exists. Wire identifiers keep their values: the access ontology IRI,
  the tool-contract fingerprint domains and the problem-type URN prefix.

- `current_actor()` needs no prior `use_actor(...)` call. With no bound actor, it
  resolves the caller from the request transport. A request without HTTP gets
  `SYSTEM_ACTOR`. An authenticated HTTP request gets its token actor. An unauthenticated
  HTTP request gets `ANONYMOUS_ACTOR`. Remove any `use_actor(SYSTEM_ACTOR)` bootstrap.
  `use_actor` stays as an explicit override (SCION-CONNECTOR-CONTROL-R025.5).

- The OAuth file store now uses complete-key digests. Its old filenames
  collided, so existing file-store users must sign in again.

- Manual OAuth completion now requires the complete redirect URL. A raw code
  has no state binding and is refused.

### Removed

- The `agent-connector-sdk` forwarder distribution (`compat/`) and its build and publish
  jobs are gone. Depend on `scion-sdk>=0.6.0,<0.7.0` directly.
- `scion_sdk.paths` no longer reads `GRAPH_OS_CONFIG_DIR`, `AGENT_UTILITIES_CONFIG_DIR`, `~/.config/graph-os` or `~/.config/agent-utilities`; the platform config lives under `ARBORA_CONFIG_DIR` / `~/.config/arbora` only. `legacy_platform_config_dir(s)` are removed.

## 0.5.5

### Added

- Declared sources carry edges (SDK-SOURCE-INGEST-R004.36). `EdgeSpec` and
  `IngestSourceSpec.edges` declare, in `source_meta(edges=...)`, the
  relationship from each record to the record a reference field names (owner,
  steward, assignment group, assignee). `SourceSyncRunner` emits the referenced
  target records and the relationships with the record batch. The pack
  ontology must declare each relationship as an object property whose domain
  is the source record type.

## 0.5.4

### Fixed

- `scion_sdk.artifacts.pack` no longer maps `manifest://` resources
  to `PackEntryKind.MANIFEST`, which `medulla` 2.27.6 removed. The SDK
  imported with `AttributeError` on a fresh install. A `manifest://` resource
  now has no pack entry kind and `build_content_pack` refuses it
  (SDK-CONNECTOR-CONTROL-R075.7).

### Changed

- The `medulla` floor is now `>=2.27.6`. The lock, the release pin and
  the pinned import-graph fixtures resolve `medulla` 2.27.6.

## 0.5.3

### Added

- `Connector` declares typed bootstrap hooks (SDK-CONNECTOR-CONTROL-R019.2):
  `tool_registry`, `action_tools` with `action_prefixes`, `inline_tools`,
  `routes` (`Route`), `readiness` (`Readiness` at `GET /ready`) and
  `content_root`. `build_server` applies each through the fastmcp API.
- `RegistrationContext` in `scion_sdk.connector_hooks`. It carries
  the server, the fleet name, the version and the parsed settings. It also
  carries the client factory and the authentication provider.
- `register_action_tools(mcp, entries, prefixes=...)` and a `prefix` argument
  on `split_action_tool`.
- `scion_sdk.config_mounts` holds the schema and the validation of
  `[[tool.pipelines.container.config_mounts]]` (SDK-CONNECTOR-CONTROL-R019.3).
  The `config_mounts` conformance check runs it.
- `ConnectorContentDirs.content`, the directory that holds the content kinds.

### Changed

- `Connector.extra_registrations` callables receive a `RegistrationContext`
  instead of the bare server, and `ingest_registration` returns such a
  callable. The pipelines central connector codemod migrates connector
  repositories, so no connector needs a hand edit.
