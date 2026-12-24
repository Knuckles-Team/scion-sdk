#!/usr/bin/env python3
"""Generate ``scion_sdk/ontology/core_catalog.json``: the engine's compiled core catalog.

The medulla engine refuses a connector pack whose ontology declares a class with
no ``rdfs:subClassOf`` path to a class the engine's compiled core catalog
declares (``ONTOLOGY_ORPHAN``). The catalog is compiled into the engine binary
from the medulla source tree; the published medulla wheel does not carry it, and
the wheel's ``ontology/`` directory is not the catalog (it bundles detail
ontologies the engine does not load). Connector builders that pick ontology
parents need the declared class set of the exact medulla release the SDK pins,
so this script derives it from that release's source:

* the non-optional ``CoreSpec`` ontologies of
  ``crates/medulla-graph-schema-sources/src/lib.rs`` at the pinned tag,
  each parsed for the classes it declares (``rdf:type owl:Class`` or
  ``rdfs:Class``);
* the object properties of those same ontologies with their domain and range
  (SCION-SOURCE-INGEST-R926.2), which the link-contract certification resolves;
* the classes of the engine's generated decision module, derived from
  ``crates/medulla-decision-run-types/src/ontology.rs`` (its contract classes) under
  the namespace of ``crates/medulla-types/src/ontology_base.rs``;
* the retired class addresses and namespaces with what replaced each one, from
  ``crates/medulla-h-admin-schema/src/retired_terms.rs`` (SCION-CONNECTOR-CONTROL-R939.1).

A core ontology that fails to parse is a refusal: the shipped data must never
silently differ from what the engine compiles. The output is deterministic: the
same medulla revision always produces the same bytes, with no date, user or
host name.

Usage::

    python3 scripts/gen_core_catalog.py [--medulla-src PATH] [--rev REV] [--release X.Y.Z] [--check]

``--medulla-src`` reads an existing medulla checkout at the pinned tag through
``git show`` (read-only; the checkout is never modified). Without it the script
shallow-clones the public medulla repository at the pinned tag into a temporary
directory. ``--rev`` reads a commit instead of the tag and ``--release`` names the engine release the
catalog is for; the commit read is recorded as ``source_commit``. ``--check`` regenerates and compares against the shipped file
without writing it.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = REPO_ROOT / "scion_sdk" / "ontology" / "core_catalog.json"
MEDULLA_URL = "https://github.com/Knuckles-Team/medulla.git"
SCHEMA_SOURCES = "crates/medulla-graph-schema-sources/src/lib.rs"
DECISION_ONTOLOGY = "crates/medulla-decision-run-types/src/ontology.rs"
ONTOLOGY_BASE = "crates/medulla-types/src/ontology_base.rs"
RETIRED_TERMS = "crates/medulla-h-admin-schema/src/retired_terms.rs"

#: The engine's decision module declares one owl:Class per contract schema; the
#: classes and their namespace are read from the pinned medulla source below.
_CONTRACT_RE = re.compile(r'\(\s*"([A-Za-z0-9_]+)",\s*schemars::schema_for!')
_NAMESPACE_RE = re.compile(
    r'DECISION_NAMESPACE:\s*&str\s*=\s*medulla_types::ontology_iri!\("([^"]+)"\)'
)
_BASE_RE = re.compile(r'macro_rules! ontology_base\s*\{\s*\(\)\s*=>\s*\{\s*"([^"]+)"')
_STRING = r'"((?:[^"\\]|\\.)*)"'
_IRI = rf"(?:medulla_types::ontology_iri!\(\s*{_STRING}\s*\)|(medulla_types::ontology_base!\(\))|{_STRING})"
_PAIR_RE = re.compile(rf"\(\s*{_IRI},\s*{_IRI},?\s*\)")
_SPECS_RE = re.compile(r"CoreSpec \{(.*?)\}", re.S)


class CatalogError(RuntimeError):
    """The catalog could not be derived from the pinned medulla revision."""


def medulla_floor(pyproject: Path) -> str:
    """The floor of the ``medulla>=X,<Y`` dependency this SDK pins."""
    document = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    for spec in document["project"]["dependencies"]:
        match = re.match(r"medulla>=([0-9][0-9.]*)", spec)
        if match:
            return match.group(1)
    raise CatalogError("pyproject.toml does not pin a medulla>=X dependency")


def _doc(source: str, entry: str, field: str, module: str) -> str | None:
    """The ``include_str!`` path a CoreSpec field names, relative to the schema-sources crate."""
    head = re.escape(field) + r":\s*"
    literal = re.search(
        head + r"Some\(\s*include_str!\(\s*\"([^\"]+)\"\s*\)\s*\)", entry
    )
    if literal:
        return literal.group(1)
    generated = re.search(
        head
        + r"Some\(\s*include_str!\(\s*concat!\(\s*env!\(\"OUT_DIR\"\)[^)]*\)\s*\)\s*\)",
        entry,
    )
    if generated:
        return None  # the decision module: derived from its source below
    none = re.search(head + r"None", entry)
    if none:
        return None
    constant = re.search(head + r"Some\((\w+)\)", entry)
    if constant:
        resolved = re.search(
            r"const "
            + re.escape(constant.group(1))
            + r": &str =\s*\n?\s*include_str!\(\s*\n?\s*\"([^\"]+)\"",
            source,
        )
        if resolved:
            return resolved.group(1)
    raise CatalogError(f"cannot parse the {field} of CoreSpec {module}")


def core_specs(source: str) -> list[dict]:
    """The ``CoreSpec`` entries of a schema-sources revision."""
    try:
        start = source.index("fn core_specs()")
    except ValueError as exc:
        raise CatalogError(f"{SCHEMA_SOURCES} has no core_specs()") from exc
    body = source[start:]
    end = body.index("\n}\n", body.index("SPECS"))
    body = body[:end]
    specs: list[dict] = []
    for block in _SPECS_RE.finditer(body):
        entry = block.group(1)
        if 'module: "' not in entry:
            continue
        module = re.search(r'module: "([^"]+)"', entry).group(1)
        version = int(re.search(r"version: (\d+)", entry).group(1))
        optional = re.search(r"optional: true", entry) is not None
        specs.append(
            {
                "module": module,
                "version": version,
                "optional": optional,
                "ontology": _repo_relative(_doc(source, entry, "ontology", module)),
            }
        )
    if not specs:
        raise CatalogError(f"{SCHEMA_SOURCES} holds no CoreSpec entries")
    return specs


#: include_str! paths in the schema-sources crate are relative to the file that
#: holds them; the catalog reader works on repository-relative paths.
_SPECS_DIR = PurePosixPath("crates/medulla-graph-schema-sources/src")


def _repo_relative(path: str | None) -> str | None:
    """Normalize a CoreSpec ontology path to a repository-relative path."""
    if path is None:
        return None
    return str(PurePosixPath(os.path.normpath(str(_SPECS_DIR / path))))


def decision_classes(source: str, base_source: str) -> tuple[str, list[str]]:
    """The decision module's namespace and its contract classes, from the pinned source."""
    namespace = _NAMESPACE_RE.search(source)
    base = _BASE_RE.search(base_source)
    if namespace is None or base is None:
        raise CatalogError(
            "cannot read the decision module namespace or the ontology base"
        )
    classes = _CONTRACT_RE.findall(source)
    if not classes:
        raise CatalogError("the decision module declares no contract classes")
    return base.group(1) + namespace.group(1), sorted(classes)


