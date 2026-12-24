"""The fast Turtle reader states what rdflib states (SCION-CONNECTOR-CONTROL-R999.18)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from rdflib import Graph, URIRef

from scion_sdk.ontology.turtle_triples import (
    TurtleSyntaxError,
    count_triples,
    read_statements,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.18")

ROOT = Path(__file__).parents[1]
TEXTS = {
    "names": (
        "@prefix a.b: <urn:x#> . PREFIX : <urn:y/>\nBASE <http://h/d/>\n"
        "a.b:c-1.2 a :d\\,e, <f#g> ; ; :p%20q _:b.c , 'o''' . # end"
    ),
    "literals": (
        "<urn:s> <urn:p> \"a \\\" # . ; b\"@en-GB, '''x'y\n''', \"\"\"q\"\"\", '', "
        '-1.5e3, .5, 7, +2., true, "1"^^<urn:t> .'
    ),
    "brackets": (
        "@prefix : <urn:x#> . [ a :T ; :p [ :q :r ] ] . [] :p ( 1 [ a :U ] () ) .\n"
        ":s :list (:a :b); :none [] ."
    ),
    "unicode": '<urn:\\u00e9> <urn:p> "\\U0001F600" . <urn:é> <urn:p> <urn:ü> .',
}
TEXTS["names"] = TEXTS["names"].replace("'o'''", "'o'")
TEXTS["literals"] = TEXTS["literals"].replace("+2.,", "+2,")


def _named(text: str) -> set[tuple[str, str, str]]:
    return {
        (statement.subject.iri, verb.predicate.iri or "", term.iri)
        for statement in read_statements(text)
        for verb in statement.verbs
        for term in verb.objects
        if statement.subject.iri and term.iri
    }


@pytest.mark.parametrize("name", TEXTS)
def test_the_grammar_is_read_as_rdflib_reads_it(name: str) -> None:
    text = TEXTS[name]
    graph = Graph().parse(data=text, format="turtle")
    assert count_triples(text) == len(graph)
    assert _named(text) == {
        (str(s), str(p), str(o))
        for s, p, o in graph
        if isinstance(s, URIRef) and isinstance(o, URIRef)
    }


def _shipped() -> Iterator[Path]:
    for folder in ("scion_sdk", "tests"):
        yield from sorted((ROOT / folder).rglob("*.ttl"))


def test_every_shipped_ontology_has_the_count_of_rdflib() -> None:
    texts = {path: path.read_text(encoding="utf-8") for path in _shipped()}
    assert len(texts) > 5
    for path, text in texts.items():
        assert count_triples(text) == len(Graph().parse(data=text)), path.name


@pytest.mark.parametrize(
    "text",
    [
        "<urn:s> <urn:p> <urn:o>",
        "x:s <urn:p> <urn:o> .",
        "<urn:s> <urn:p> .",
        "<urn:s> <urn:p> 'open .",
        "<urn:s> 'text' <urn:o> .",
        "'text' <urn:p> <urn:o> .",
        "<urn:s> <urn:p> [ <urn:q> ] .",
        "<urn:s> <urn:p> ( 1 .",
        "nothing here .",
        "@prefix x:y <urn:x> .",
        "<urn:s> <urn:p> " + "( " * 100_000,
        "<urn:s> <urn:p> " + "( " * 900 + ") " * 900 + ".",
        "<urn:s> <urn:p> " + "[ <urn:q> " * 900 + "1" + " ]" * 900 + " .",
        "<urn:\\UFFFFFFFF> <urn:p> 1 .",
        "<urn:\\uD800> <urn:p> 1 .",
        "<urn:a\\u0020b> <urn:p> 1 .",
        '<urn:s> <urn:p> "\\q" .',
        "<urn:s> <urn:p> '''\\UFFFFFFFF''' .",
        "<urn:s> <urn:p> '\udcff' .",
    ],
)
def test_what_is_no_turtle_is_refused_without_its_text(text: str) -> None:
    with pytest.raises(TurtleSyntaxError) as refusal:
        count_triples(text)
    assert "urn" not in str(refusal.value) and "text" not in str(refusal.value)
