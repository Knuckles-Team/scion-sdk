"""The rule by which the builder states the HTTP method of an operation."""

from __future__ import annotations

import ast
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from connector_dist import CLIENT, build

from scion_sdk.connector_builder.cli import main
from scion_sdk.connector_builder.verb_statements import (
    ACTION_WORDS,
    ASKS,
    CHANGES,
    READS,
    Judgement,
    contradictions,
    described_action,
    gives_a_secret,
    judge,
    judged_operations,
    named_action,
    review_digest,
    shared_sign_in,
    unreviewed_reads,
    write_statements,
)
from scion_sdk.connector_builder.verb_trace import followed_verbs

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.12")


class Api:
    def __init__(self, url: str) -> None:
        self._url = url
        self._http = httpx.Client(base_url=url)

    def _get(self, path: str, **params: Any) -> Any:
        return self._http.get(f"{self._url}{path}", params=params).json()

    def list_users(self) -> Any:
        return self._get("/users")

    def get_user(self, ident: str) -> Any:
        return self._get(f"/users/{ident}")

    def has_user(self, ident: str) -> Any:
        return self._http.head(f"/users/{ident}")

    def empty_it(self) -> Any:
        return self._get("/jobs")

    def look(self) -> Any:
        return self._get("/jobs/clear-queue")

    def look_camel(self) -> Any:
        return self._get("/jobs/clearQueue")

    def look_by_query(self) -> Any:
        return self._get("/api?do=restart")

    def look_by_parameter(self) -> Any:
        return self._get("/api", do="pause")

    def look_for_secrets(self) -> Any:
        return self._get("/users/1/api_tokens")

    def look_at(self, path: str) -> Any:
        return self._get(path)

    def look_under(self, ident: str, action: str) -> Any:
        return self._get(f"/jobs/{ident}/{action}")

    def look_with(self, command: str) -> Any:
        return self._get("/api", c=command)

    def list_queue(self) -> Any:
        return self._get("/queue")

    def list_restart(self) -> Any:
        return self._get("/restart")

    def list_from(self, start: int) -> Any:
        return self._http.get("/users", params={"start": start})

    def get_endpoint(self, endpoint_id: str) -> Any:
        return self._get(f"/endpoints/{endpoint_id}")

    def follow(self, next_link: str) -> Any:
        return self._get(f"/users/{next_link}")

    def get_run(self, ident: str) -> Any:
        return self._get(f"/runs/{ident}")

    def get_result(self, ident: str) -> Any:
        return self._get(f"/jobs/{ident}/run")

    def get_by_key(self, key: str) -> Any:
        return self._get(f"/definitions/key/{key}")

    def get_api_key(self, ident: str) -> Any:
        return self._get(f"/apiKey/{ident}")

    def consume_records(self) -> Any:
        return self._get("/records")

    def remove_user(self, ident: str) -> Any:
        return self._http.delete(f"/users/{ident}")

    def unknown(self) -> Any:
        return self._other.fetch("/users")  # type: ignore[attr-defined]


def judged(name: str) -> Judgement:
    function = getattr(Api, name)
    return judge(f"t_{name}", function, followed_verbs(function, Api))


@pytest.mark.parametrize(
    ("name", "effect", "verb"),
    [
        ("list_users", READS, "GET"),
        ("get_user", READS, "GET"),
        ("has_user", READS, "HEAD"),
        ("empty_it", CHANGES, "GET"),
        ("look", CHANGES, "GET"),
        ("look_camel", CHANGES, "GET"),
        ("look_by_query", CHANGES, "GET"),
        ("look_by_parameter", CHANGES, "GET"),
        ("look_for_secrets", CHANGES, "GET"),
        ("look_at", ASKS, "GET"),
        ("look_under", ASKS, "GET"),
        ("look_with", ASKS, "GET"),
        ("list_queue", READS, "GET"),
        ("get_run", READS, "GET"),
        ("get_result", CHANGES, "GET"),
        ("get_by_key", READS, "GET"),
        ("get_api_key", CHANGES, "GET"),
        ("consume_records", CHANGES, "GET"),
        ("list_restart", CHANGES, "GET"),
        ("list_from", READS, "GET"),
        ("get_endpoint", READS, "GET"),
        ("follow", ASKS, "GET"),
        ("remove_user", CHANGES, "DELETE"),
        ("unknown", ASKS, None),
    ],
)
def test_only_a_get_without_an_action_is_a_read(
    name: str, effect: str, verb: str | None
) -> None:
    found = judged(name)
    assert (found.effect, found.verb) == (effect, verb), found