def _list(source: str, name: str) -> str:
    """The body of one ``const NAME: … = &[…];`` without its comments."""
    found = re.search(rf"const {name}: [^=]+= &?\[\n(.*?)\n\];", source, re.S)
    if found is None:
        raise CatalogError(f"{RETIRED_TERMS} has no list {name}")
    return re.sub(r"^\s*//.*$", "", found.group(1), flags=re.M)


def retired_addresses(source: str, base_source: str) -> dict[str, list]:
    """The retired terms and namespaces with their replacements, and the retired hosts."""
    base = _BASE_RE.search(base_source)
    if base is None:
        raise CatalogError("cannot read the ontology base")

    def iri(suffix: str, whole_base: str, plain: str) -> str:
        return base.group(1) + suffix if suffix or whole_base else plain

    def pairs(name: str) -> list[list[str]]:
        body = _list(source, name)
        found = [[iri(*m[:3]), iri(*m[3:])] for m in _PAIR_RE.findall(body)]
        if not found or _PAIR_RE.sub("", body).replace(",", "").strip():
            raise CatalogError(f"cannot read every entry of {name}")
        return found

    return {
        "terms": pairs("RETIRED_TERMS"),
        "namespaces": pairs("NAMESPACE_REWRITES"),
        "hosts": re.findall(_STRING, _list(source, "RETIRED_MARKERS")),
    }


def _core_graphs(specs: list[dict], read: Callable[[str], str]) -> list:
    """The parsed non-optional core ontologies. One that fails to parse is a refusal."""
    from rdflib import Graph

    graphs = []
    for spec in specs:
        path = spec["ontology"]
        if path is None or spec["optional"]:
            continue
        graph = Graph()
        try:
            graph.parse(data=read(path), format="turtle")
        except Exception as exc:
            raise CatalogError(
                f"the core ontology {path} of module {spec['module']} does not parse: {exc}"
            ) from exc
        graphs.append(graph)
    return graphs


