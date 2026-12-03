"""The registry binds ``graphql_query`` to the GraphQL client (SCION-SOURCE-INGEST-R911.1)."""

from __future__ import annotations

import importlib

import pytest

from scion_sdk.tls.resolve import resolve_tls_profile
from scion_sdk.transports.graphql import GraphQLClient, GraphQLMutationRefused
from scion_sdk.transports.registry import registered_transport

_MUTATION = "mutation { deleteEverything { id } }"


@pytest.mark.spec("SCION-SOURCE-INGEST-R911.1")
def test_graphql_query_registration_exports_the_client_and_refuses_mutations() -> None:
    registration = registered_transport("graphql_query")
    assert registration is not None
    assert registration.module == "scion_sdk.transports.graphql"
    contract = registration.contract
    assert contract.auth_model == "bearer"
    assert contract.paging == "cursor"
    assert contract.pushdown == frozenset({"filter", "project", "limit"})
    assert importlib.import_module(registration.module).GraphQLClient is GraphQLClient

    client = GraphQLClient(
        "https://example.invalid/graphql",
        tls_profile=resolve_tls_profile("graphql"),
        read_only=True,
    )

    class _Never:
        def execute(self, *_a: object, **_k: object) -> object:
            raise AssertionError("a refused document reached the transport")

    client._client = _Never()
    for document in (_MUTATION, "subscription { tick }"):
        with pytest.raises(GraphQLMutationRefused, match="GRAPHQL_MUTATION_REFUSED"):
            client.execute(document)