_SOURCE = '''"""ä client."""
class Api:
    def one(self):
        """List them."""
        return 1

    def two(self, a):
        """List them.

        Args:
            a: the ä.
        """
        return 2

    @property
    def three(self):
        return 3

    def four(self): return 4

    def five(self):
        """Clear it."""
        return 5
'''


def _found(path: Path, method: str, line: int, **changes: Any) -> Judgement:
    values = {"effect": READS, "verb": "GET", "reason": "", "stated": None, **changes}
    return Judgement(
        tool=f"t_{method}",
        method=method,
        addresses=("{self._url}/a/{ident}",),
        file=str(path),
        line=line,
        **values,
    )


def test_a_statement_is_written_where_the_server_reads_it(tmp_path: Path) -> None:
    path = tmp_path / "api.py"
    path.write_text(_SOURCE, encoding="utf-8")
    found = [
        _found(path, "one", 3),
        _found(path, "two", 7, verb="DELETE", effect=CHANGES),
        _found(path, "three", 15),
        _found(path, "four", 19),
        _found(path, "five", 21, effect=CHANGES, reason="word: clear"),
        _found(tmp_path.parent / "other.py", "six", 1),
    ]
    written = write_statements(tmp_path, found)
    assert {each.method for each in written} == {"one", "two", "three"}
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {
        node.name: ast.get_docstring(node)
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef)
    }
    assert docs["one"] == "List them.\n\nGET /a/{ident}"
    assert docs["two"] == "List them.\n\nArgs:\n    a: the ä.\n\nDELETE /a/{ident}"
    assert docs["three"] == "GET /a/{ident}"
    # A GET with an action is not stated: the statement would make it a read.
    assert docs["four"] is None and docs["five"] == "Clear it."


def test_a_stated_read_that_sends_a_write_is_a_contradiction(tmp_path: Path) -> None:
    path = tmp_path / "api.py"
    wrong = _found(path, "one", 1, verb="POST", effect=CHANGES, stated="GET")
    right = _found(path, "two", 2, stated="GET")
    unknown = _found(path, "three", 3, verb=None, effect=ASKS, stated="GET")
    assert contradictions([wrong, right, unknown]) == [wrong]


