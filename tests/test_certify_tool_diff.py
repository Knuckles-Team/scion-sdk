"""The release tool-name diff replaces the successor-parity refusal.

SCION-CONNECTOR-CONTROL-R940.4: the condensed cutover changes tool names
wholesale, so a successor release is not refused for renaming its surface;
it reports the diff. ``tool_name_diff`` reports the kept, added and removed
tool names of two releases and refuses duplicate names.
"""

from __future__ import annotations

import pytest

from scion_sdk.certify.tool_diff import ToolNameDiff, tool_name_diff


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R940.4")
def test_the_release_diff_reports_kept_added_and_removed_tools() -> None:
    predecessor = ["demo_items", "demo_users", "demo_legacy"]
    successor = ["demo_items", "demo_projects", "demo_users"]
    diff = tool_name_diff(predecessor, successor)
    assert isinstance(diff, ToolNameDiff)
    assert diff.kept == ("demo_items", "demo_users")
    assert diff.added == ("demo_projects",)
    assert diff.removed == ("demo_legacy",)
    # A rename is a report, never a refusal: the whole surface may change.
    wholesale = tool_name_diff(["old_one"], ["new_one", "new_two"])
    assert wholesale.kept == ()
    assert wholesale.removed == ("old_one",)
    assert wholesale.document() == {
        "kept": [],
        "added": ["new_one", "new_two"],
        "removed": ["old_one"],
    }
    # Duplicate names in either release refuse.
    with pytest.raises(ValueError, match="duplicate"):
        tool_name_diff(["a", "a"], ["a"])
    with pytest.raises(ValueError, match="duplicate"):
        tool_name_diff(["a"], ["a", "a"])
