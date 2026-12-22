The one input of `scion-connector new`. Draft it with `scion-connector brief --openapi <url or file>` or write it by hand.

# The connector brief

One YAML document is the whole input: the creative `name` (the fleet name is
`<creative-name>-connector`, PIPE-CONNSPEC-R192), a `summary`, a `description` (the
package description: one sentence, one line, ending in a full stop, saying what
the connector reaches, with no quotation mark), the `kind`
(`rest`, `cli` or `mixed` — both recipe blocks, R030), the recipe block (`upstreams:` for REST, `cli:` for a CLI)
and the fleet `joins:` — at least three joins, at least two distinct other
fleet connectors, every record class joined, every join property ranging onto
a declared core class. The schema validates it; every violation refuses with
a stable refusal code naming the schema path, and a refused brief writes
nothing.

Before the brief renders, the overlap search reads the workspace manifest
(`--workspace`) and the core catalog: when an existing connector already
serves one of the brief's record classes or already covers the creative
domain, generation refuses with `OVERLAP_COVERED`, naming the covering
connector and offering the extension path — extend that connector instead of
scaffolding a new repository (owner rule: fewest connectors). A manifest that
does not load refuses with `OVERLAP_UNAVAILABLE`: the search refuses to
guess. Generic core classes (`Concept`, `Event`, `Observation`, …) are no
overlap signal: every connector may roll up onto them.

An upstream states `system`, the name a person knows the system by
(`system: Wikidata SPARQL endpoint`). The README and the settings name the
systems by it. Without it the builder writes the words of the prefix.

An upstream may declare typed record `sources:` (R020.16, R020.17). Each source
names its `record` class, the `list_operation` that lists the records, the
`id_field` (a key of `fields`; the source emits its response path, R035), the `fields` map from record field to response path and the
`records_path` of the list; an operation's optional `response` schema checks
every path, and a path the schema lacks refuses. A source with `instances:`
(one per jurisdiction, each with a `name` and optionally its own
`base_url_env`) repeats once per instance as `<prefix>_<record>_<instance>`.

```yaml
    sources:
      - record: {class: ParcelRecord, parent: Observation}
        list_operation: list_parcels
        id_field: parcel_id
        fields: {parcel_id: pin, zoning: attributes.zone}
        records_path: data
        instances: [{name: county_a}, {name: county_b, base_url_env: COUNTY_B_URL}]
```

A query argument is optional. Write `name!` for one that the system needs: without
the mark a caller can leave it out, and the call then fails or answers something
else. A body argument is required unless it is written `name?`.

An operation may also declare `fixed` constants (query parameters on a GET or
HEAD, body fields otherwise), a `content_type` of `text/csv` (decoded into typed
rows by its `columns` map of `int`, `float`, `bool` or `str`) or `text/plain`
(returned as `text`), and `guards:` — a numeric range (`min`, `max`), an enum
(`enum`) or a bounding-box area limit (`bbox_max_area`) on one argument — that
refuse with `INVALID_ARGUMENT` before any request (R024, R027, R028). Tool names
follow the SDK: a prefix an operation name already starts with is not doubled
(R026).

A CSV operation whose reply has prose around the table declares
`header: {skip: N}` or `{match: "<regex>"}` plus an optional `stop: "<regex>"`; a body
without the header refuses (R033). A CLI recipe declares one `command`, or named `binaries:` (each a `command` and
an optional `command_env`) with each vector naming its `binary`; a vector's
`report` (`junit`, or `json` with `cases`, `name` and `status`) makes a test runner
return one `pass`/`fail`/`error`/`skipped` verdict per case, read from the
report file only (R029).

An upstream's `auth` is `none`, `bearer` or `api_key`. An `api_key` upstream
names where its key goes: `key_header` for a request header, `key_param` for a
query parameter; prefer the header, because URLs reach server logs.

Each path argument is sent as one escaped segment: a value with `/`, a
backslash or `%`, and `.` or `..`, is refused with `INVALID_ARGUMENT`. A list,
scalar or text answer is returned as `result`.

A complete `kind: rest` brief:

```yaml
name: geo-alerts
summary: Public seismic and weather alerts over MCP.
description: Reads public seismic and weather alerts from one open alerts service.
kind: rest
upstreams:
  - prefix: quake
    auth: none
    record: {class: QuakeAlert, parent: Event}
    operations:
      - name: get_alert
        method: GET
        path: /alerts/{alert_id}
        summary: Read one alert
      - name: list_alerts
        method: GET
        path: /alerts
        summary: List the alerts
        query: [region:string]
joins:
  - question: Which alerts were observed by which stations?
    connectors: [quake-track, sky-audit]
    keys: the alert identifier and the station identifier
    owl: observedBy joins QuakeAlert onto core:Observation
    shacl: every alert is observed by at least one station
    uql: MATCH (a:QuakeAlert)-[:observedBy]->(o:Observation) RETURN a.id, o.id
    properties:
      - {name: observedBy, domain: QuakeAlert, range: Observation}
  - question: Which alerts concern which regions?
    connectors: [quake-track, tide-gauge]
    keys: the alert identifier and the region identifier
    owl: concernsRegion joins QuakeAlert onto core:Region
    shacl: every alert names the region it concerns
    uql: MATCH (a:QuakeAlert)-[:concernsRegion]->(r:Region) RETURN a.id, r.id
    properties:
      - {name: concernsRegion, domain: QuakeAlert, range: Region}
  - question: Which documents describe which alerts?
    connectors: [sky-audit, tide-gauge]
    keys: the document identifier and the alert identifier
    owl: describedBy joins QuakeAlert onto core:Document
    shacl: every document describes the alert it documents
    uql: MATCH (d:Document)-[:describedBy]->(a:QuakeAlert) RETURN d.id, a.id
    properties:
      - {name: describedBy, domain: QuakeAlert, range: Document}
```

A `kind: cli` brief keeps the same shape and replaces the recipe block with
`cli:` — one bounded, sandboxed vector per argument list:

```yaml
name: ngspice-batch
summary: Ngspice batch simulation vectors over MCP.
description: Runs bounded ngspice batch simulations and lists model cards.
kind: cli
cli:
  command: ngspice
  timeout: 30
  vectors:
    - name: run_batch
      arguments: [circuit, output]
      args: ["-c", "{circuit}", "-o", "{output}"]
      artifacts: ["*.raw"]
      record: {class: SimulationRun, parent: Artifact}
```

with the same `joins:` block as above. The generated tests drive
`httpx.MockTransport` (REST) or a fake executable (CLI) and assert the
operations, the bounds and the refusals; the ontology test asserts every join
property exists with a core range.

Each vector may state `effect: read` or `effect: write`. When omitted, a vector whose
name starts with a reading word (`get`, `list`, `search`, `read`, `fetch`, `find`, `query`, `count`, `ping`)
is `read` and any other is `write`; a `write` vector needs an approval reference. The
effect is written to `connector_contracts.EFFECTS` and appears in the README, where a
`write` vector is stated `destructive`: it can change another system
(SCION-CONNECTOR-CONTROL-R943).
