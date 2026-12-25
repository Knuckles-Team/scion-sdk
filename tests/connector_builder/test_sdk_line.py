"""The range of the SDK moves with every text that repeats it."""

from __future__ import annotations

import pytest

from scion_sdk.connector_builder.sdk_line import (
    SdkLine,
    require_sdk,
    restate_line,
    stated_line,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-BUILDER-R062.7")

_PROJECT = (
    '# "scion-sdk>=0.1" was the first one\n[project]\ndependencies = [\n'
    '    "scion-sdk[mcp, storage-s3]>=0.16.0,<0.17; python_version > \'3\'", # "why"\n'
    '    "scion-sdk-extra>=1",\n    "scion-sdk @ file:///x",\n    "medulla>=3",\n]\n'
)
_OLD = SdkLine(0, 16, "0.16.0")


def test_the_range_is_the_one_of_the_moved_rules() -> None:
    new = require_sdk(_PROJECT, "0.18.3")
    assert new == _PROJECT.replace(">=0.16.0,<0.17;", ">=0.18.0,<0.19;")
    assert require_sdk(new, "0.18.3") == new
    plain = "# why\nscion-sdk[mcp]>=0.6.4,<0.7.0\nrequests>=2"
    assert require_sdk(plain, "0.18.3", plain=True) == (
        "# why\nscion-sdk[mcp]>=0.18.0,<0.19\nrequests>=2"
    )


def test_the_stated_line_is_read_from_the_entry_and_not_from_a_comment() -> None:
    assert stated_line(_PROJECT) == _OLD
    assert stated_line('[project]\ndependencies = ["scion-sdk", "x>=1"]\n') is None


def test_the_bound_test_and_its_row_follow() -> None:
    test = (
        '"""The connector serves the scion-sdk 0.16 line (ROW)."""\n'
        "def test_the_scion_sdk_0_16_line_is_served() -> None:\n"
        '    assert ">=0.16.0" in r and "<0.17" in r\n'
        '    assert v.startswith("0.16.")\n'
        "    assert _release(v) >= (0, 16)  # at the 0.16.0 floor\n"
    )
    new = restate_line(test, _OLD, "0.18.0")
    assert "0.16" not in new and "0_16" not in new and "0.17" not in new
    assert "scion-sdk 0.18 line" in new and '"<0.19"' in new and '"0.18."' in new
    assert ">= (0, 18)  # at the 0.18.0 floor" in new
    spec = (
        "# Rows\n| `R2` | must raise its floor to scion-sdk 0.16.0 |\n"
        "| `R3` | serves the scion-sdk 0.16 line, >=0.16.0,<0.17, a 0.16.x release of the 0.16 line |"
        " `tests/test_scion_0_16.py::test_the_scion_sdk_0_16_line_is_served` |\n"
    )
    new = restate_line(spec, _OLD, "0.18.0")
    assert new.splitlines()[1] == spec.splitlines()[1], "history stays"
    assert new.splitlines()[2] == (
        "| `R3` | serves the scion-sdk 0.18 line, >=0.18.0,<0.19, a 0.18.x release of the 0.18 line |"
        " `tests/test_scion_sdk_line.py::test_the_scion_sdk_line_is_served` |"
    )
    assert restate_line("nothing about it", _OLD, "0.18.0") == "nothing about it"


@pytest.mark.parametrize(
    "text",
    [
        "fails when a pin leaves the {} line or the lock resolves another line",
        "fails when a pin drops below the {} floor or the lock resolves an older one",
        "Outcome: every requirement holds the {} floor",
        "reads uv.lock for a resolved scion-sdk of {} or newer",
        "parses uv.lock for the {} scion-sdk line",
    ],
)
def test_what_the_bound_test_reads_follows_even_from_an_older_line(text: str) -> None:
    assert restate_line(text.format("0.14"), _OLD, "0.18.0") == text.format("0.18")
    history = "raised the floor to scion-sdk 0.14.0 and left the 0.14 line"
    assert restate_line(history, _OLD, "0.18.0") == history
