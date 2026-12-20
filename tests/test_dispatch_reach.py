"""A served tool whose call reaches nothing fails the shared conformance run."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from connector_dist import build

from scion_sdk.connector import resolve_connector
from scion_sdk.testing.conformance import run_check
from scion_sdk.testing.dispatch_reach import dead_calls

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.10")

CLIENT = '''\
from pydantic import BaseModel


class Api:
    """The real client of the demo connector."""

    def __init__(self, base_url: str = "") -> None:
        self.base_url = base_url

    def list_items(self) -> list[dict[str, str]]:
        return [{"id": "1"}]

    def describe(self, namespace: str) -> dict[str, str]:
        return {"namespace": namespace}

    def scale(self, name: str, replicas: int, namespace: str = "default") -> dict:
        return {"name": name, "replicas": replicas, "namespace": namespace}

    def restart(self, name: str) -> dict:
        raise NotImplementedError

    def status(self, name: str) -> dict:
        return {"state": "ok"}


class Facts(BaseModel):
    """A value class: a pydantic model answers any attribute of its fields."""

    name: str = ""


def get_client() -> Api:
    return Api()
'''

TOOLS = """\
from democonn.client import Api, get_client


def _dispatch(action, target_manager, namespace, name, replicas):
    if action == "list_items":
        return target_manager.list_items()
    if action == "describe":
        return target_manager.describe(namespace)
    if action == "scale":
        return target_manager.scale(name, replicas, namespace=namespace)
    return target_manager.RUNNER


_ACTIONS = {"all": _dispatch}


def register_demo_tools(mcp):
    @mcp.tool()
    async def demo_group(action: str, namespace: str = "default", name: str = "", replicas: int = 1):
        backend = "docker"
        client = get_client()
        label = backend.lower()
        return _ACTIONS["all"](action, client, namespace, name, replicas), label

    @mcp.tool()
    async def demo_direct(name: str, client: Api = None):
        return client.describe(namespace=name)
"""


def _findings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tools: str,
    client: str = CLIENT,
    extra: dict[str, str] | None = None,
):
    build(
        tmp_path,
        extra_files={"client.py": client, "tools.py": tools, **(extra or {})},
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        monkeypatch.delitem(sys.modules, name)
    try:
        return dead_calls(resolve_connector("democonn")), tmp_path
    finally:
        for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
            sys.modules.pop(name)


def _reasons(tmp_path, monkeypatch, tools: str, client: str = CLIENT) -> list[str]:
    reach, _ = _findings(tmp_path, monkeypatch, tools, client)
    return [f"{f.call}: {f.reason}" for f in reach.findings]


def test_a_complete_connector_has_no_finding(tmp_path, monkeypatch) -> None:
    complete = TOOLS.replace("    return target_manager.RUNNER\n", "    return None\n")
    reach, _ = _findings(tmp_path, monkeypatch, complete)
    assert reach.findings == []
    assert reach.tools == 2
    assert reach.checked >= 4


def test_a_call_to_a_method_no_class_defines_fails_the_check(
    tmp_path, monkeypatch
) -> None:
    tools = TOOLS.replace(
        "target_manager.RUNNER", "target_manager.list_deployments(namespace=namespace)"
    )
    reasons = _reasons(tmp_path, monkeypatch, tools)
    assert reasons == ["target_manager.list_deployments: no class defines it (Api)"]


def test_arguments_no_signature_accepts_fail_the_check(tmp_path, monkeypatch) -> None:
    tools = TOOLS.replace(
        "target_manager.RUNNER", "target_manager.describe(namespace, force=True)"
    )
    tools = tools.replace("client.describe(namespace=name)", "client.scale(name)")
    assert _reasons(tmp_path, monkeypatch, tools) == [
        "target_manager.describe: no class accepts these arguments",
        "client.scale: no class accepts these arguments",
    ]


def test_a_dispatch_table_helper_is_checked_against_every_backend_class(
    tmp_path, monkeypatch
) -> None:
    client = (
        CLIENT
        + """

class Podman:
    def list_items(self) -> list[dict[str, str]]:
        return []

    def deploy(self, name: str) -> dict:
        return {"name": name}
