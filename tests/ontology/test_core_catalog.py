"""The shipped core catalog is the pinned medulla release's compiled catalog, and the generator derives it."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest

from scion_sdk.ontology.core_catalog import (
    CoreProperty,
    catalog_medulla_version,
    catalog_source_commit,
    classes_by_namespace,
    declared_classes,
    declared_properties,
    resolve_property,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = REPO_ROOT / "scripts" / "gen_core_catalog.py"
CORE_CONFIGURATION_ITEM = (
    "https://knuckles-team.github.io/ontology/core#ConfigurationItem"
)
INFRASTRUCTURE_DEVICE = "https://knuckles-team.github.io/ontology/infrastructure#Device"


RETIRED_SOURCE = """
pub const RETIRED_TERMS: &[(&str, &str)] = &[
    // A comment, with ("old", "new"), is no entry.
    (
        medulla_types::ontology_iri!("mini#Old"),
        medulla_types::ontology_iri!("mini#Thing"),
    ),
];
pub const NAMESPACE_REWRITES: &[(&str, &str)] = &[
    (
        "http://old.example/kg#",
        medulla_types::ontology_iri!("core#"),
    ),
    ("http://old.example/kg/", medulla_types::ontology_base!()),
];
const PAGES: &str = "pages.example/";
const RETIRED_MARKERS: [&str; 2] = [
    "old.example/",
    PAGES,
];
"""


def _load_generator() -> Any:
    spec = importlib.util.spec_from_file_location("gen_core_catalog", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pinned_floor() -> str:
    document = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    for entry in document["project"]["dependencies"]:
        match = re.match(r"medulla>=([0-9][0-9.]*)", entry)
        if match:
            return match.group(1)
    raise AssertionError("the SDK does not pin a medulla floor")


# spec: SCION-CONNECTOR-CONTROL-R939
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R939")
def test_the_shipped_catalog_is_the_pinned_release_and_holds_the_stable_parents() -> (
    None
):
    # The catalog is for the engine release the SDK requires, and records the medulla
    # commit it was read from so the release tag can regenerate it and diff to zero.
    assert catalog_medulla_version() == _pinned_floor()
    commit = catalog_source_commit()
    assert commit is not None and len(commit) == 40
    classes = declared_classes()
    assert isinstance(classes, frozenset)
    assert classes
    assert all(isinstance(iri, str) for iri in classes)
    assert CORE_CONFIGURATION_ITEM in classes
    assert INFRASTRUCTURE_DEVICE in classes
    shipped = json.loads(
        (_SCRIPT.parents[1] / "scion_sdk" / "ontology" / "core_catalog.json").read_text(
            "utf-8"
        )
    )
    assert shipped["classes"] == sorted(shipped["classes"])
    assert shipped["classes"] == sorted(classes)


# spec: SCION-CONNECTOR-CONTROL-R939
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R939")
def test_classes_by_namespace_groups_every_declared_class() -> None:
    groups = classes_by_namespace()
    flat = {iri for members in groups.values() for iri in members}
    assert flat == declared_classes()
    for members in groups.values():
        assert members == tuple(sorted(members))
    core = "https://knuckles-team.github.io/ontology/core#"
    assert core in groups
    assert CORE_CONFIGURATION_ITEM in groups[core]
    assert (
        INFRASTRUCTURE_DEVICE
        in groups["https://knuckles-team.github.io/ontology/infrastructure#"]
    )


# spec: SCION-CONNECTOR-CONTROL-R939
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R939")
def test_the_generator_derives_the_catalog_and_refuses_a_core_that_does_not_parse(
    tmp_path: Path,
) -> None:
    gen = _load_generator()
    schema_sources = """
fn core_specs() -> &'static [CoreSpec] {
    const SPECS: &[CoreSpec] = &[
        CoreSpec { module: "mini", version: 1, optional: false,
            shapes: None, ontology: Some(include_str!("../../mini/ontology/mini-v1.ttl")) },
        CoreSpec { module: "mini-shapes", version: 1, optional: false,
            shapes: Some(include_str!("../../mini/ontology/mini-v1.shapes.ttl")), ontology: None },
    ];
    SPECS
}
"""
    decision_source = """
