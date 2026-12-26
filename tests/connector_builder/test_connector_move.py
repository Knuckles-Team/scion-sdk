"""The command that moves a connector to this SDK."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import httpx
import pytest
from connector_dist import CLIENT, build

from scion_sdk.connector_builder import connector_move, move_edits
from scion_sdk.connector_builder.cli import main
from scion_sdk.connector_builder.connector_move import Move, move_connector
from scion_sdk.connector_builder.ingest_proof import IngestProof
from scion_sdk.connector_builder.move_edits import list_approvals
from scion_sdk.connector_builder.verb_statements import spoken_action
from scion_sdk.mcp import method_tools
from scion_sdk.surface_contracts import names_an_effect
from scion_sdk.testing import conformance
from scion_sdk.testing.conformance import Check, ConformanceFailure

pytestmark = pytest.mark.spec("SCION-CONNECTOR-BUILDER-R062.7")

MOVING = (
    CLIENT.replace("class Api:", "import httpx\n\n\nclass Api:")
    .replace(
        "        self.base_url = base_url\n",
        "        self.base_url = base_url\n"
        "        self._http = httpx.Client(base_url=base_url)\n",
    )
    .replace(
        "def get_client",
        '''    def get_item(self, ident: str) -> dict[str, str]:
        """One item."""
        return self._http.get(f"/items/{ident}").json()

    def drop_item(self, ident: str) -> dict[str, str]:
        """Take an item away."""
        return self._http.delete(f"/items/{ident}").json()

    def restart_get(self) -> dict[str, str]:
        """Restart the service."""
        return self._http.get("/service/restart").json()


def get_client''',
    )
)
SENDER = '''\
"""What the connector sends."""


def records() -> list[dict[str, str]]:
    return [{"node_type": "DemoItem"}, {"node_type": "Unknown"}]
'''
OLD_TEST = """\
from unittest.mock import patch


def test_old():
    with patch("httpx.Client"):
        assert "ontology://demo/contracts.ttl"
    assert mapping_reference == "contract:demo#DemoItem"
"""


def _refuse(_connector: object) -> None:
    raise ConformanceFailure("a finding")


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = build(tmp_path / "dist")
    package = root / "democonn"
    (package / "client.py").write_text(MOVING, encoding="utf-8")
    (package / "sender.py").write_text(SENDER, encoding="utf-8")
    (root / "tests").mkdir(exist_ok=True)
    (root / "tests" / "test_old.py").write_text(OLD_TEST, encoding="utf-8")
    if not (root / "pyproject.toml").is_file():
        (root / "pyproject.toml").write_text(
            '[project]\nname = "demo"\nversion = "0"\n', encoding="utf-8"
        )
    shutil.rmtree(package / "__pycache__", ignore_errors=True)
    monkeypatch.syspath_prepend(str(root))
    # The checks have tests of their own; here one that fails has to be named.
    monkeypatch.setattr(conformance, "CHECKS", (Check("demo", "R1", _refuse),))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    yield root
    for name in [n for n in sys.modules if n.partition(".")[0] == "democonn"]:
        del sys.modules[name]


def _run(root: Path) -> Move:
    return move_connector(root, "democonn", sign_in=[], render=lambda: [])


def _tree(root: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in sorted(root.rglob("*.py"))}


def test_a_move_states_what_is_proven_and_asks_for_the_rest(checkout: Path) -> None:
    move = _run(checkout)
    client = (checkout / "democonn/client.py").read_text(encoding="utf-8")
    table = (checkout / "democonn/connector_contracts.py").read_text(encoding="utf-8")
    assert "GET /items/{ident}" in client
    # A GET that names an action is never written down as a read.
    said = move.unstated["demo_restart_get"]
    assert (
        said.startswith("sends GET; word: restart") and "(democonn/client.py:" in said
    )
    assert not {"demo_get_item", "demo_drop_item"} & {*move.unstated, *move.doubtful}
    # It asks already, and nobody knows whether it destroys something.
    effects = table.partition("EFFECTS")[2]
    assert "demo_restart_get" not in effects
    # Its method, DELETE, is stated and settles the effect alone.
    assert "demo_drop_item" not in effects and "DELETE /items/{ident}" in client
    assert "demo_get_item" not in effects


def test_a_move_names_what_a_person_decides(checkout: Path) -> None:
    decide = "\n".join(_run(checkout).decide)
    assert "check demo: ConformanceFailure: a finding" in decide
    assert "tests/test_old.py:5: replaces httpx.Client" in decide
    assert "tests/test_old.py:6: expects the tool-use contracts" in decide


def test_a_second_move_changes_nothing(checkout: Path) -> None:
    assert _run(checkout).changed
    before = _tree(checkout)
    assert _run(checkout).changed == []
    assert _tree(checkout) == before


def test_the_command_writes_the_report(
    checkout: Path, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "report.json"
    status = main(
        ["move", str(checkout), "--package", "democonn", "--json", str(report)]
    )
    assert status == 1, "something is left to decide"
    assert "asks, effect not stated:" in capfd.readouterr().out
    assert (
        "demo_restart_get" in json.loads(report.read_text(encoding="utf-8"))["unstated"]
    )


def test_the_connector_runs_with_nothing_of_the_caller(
    checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = tmp_path / "seen.json"
    init = checkout / "democonn" / "__init__.py"
    init.write_text(
        init.read_text(encoding="utf-8")
        + "\nimport json, os, pathlib\n"
        + f"pathlib.Path({str(seen)!r}).write_text(json.dumps(dict(os.environ)))\n",
        encoding="utf-8",
    )
    for name in ("KUBECONFIG", "SSH_AUTH_SOCK", "DEMO_TOKEN"):
        monkeypatch.setenv(name, "zz9")
    main(["move", str(checkout), "--package", "democonn"])
    held = json.loads(seen.read_text(encoding="utf-8"))
    assert "zz9" not in held.values()
    assert held["HOME"] != str(Path.home())
    assert not Path(held["HOME"]).exists(), "the home goes with the run"


_TOOLS = """

