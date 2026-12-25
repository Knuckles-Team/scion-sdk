"""One entry leaves an array of a TOML file; every other byte stays."""

from __future__ import annotations

import tomllib

import pytest

from scion_sdk.connector_builder import move_edits
from scion_sdk.connector_builder.move_edits import drop_driver_override
from scion_sdk.connector_builder.toml_entries import with_strings, without_entries

pytestmark = pytest.mark.spec("SCION-CONNECTOR-BUILDER-R062.7")

_DRIVER = '    "fastmcp-slim[client,server]>=4.1.0",\n'
_HEAD = "[tool.uv]\noverride-dependencies = [\n"


@pytest.mark.parametrize(
    "rest",
    [
        '    # the library caps it (request "remove the upper bound"); [see it]\n    "x>=1",\n',
        '    "x>=1", # why: "y" and ]\n',
        "    # it's one quote\n    'x>=1',\n",
        "    \"x[a,b]>=1; python_version < '3.13' and extra == 'c'\",\n",
        '    "x>=1"\n',
        '    # nothing else, but a reason "with quotes" ]\n',
        '    "fast#mcp>=1",\n',
    ],
)
@pytest.mark.parametrize("first", [True, False])
def test_only_the_driver_leaves_the_array(rest: str, first: bool) -> None:
    if not first and not rest.rstrip().endswith((",", "]")):
        rest = rest.replace('"\n', '",\n')
    inner = _DRIVER + rest if first else rest + _DRIVER
    text = f"[a]\nb = 1\n\n{_HEAD}{inner}]\n\n[c]\nd = [1]\n"
    assert drop_driver_override(text) == text.replace(_DRIVER, "")
    assert drop_driver_override(text.replace(_DRIVER, "")) == text.replace(_DRIVER, "")


def test_a_comment_behind_the_driver_stays() -> None:
    text = f'{_HEAD}    "fastmcp>=4", # the old line\n    "x>=1",\n]\n'
    new = drop_driver_override(text)
    assert "# the old line" in new
    assert tomllib.loads(new) == {"tool": {"uv": {"override-dependencies": ["x>=1"]}}}


def test_an_array_in_one_line_and_an_empty_one() -> None:
    text = '[tool.uv]\noverride-dependencies = ["fastmcp>=4", "x>=1"]\n'
    assert drop_driver_override(text) == text.replace('"fastmcp>=4", ', "")
    alone = '[tool.uv]\nx = 1\noverride-dependencies = ["fastmcp>=4"]\n[c]\n'
    assert drop_driver_override(alone) == "[tool.uv]\nx = 1\n[c]\n"


def test_the_same_words_elsewhere_are_not_the_array() -> None:
    text = (
        '[other]\noverride-dependencies = ["fastmcp>=4"]\n[a]\n'
        'text = """\n[tool.uv]\noverride-dependencies = [\'fastmcp\']\n"""\n'
        "# [tool.uv]\n"
    )
    assert drop_driver_override(text) == text
    real = text + _HEAD + _DRIVER + "]\n"
    assert drop_driver_override(real) == text


def test_a_form_that_the_scanner_does_not_know_is_left_to_a_person() -> None:
    text = 'tool.uv.override-dependencies = ["fastmcp>=4"]\n'
    with pytest.raises(ValueError, match="by hand"):
        without_entries(text, "tool.uv", "override-dependencies", lambda _: True)


def test_a_name_in_a_comment_binds_no_link_key() -> None:
    from scion_sdk.links import LINK_CONTRACTS

    name = next(iter(LINK_CONTRACTS))
    assert move_edits.scoped_link_key([f'x = 1  # as "{name}" does\n']) is None
    assert move_edits.scoped_link_key([f'x = "{name}"\n']) is not None


def test_only_the_changed_strings_are_written_again() -> None:
    text = "a = 'old' # 'old' stays in a comment\nb = [\"x\", 'old']\n"
    changed = with_strings(text, lambda value: value.replace("old", "new"))
    assert changed == 'a = "new" # \'old\' stays in a comment\nb = ["x", "new"]\n'


def test_a_string_over_several_lines_is_edited_by_hand() -> None:
    with pytest.raises(ValueError, match="by hand"):
        with_strings('a = """old\ntext"""\n', lambda value: value.replace("old", "new"))
