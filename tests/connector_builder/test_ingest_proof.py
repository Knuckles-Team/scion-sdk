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
import subprocess
from dataclasses import dataclass
from typing import Any
from pathlib import Path

from scion_sdk.ingest import ChangeSet, Entity, IngestBinding, KnowledgeIngest

OWN = IngestBinding(contract_iri="contract:demo", connector="demo", stream="items")
OTHER = IngestBinding(contract_iri="contract:other", connector="other", stream="items")


def _records(rows):
    return ChangeSet(entities=tuple(Entity(r["id"], "DemoItem", r) for r in rows))


async def only_ingests(client, ingest: KnowledgeIngest):
    rows = client.list_items()
    return await ingest.submit(OWN, _records(rows))


async def no_ingest(client):
    return client.list_items()


async def writes_too(client, ingest: KnowledgeIngest):
    client.delete_item("1")
    return await ingest.submit(OWN, _records([]))


async def for_another(client, ingest: KnowledgeIngest):
    return await ingest.submit(OTHER, _records(client.list_items()))


async def withdraws(client, ingest: KnowledgeIngest):
    return await ingest.submit(OWN, ChangeSet(withdrawals=("1",)))


async def reconciles(client, ingest: KnowledgeIngest):
    return await ingest.submit(OWN, _records([]), mode="reconcile")


async def starts_a_program(client, ingest: KnowledgeIngest):
    subprocess.run(["true"], check=True)
    return await ingest.submit(OWN, _records([]))


async def writes_a_file(client, ingest: KnowledgeIngest):
    Path("x").write_text("y")
    return await ingest.submit(OWN, _records([]))


async def chooses(client, ingest: KnowledgeIngest, name: str):
    getattr(client, name)()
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
    "live_answer": 'client.live_item().update("1")',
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


class Live:
    def live_item(self):
        return self.session.item("1")


async def on_data(client, ingest: KnowledgeIngest, names: list[str]):
    rows = client.list_items()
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

async def form_{name}(client, tracker, gitea, t, ingest: KnowledgeIngest):
    {code}
    return await ingest.submit(OWN, _records(client.list_items()))
"""
        for name, code in _FORMS.items()
    )
)


@pytest.fixture
def sender(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    build(tmp_path, extra_files={"sender.py": _FORMS_SOURCE})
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
        ("for_another", "OTHER writes under another connector's name"),
        ("withdraws", "takes records away"),
        ("reconciles", "takes records away"),
        ("starts_a_program", "subprocess"),
        ("writes_a_file", "changes a file"),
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
    proof = _prove(sender, f"form_{form}")
    assert proof.ingests
    assert proof.doubts


def test_changing_plain_data_is_no_doubt(sender: ModuleType) -> None:
    proof = _prove(sender, "on_data")
    assert proof.only_ingests, proof.doubts


def test_a_tool_that_asks_is_no_read_for_the_proof(tmp_path: Path) -> None:
    source = """\
import dataclasses

from democonn.sender import OWN, _records
from scion_sdk.ingest import KnowledgeIngest


def _hook(context):
    @context.server.tool
    async def demo_ingest_items() -> dict:
        ingest = KnowledgeIngest(None)
        client = get_client()
        await ingest.submit(OWN, _records(client.list_items()))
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