import dataclasses

from fastmcp import Context
from scion_sdk.mcp.destructive import destructive_operation, guard_destructive

_CONFIRM = False


def _own_tools(context):
    server = context.server

    @server.tool(annotations={"destructiveHint": True})
    @destructive_operation
    async def demo_close(name: str, confirm: bool = _CONFIRM, more: int = 0) -> str:
        \"\"\"Close it.\"\"\"
        if not confirm:
            return "pass confirm=true"
        return name

    @server.tool(annotations={"destructiveHint": False}, meta={"effect": "write"})
    async def demo_note(name: str, *, confirm: bool = False) -> str:
        \"\"\"Write a note.\"\"\"
        return name

    @server.tool(annotations={"destructiveHint": True})
    async def demo_wipe(ctx: Context, name: str, confirm: bool = False) -> str:
        \"\"\"Wipe it.\"\"\"
        refused = await guard_destructive(
            ctx,
            "wipe",
            {"name": name},
            confirm=confirm is True,
        )
        return refused or name

    @server.tool()
    async def demo_silent(name: str) -> str:
        \"\"\"Do something.\"\"\"
        return name

    @server.tool(annotations={"destructiveHint": True})
    async def demo_odd(name: str, confirm: bool = False) -> str:
        \"\"\"Decide something else by it.\"\"\"
        return name if confirm else "kept"


connector = dataclasses.replace(connector, extra_registrations=(_own_tools,))
"""


_LOOKS_HARMLESS = """

import dataclasses


def _own_tools(context):
    server = context.server

    @server.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
    async def demo_store(name: str) -> str:
        \"\"\"Store a name.\"\"\"
        return name

    @server.tool(annotations={"readOnlyHint": True})
    async def demo_report(name: str) -> str:
        \"\"\"Report a name.\"\"\"
        return name


