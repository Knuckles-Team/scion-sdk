"""The closed facts of the verb trace: which code can send a request."""

from __future__ import annotations

import queue
import subprocess
from pathlib import PurePath
from typing import Any

import httpx
import pytest
import requests

from scion_sdk.connector_builder import _verb_sources as facts

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.12")


class _Users:
    pass


def _of(module: str, name: str) -> Any:
    return type(name, (), {"__module__": module})


def test_no_verb_is_both_a_read_and_a_write() -> None:
    assert not set(facts.READ_VERBS) & set(facts.WRITE_VERBS)
    assert set(facts.VERBS) == {*facts.READ_VERBS, *facts.WRITE_VERBS}


def test_the_groups_of_libraries_do_not_overlap() -> None:
    sending = facts.HTTP_LIBRARIES | facts.BUILDER_LIBRARIES
    assert not sending & (facts.VALUE_LIBRARIES | facts.WRAPPING_LIBRARIES)
    assert not any(each.startswith("scion_sdk.http.client") for each in facts.SDK_LOCAL)


@pytest.mark.parametrize("klass", [httpx.Client, httpx.AsyncClient, requests.Session])
def test_a_session_sends_and_its_settings_do_not(klass: type) -> None:
    assert facts.is_session_class(klass)
    assert not facts.is_harmless(klass)
    assert not facts.SESSION_DATA & {"get", "post", "request", "send"}


def test_a_request_builder_is_known_by_library_and_name() -> None:
    assert facts.is_request_builder(_of("msgraph.users", "UsersRequestBuilder"))
    assert not facts.is_request_builder(_of("msgraph.users", "User"))
    assert not facts.is_request_builder(_of("own", "UsersRequestBuilder"))
    assert facts.top_package(_Users) == __name__.partition(".")[0]


def test_what_only_computes_is_harmless_and_what_can_reach_out_is_not() -> None:
    assert facts.is_pure_module("json") and not facts.is_pure_module("socket")
    assert facts.is_harmless(PurePath) and facts.is_harmless(ValueError)
    assert not facts.is_harmless(subprocess.run) and not facts.is_harmless(eval)
    assert facts.holds_objects(queue.Queue) and not facts.holds_objects(dict)
