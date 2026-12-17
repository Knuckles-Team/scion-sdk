"""The class facts behind the served-tool reachability check."""

from __future__ import annotations

import enum

import pytest
from pydantic import BaseModel

from scion_sdk.testing._dispatch_types import (
    OPAQUE,
    Known,
    binds,
    has_attribute,
    is_data_class,
    is_function,
    member,
    placeholder,
)
from scion_sdk.testing.dispatch_reach import DeadCall, Reach

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.10")


class Client:
    def __init__(self) -> None:
        self.session = object()

    def get(self, name: str, *, force: bool = False) -> str:
        return name + str(force)

    @staticmethod
    def make(size: int) -> int:
        return size

    def todo(self, name: str) -> None:
        raise NotImplementedError

    def canned(self, name: str) -> dict[str, str]:
        return {"state": "ok"}

    def empty(self) -> dict[str, str]:
        return {}


class Proxy:
    def __getattr__(self, name: str) -> int:
        return 1


class Color(enum.Enum):
    RED = 1


class Fields(BaseModel):
    name: str = ""


def test_known_with_no_class_is_a_value_outside_the_package() -> None:
    assert OPAQUE.classes == ()
    assert Known((Client,), True).strict


def test_a_call_shape_binds_to_the_signature() -> None:
    assert binds(Client.get, 1, [], True)
    assert binds(Client.get, 1, ["force"], True)
    assert not binds(Client.get, 1, ["missing"], True)
    assert not binds(Client.get, 3, [], True)
    assert binds(Client.make, 1, [], False)


def test_an_attribute_is_found_on_the_class_or_set_on_self() -> None:
    assert has_attribute(Client, "get")
    assert has_attribute(Client, "session")
    assert not has_attribute(Client, "list_deployments")
    assert has_attribute(Proxy, "anything")


def test_values_are_not_clients() -> None:
    assert is_data_class(Color)
    assert is_data_class(Fields)
    assert is_data_class(ValueError)
    assert not is_data_class(Client)


def test_methods_are_told_from_data() -> None:
    assert is_function(Client, "get")
    assert is_function(Client, "make")
    assert not is_function(Client, "session")
    assert member(Client, "make")(2) == 2


def test_a_placeholder_is_named_and_real_bodies_are_not() -> None:
    assert placeholder(Client.todo) == "raises NotImplementedError"
    assert placeholder(Client.canned) == "returns a constant for any input"
    assert placeholder(Client.get) == ""
    assert placeholder(Client.empty) == ""


def test_a_finding_reads_as_one_line() -> None:
    finding = DeadCall("tool", "pkg.mod", 7, "client.go", "no class defines it")
    assert str(finding) == "tool: pkg.mod:7 client.go: no class defines it"
    assert Reach([finding], 1, 2, 0, []).findings == [finding]