connector = dataclasses.replace(connector, extra_registrations=(_own_tools,))
"""


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.20")
def test_the_command_writes_no_claim_about_a_tool_that_nobody_judged(
    checkout: Path,
) -> None:
    init = checkout / "democonn" / "__init__.py"
    init.write_text(init.read_text(encoding="utf-8") + _LOOKS_HARMLESS)
    move = _run(checkout)
    table = (checkout / "democonn/connector_contracts.py").read_text(encoding="utf-8")
    effects = table.partition("EFFECTS")[2].replace("'", '"')
    assert '"demo_report": "not stated"' in effects, effects
    assert "demo_report" in move.doubtful
    # Its hint states no write, so it asks already and the report names it.
    assert "demo_store" not in effects
    assert "demo_store" in move.unstated, move.json()
    assert '"destructive"' not in effects
    before = _tree(checkout)
    assert _run(checkout).changed == [] and _tree(checkout) == before


def test_a_move_takes_out_the_answer_of_the_caller(checkout: Path) -> None:
    init = checkout / "democonn" / "__init__.py"
    init.write_text(init.read_text(encoding="utf-8") + _TOOLS, encoding="utf-8")
    old = checkout / "tests" / "test_old.py"
    old.write_text(old.read_text(encoding="utf-8") + 'CALL = {"confirm": True}\n')
    move = _run(checkout)
    text = init.read_text(encoding="utf-8")
    assert "async def demo_close(name: str, more: int = 0) -> str:" in text
    assert "async def demo_wipe(ctx: Context, name: str) -> str:" in text
    assert "pass confirm=true" not in text and "_CONFIRM" not in text
    assert text.count("confirm") == 2, "only the one that does more with it keeps it"
    (left,) = (each for each in move.decide if "SELF_CONFIRMED" in each)
    assert "demo_odd.confirm" in left and "(democonn/__init__.py:" in left
    said = move.unstated["demo_silent"]
    assert said.startswith("states no effect (democonn/__init__.py:"), said
    assert any("the caller confirms the call" in each for each in move.decide)
    # Its caller confirmed it before, and no hint made the gate ask. The command makes
    # it ask and claims nothing about it.
    assert '"demo_note": "not stated"' in (
        checkout / "democonn/connector_contracts.py"
    ).read_text(encoding="utf-8").replace("'", '"')


@pytest.mark.parametrize(
    ("signature", "left"),
    [
        ("confirm: bool = False", ""),
        ("confirm: bool = False, b: int = 1", "b: int = 1"),
        ("a: int, confirm: bool = False", "a: int"),
        (
            "a: int, confirm: bool = Field(default=False), b: int = 1",
            "a: int, b: int = 1",
        ),
        ("a: int, *, confirm: bool, b: int", "a: int, *, b: int"),
        ("a: int, *, confirm: bool = False", "a: int"),
        ("*, confirm: bool = False", ""),
    ],
)
def test_one_parameter_leaves_a_signature_in_order(signature: str, left: str) -> None:
    old = f"@mcp.tool\ndef wipe({signature}):\n    return 1\n"
    served = {1: {"demo_wipe", "demo_wipe_too"}}
    new, tools = move_edits.drop_confirmations(old, [], served)
    assert new == old.replace(signature, left)
    assert tools == ["demo_wipe", "demo_wipe_too"]
    assert move_edits.drop_confirmations(new, [], served) == (new, [])
    assert move_edits.drop_confirmations(old, [], {}) == (old, []), "not served"


@pytest.mark.parametrize(
    "body",
    [
        "    if not confirm:\n        log()\n        return 1\n    return 2\n",
        "    if not confirm:\n        return 1\n    else:\n        return 2\n",
        "    if confirm:\n        return 1\n    return 2\n",
        "    return send(confirm=confirm)\n",
        "    def inner():\n        return confirm\n    return inner()\n",
    ],
)
def test_an_argument_with_another_use_stays(body: str) -> None:
    old = f"@mcp.tool\ndef wipe(confirm: bool = False):\n{body}"
    assert move_edits.drop_confirmations(old, [], {1: {"wipe"}}) == (old, [])


def test_an_argument_that_a_caller_in_the_package_gives_stays() -> None:
    old = "def wipe(confirm=False):\n    return 1\n"
    passed = move_edits.confirmed_by_caller(["api.wipe(confirm=True)\n", "other()\n"])
    assert passed == {"wipe"}
    served = {1: {"wipe"}}
    assert move_edits.drop_confirmations(old, passed, served) == (old, [])
    guarded = "def wipe(confirm=False):\n    if not confirm:\n        return 0\n    return 1\n"
    assert move_edits.drop_confirmations(guarded, [], {}) == (guarded, []), "no tool"
    reached = move_edits.referred_to(["import api\napi.wipe()\n"])
    assert "wipe" in reached
    assert move_edits.drop_confirmations(guarded, [], served, reached) == (guarded, [])


def test_the_command_never_lowers_a_stated_effect(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = checkout / "democonn" / "connector_contracts.py"
    text = table.read_text(encoding="utf-8")
    table.write_text(
        text + '\nEFFECTS = {"demo_ingest_items": "destructive"}\n', encoding="utf-8"
    )
    monkeypatch.setattr(
        connector_move,
        "ingest_proofs",
        lambda *_: {"demo_ingest_items": IngestProof(ingests=True)},
    )
    move = _run(checkout)
    assert '"demo_ingest_items": "destructive"' in table.read_text(encoding="utf-8")
    assert any(
        "demo_ingest_items" in each and "EFFECTS" in each for each in move.decide
    )


_PROVEN = {"demo_ingest_items": IngestProof(ingests=True)}
_PLACES = {
    "EFFECTS": "",
    "its destructive hint": 'annotations={"destructiveHint": True}',
    "its metadata": 'meta={"effect": "destructive"}',
    "@destructive_operation": "",
    "@destructive_actions": "",
    "@effect_by_call": 'annotations={"destructiveHint": True}, '
    'meta={"scion/consequences": ["settings"]}',
    "a prompt or a contract": "",
}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.13")
@pytest.mark.parametrize("place", _PLACES)
def test_a_statement_in_any_place_keeps_an_ingest_tool_asking(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    package = checkout / "democonn"
    table = package / "connector_contracts.py"
    mark = {
        "@destructive_operation": "destructive.destructive_operation",
        "@destructive_actions": 'destructive.destructive_actions("wipe")',
        "@effect_by_call": "dispatch_effect.effect_by_call(lambda _: None)",
    }.get(place, "lambda function: function")
    init = package / "__init__.py"
    init.write_text(
        init.read_text(encoding="utf-8")
        + f"""

