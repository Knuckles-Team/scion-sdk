"""A fixed GraphQL document in the source is the statement of what an operation does."""

from __future__ import annotations

from typing import Any

import pytest

from scion_sdk.connector_builder._verb_sources import (
    GRAPHQL_QUERY,
    GRAPHQL_SENDERS,
)
from scion_sdk.connector_builder.verb_statements import (
    ASKS,
    CHANGES,
    READS,
    Judgement,
    _statement,
    contradictions,
    judge,
    unreviewed_reads,
)
from scion_sdk.connector_builder.verb_trace import followed_verbs
from scion_sdk.transports.graphql import GraphQLClient

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.19")

_FRAGMENT = "fragment Person on User { login }"
_PEOPLE = "query { people { ...Person } } " + _FRAGMENT


class Api:
    def __init__(self, url: str) -> None:
        self._gql = GraphQLClient(url)

    def execute_gql(self, query_str: str, variables: Any = None) -> Any:
        return self._gql.execute(query_str, variables)

    def get_viewer(self) -> Any:
        query = """
        query { viewer { login } }
        """
        return self.execute_gql(query)

    def list_people(self) -> Any:
        return self.execute_gql(_PEOPLE)

    def list_members(self) -> Any:
        return self.execute_gql(f"query {{ members {{ ...Person }} }} {_FRAGMENT}")

    def list_pages(self) -> Any:
        document = "query($after: String) { pages(after: $after) { nodes { id } } }"
        return list(self._gql.paginate(document, ("pages",)))

    async def get_later(self) -> Any:
        return await self._gql.execute_async("query { later { id } }")

    def get_thing(self) -> Any:
        return self.execute_gql("mutation { query: thing { id } }")

    def get_either(self, old: bool) -> Any:
        document = "query { a { id } }"
        if old:
            document = "mutation { b { id } }"
        return self.execute_gql(document)

    def get_broken(self) -> Any:
        return self.execute_gql("query { a { id }")

    def get_part(self, fields: str) -> Any:
        return self.execute_gql(f"query {{ a {{ id }} }} {fields}")

    def get_part_plain(self, fields: str) -> Any:
        return self.execute_gql("query { a { id } } " + fields)

    def get_table(self, name: str) -> Any:
        return self.execute_gql("query { NAME { id } }".replace("NAME", name))


def _judged(name: str, stated: str | None = None) -> Judgement:
    function = getattr(Api, name)
    return judge(f"t_{name}", function, followed_verbs(function, Api), stated)


@pytest.mark.parametrize(
    "name", ["get_viewer", "list_people", "list_members", "list_pages", "get_later"]
)
def test_a_fixed_query_is_a_read_and_states_itself(name):
    found = _judged(name)
    assert (found.effect, found.verb, found.reason) == (READS, GRAPHQL_QUERY, "")
    assert _statement(found) == "QUERY /graphql"


def test_the_followed_senders_are_methods_of_the_client():
    names = {each.partition(".")[2] for each in GRAPHQL_SENDERS}
    assert names == {"execute", "execute_async", "paginate"}
    assert all(callable(getattr(GraphQLClient, name)) for name in names)


@pytest.mark.parametrize("name", ["get_thing", "get_either", "get_broken"])
def test_a_document_that_is_no_query_changes_whatever_its_words_say(name):
    found = _judged(name, "QUERY")
    assert (found.effect, found.verb) == (CHANGES, "POST")
    assert contradictions([found]) == [found]


@pytest.mark.parametrize("name", ["get_part", "get_part_plain", "get_table"])
def test_a_document_with_an_open_part_asks_also_when_it_states_a_query(name):
    found = _judged(name, "QUERY")
    assert (found.effect, found.reason) == (ASKS, "GRAPHQL_DOCUMENT_OPEN")
    assert unreviewed_reads([found], [found.tool], {}) == [(found, "REVIEW_MISSING")]
