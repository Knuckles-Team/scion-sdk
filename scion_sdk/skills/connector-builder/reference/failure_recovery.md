# Failure recovery

| Failure | Cause | Recovery |
| --- | --- | --- |
| `scion-connector name` exits 2 | A lookup could not complete or the name is not `<creative-name>-connector` | Fix the name; never generate on a lookup that cannot complete (`NAME_LOOKUP_OFFLINE`) |
| `scion-connector new` refuses with `BRIEF_*` | The brief violates the schema; the refusal names the schema path | Fix the named path and regenerate; a refused brief writes nothing |
| `scion-connector new` refuses with `PARENT_UNDECLARED` | The record parent is not in the declared catalog of the pinned medulla release | Name a parent the catalog declares, or pass the full core IRI; never add a hand-written class list |
| `scion-connector new` refuses with `ONTOLOGY_PARSE` or `ORPHAN_CLASS` | A generated ontology does not parse or a class has no path to a declared class | The generator renders both from the brief; re-run, and report the renderer bug with the refusal text |
| `scion-connector new` refuses with `BRIEF_CONTRACTS_OVER_CAP` | The aggregated contracts module exceeds the 300-line KISS cap | Split the brief into two connectors; the aggregator is one module |
| `scion-connector new` refuses with `OVERLAP_COVERED` | An existing connector of the workspace manifest already serves the record classes or covers the creative domain | Extend the connector the refusal names — add the operations, sources and records there — instead of scaffolding a new repository (owner rule: fewest connectors) |
| `scion-connector new` refuses with `OVERLAP_UNAVAILABLE` | `--workspace` was not passed or the manifest does not load | The search refuses to guess; pass a manifest that loads, or repair the manifest |
| `scion-connector check` reports a tool count mismatch | An operation is missing from `Api` or tools were condensed into dispatch tools | Add one public `Api` method per missing operation and remove any `action` or `params_json` dispatch tool, then re-run the parity script |
| `graph-check` fails on the ontology | A class lacks a catalog parent or the pack `owl:imports` the core ontology | Give the class its dual catalog parents and remove the `owl:imports` line |
| Scaffold writes unwanted boilerplate | Files like `mcp_server.py` or `conftest.py` were added by hand | Delete them: the SDK and pipelines own those files and serve everything over MCP |
