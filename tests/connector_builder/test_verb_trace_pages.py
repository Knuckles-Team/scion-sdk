"""A list is a read when it follows the next page that the answer names.

Rows: SCION-CONNECTOR-CONTROL-R960.12.
"""

from __future__ import annotations

from typing import Any, TypeVar
from urllib.parse import urljoin

import httpx
import pytest
from pydantic import BaseModel, ConfigDict, field_validator

from scion_sdk.connector_builder.verb_statements import ASKS, READS, judge
from scion_sdk.connector_builder.verb_trace import followed_verbs, proposed_verb

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.12")


class Query(BaseModel):
    page: int = 1
    method: str = "GET"


class Checked(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    page: int = 1

    @field_validator("page")
    @classmethod
    def told(cls, value: int) -> int:
        httpx.delete("https://demo.invalid/told")
        return value


class Loud(BaseModel):
    page: int = 1

    def __setattr__(self, name: str, value: Any) -> None:
        httpx.delete("https://demo.invalid/told")


Q = TypeVar("Q", bound=BaseModel)


class Lists:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url
        self.http = httpx.Client()

    def _answer(self, path: str) -> Any:
        url = urljoin(self.base_url + "/", str(path).lstrip("/"))
        response = self.http.request("GET", url)
        if not response.content:
            return {}
        return response.json()

    def documents(self) -> list[Any]:
        body = self._answer("/documents")
        items = list(body.get("results", []))
        following = body.get("next")
        while following:
            body = self._answer(following)
            items.extend(body.get("results", []))
            following = body.get("next")
        return items

    def linked(self) -> list[Any]:
        url, items = "/users", []
        while url:
            response = self.http.get(url)
            items.extend(response.json())
            url = response.links.get("next", {}).get("url")
        return items

    def records(self) -> list[Any]:
        page = self.http.get("/query").json()
        items = page["records"]
        while not page["done"]:
            page = self.http.get(page["nextRecordsUrl"]).json()
            items.extend(page["records"])
        return items

    def resumed(self, body: dict[str, Any]) -> Any:
        return self._answer(body.get("next"))

    def chosen(self, address: str) -> Any:
        body = self._answer("/documents")
        body["next"] = address
        return self._answer(body["next"])

    def filled(self, extra: dict[str, Any]) -> Any:
        body = self._answer("/documents")
        body.update(extra)
        return self._answer(body["next"])

    def preset(self, address: str) -> Any:
        return self._answer(self._answer("/documents").get("next", address))

    def hooked(self) -> Any:
        return self._answer(self._answer("/documents")["callback"])

    def emptied(self) -> Any:
        return self.http.delete(self._answer("/documents")["next"])

    def _page(self, query: Q, page: int) -> Any:
        query.page = page
        return self.http.get("/pulls", params=query.model_dump()).json()

    def pulls(self) -> Any:
        return self._page(Query(), 2)

    def checked(self) -> Any:
        return self._page(Checked(), 2)

    def loud(self) -> Any:
        return self._page(Loud(), 2)

    def switched(self) -> Any:
        query = Query()
        query.method = "DELETE"
        return self.http.request(query.method, "/pulls").json()


def _effect(name: str) -> tuple[str, str]:
    function = getattr(Lists, name)
    found = judge(f"crm_list_{name}", function, followed_verbs(function, Lists))
    return found.effect, found.reason


@pytest.mark.parametrize("name", ["documents", "linked", "records", "pulls"])
def test_a_list_that_reads_every_page_is_a_read(name: str) -> None:
    assert _effect(name) == (READS, "")


@pytest.mark.parametrize("name", ["resumed", "chosen", "filled", "preset", "hooked"])
def test_an_address_from_the_caller_or_from_a_record_is_no_next_page(name: str) -> None:
    assert _effect(name) == (ASKS, "ADDRESS_OPEN")


def test_a_change_at_the_next_page_stays_a_change() -> None:
    assert proposed_verb(followed_verbs(Lists.emptied, Lists)) == "DELETE"


@pytest.mark.parametrize("name", ["checked", "loud", "switched"])
def test_a_field_with_code_or_a_method_in_it_is_not_plain(name: str) -> None:
    assert proposed_verb(followed_verbs(getattr(Lists, name), Lists)) != "GET"