pub const DECISION_NAMESPACE: &str = medulla_types::ontology_iri!("core#");
fn contract_classes() -> ContractClasses {
    let mut classes = ContractClasses::new();
    classes.insert(
        ("AskRequest", schemars::schema_for!(AskRequest)),
    );
    classes.insert(("FinalRecord", schemars::schema_for!(FinalRecord)));
    classes
}
"""
    base_source = """
#[macro_export]
macro_rules! ontology_base {
    () => {
        "https://example.test/onto/"
    };
}
"""
    good_ttl = (
        "@prefix : <https://example.test/onto/mini#> .\n"
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n\n"
        ":Thing a owl:Class .\n"
        ":Sub a owl:Class ; rdfs:subClassOf :Thing .\n"
    )
    files = {
        gen.SCHEMA_SOURCES: schema_sources,
        gen.DECISION_ONTOLOGY: decision_source,
        gen.ONTOLOGY_BASE: base_source,
        "crates/mini/ontology/mini-v1.ttl": good_ttl,
    }

    def read(path: str) -> str:
        return files[path]

    specs = gen.core_specs(files[gen.SCHEMA_SOURCES])
    assert [s["module"] for s in specs] == ["mini", "mini-shapes"]
    decision = gen.decision_classes(
        files[gen.DECISION_ONTOLOGY], files[gen.ONTOLOGY_BASE]
    )
    assert decision == (
        "https://example.test/onto/core#",
        ["AskRequest", "FinalRecord"],
    )
    classes = gen.declared_classes(specs, read, decision)
    assert classes == frozenset(
        {
            "https://example.test/onto/mini#Thing",
            "https://example.test/onto/mini#Sub",
            "https://example.test/onto/core#AskRequest",
            "https://example.test/onto/core#FinalRecord",
        }
    )
    document = gen.build_catalog("9.9.9", classes, [])
    assert document["classes"] == sorted(document["classes"])
    assert json.dumps(document) == json.dumps(gen.build_catalog("9.9.9", classes, []))

    broken = dict(files)
    broken["crates/mini/ontology/mini-v1.ttl"] = "@prefix : <x> . :Thing a owl:Class"
    with pytest.raises(gen.CatalogError, match="does not parse"):
        gen.declared_classes(specs, lambda path: broken[path], decision)


# spec: SCION-CONNECTOR-CONTROL-R939
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R939")
@pytest.mark.spec("SCION-SOURCE-INGEST-R926.2")
def test_the_generator_cli_writes_and_checks_a_catalog_from_a_medulla_checkout(
    tmp_path: Path,
) -> None:
    gen = _load_generator()
    checkout = tmp_path / "medulla"
    (checkout / "crates" / "medulla-graph-schema-sources" / "src").mkdir(parents=True)
    (checkout / "crates" / "medulla-decision-run-types" / "src").mkdir(parents=True)
    (checkout / "crates" / "medulla-types" / "src").mkdir(parents=True)
    (checkout / "crates" / "mini" / "ontology").mkdir(parents=True)
    (
        checkout / "crates" / "medulla-graph-schema-sources" / "src" / "lib.rs"
    ).write_text(
        """
fn core_specs() -> &'static [CoreSpec] {
    const SPECS: &[CoreSpec] = &[
        CoreSpec { module: "mini", version: 1, optional: false,
            shapes: None, ontology: Some(include_str!("../../mini/ontology/mini-v1.ttl")) },
    ];
    SPECS
}
""",
        encoding="utf-8",
    )
    (
        checkout / "crates" / "medulla-decision-run-types" / "src" / "ontology.rs"
    ).write_text(
        """
pub const DECISION_NAMESPACE: &str = medulla_types::ontology_iri!("core#");
fn contract_classes() -> ContractClasses {
    let mut classes = ContractClasses::new();
    classes.insert(("AskRequest", schemars::schema_for!(AskRequest)));
    classes
}
""",
        encoding="utf-8",
    )
    (checkout / "crates" / "medulla-types" / "src" / "ontology_base.rs").write_text(
        """
