# SCION-CONNECTOR-CONTROL research: upstream MCP registry

This file records what the registry rows (`SCION-CONNECTOR-CONTROL-R914`) rely on. It describes capabilities, not products.

## Capabilities of the MCP framework the SDK pins

- A proxy provider takes a client factory and forwards tool, resource, template and prompt calls to another MCP server. It caches component lists for 300 seconds by default and can disable the cache.
- An aggregate provider combines providers. It adds a namespace to a provider's components. Its error strategy is `warn` (log and skip) or `raise` (fail the operation).
- The namespace transform prefixes a tool with `<namespace>_` and puts the namespace in resource URIs after the scheme.
- A visibility transform hides components by tag, name or key. A request context can enable or disable components for one session and then notifies that session of the list change.
- The proxy client forwards elicitation, sampling, roots, logging and progress from the upstream to the connected client. By default it opens a fresh upstream session for each request.
- The stdio client transport keeps its subprocess alive between sessions unless `keep_alive` is off.

## Findings

- A hidden provider is still asked to list its components. Without a gate, one list call would start every stdio upstream. The registry needs a gate that answers empty until a session activates the namespace.
- The framework's elicitation forwarding raises when the front client cannot elicit. The registry must turn that into an explicit `decline`, so the upstream returns its own refusal.
- Tool names collide across upstreams (`execute`, `save`, `export`, `screenshot`), so a namespace is required, not optional.
- The SDK already owns the pieces the registry reuses: secret references, TLS profiles, egress checks, the tool fingerprint and readiness. The registry adds no parallel copy.

## Decisions

See the decision paragraphs in `plan.md` under "Upstream MCP registry (R914)": pooled lifecycle, lazy activation, `<namespace>_<tool>` naming, pass-through confirmation.

## Kerberos SPNEGO library for outbound Negotiate auth (R028.4.1)

Surveyed 2026-12-11 against the PyPI JSON API and the packages' sources. The row needs a
maintained SPNEGO Negotiate client for `httpx` clients, usable from a keytab or a credential
cache, with mutual authentication.

- `httpx-gssapi` 0.6: an `httpx.Auth` SPNEGO implementation, but it requires `httpx<0.29` and
  this SDK pins `httpx>=0.29.0`. Installing it would break the SDK's own pin. Rejected.
- `requests-gssapi` 1.4.0: the same handshake over `requests`, not `httpx`. Rejected.
- `pyspnego` 0.13.0: a token-level SPNEGO state machine. On Linux it still delegates to
  `gssapi` plus the system Kerberos libraries, so it adds a layer without removing a
  dependency. Rejected.
- `kerberos` 1.3.1: last release 2021, unmaintained. Rejected.
- `gssapi` (python-gssapi) 1.12.0, released 2026-08-26: the maintained GSSAPI binding this
  ecosystem's host Kerberos development packages already carry. It exposes `Credentials`
  acquisition from a keytab or credential cache store and a `SecurityContext` step loop for
  the Negotiate exchange, which is the whole of what the row needs. Chosen as the `kerberos`
  extra at `gssapi>=1.12.0`.

The SDK implements the Negotiate handshake itself over `gssapi` rather than adopting a
wrapper, because every wrapper it surveyed either conflicts with the SDK's `httpx` pin or
is a redundant layer over `gssapi`. The GSSAPI import stays lazy inside the helper so the
extra remains optional: without it, construction refuses with a named error instead of
failing at import time.

## Linear token masking for the ontology lexer (R022.1)

Recorded 2026-12-11 from a profile of one connector content pack build. The
character-by-character scan dominated the Python-side pack build: the delimiter
probe ran once per character with two prefix checks per step, and the mask walk
accounted for most of the build's CPU time on the largest ontology bodies.

- Keep the character scan: the step count grows with the character count. Rejected.
- `str.find`-driven jumps: linear, but the escape walk still loops per pair and
  the closing search re-scans from every position. Rejected in favour of one
  compiled pass.
- One compiled token alternation over comments, IRIs, quoted literals and plain
  runs: chosen. One `re` pass tiles the body, each step consumes one token, and
  the step count tracks the token count, not the character count. Masking uses
  one slice fill per token kind.

Every literal branch ends at the closing delimiter, at the end of the text, or
at a trailing backslash, so an unclosed literal masks to the end exactly as the
character scan did. A differential test over every TTL fixture plus the
recorded connector ontology bodies proves the masked view stays byte-identical.
A work-bound test counts scan steps with no clock.

## Open items

None.
