"""A source declares its incident mapping through the one source metadata helper (SCION-CONNECTOR-CONTROL-R075.8)."""

from __future__ import annotations

import pytest

from scion_sdk.ingest.source_metadata import (
    INCIDENT_CLASS,
    IncidentMapping,
    source_meta,
)

_MAPPING = {"severity_map": {"1": "high", "3": "low"}, "resolved_states": ["closed"]}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R075.8")
def test_an_incident_class_source_carries_a_validated_mapping() -> None:
    meta = source_meta(
        source_id="s",
        record_type="r",
        id_field="id",
        ontology_class=INCIDENT_CLASS,
        incident=_MAPPING,
    )
    declared = IncidentMapping.model_validate(
        meta["connector_sources"][0]["preset"]["incident"]
    )
    assert declared.resolved_states == ["closed"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R075.8")
def test_a_mapping_on_another_class_is_refused() -> None:
    with pytest.raises(ValueError):
        source_meta(
            source_id="s",
            record_type="r",
            id_field="id",
            ontology_class="Ticket",
            incident=_MAPPING,
        )