#[macro_export]
macro_rules! ontology_base {
    () => {
        "https://example.test/onto/"
    };
}
""",
        encoding="utf-8",
    )
    retired = checkout / gen.RETIRED_TERMS
    retired.parent.mkdir(parents=True)
    retired.write_text(RETIRED_SOURCE, encoding="utf-8")
    (checkout / "crates" / "mini" / "ontology" / "mini-v1.ttl").write_text(
        "@prefix : <https://example.test/onto/mini#> .\n"
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n\n"
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n\n"
        ":Thing a owl:Class .\n"
        ":partOf a owl:ObjectProperty ; rdfs:domain :Thing ; rdfs:range :Thing .\n",
        encoding="utf-8",
    )
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    subprocess.run(["git", "init", "-q", str(checkout)], check=True, env=env)
    subprocess.run(
        ["git", "-C", str(checkout), "add", "--", "crates"], check=True, env=env
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(checkout),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "commit",
            "-qm",
            "fixture",
        ],
        check=True,
        env=env,
    )
    subprocess.run(["git", "-C", str(checkout), "tag", "v9.9.9"], check=True, env=env)
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        '[project]\ndependencies = ["medulla>=9.9.9,<10"]\n', encoding="utf-8"
    )
    out = tmp_path / "core_catalog.json"

    written = gen.main(
        [
            "--medulla-src",
            str(checkout),
            "--pyproject",
            str(pyproject),
            "--out",
            str(out),
        ]
    )
    assert written == 0
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["medulla_version"] == "9.9.9"
    assert document["classes"] == [
        "https://example.test/onto/core#AskRequest",
        "https://example.test/onto/mini#Thing",
    ]
    assert document["properties"] == [
        {
            "iri": "https://example.test/onto/mini#partOf",
            "domain": ["https://example.test/onto/mini#Thing"],
            "range": ["https://example.test/onto/mini#Thing"],
        }
    ]
    check = [
        "--medulla-src",
        str(checkout),
        "--pyproject",
        str(pyproject),
        "--out",
        str(out),
        "--check",
    ]
    assert gen.main(check) == 0
    assert gen.main(check) == 0
    out.write_text(
        json.dumps({**document, "properties": []}, indent=1) + "\n", encoding="utf-8"
    )
    assert gen.main(check) == 1

    missing = gen.main(
        [
            "--medulla-src",
            str(tmp_path),
            "--pyproject",
            str(pyproject),
            "--out",
            str(out),
        ]
    )
    assert missing == 2


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.2")
def test_catalog_lists_declared_object_properties_with_domain_and_range() -> None:
    properties = declared_properties()
    assert properties
    assert all(isinstance(prop, CoreProperty) for prop in properties)
    (found,) = resolve_property("affectsService")
    assert found.iri == "https://knuckles-team.github.io/ontology/core#affectsService"
    assert found.name == "affectsService"
    assert found.range == (
        "https://knuckles-team.github.io/ontology/infrastructure#Service",
    )
    assert resolve_property(found.iri) == (found,)
    assert resolve_property("notYetDeclaredLink") == ()
    shipped = json.loads(
        (_SCRIPT.parents[1] / "scion_sdk" / "ontology" / "core_catalog.json").read_text(
            "utf-8"
        )
    )
    assert [p["iri"] for p in shipped["properties"]] == sorted(
        p["iri"] for p in shipped["properties"]
    )
    assert {p.iri for p in properties} == {p["iri"] for p in shipped["properties"]}


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.2")
def test_a_malformed_catalog_document_refuses_to_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scion_sdk.ontology import core_catalog

    base = {"medulla_version": "1", "source": "s", "classes": []}
    (tmp_path / "ontology").mkdir()
    document = tmp_path / "ontology" / "core_catalog.json"
    monkeypatch.setattr(core_catalog.resources, "files", lambda _package: tmp_path)
    for bad in (
        {**base},
        {**base, "properties": "x"},
        {**base, "properties": [{"iri": "", "domain": [], "range": []}]},
        {**base, "properties": [{"iri": "i", "domain": [1], "range": []}]},
        {**base, "properties": [{"iri": "i", "domain": [], "range": "r"}]},
    ):
        document.write_text(json.dumps(bad), encoding="utf-8")
        core_catalog._document.cache_clear()
        with pytest.raises(ValueError, match="properties"):
            core_catalog._document()
    monkeypatch.undo()
    core_catalog._document.cache_clear()
    assert declared_properties()
