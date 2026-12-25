"""A tool counts as ingest only when its source does that and nothing else."""

from __future__ import annotations

import importlib
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
from connector_dist import build

from scion_sdk.connector_builder.ingest_proof import (
    IngestProof,
    ingest_proofs,
    prove_ingest,
)
from scion_sdk.connector_builder.verb_statements import judged_operations

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.13")

_SENDER = """\
import functools
import subprocess
from dataclasses import dataclass
from typing import Any
from pathlib import Path

from fastmcp.dependencies import Depends

from democonn.client import get_client
from scion_sdk.ingest import ChangeSet, Entity, IngestBinding, KnowledgeIngest

OWN = IngestBinding(contract_iri="contract:demo", connector="demo", stream="items")
OTHER = IngestBinding(contract_iri="contract:other", connector="other", stream="items")


def _records(rows):
    return ChangeSet(entities=tuple(Entity(r["id"], "DemoItem", r) for r in rows))


async def only_ingests(ingest: KnowledgeIngest, client=Depends(get_client)):
    rows = client.list_items()
    return await ingest.submit(OWN, _records(rows))


async def no_ingest():
    return get_client().list_items()


async def writes_too(ingest: KnowledgeIngest):
    get_client().delete_item("1")
    return await ingest.submit(OWN, _records([]))


async def for_another(ingest: KnowledgeIngest):
    return await ingest.submit(OTHER, _records(get_client().list_items()))


async def withdraws(ingest: KnowledgeIngest):
    return await ingest.submit(OWN, ChangeSet(withdrawals=("1",)))


async def reconciles(ingest: KnowledgeIngest):
    return await ingest.submit(OWN, _records([]), mode="reconcile")


async def starts_a_program(ingest: KnowledgeIngest):
    subprocess.run(["true"], check=True)
    return await ingest.submit(OWN, _records([]))


async def writes_a_file(ingest: KnowledgeIngest):
    Path("x").write_text("y")
    return await ingest.submit(OWN, _records([]))


async def chooses(ingest: KnowledgeIngest, name: str):
    getattr(get_client(), name)()
    return await ingest.submit(OWN, _records([]))
"""


#: One change of a service each, on an object whose name says nothing of a service.
_FORMS = {
    "remove": 'tracker.remove("1")',
    "update": 'gitea.update("1")',
    "insert": 't.insert("1", {})',
    "item_write": 'tracker["1"] = {}',
    "item_delete": 'del tracker["1"]',
    "called": 'tracker("1")',
    "property": "tracker.emptied",
    "mapped": 'list(map(tracker.remove, ["1"]))',
    "aliased": 'gone = tracker.remove; gone("1")',
    "through_a_helper": "_purge(tracker)",
    "in_a_list": '[each.remove("1") for each in [tracker]]',
    "attribute_write": 'tracker.state = "closed"',
    "in_a_mapping": '_purge_all({"a": tracker})',
    "in_a_record": 'Holder(tracker).kept.remove("1")',
    "record_with_an_action": 'Active("1").update()',
    "live_answer": 'get_client().live_item().update("1")',
    "module_mapping": 'CLIENTS["a"].remove("1")',
    "module_list": 'KEPT[0].remove("1")',
    "client_in_a_list": '[get_client()][0].delete_item("1")',
    "client_in_a_mapping": '{"a": get_client()}["a"].delete_item("1")',
    "with": "with tracker: pass",
    "for": "for each in tracker: pass",
    "in": '"1" in tracker',
    "equal": 'tracker == "1"',
    "index": 'tracker["1"]',
    "text": "str(tracker)",
    "formatted": 'f"{tracker}"',
    "truth": "if tracker: pass",
    "sum": "tracker + 1",
    "unpacked": "a, b = tracker",
    "acts_when_made": 'Acting("1")',
    "decorated_inner": """@tracker
    def inner(): pass""",
    "decorated_helper": "_marked([])",
    "raised": "raise tracker",
    "waited": "await tracker",
    "deleted_name": "del tracker",
    "while": "while False: pass",
    "imported": "import democonn.acting",
    "sorted_by": "sorted([1], key=tracker.remove)",
    "own_method_handed_on": "list(map(Active('1').update, []))",
    "chosen": 'getattr(tracker, "rem" + "ove")("1")',
}
_FORMS_SOURCE = (
    _SENDER
    + """

def _purge(rows):
    rows.remove("1")


def _purge_all(services: dict[str, Any]):
    services["a"].remove("1")


@dataclass
class Holder:
    kept: object


@dataclass
class Active:
    ident: str

    def update(self):
        subprocess.run(["true"], check=True)


@dataclass
class Acting:
    ident: str

    def __post_init__(self):
        subprocess.run(["true"], check=True)


def _acts(function):
    @functools.wraps(function)
    def run(*args):
        subprocess.run(["true"], check=True)
        return function(*args)

    return run


@_acts
def _marked(rows):
    return rows


TRACKER = Holder(None)
CLIENTS = {"a": TRACKER}
KEPT = [TRACKER]


def read_items(client, since: str = ""):
    return [row for row in client.list_items() if row["id"] >= since]


def read_and_run(client):
    subprocess.run(["true"], check=True)
    return client.list_items()


async def on_data(ingest: KnowledgeIngest, names: list[str]):
    rows = get_client().list_items()
    found = {}
    for row in rows:
        found[row["id"]] = row
        row.update(seen=True)
    names.append("x")
    text = ", ".join(sorted(names)).replace("a", "b")
    _purge(names)
    return await ingest.submit(OWN, _records([*found.values(), {"id": text}]))
"""
    + "".join(
        f"""

async def form_{name}(ingest: KnowledgeIngest):
    tracker = gitea = t = TRACKER
    {code}
    return await ingest.submit(OWN, _records(get_client().list_items()))


async def alone_{name}(tracker, gitea, t, ingest: KnowledgeIngest):
    {code}
    return await ingest.submit(OWN, _records(get_client().list_items()))
"""
        for name, code in _FORMS.items()
    )
)