def declared_classes(
    specs: list[dict],
    read: Callable[[str], str],
    decision: tuple[str, list[str]],
) -> frozenset[str]:
    """Every class IRI the engine's compiled catalog declares for this revision.

    ``read(path)`` returns the text of a file in the medulla tree. A core
    ontology that cannot be parsed is a refusal, never an empty contribution.
    """
    from rdflib import URIRef
    from rdflib.namespace import RDF, Namespace

    owl_class = Namespace("http://www.w3.org/2002/07/owl#").Class
    rdfs_class = Namespace("http://www.w3.org/2000/01/rdf-schema#").Class
    declared: set[str] = set()
    for graph in _core_graphs(specs, read):
        for subject, _, obj in graph.triples((None, RDF.type, None)):
            # rdflib identifiers compare strict-typed: keep plain IRIs, never BNodes.
            if obj in (owl_class, rdfs_class) and isinstance(subject, URIRef):
                declared.add(str(subject))
    namespace, names = decision
    declared.update(f"{namespace}{name}" for name in names)
    return frozenset(declared)


def declared_properties(
    specs: list[dict], read: Callable[[str], str]
) -> list[dict[str, object]]:
    """Every object property the core ontologies declare, with its domain and range.

    A property declared by several modules merges its domains and ranges. Only
    plain IRIs are kept; a blank-node (union) domain or range is not listed.
    """
    from rdflib import URIRef
    from rdflib.namespace import OWL, RDF, RDFS

    found: dict[str, dict[str, set[str]]] = {}
    for graph in _core_graphs(specs, read):
        for subject in graph.subjects(RDF.type, OWL.ObjectProperty):
            if not isinstance(subject, URIRef):
                continue
            entry = found.setdefault(str(subject), {"domain": set(), "range": set()})
            for key, predicate in (("domain", RDFS.domain), ("range", RDFS.range)):
                entry[key].update(
                    str(value)
                    for value in graph.objects(subject, predicate)
                    if isinstance(value, URIRef)
                )
    return [
        {
            "iri": iri,
            "domain": sorted(found[iri]["domain"]),
            "range": sorted(found[iri]["range"]),
        }
        for iri in sorted(found)
    ]


def _direct_parents(graph) -> dict[str, set[str]]:
    """The named parents of each named class: subclass, equivalence, intersection."""
    from rdflib import URIRef
    from rdflib.collection import Collection
    from rdflib.namespace import OWL, RDFS

    parents: dict[str, set[str]] = {}
    for predicate in (RDFS.subClassOf, OWL.equivalentClass):
        for child, parent in graph.subject_objects(predicate):
            if not isinstance(child, URIRef):
                continue
            if isinstance(parent, URIRef):
                parents.setdefault(str(child), set()).add(str(parent))
                if predicate == OWL.equivalentClass:
                    parents.setdefault(str(parent), set()).add(str(child))
                continue
            members = graph.value(parent, OWL.intersectionOf)
            if members is not None:
                parents.setdefault(str(child), set()).update(
                    str(m) for m in Collection(graph, members) if isinstance(m, URIRef)
                )
    return parents


def disjoint_sets(specs: list[dict], read: Callable[[str], str]) -> dict:
    """The disjoint classes of the core ontologies and which class is under which.

    ``members`` lists every class named in an axiom of disjoint classes, ``groups`` the
    pairwise disjoint sets as indexes into it, and ``under`` the indexes each
    class reaches through its parents, itself included.
    """
    from rdflib import Graph, URIRef
    from rdflib.namespace import OWL, RDF

    graph = Graph()
    for part in _core_graphs(specs, read):
        graph += part
    sets = [
        {str(a), str(b)}
        for a, b in graph.subject_objects(OWL.disjointWith)
        if isinstance(a, URIRef) and isinstance(b, URIRef)
    ]
    for node in graph.subjects(RDF.type, OWL.AllDisjointClasses):
        head = graph.value(node, OWL.members)
        sets.append({str(m) for m in graph.items(head) if isinstance(m, URIRef)})
    members = sorted(set().union(*sets)) if sets else []
    index = {iri: number for number, iri in enumerate(members)}
    parents = _direct_parents(graph)
    under: dict[str, list[int]] = {}
    for start in sorted({*parents, *members}):
        seen, queue = {start}, [start]
        while queue:
            found = parents.get(queue.pop(), set()) - seen
            seen |= found
            queue.extend(found)
        reached = sorted(index[iri] for iri in seen if iri in index)
        if reached:
            under[start] = reached
    return {
        "members": members,
        "groups": sorted(sorted(index[m] for m in group) for group in sets),
        "under": under,
    }


