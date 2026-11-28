# Contract — the fixture fleet and the city formats it serves

Provider: arbora-city CITY-MAPPING-R004.1
Provider: arbora-city CITY-SOURCE-R011.1
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R931.1
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R932
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R932

## Wire shape

- Input: the coverage manifest `{ version: 1, catalogVersion, roles, capabilities, streamKinds }` of arbora-city, and the scenario step `{ at_s, stream, entry }`.
- Output: one fixture profile per role, `fleet/<role>/` with `descriptor.json` `{ server, classes, capabilities, streams }`, the recorded calls of the fixture mode, and `events.json` `{ version: 1, events: [{ at_s, stream, entry }] }`.
- The `fixture_events` tool returns `{ events: [{ ordinal, at_s, stream, entry }] }` in file order.

## Refusal codes

- `COVERAGE_GAP`: a role, capability or stream kind of the manifest has no profile.
- `fixture_events_invalid`: `events.json` breaks the scenario step format; the start fails with the JSON path.
- `fixture_not_found`: a call matches no recorded fixture (from the fixture mode).

## Authoritative types

The manifest and step schemas of arbora-city; `FixtureStore` in `scion_sdk/mcp/fixture_mode.py`.

## Test vectors

`tests/test_fixture_fleet.py` and `tests/test_fixture_mode.py`.