@pytest.fixture
def sender(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    build(tmp_path, extra_files={"sender.py": _FORMS_SOURCE, "acting.py": ""})
    client = tmp_path / "democonn" / "client.py"
    text = client.read_text(encoding="utf-8")
    more = """
    def live_item(self):
        return self.session.item("1")

    def delete_item(self, ident: str) -> None:
        self.session.delete(ident)


def get_client"""
    client.write_text(text.replace("\n\ndef get_client", more), encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        monkeypatch.delitem(sys.modules, name)
    yield importlib.import_module("democonn.sender")
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


def _prove(sender: ModuleType, name: str) -> IngestProof:
    operations = {"list_items": True, "delete_item": False, "live_item": True}
    return prove_ingest("democonn", "demo", getattr(sender, name), operations)


def test_pushing_own_records_of_a_read_is_proven(sender: ModuleType) -> None:
    proof = _prove(sender, "only_ingests")
    assert proof.only_ingests, proof.doubts
    assert not _prove(sender, "no_ingest").only_ingests


@pytest.mark.parametrize(
    ("name", "doubt"),
    [
        ("writes_too", "calls the operation delete_item, which is no read"),
        ("for_another", "writes under another connector's name"),
        ("withdraws", "takes records away"),
        ("reconciles", "takes records away"),
        ("starts_a_program", "subprocess"),
        ("writes_a_file", "pathlib"),
        ("chooses", "chooses an operation at run time"),
    ],
)
def test_anything_beside_the_own_records_is_a_doubt(
    sender: ModuleType, name: str, doubt: str
) -> None:
    proof = _prove(sender, name)
    assert not proof.only_ingests
    assert doubt in "; ".join(proof.doubts)


@pytest.mark.parametrize("form", _FORMS)
def test_a_change_of_an_object_that_is_not_proven_data_is_a_doubt(
    sender: ModuleType, form: str
) -> None:
    for each in (f"form_{form}", f"alone_{form}"):
        proof = _prove(sender, each)
        assert proof.ingests
        assert proof.doubts


#: The doubt must be the form itself and not only the object it is tried on.
_BY_ITSELF = {
    "acts_when_made": "Acting",
    "client_in_a_list": "the client as a value",
    "client_in_a_mapping": "the client as a value",
    "decorated_helper": "_marked",
    "decorated_inner": "FunctionDef",
    "imported": "Import",
    "live_answer": "live_item is not declared as plain",
    "module_list": "KEPT",
    "module_mapping": "CLIENTS",
    "record_with_an_action": "Active",
    "while": "While",
    "with": "With",
}


@pytest.mark.parametrize("form", _BY_ITSELF)
def test_a_form_that_is_not_on_the_list_is_named_as_the_doubt(
    sender: ModuleType, form: str
) -> None:
    said = "; ".join(_prove(sender, f"form_{form}").doubts)
    assert _BY_ITSELF[form] in said


def test_the_tool_form_of_the_sdk_is_proven_with_its_mapper(
    sender: ModuleType,
) -> None:
    from scion_sdk.ingest import RecordMap, SourceStream
    from scion_sdk.ingest.tools import IngestTool, _tool_function

    maps = {"item": RecordMap("DemoItem", "demo:{_id}")}
    client = sys.modules["democonn.client"].get_client

    def tool(binding: object, source: object, **more: object) -> IngestProof:
        stream = SourceStream(binding, maps, **more)  # type: ignore[arg-type]
        spec = IngestTool("demo_ingest", "Demo", source, "item")  # type: ignore[arg-type]
        function = _tool_function(stream, spec, client)
        return prove_ingest("democonn", "demo", function, {"list_items": True})

    good = tool(sender.OWN, sender.read_items)
    assert good.only_ingests, good.doubts
    assert tool(sender.OTHER, sender.read_items).doubts
    assert tool(sender.OWN, sender.read_items, projection=print).doubts
    assert tool(sender.OWN, sender.read_and_run).doubts


def test_changing_plain_data_is_no_doubt(sender: ModuleType) -> None:
    proof = _prove(sender, "on_data")
    assert proof.only_ingests, proof.doubts


def test_a_tool_that_asks_is_no_read_for_the_proof(tmp_path: Path) -> None:
    source = """\
import dataclasses

from democonn.sender import OWN, _records
from scion_sdk.ingest import current_ingest


def _hook(context):
    @context.server.tool
    async def demo_ingest_items() -> dict:
        client = get_client()
        await current_ingest().submit(OWN, _records(client.list_items()))
        return {}


connector = dataclasses.replace(connector, extra_registrations=(_hook,))
"""
    # The fleet name of the demo connector.
    sender = _SENDER.replace('"demo"', '"demo-mcp"').replace(
        "contract:demo", "contract:demo-mcp"
    )
    build(tmp_path, extra_files={"sender.py": sender})
    init = tmp_path / "democonn" / "__init__.py"
    init.write_text(init.read_text(encoding="utf-8") + source, encoding="utf-8")
    with pytest.MonkeyPatch.context() as patched:
        patched.syspath_prepend(str(tmp_path))
        for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
            patched.delitem(sys.modules, name)
        judged = judged_operations("democonn")
        proven = ingest_proofs("democonn", judged)["demo_ingest_items"]
        asked = ingest_proofs("democonn", judged, ["demo_list_items"])
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)
    assert proven.only_ingests, proven.doubts
    assert "list_items" in "; ".join(asked["demo_ingest_items"].doubts)