def build_catalog(
    version: str,
    classes: frozenset[str],
    properties: list[dict[str, object]],
    source_commit: str | None = None,
    disjoint: dict | None = None,
    retired: dict | None = None,
) -> dict:
    """The shipped document: deterministic, no date, user or host name.

    ``source_commit`` is the medulla commit the catalog was read from, so a later
    run at the release tag can regenerate it and diff it to zero.
    """
    document: dict = {
        "medulla_version": version,
        "source": (
            f"the non-optional CoreSpec ontologies of {SCHEMA_SOURCES} plus the "
            f"contract classes of {DECISION_ONTOLOGY}"
        ),
    }
    if source_commit is not None:
        document["source_commit"] = source_commit
    document["classes"] = sorted(classes)
    document["properties"] = properties
    if disjoint is not None:
        document["disjoint"] = disjoint
    if retired is not None:
        document["retired"] = retired
    return document


def _git_reader(checkout: Path, rev: str) -> Callable[[str], str]:
    def read(path: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(checkout), "show", f"{rev}:{path}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise CatalogError(
                f"{checkout} at {rev} does not hold {path}: {result.stderr.strip()}"
            )
        return result.stdout

    return read


def _tree_reader(checkout: Path) -> Callable[[str], str]:
    def read(path: str) -> str:
        return (checkout / path).read_text(encoding="utf-8")

    return read


def _generate(version: str, read, source_commit: str | None = None) -> dict:
    specs = core_specs(read(SCHEMA_SOURCES))
    decision = decision_classes(read(DECISION_ONTOLOGY), read(ONTOLOGY_BASE))
    return build_catalog(
        version,
        declared_classes(specs, read, decision),
        declared_properties(specs, read),
        source_commit,
        disjoint_sets(specs, read),
        retired_addresses(read(RETIRED_TERMS), read(ONTOLOGY_BASE)),
    )


def _canonical(document: dict) -> str:
    return json.dumps(document, indent=1, sort_keys=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--medulla-src",
        type=Path,
        help="an existing medulla checkout (read through git show)",
    )
    parser.add_argument(
        "--rev",
        help="the revision to read instead of the tag v<medulla floor> (a commit, branch or tag)",
    )
    parser.add_argument(
        "--release",
        help="the medulla release the catalog is for, instead of the floor in pyproject.toml",
    )
    parser.add_argument("--pyproject", type=Path, default=REPO_ROOT / "pyproject.toml")
    parser.add_argument("--out", type=Path, default=CATALOG_PATH)
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare against the shipped file; write nothing",
    )
    args = parser.parse_args(argv)
    version = args.release or medulla_floor(args.pyproject)
    rev = args.rev or f"v{version}"
    commit: str | None = None
    temporary = None
    try:
        if args.medulla_src is not None:
            if not (args.medulla_src / ".git").exists():
                raise CatalogError(f"{args.medulla_src} is not a git checkout")
            resolved = subprocess.run(
                ["git", "-C", str(args.medulla_src), "rev-parse", f"{rev}^{{commit}}"],
                capture_output=True,
                text=True,
                check=False,
            )
            if resolved.returncode != 0:
                raise CatalogError(f"{args.medulla_src} does not hold {rev}")
            commit = resolved.stdout.strip()
            read = _git_reader(args.medulla_src, commit)
            try:
                read(SCHEMA_SOURCES)
            except CatalogError:
                raise CatalogError(
                    f"{args.medulla_src} does not hold the tag {rev}"
                ) from None
        else:
            if shutil.which("git") is None:
                raise CatalogError("git is not installed; pass --medulla-src")
            temporary = Path(tempfile.mkdtemp(prefix="medulla-catalog-"))
            clone = subprocess.run(
                [
                    "git",
                    "clone",
                    "--quiet",
                    "--depth",
                    "1",
                    "--branch",
                    rev,
                    MEDULLA_URL,
                    str(temporary / "medulla"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if clone.returncode != 0:
                raise CatalogError(
                    f"cannot clone {MEDULLA_URL} at {rev}: {clone.stderr.strip()}"
                )
            checkout = temporary / "medulla"
            head = subprocess.run(
                ["git", "-C", str(checkout), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                check=False,
            )
            commit = head.stdout.strip() or None
            read = _tree_reader(checkout)
        document = _generate(version, read, commit)
    except CatalogError as exc:
        print(f"gen_core_catalog: {exc}", file=sys.stderr)
        return 2
    finally:
        if temporary is not None:
            shutil.rmtree(temporary, ignore_errors=True)
    text = _canonical(document)
    if args.check:
        shipped = args.out.read_text(encoding="utf-8") if args.out.is_file() else None
        if shipped == text:
            print(
                f"gen_core_catalog: {args.out} matches medulla {version} ({len(document['classes'])} classes)"
            )
            return 0
        print(
            f"gen_core_catalog: {args.out} differs from medulla {version}",
            file=sys.stderr,
        )
        return 1
    args.out.write_text(text, encoding="utf-8")
    print(
        f"gen_core_catalog: wrote {args.out} from medulla {version} ({len(document['classes'])} classes)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
