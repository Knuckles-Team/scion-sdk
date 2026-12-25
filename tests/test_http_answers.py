"""The answer of an upstream becomes an object, or a refusal that says what came instead."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from scion_sdk.exceptions import RefusalError
from scion_sdk.http.answers import ACCEPT_JSON, answer_object

pytestmark = pytest.mark.spec("SCION-CONNECTOR-BUILDER-R052.1")


@pytest.mark.parametrize(
    ("reply", "answer"),
    [
        ({"json": {"id": 1}}, {"id": 1}),
        ({"json": [1, 2]}, {"result": [1, 2]}),
        ({"text": "4.2.0"}, {"result": "4.2.0"}),
        ({"content": b""}, {}),
    ],
)
def test_data_is_an_object(reply: dict[str, Any], answer: dict[str, Any]) -> None:
    assert answer_object(httpx.Response(200, **reply), read=True) == answer


@pytest.mark.parametrize(
    "kind", ["text/html", "application/xml", "image/png", "application/json"]
)
def test_only_a_read_refuses_what_it_cannot_decode(kind: str) -> None:
    response = httpx.Response(200, content=b"\x89\xff", headers={"content-type": kind})
    with pytest.raises(RefusalError, match=kind) as refused:
        answer_object(response, read=True)
    assert refused.value.reason == "UNREADABLE_ANSWER"
    assert "result" in answer_object(response, read=False)


def test_json_is_preferred_and_anything_is_accepted() -> None:
    assert ACCEPT_JSON.startswith("application/json")
    assert "*/*" in ACCEPT_JSON