class SignsIn:
    """A client whose helper signs in before nearly every request."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._http = httpx.Client(base_url=url)

    def _call(self, method: str, path: str) -> Any:
        self._http.post(f"{self._url}/oauth2/token")
        self._http.post(f"{self._url}/audit")
        return self._http.request(method, path)

    def list_a(self) -> Any:
        return self._call("GET", "/a")

    def list_b(self) -> Any:
        return self._call("GET", "/b")

    def list_c(self) -> Any:
        return self._call("GET", "/c")

    def list_d(self) -> Any:
        return self._call("GET", "/d")

    def renew(self) -> Any:
        return self._http.post(f"{self._url}/oauth2/token")

    def drop(self) -> Any:
        return self._call("DELETE", "/a")


def test_only_a_shared_sign_in_of_a_helper_is_set_apart() -> None:
    shared = shared_sign_in(SignsIn)
    assert shared == [("POST", "{self._url}/oauth2/token")]
    # The audit note is a write that no name explains, and a direct call stays one.
    for name in ("list_a", "renew", "drop"):
        trace = followed_verbs(getattr(SignsIn, name), SignsIn, sign_in=shared)
        assert {call.verb for call in trace.reached} & {"POST", "DELETE"}, name


def test_a_stated_read_whose_name_is_an_action_asks() -> None:
    unknown = judge("t", Api.unknown, followed_verbs(Api.unknown, Api), "GET")
    assert unknown.effect == ASKS
    found = judge("t", Api.empty_it, followed_verbs(Api.empty_it, Api), "GET")
    assert (found.effect, found.reason) == (CHANGES, "word: empty")


class Plain:
    def search(self, text: str) -> Any:
        """Find records."""
        return httpx.post("https://crm.example/search", json={"q": text}).json()

    def feed(self) -> Any:
        """Set the refresh interval of a feed."""
        return httpx.get("https://crm.example/feeds").json()

    def records(self) -> Any:
        """List records."""
        return httpx.get("https://crm.example/records").json()


def _judged(name: str) -> Judgement:
    function = getattr(Plain, name)
    return judge(f"crm_{name}", function, followed_verbs(function, Plain))


def test_a_served_read_the_rule_does_not_call_one_needs_a_valid_review() -> None:
    found = [_judged("search"), _judged("feed"), _judged("records")]
    assert [each.effect for each in found] == [CHANGES, READS, READS]
    reads = [each.tool for each in found]
    missing = [(e.tool, code) for e, code in unreviewed_reads(found, reads, {})]
    # The second is a GET whose own description names a change.
    assert missing == [
        ("crm_search", "REVIEW_MISSING"),
        ("crm_feed", "REVIEW_MISSING"),
    ]
    reviews = {each.tool: ("search", each.digest) for each in found}
    assert unreviewed_reads(found, reads, reviews) == []
    assert unreviewed_reads(found, [], {}) == []
    unknown = replace(found[2], effect=ASKS, verb=None, stated="GET")
    assert unreviewed_reads([unknown], reads, {}) == []
    unstated = replace(unknown, stated=None)
    assert unreviewed_reads([unstated], reads, {}) == [(unstated, "REVIEW_MISSING")]


@pytest.mark.parametrize(
    ("method", "address", "secret"),
    [
        ("get_api_keys", "/api/api-keys", True),
        ("getUserPassword", "/users/{id}", True),
        ("get_settings", "/settings/apikey", True),
        ("show_credentials", "/c", True),
        ("rotate", "/recovery_codes", True),
        ("get_token_price", "/tokens/{address}", False),
        ("list_keys", "/keys", False),
        ("get_item", "/secrets/{name}/item", False),
    ],
)
def test_no_review_makes_a_read_of_what_gives_away_a_secret(
    method: str, address: str, secret: bool
) -> None:
    each = replace(_judged("records"), method=method, addresses=(address,))
    assert gives_a_secret(each) is secret
    reviews = {each.tool: ("query", each.digest)}
    found = unreviewed_reads([each], [each.tool], reviews)
    assert found == ([(each, "SECRET_READ")] if secret else [])
    assert unreviewed_reads([each], [], reviews) == [], "a tool that asks is in order"


def test_a_review_is_void_when_the_code_or_a_call_changes() -> None:
    before = _judged("search")

    class Changed(Plain):
        def search(self, text: str) -> Any:
            """Another description."""
            return httpx.post("https://crm.example/search", json={"q": text}).json()

    function = Changed.search
    same = judge("crm_search", function, followed_verbs(function, Changed))
    assert same.digest == before.digest

    class Moved(Plain):
        def search(self, text: str) -> Any:
            return httpx.post("https://crm.example/delete", json={"q": text}).json()

    function = Moved.search
    moved = judge("crm_search", function, followed_verbs(function, Moved))
    reviews = {"crm_search": ("search", before.digest)}
    assert unreviewed_reads([moved], ["crm_search"], reviews) == [
        (moved, "REVIEW_STALE")
    ]


@pytest.mark.parametrize(
    ("text", "action"),
    [
        ("Set the refresh interval of an RSS feed.", "set"),
        ("Sets a flag.", "set"),
        ("Open a WebSocket connection", "open"),
        ("Read the queue. Consumes the message.", "consumes"),
        ("List the settings.", ""),
        ("Get one record.\n\nIt will delete nothing.", ""),
        ("Call GET /instances", ""),
        # A real one: a GET that writes a file into cloud storage.
        (
            "Provides storage for runs. It creates a blob file in the cloud.",
            "creates a",
        ),
        ("Call GET /files It creates a blob file.", "creates a"),
    ],
)
def test_the_description_is_held_against_the_mark(text: str, action: str) -> None:
    assert described_action(text) == action


WRITING = (
    CLIENT
    + """
    def _send(self, verb: str, path: str) -> dict[str, str]:
        import httpx

        return httpx.request(verb, "https://demo.invalid" + path).json()

    def find_item(self, ident: str) -> dict[str, str]:
        return self._send("GET", f"/items/{ident}")

    def drop_item(self, ident: str) -> dict[str, str]:
        return self._send("DELETE", f"/items/{ident}")