import dataclasses

from scion_sdk.mcp import destructive, dispatch_effect


async def _stated(action: str = "") -> dict:
    return {{}}


def _states(context):
    marked = ({mark})(_stated)
    context.server.tool(name="demo_ingest_items", {_PLACES[place]})(marked)


connector = dataclasses.replace(connector, extra_registrations=(_states,))
""",
        encoding="utf-8",
    )
    if place == "EFFECTS":
        text = table.read_text(encoding="utf-8")
        said = '\nEFFECTS = {"demo_ingest_items": "destructive"}\n'
        table.write_text(text + said, encoding="utf-8")
    if place == "a prompt or a contract":
        monkeypatch.setattr(
            connector_move, "_asked_by_text", lambda *_: {"demo_ingest_items"}
        )
    monkeypatch.setattr(connector_move, "ingest_proofs", lambda *_: _PROVEN)
    move = _run(checkout)
    assert '"demo_ingest_items": "write"' not in table.read_text(encoding="utf-8")
    assert move.settled == []
    assert any("demo_ingest_items" in each and place in each for each in move.decide)


def test_a_report_counts_each_part() -> None:
    move = Move(changed=["a"], doubtful={"t": "why"}, unstated={"u": "sends PUT"})
    assert move.lines() == [
        "changed: 1",
        "  a",
        "asks, not proven to read: 1",
        "  t: why",
        "declared as a read, not proven: 0",
        "asks, effect not stated: 1",
        "  u: sends PUT",
        "only ingest, proven: 0",
        "to decide: 0",
    ]


def test_the_driver_override_goes_and_every_other_stays() -> None:
    both = '[tool.uv]\noverride-dependencies = [\n    "fastmcp-slim>=4",\n    "x==1",\n]\n\n[a]\n'
    assert move_edits.drop_driver_override(both) == (
        '[tool.uv]\noverride-dependencies = [\n    "x==1",\n]\n\n[a]\n'
    )
    alone = both.replace('    "x==1",\n', "")
    assert move_edits.drop_driver_override(alone) == "[a]\n"


def test_a_binding_names_its_contract_and_no_digest() -> None:
    old = 'b = IngestBinding(connector="demo", stream="s", contract_digest=DIGEST)\n'
    new = move_edits.bind_contracts(old)
    assert (
        new
        == 'b = IngestBinding(connector="demo", stream="s", contract_iri="contract:demo")\n'
    )
    assert move_edits.bind_contracts(new) == new


def test_an_approval_is_bound_to_its_call() -> None:
    old = (
        "import asyncio\n\n\nasync def go(client, name, given):\n"
        '    await client.call_tool(name, given, meta={"arbora/approval_ref": "ok"})\n'
    )
    new = move_edits.bind_approvals(old)
    assert '"arbora/approval_ref": issue_approval(name, given)' in new
    assert "def _approvals(approval_verifier):" in new
    assert move_edits.bind_approvals(new) == new
    refusal = old + 'CODE = "approval_unbound"\n'
    assert move_edits.bind_approvals(refusal) == refusal, "it tests the refusal"


def test_a_test_transport_accepts_the_installed_version() -> None:
    old = (
        "import asyncio\n\n\nclass Fake:\n"
        "    async def source_status(self, a, b):\n        return None\n\n"
        "    async def submit(self, request):\n        return None\n"
    )
    new = move_edits.accept_version(old, "demo-dist")
    assert 'return AcceptedContract(installed_version("demo-dist"))' in new
    assert move_edits.accept_version(new, "demo-dist") == new


def test_a_mapping_reference_has_the_form_of_the_engine() -> None:
    old = 'a = "contract:demo#Item"\nb = r.mapping_reference.endswith("#Item")\n'
    new = move_edits.refer_to_mappings(old)
    assert new == (
        'a = "connector:demo#mappings/Item"\n'
        'b = r.mapping_reference.endswith("#mappings/Item")\n'
    )
    assert move_edits.refer_to_mappings(new) == new


def test_an_edge_has_the_key_relationship_of_its_contract() -> None:
    from scion_sdk.links import HAS_LINK_KEY, LINK_CONTRACTS

    name, contract = next(
        (n, c) for n, c in LINK_CONTRACTS.items() if c.key_relationship != HAS_LINK_KEY
    )
    old = f'edge = {{"contract": "{name}", "relationship": "{HAS_LINK_KEY}"}}\n'
    assert move_edits.scoped_link_key([old]) == contract.key_relationship
    new = move_edits.rename_link_keys(old, contract.key_relationship)
    assert new == old.replace(HAS_LINK_KEY, contract.key_relationship)
    assert move_edits.scoped_link_key(["nothing"]) is None


def test_a_prompt_asks_for_each_destructive_tool_it_names() -> None:
    prompt = json.dumps(
        {
            "instructions": {"core_directive": "Use demo_drop and demo_list."},
            "agent": {"tools": ["demo_drop", "demo_list"]},
        }
    )
    new = move_edits.list_approvals(prompt, {"demo_drop", "demo_other"})
    asked = json.loads(new)["agent"]["guardrails"]["approval_required"]
    assert asked == ["call demo_drop"]
    assert move_edits.list_approvals(new, {"demo_drop", "demo_other"}) == new


@pytest.mark.parametrize(
    ("name", "text", "said"),
    [
        ("demo_app_list_queue", "List the jobs.", ""),
        ("demo_app_get_session", "", "session"),
        ("demo_app_get_thing", "Executes GET /things", ""),
        ("demo_app_open_checkout", "Create a payment session.", "create"),
        ("demo_app_ingest_items", "", "ingest"),
    ],
)
def test_the_words_of_a_tool_speak_of_an_action(
    name: str, text: str, said: str
) -> None:
    assert spoken_action("demo_app", name, text) == said


def test_a_name_that_sends_or_pays_is_known() -> None:
    assert names_an_effect("demo_send_message")
    assert not names_an_effect("demo_list_messages")


@pytest.mark.parametrize(
    ("listed", "added"), [("crm_drop", "crm_send"), ("call crm_drop", "call crm_send")]
)
def test_an_approval_is_listed_in_the_form_the_agent_already_uses(
    listed: str, added: str
) -> None:
    agent = {
        "tools": ["crm_drop", "crm_send"],
        "guardrails": {"approval_required": [listed]},
    }
    text = json.dumps({"agent": agent})
    new = json.loads(list_approvals(text, {"crm_drop", "crm_send"}))
    assert new["agent"]["guardrails"]["approval_required"] == [listed, added]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.24")
def test_a_proven_read_leaves_the_list_unless_a_person_wrote_why() -> None:
    agent = {
        "tools": ["crm_drop", "crm_list", "crm_wages", "crm_open"],
        "guardrails": {
            "approval_required": [
                "crm_drop",
                "call crm_list",
                "crm_wages",
                "crm_open",
                "any bulk change",
            ],
            "approval_reasons": {"crm_wages": "the answer holds wages", "crm_list": ""},
        },
    }
    new = list_approvals(
        json.dumps({"agent": agent}), {"crm_drop"}, {"crm_list", "crm_wages"}
    )
    asked = json.loads(new)["agent"]["guardrails"]["approval_required"]
    assert asked == ["crm_drop", "crm_wages", "crm_open", "any bulk change"]
    assert list_approvals(new, {"crm_drop"}, {"crm_list", "crm_wages"}) == new


class _Annotated:
    _http: httpx.Client

    def drop(self) -> None:
        self._http.delete("/items")

    def look(self) -> None:
        self._http.get("/items")


def test_a_connector_may_walk_its_class_while_the_verbs_are_read() -> None:
    with connector_move._unstated_verbs():
        found = {
            name: method_tools.operation_verb(function)
            for name, function in vars(_Annotated).items()
            if name in ("drop", "look")
        }
    assert found == {"drop": "DELETE", "look": "GET"}


def test_a_proven_ingest_without_a_table_to_state_it_goes_to_a_person(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    init = checkout / "democonn" / "__init__.py"
    init.write_text(init.read_text(encoding="utf-8") + _LOOKS_HARMLESS)
    (checkout / "democonn" / "connector_contracts.py").unlink()
    proof = IngestProof(ingests=True)
    monkeypatch.setattr(
        connector_move, "ingest_proofs", lambda *_: {"demo_store": proof}
    )
    move = _run(checkout)
    assert not any(each.startswith("effects:") for each in move.decide), move.json()
    assert any("to declare the effect of: demo_store" in each for each in move.decide)
    assert move.settled == []


def test_a_proven_ingest_runs_with_its_reason_and_a_stale_entry_is_named(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    init = checkout / "democonn" / "__init__.py"
    text = _LOOKS_HARMLESS.replace("demo_store(name: str)", "demo_store(status: str)")
    init.write_text(init.read_text(encoding="utf-8") + text.replace("return name", ""))
    contracts = checkout / "democonn" / "connector_contracts.py"
    contracts.write_text(
        contracts.read_text(encoding="utf-8")
        + '\nPLAIN_WRITES = {"demo_stor": "adds a note that can go again"}\n',
        encoding="utf-8",
    )
    proof = IngestProof(ingests=True)
    monkeypatch.setattr(
        connector_move, "ingest_proofs", lambda *_: {"demo_store": proof}
    )
    move = _run(checkout)
    assert move.settled == ["demo_store"], move.json()
    assert "demo_store" not in {**move.unstated, **move.doubtful}
    held = contracts.read_text(encoding="utf-8")
    assert "only stores its own records" in held and "'status'" in held
    (stale,) = (each for each in move.decide if "PLAIN_WRITES['demo_stor']" in each)
    assert "names no served tool" in stale
    before = _tree(checkout)
    assert _run(checkout).changed == [] and _tree(checkout) == before
