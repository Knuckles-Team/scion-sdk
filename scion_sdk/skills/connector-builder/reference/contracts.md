# Contracts

- Preserve 100% of the supported source operation catalog across API and MCP
  surfaces. Require deterministic inventory, schema and dispatch parity;
  distinguish mocked transport coverage from live endpoint checks. Do not
  replace a full integration with placeholder or selected operations.
- Keep vendor requests and pagination in the API client. MCP tools validate
  inputs and use SDK registration; they do not bypass authorization or effect
  controls.
- Use typed SDK ingestion. Source adapters and write-back ports require their
  applicable conformance checks.
- Preserve user scope, authorization and credential-reference boundaries.
  Scaffolding does not authorize external writes, deployment, credential
  creation, publication or changes to live services.
- Keep generated files environment-neutral. Never generate credentials,
  private endpoints, personal identities, a committed .env or a
  TLS-verification bypass.
