"""Redaction decides from the semantic type of the owning record (SCION-CONNECTOR-CONTROL-R933, R934)."""

from __future__ import annotations

import pytest

from scion_sdk.privacy import sanitize_for_persistence as s


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R933")
def test_team_and_channel_display_names_are_not_personal():
    out, _ = s(
        {
            "teams": [{"id": "t1", "displayName": "Platform Team"}],
            "channel": {"id": "c1", "display_name": "Town Square", "type": "O"},
            "record": {"type": "Team", "displayName": "Ops"},
            "bare": {"id": "x", "displayName": "Weekly Sync"},
        },
        deny_terms=[],
    )
    assert out["teams"][0]["displayName"] == "Platform Team"
    assert out["channel"]["display_name"] == "Town Square"
    assert out["record"]["displayName"] == "Ops"
    assert out["bare"]["displayName"] == "Weekly Sync"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R933")
def test_a_person_display_name_is_still_redacted():
    out, report = s(
        {
            "user": {"displayName": "Alice Smith"},
            "members": [{"displayName": "Bob"}],
            "rec": {"@type": "Person", "displayName": "Carol"},
            "profile": {"displayName": "Dan", "email_address": "x"},
            "p2": {"displayName": "Eve", "username": "eve"},
            "p3": {"displayName": "Fay", "first_name": "Fay"},
        },
        deny_terms=[],
    )
    assert out["user"]["displayName"] == "[REDACTED_PERSON]"
    assert out["members"][0]["displayName"] == "[REDACTED_PERSON]"
    assert out["rec"]["displayName"] == "[REDACTED_PERSON]"
    assert out["p2"]["displayName"] == "[REDACTED_PERSON]"
    assert out["p3"]["displayName"] == "[REDACTED_PERSON]"
    assert out["p2"]["username"] == "[REDACTED_PERSON]"
    assert report.changed
