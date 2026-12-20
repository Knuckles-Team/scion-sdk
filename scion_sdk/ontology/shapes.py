"""SHACL shapes derived from the SDK's own ontology files.

The shapes are generated from the ontology they constrain, so they cannot
drift from it (SCION-CONNECTOR-CONTROL-R948). Three rules apply:

* a property with an ``rdfs:domain`` constrains every instance of that class:
  its range becomes a datatype or an IRI node kind, it holds at most one value
  unless the rules mark it repeatable, and at least one when the rules mark it
  required;
* a property without a domain constrains every subject that uses it;
* a class that extends the core transition class must name exactly one source
  state, one target state and one firing event, and at most one guard.

``python -m scion_sdk.ontology.shapes --write`` rewrites the shipped files and
``--check`` fails when one differs from what the ontology generates.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from rdflib import OWL, RDF, RDFS, XSD, Graph, URIRef

__all__ = [
    "ONTOLOGY_RULES",
    "SHAPES_DIR",
    "ShapeRules",
    "main",
    "render_shapes",
    "shipped_shapes",
]

SH = "http://www.w3.org/ns/shacl#"
CORE = "https://knuckles-team.github.io/ontology/core#"
AC = "https://knuckles-team.github.io/ontology/access#"
SC = "https://knuckles-team.github.io/ontology/surface-contract#"
SHAPES_DIR = Path(__file__).parent / "shapes"
_PROPERTY_KINDS = (OWL.DatatypeProperty, OWL.ObjectProperty)


@dataclass(frozen=True)
class ShapeRules:
    """The cardinality facts an ontology file does not state itself.

    ``required`` and ``repeatable`` hold full property IRIs.
    """

    required: frozenset[str] = frozenset()
    repeatable: frozenset[str] = frozenset()


def _iris(namespace: str, *names: str) -> frozenset[str]:
    return frozenset(namespace + name for name in names)


# The access-contract parser (`scion_sdk.access_contract`) refuses a contract without
# these properties; a test checks the parser and these rules agree.
ONTOLOGY_RULES: dict[str, ShapeRules] = {
    "access_contract": ShapeRules(
        required=_iris(
            AC,
            "classIri",
            "sourceId",
            "entity",
            "keyField",
            "accessKind",
            "operation",
            "contract",
            "property",
            "field",
        ),
        repeatable=_iris(AC, "parameter", "pushdown"),
    ),
    "surface_contract": ShapeRules(
        required=_iris(
            SC,
            "forTask",
            "stepOrder",
            "callsTool",
            "refusalCode",
            "holdsClass",
            "instance",
            "readTool",
        ),
        repeatable=_iris(
            SC,
            "param",
            "resultField",
            "refusal",
            "holdsClass",
            "servesTask",
            "usesTool",
            "usesSkill",
            "readsLocation",
            "writesLocation",
        ),
    ),
    "connector_lifecycle": ShapeRules(),
    "stream_transport": ShapeRules(),
}


def _term(iri: str) -> str:
    return f"<{iri}>"


def _local(iri: str) -> str:
    return iri.rsplit("#", 1)[-1].rsplit("/", 1)[-1]


def _range_constraint(graph: Graph, prop: URIRef) -> str:
    target = graph.value(prop, RDFS.range)
    if (
        isinstance(target, URIRef)
        and str(target).startswith(str(XSD))
        and (prop, RDF.type, OWL.DatatypeProperty) in graph
    ):
        return f"sh:datatype {_term(str(target))}"
    return "sh:nodeKind sh:IRI"


def _property_shape(
    graph: Graph, prop: URIRef, shape_iri: str, rules: ShapeRules
) -> list[str]:
    parts = [f"sh:path {_term(str(prop))}", _range_constraint(graph, prop)]
    if str(prop) in rules.required:
        parts.append("sh:minCount 1")
    if str(prop) not in rules.repeatable:
        parts.append("sh:maxCount 1")
    body = " ;\n    ".join(parts)
    return [f"{_term(shape_iri)} a sh:PropertyShape ;\n    {body} ."]


def _class_shapes(graph: Graph, rules: ShapeRules) -> list[str]:
    by_domain: dict[str, list[URIRef]] = {}
    free: list[URIRef] = []
    for kind in _PROPERTY_KINDS:
        for prop in graph.subjects(RDF.type, kind):
            if not isinstance(prop, URIRef):
                continue
            domain = graph.value(prop, RDFS.domain)
            if isinstance(domain, URIRef):
                by_domain.setdefault(str(domain), []).append(prop)
            else:
                free.append(prop)
    blocks: list[str] = []
    for domain_iri in sorted(by_domain):
        node = f"{domain_iri}Shape"
        props = sorted(by_domain[domain_iri])
        refs = ", ".join(_term(f"{node}.{_local(str(p))}") for p in props)
        blocks.append(
            f"{_term(node)} a sh:NodeShape ;\n"
            f"    sh:targetClass {_term(domain_iri)} ;\n"
            f"    sh:property {refs} ."
        )
        for prop in props:
            blocks.extend(
                _property_shape(graph, prop, f"{node}.{_local(str(prop))}", rules)
            )
    for prop in sorted(free):
        node = f"{prop}Shape"
        blocks.append(
            f"{_term(node)} a sh:NodeShape ;\n"
            f"    sh:targetSubjectsOf {_term(str(prop))} ;\n"
            f"    sh:property {_term(node + '.use')} ."
        )
        blocks.extend(_property_shape(graph, prop, node + ".use", rules))
    return blocks


def _transition_shapes(graph: Graph) -> list[str]:
    transition = URIRef(CORE + "Transition")
    classes = sorted(
        str(c)
        for c in graph.subjects(RDFS.subClassOf, transition)
        if isinstance(c, URIRef)
    )
    blocks: list[str] = []
    for cls in classes:
        node = f"{cls}.transition"
        blocks.append(
            f"{_term(node)} a sh:NodeShape ;\n"
            f"    sh:targetNode {_term(cls)} ;\n"
            f"    sh:property {_term(node + '.from')}, {_term(node + '.to')}, "
            f"{_term(node + '.event')}, {_term(node + '.guard')} ."
        )
        for suffix, pred, required in (
            ("from", "fromState", True),
            ("to", "toState", True),
            ("event", "firedBy", True),
            ("guard", "guardedBy", False),
        ):
            minimum = "    sh:minCount 1 ;\n" if required else ""
            blocks.append(
                f"{_term(f'{node}.{suffix}')} a sh:PropertyShape ;\n"
                f"    sh:path {_term(CORE + pred)} ;\n"
                f"    sh:nodeKind sh:IRI ;\n{minimum}    sh:maxCount 1 ."
            )
    return blocks


def render_shapes(ontology: str, rules: ShapeRules | None = None) -> str:
    """The SHACL shapes of one ontology document, as deterministic Turtle."""
    rules = rules or ShapeRules()
    graph = Graph()
    graph.parse(data=ontology, format="turtle")
    blocks = _class_shapes(graph, rules) + _transition_shapes(graph)
    header = "@prefix sh: <http://www.w3.org/ns/shacl#> .\n"
    return (
        "# Generated from the ontology it constrains; do not edit.\n"
        + header
        + "\n"
        + "\n".join(blocks)
        + "\n"
    )


def _ontology_texts() -> Iterable[tuple[str, str]]:
    root = resources.files("scion_sdk") / "ontology"
    for stem in sorted(ONTOLOGY_RULES):
        yield stem, (root / f"{stem}.ttl").read_text(encoding="utf-8")


def shipped_shapes() -> dict[str, str]:
    """The shapes each shipped ontology file generates, keyed by file name."""
    return {
        f"{stem}.shapes.ttl": render_shapes(text, ONTOLOGY_RULES[stem])
        for stem, text in _ontology_texts()
    }


def main(argv: list[str] | None = None) -> int:
    """``--write`` rewrites the shipped shape files; ``--check`` fails on drift."""
    args = sys.argv[1:] if argv is None else argv
    if args not in (["--write"], ["--check"]):
        print("usage: python -m scion_sdk.ontology.shapes --write | --check")
        return 2
    drift = 0
    for name, text in shipped_shapes().items():
        path = SHAPES_DIR / name
        if args == ["--write"]:
            SHAPES_DIR.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8")
        elif not path.exists() or path.read_text(encoding="utf-8") != text:
            print(f"{path.name} differs from what its ontology generates")
            drift = 1
    return drift


if __name__ == "__main__":
    raise SystemExit(main())
