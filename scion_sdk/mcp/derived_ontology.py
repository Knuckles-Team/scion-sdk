"""Serve the ontology the SDK derives for a connector from its live declaration.

``records.ttl`` holds a class for each record type the connector names none for
(SCION-SOURCE-INGEST-R926.25), ``links.ttl`` the relationships of its link edges
(SCION-SOURCE-INGEST-R926.24).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from fastmcp.resources import Resource
from fastmcp.server.providers import Provider
from pydantic import AnyUrl

from scion_sdk.ingest.live_declaration import build_declaration
from scion_sdk.ingest.record_classes import (
    documents_without_text,
    general_record_types,
    records_turtle,
)
from scion_sdk.links.pack_vocabulary import (
    class_names,
    link_relations,
    links_turtle,
    typed_relations,
)
from scion_sdk.mcp._content_descriptors import _ontology_texts
from scion_sdk.mcp._described import _DescribedFunction, _DescribedText

__all__ = ["derived_ontologies", "register_derived_ontology"]

_logger = logging.getLogger(__name__)


class _DerivedOntologyProvider(Provider):
    """List each derived ontology only while the declaration calls for it."""

    def __init__(self, mcp: Any, content: Any, declared: dict[str, Any]) -> None:
        super().__init__()
        self._mcp, self._content, self._declared = mcp, content, declared

    async def _list_resources(self) -> Sequence[Resource]:
        connector = self._content.connector
        try:
            texts = self._texts()
        except Exception as refusal:
            return [_refusing(f"ontology://{connector}/records.ttl", refusal)]
        return [
            _DescribedText(
                uri=AnyUrl(uri), name=uri, text=text, mime_type="text/turtle"
            )
            for name, text in texts.items()
            if (uri := f"ontology://{connector}/{name}.ttl")
        ]

    def _texts(self) -> dict[str, str]:
        from scion_sdk.mcp.tool_surface import registered_tools

        connector = self._content.connector
        declaration = build_declaration(
            connector,
            registered_tools(self._mcp).values(),
            declared=self._declared,
        )
        own_classes = self._declared.get("ONTOLOGY_CLASSES", {})
        ontologies = _ontology_texts(self._content)
        texts = {}
        records = records_turtle(declaration, own_classes)
        if records is not None:
            texts["records"] = records
            ontologies = [*ontologies, records]
        general = general_record_types(declaration, own_classes)
        if general:
            _logger.warning(
                "%s: record types under the general record class: %s",
                connector,
                ", ".join(general),
            )
        unreadable = documents_without_text(declaration, ontologies)
        if unreadable:
            _logger.warning(
                "%s: document kinds with no field mapped to body or content_ref, "
                "every record is refused: %s",
                connector,
                ", ".join(unreadable),
            )
        links = links_turtle(
            connector,
            link_relations(declaration.sources),
            ontologies,
            class_names(declaration.schema_mappings),
            typed_relations(declaration.sources),
        )
        if links is not None:
            texts["links"] = links
        return texts


def derived_ontologies(mcp: Any, content: Any) -> dict[str, str]:
    """The derived texts by name, for a server that has every tool registered.

    Raises:
        LinkVocabularyConflict: a link edge does not fit the connector's ontology.
        RecordClassConflict: a record type and a class of the ontology differ.
    """
    return _provider(mcp, content)._texts()


def _provider(mcp: Any, content: Any) -> _DerivedOntologyProvider:
    from scion_sdk.ingest.live_declaration import declared_module

    return _DerivedOntologyProvider(
        mcp, content, dict(declared_module(content.package_root))
    )


def _refusing(uri: str, refusal: Exception) -> Resource:
    """A listed resource whose read raises ``refusal``.

    A provider that raises while listing is only logged and dropped, which would
    build a pack without the link ontology. A read that raises stops the build.
    """

    def read() -> str:
        raise refusal

    return _DescribedFunction(
        uri=AnyUrl(uri), name=uri, mime_type="text/turtle", fn=read
    )


def register_derived_ontology(mcp: Any, content: Any) -> None:
    """Add the provider of the connector's derived ontology to ``mcp``."""
    mcp.add_provider(_provider(mcp, content))