"""
)


def test_the_command_judges_the_tools_of_the_built_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = build(tmp_path)
    source = root / "democonn" / "client.py"
    head, _, tail = WRITING.partition("\ndef get_client")
    methods = tail[tail.index("    def _send") :]
    source.write_text(
        f"{head}\n{methods}\n\ndef get_client{tail[: tail.index('    def _send')]}"
    )
    monkeypatch.syspath_prepend(str(root))
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        monkeypatch.delitem(sys.modules, name)
    found = {each.method: each for each in judged_operations("democonn")}
    assert (found["find_item"].effect, found["drop_item"].effect) == (READS, CHANGES)
    assert len(found["find_item"].digest) == 12
    assert main(["verbs", str(root), "--write"]) == 0
    assert "stated 2 operation(s)" in capsys.readouterr().out
    text = source.read_text()
    assert "GET /items/{ident}" in text and "DELETE /items/{ident}" in text


def test_a_review_reads_the_code_and_no_word_is_both_harmless_and_an_action() -> None:
    trace = followed_verbs(Api.list_users, Api)
    assert review_digest(Api.list_users, trace) == review_digest(Api.list_users, trace)
    assert "delete" in ACTION_WORDS and "list" not in ACTION_WORDS


class Files(Api):
    def save_bytes(self, dest: str) -> None:
        Path(dest).write_bytes(self._http.get("/files").content)

    def save_open(self, dest: str) -> None:
        data = self._http.get("/files").content
        with open(dest, "wb") as target:
            target.write(data)

    def save_mode(self, dest: str, kind: str) -> None:
        self._http.get("/files")
        open(dest, kind).close()

    def drop_folder(self, dest: str) -> None:
        self._http.get("/files")
        shutil.rmtree(dest)

    def read_back(self, dest: str) -> str:
        self._http.get("/files")
        with open(dest, encoding="utf-8") as source:
            return source.read()


@pytest.mark.parametrize(
    ("name", "effect"),
    [
        ("save_bytes", ASKS),
        ("save_open", ASKS),
        ("save_mode", ASKS),
        ("drop_folder", ASKS),
        ("read_back", READS),
    ],
)
def test_a_get_that_changes_a_local_file_is_no_read(name: str, effect: str) -> None:
    function = getattr(Files, name)
    found = judge(name, function, followed_verbs(function, Files))
    assert found.effect == effect
    assert found.reason == ("LOCAL_CHANGE" if effect == ASKS else "")


def test_the_word_of_an_action_is_found_in_a_name_and_not_in_a_field() -> None:
    assert named_action("restart_node", (), ()) == "restart"
    assert not named_action("list_nodes", ["/nodes"], ["restart-count"])


@pytest.mark.parametrize(
    ("name", "address", "word"),
    [
        # The word names what is read.
        ("crm_poll_get_poll_runs", "/poll_runs", ""),
        ("risk_sync_preview_retrieve", "/risks/{id}/sync_preview", ""),
        ("get_poll", "/polls/{id}", ""),
        # The word is what the call does.
        ("poll_events", "/events", "poll"),
        ("mark_read", "/items/{id}/mark", "mark"),
        ("update_list", "/lists/{id}", "update"),
        ("node_restart_get", "/nodes/{id}", "restart"),
        ("job_run_get", "/jobs/{id}/run", "run"),
        ("get_node", "/nodes/{id}/restart", "restart"),
        ("get_item", "/items/{id}/delete", "delete"),
    ],
)
def test_a_word_that_names_a_thing_is_no_action(
    name: str, address: str, word: str
) -> None:
    assert named_action(name, [address], ()) == word


class Pages:
    def __init__(self) -> None:
        self.http = httpx.Client()

    def get_calendar(self, start: str | None = None, format: str = "json") -> Any:
        params: dict[str, Any] = {}
        params["start"] = start
        params["format"] = format
        return self.http.get("/calendar", params=params).json()

    def get_job(self) -> Any:
        params: dict[str, Any] = {}
        params["restart"] = "1"
        return self.http.get("/jobs", params=params).json()


def test_a_field_that_says_where_a_list_begins_is_no_action() -> None:
    found = [
        judge(name, getattr(Pages, name), followed_verbs(getattr(Pages, name), Pages))
        for name in ("get_calendar", "get_job")
    ]
    assert [(each.effect, each.reason) for each in found] == [
        (READS, ""),
        (CHANGES, "word: restart"),
    ]