"""
    )
    tools = TOOLS.replace("target_manager.RUNNER", "target_manager.deploy(name)")
    assert _reasons(tmp_path, monkeypatch, tools, client) == []
    tools = TOOLS.replace(
        "target_manager.RUNNER", "target_manager.deploy(name, replicas)"
    )
    assert _reasons(tmp_path, monkeypatch, tools, client) == [
        "target_manager.deploy: no class accepts these arguments"
    ]


def test_a_placeholder_method_fails_the_check(tmp_path, monkeypatch) -> None:
    client = CLIENT.replace(
        'return {"state": "ok"}', 'return {"state": "ok", "uptime": 1}'
    )
    tools = TOOLS.replace("target_manager.RUNNER", "target_manager.restart(name)")
    assert _reasons(tmp_path, monkeypatch, tools, client) == [
        "target_manager.restart: raises NotImplementedError"
    ]
    tools = TOOLS.replace("target_manager.RUNNER", "target_manager.status(name)")
    assert _reasons(tmp_path, monkeypatch, tools, client) == [
        "target_manager.status: returns a constant for any input"
    ]


def test_the_shared_conformance_run_names_the_dead_call(tmp_path, monkeypatch) -> None:
    tools = TOOLS.replace("target_manager.RUNNER", "target_manager.list_deployments()")
    build(tmp_path, extra_files={"client.py": CLIENT, "tools.py": tools})
    monkeypatch.syspath_prepend(str(tmp_path))
    # Another test of this worker may have left its own `democonn` imported: start clean.
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        monkeypatch.delitem(sys.modules, name)
    try:
        resolved = resolve_connector("democonn")
        with pytest.raises(AssertionError, match=r"demo_group.*list_deployments"):
            run_check("dispatch_reach", resolved)
    finally:
        for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
            sys.modules.pop(name)


UNLOADED_TOOLS = TOOLS.replace(
    "from democonn.client import Api, get_client\n",
    "import a_dependency_that_is_not_installed\n\nfrom democonn.client import Api, get_client\n",
)


def test_a_tool_module_that_does_not_import_is_a_finding(tmp_path, monkeypatch) -> None:
    reach, _ = _findings(
        tmp_path, monkeypatch, TOOLS, extra={"more_tools.py": UNLOADED_TOOLS}
    )
    assert [f.where for f in reach.findings] == ["democonn.more_tools"]
    assert "does not load: ModuleNotFoundError" in reach.findings[0].reason
    assert "2 tool(s)" in reach.findings[0].reason
    assert reach.skipped == []


def test_a_tool_module_that_cannot_be_parsed_is_a_finding(
    tmp_path, monkeypatch
) -> None:
    broken = "def register(mcp):\n    @mcp.tool()\n    def t(:\n"
    reach, _ = _findings(tmp_path, monkeypatch, TOOLS, extra={"broken.py": broken})
    assert [f.where for f in reach.findings] == ["democonn.broken"]
    assert "tools it may define" in reach.findings[0].reason


def test_a_module_without_tools_that_does_not_import_is_named_not_failed(
    tmp_path, monkeypatch
) -> None:
    optional = "import a_dependency_that_is_not_installed\n"
    reach, _ = _findings(tmp_path, monkeypatch, TOOLS, extra={"optional.py": optional})
    assert reach.findings == []
    assert len(reach.skipped) == 1
    assert reach.skipped[0].startswith("democonn.optional: ModuleNotFoundError")


SUBOBJECTS = CLIENT.replace(
    "class Api:",
    """class Stats:
    def count(self, kind: str) -> int:
        return len(kind)


class Api:
    stats: Stats""",
).replace(
    "        self.base_url = base_url\n",
    "        self.base_url = base_url\n        self.stats = Stats()\n",
)

SUB_TOOLS = """from democonn.client import get_client


def register_demo_tools(mcp):
    @mcp.tool()
    async def demo_stats(kind: str):
        client = get_client()
        return client.stats.count(kind), client.stats.average(kind)
"""


def test_attributes_of_a_typed_clients_sub_object_are_checked(
    tmp_path, monkeypatch
) -> None:
    assert _reasons(tmp_path, monkeypatch, SUB_TOOLS, SUBOBJECTS) == [
        "client.stats.average: no class defines it (Stats)"
    ]


def test_a_sub_object_set_in_the_constructor_is_found_without_an_annotation(
    tmp_path, monkeypatch
) -> None:
    client = SUBOBJECTS.replace("    stats: Stats", "    pass")
    assert _reasons(tmp_path, monkeypatch, SUB_TOOLS, client) == [
        "client.stats.average: no class defines it (Stats)"
    ]
