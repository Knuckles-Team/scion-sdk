"""Outbound credentials for a connector's vendor API, always by reference.

Inbound authentication of the connector's own MCP server lives in
:mod:`scion_sdk.mcp.auth`; this package authenticates the connector to
the systems it calls. Every constructor that needs a secret takes an ``env://``
or ``openbao://`` reference, never a value.

* :mod:`~scion_sdk.auth.static`: bearer, HTTP Basic and API-key auth.
* :mod:`~scion_sdk.auth.client_credentials`: the OAuth 2.0
  client-credentials grant with token caching and refresh.
* :mod:`~scion_sdk.auth.delegation`: RFC 8693 token exchange on behalf
  of the MCP caller.
* :mod:`~scion_sdk.auth.tokens`: token endpoint requests.
* :mod:`~scion_sdk.auth.source_credentials`: typed outbound credentials
  looked up by source name.
* :mod:`~scion_sdk.auth.provider_profile`: the reference-only provider
  profile a launcher selects with ``AGENT_PROVIDER_PROFILE``.
* :mod:`~scion_sdk.auth.kerberos`: Kerberos SPNEGO Negotiate auth from a
  keytab or credential cache, behind the ``kerberos`` extra.

Replaces ``agent_utilities.mcp.client_credentials``,
``agent_utilities.mcp.delegated_auth`` and ``mcp_auth_config``.

The declaration surface lives in :mod:`~scion_sdk.auth.declare`:
``Bearer``, ``ApiKey``, ``Basic``, ``ClientCredentials``, ``Kerberos``,
``RefreshToken``, ``SessionLogin`` and ``NoAuth`` plus ``client_factory``. A
connector declares its scheme in one line and holds no client or token code.
"""
