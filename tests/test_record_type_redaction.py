"""Redaction decides from the semantic type of the owning record (SCION-CONNECTOR-CONTROL-R933, R934)."""

from __future__ import annotations

import pytest

from scion_sdk.privacy import PersistencePrivacyGuard
from scion_sdk.privacy import sanitize_for_persistence as s
from scion_sdk.privacy_rules import infrastructure_value_field, record_type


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


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R934")
def test_infrastructure_urls_are_not_personal_locations():
    out, _ = s(
        {
            "endpoints": [{"id": 1, "endpointUrl": "tcp://10.0.0.5:2375"}],
            "env": {"kind": "Environment", "url": "https://portainer.example/api"},
            "stack": {"id": 2, "base_url": "https://stack.example"},
            "bare": {"id": 3, "endpoint_url": "unix:///var/run/docker.sock"},
        },
        deny_terms=[],
    )
    assert out["endpoints"][0]["endpointUrl"] == "tcp://10.0.0.5:2375"
    assert out["env"]["url"] == "https://portainer.example/api"
    assert out["stack"]["base_url"] == "https://stack.example"
    assert out["bare"]["endpoint_url"] == "unix:///var/run/docker.sock"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R934")
def test_a_person_location_and_local_paths_are_still_redacted():
    out, _ = s(
        {
            "user": {"url": "https://home.example/alice", "home": "/home/alice"},
            "profile": {"username": "al", "web_url": "https://x.example/al"},
            "doc": {"url": "https://x.example/doc", "file_path": "/srv/a"},
            "endpoint": {"id": 1, "file_path": "/home/alice/x"},
        },
        deny_terms=[],
    )
    assert out["user"] == {"url": "[REDACTED_LOCATION]", "home": "[REDACTED_LOCATION]"}
    assert out["profile"]["web_url"] == "[REDACTED_LOCATION]"
    assert out["doc"] == {
        "url": "[REDACTED_LOCATION]",
        "file_path": "[REDACTED_LOCATION]",
    }
    assert out["endpoint"]["file_path"] == "[REDACTED_LOCATION]"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R934")
def test_the_predicate_types_a_url_field_by_subject_or_record():
    assert infrastructure_value_field("endpoint_url", ())
    assert infrastructure_value_field("url", ("stacks",))
    assert not infrastructure_value_field("url", ("user",))
    assert not infrastructure_value_field("url", ())
    assert not infrastructure_value_field("file_path", ("endpoint",))


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R934")
def test_a_declared_record_class_decides_before_any_field_subject():
    guard = PersistencePrivacyGuard(deny_terms=[])
    page, _ = guard.sanitize(
        {"endpoint_url": "https://x.example/a", "displayName": "Doc"},
        record_class="web_page",
    )
    assert page["endpoint_url"] == "[REDACTED_LOCATION]"
    stack, _ = guard.sanitize({"url": "https://x.example/s"}, record_class="Stack")
    assert stack["url"] == "https://x.example/s"
    person, _ = guard.sanitize({"displayName": "Gus"}, record_class="Person")
    assert person["displayName"] == "[REDACTED_PERSON]"
    assert record_type((), None, "Team") == "organization"
