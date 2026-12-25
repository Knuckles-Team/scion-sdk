"""A package of content brings its finished pack along, and a start only reads it."""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

import pytest

from scion_sdk.artifacts.content_pack import (
    CONTENT_PACK_DIGEST_FILE,
    CONTENT_PACK_FILE,
    content_files,
    read_content_pack,
    source_digest,
)
from scion_sdk.artifacts.delivered_pack import (
    CONTENT_PIN,
    DeliveredPackError,
    content_digest,
    document_pin,
    pack_document,
    pack_file,
    read_pack_document,
    read_pack_file,
)
from scion_sdk.artifacts.pack import build_connector_content_pack
from scion_sdk.mcp.content import ConnectorContent
from scion_sdk.testing import pack_cli
from scion_sdk.testing.content_release import (
    build_content_document,
    read_wheel_content,
    tree_content,
)
from scion_sdk.testing.release_pack import (
    PackBuildError,
    made_with,
    require_current_addresses,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R650.1.8")

_SKILL = "---\nname: {0}\ndescription: Do the {0}.\n---\n\n# {0}\n"
_ONTOLOGY = """\
@prefix owl: <http://www.w3.org/2002/07/owl#> .
<https://knuckles-team.github.io/ontology/core#Widget> a owl:Class .
"""


def _tree(root: Path, version: str = "1.2.0") -> Path:
    """A project with two skills and an ontology, and no server."""
    package = root / "demo_skills"
    for name in ("first-skill", "second-skill"):
        (package / "skills" / name / "scripts").mkdir(parents=True)
        (package / "skills" / name / "SKILL.md").write_text(_SKILL.format(name))
        (package / "skills" / name / "scripts" / "run.py").write_text("print(1)\n")
    (package / "ontology").mkdir()
    (package / "ontology" / "demo.ttl").write_text(_ONTOLOGY)
    (package / "__init__.py").write_text("")
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "demo-skills"\nversion = "{version}"\n'
        '[project.entry-points."scion_sdk.connector"]\ndemo-skills = "demo_skills"\n'
    )
    return root


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tree = _tree(tmp_path_factory.mktemp("built") / "tree")
    assert pack_cli.main([str(tree), "--content"]) == 0
    return tree


@pytest.fixture
def tree(built: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(built, tmp_path / "tree"))


def _document(tree: Path) -> bytes:
    return read_pack_file((tree / "demo_skills" / CONTENT_PACK_FILE).read_bytes())


async def test_the_pack_is_the_one_that_the_same_function_builds(tree: Path) -> None:
    content = tree_content(tree)
    pack = read_content_pack(content)
    clean = Path(shutil.copytree(tree, tree.parent / "again", symlinks=True))
    assert pack == await build_connector_content_pack(tree_content(clean))
    assert read_pack_document(build_content_document(tree_content(clean))).pack == pack
    assert {"skill://first-skill/SKILL.md", "ontology://demo-skills/demo.ttl"} <= {
        entry.uri for entry in pack.archive.entries
    }


def test_place_home_time_zone_and_bytecode_do_not_change_the_bytes(
    built: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = _tree(tmp_path / "another place" / "deep" / "tree")
    cache = other / "demo_skills" / "skills" / "first-skill" / "scripts" / "__pycache__"
    cache.mkdir()
    (cache / "run.cpython-314.pyc").write_bytes(b"bytecode")
    for name, value in (("HOME", str(tmp_path)), ("TZ", "Asia/Tokyo"), ("LANG", "C")):
        monkeypatch.setenv(name, value)
    assert pack_cli.main([str(other), "--content"]) == 0
    for name in (CONTENT_PACK_FILE, CONTENT_PACK_DIGEST_FILE):
        ours, theirs = (t / "demo_skills" / name for t in (built, other))
        assert ours.read_bytes() == theirs.read_bytes()
    assert pack_cli.main([str(other), "--content", "--check"]) == 0


def test_the_versions_say_where_a_pack_comes_from_and_decide_nothing(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert pack_cli.main([str(tree), "--content"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["made_with"] == made_with()
    assert set(made_with()) == {"fastmcp", "medulla", "scion-sdk"}
    before = read_content_pack(tree_content(tree))
    head, _, data = _document(tree).partition(b"\n")
    said = json.loads(head) | {"made_with": {"medulla": "99.0.0", "fastmcp": "0.1"}}
    _place(tree, json.dumps(said).encode() + b"\n" + data)
    after = read_content_pack(tree_content(tree))
    assert after == before
    assert CONTENT_PIN + content_digest(after) == printed["digests"][1]


def _place(tree: Path, document: bytes) -> None:
    """A pack with its own digest beside it, so that only its content is judged."""
    package = tree / "demo_skills"
    (package / CONTENT_PACK_FILE).write_bytes(pack_file(document))
    (package / CONTENT_PACK_DIGEST_FILE).write_text(document_pin(document) + "\n")


def _other_format(tree: Path) -> None:
    head, _, data = _document(tree).partition(b"\n")
    _place(tree, json.dumps(json.loads(head) | {"schema": 2}).encode() + b"\n" + data)


def _changed_skill(tree: Path) -> None:
    file = tree / "demo_skills" / "skills" / "first-skill" / "scripts" / "run.py"
    file.write_text("print(2)\n")


def _new_version(tree: Path) -> None:
    file = tree / "pyproject.toml"
    file.write_text(file.read_text().replace("1.2.0", "1.3.0"))


def _other_owner(tree: Path) -> None:
    file = tree / "pyproject.toml"
    file.write_text(file.read_text().replace("\ndemo-skills = ", "\nother-skills = "))


def _changed_pack(tree: Path) -> None:
    delivered = read_pack_document(_document(tree))
    document = pack_document(type(delivered)(delivered.pack, {"tool": ("SETTING",)}))
    (tree / "demo_skills" / CONTENT_PACK_FILE).write_bytes(pack_file(document))


def _gone(name: str) -> Any:
    return lambda tree: (tree / "demo_skills" / name).unlink()


def _cut_off(tree: Path) -> None:
    file = tree / "demo_skills" / CONTENT_PACK_FILE
    file.write_bytes(file.read_bytes()[:-9])


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (_gone(CONTENT_PACK_FILE), "PACK_MISSING"),
        (_gone(CONTENT_PACK_DIGEST_FILE), "PACK_MISSING"),
        (_changed_pack, "PACK_DIGEST_MISMATCH"),
        (_changed_skill, "PACK_STALE"),
        (_new_version, "PACK_VERSION_MISMATCH"),
        (_other_owner, "PACK_OWNER_MISMATCH"),
        (_other_format, "PACK_FORMAT_UNKNOWN"),
        (_cut_off, "PACK_INVALID"),
    ],
)
def test_a_pack_that_does_not_fit_is_refused_by_name_and_never_built(
    tree: Path, monkeypatch: pytest.MonkeyPatch, change: Any, code: str
) -> None:
    change(tree)

    def build(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("a start builds nothing")

    monkeypatch.setattr("scion_sdk.artifacts.pack.build_connector_content_pack", build)
    with pytest.raises(DeliveredPackError) as refused:
        read_content_pack(tree_content(tree))
    assert refused.value.code == code
    if code not in ("PACK_FORMAT_UNKNOWN", "PACK_INVALID"):
        assert "`connector-release-pack TREE --content`" in str(refused.value)


def test_bytecode_of_an_installation_is_no_content(tree: Path) -> None:
    package = tree / "demo_skills"
    before = source_digest(package)
    cache = package / "skills" / "first-skill" / "scripts" / "__pycache__"
    cache.mkdir()
    (cache / "run.cpython-312.pyc").write_bytes(b"x")
    assert source_digest(package) == before
    assert len(list(content_files(package))) == 5


def _wheel(tree: Path, *left_out: str) -> Path:
    wheel = tree / "demo_skills-1.2.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for file in sorted((tree / "demo_skills").rglob("*")):
            name = file.relative_to(tree).as_posix()
            if file.is_file() and not name.endswith(left_out or ("nothing",)):
                archive.write(file, name)
        info = "demo_skills-1.2.0.dist-info"
        archive.writestr(f"{info}/METADATA", "Name: demo-skills\nVersion: 1.2.0\n")
        points = "[scion_sdk.connector]\ndemo-skills = demo_skills\n"
        archive.writestr(f"{info}/entry_points.txt", points)
    return wheel


def test_the_release_reads_its_wheel_as_a_start_does(
    tree: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    assert read_wheel_content(_wheel(tree)) == read_content_pack(tree_content(tree))
    assert pack_cli.main([str(_wheel(tree))]) == 0
    assert json.loads(capsys.readouterr().out)["entries"] >= 3
    for left_out, code in (
        (CONTENT_PACK_FILE, "PACK_MISSING"),
        ("second-skill/scripts/run.py", "PACK_STALE"),
    ):
        assert pack_cli.main([str(_wheel(tree, left_out))]) == 2
        assert code in caplog.text


def _install(tree: Path, site: Path, *, editable: bool) -> ConnectorContent:
    """The project as an installer leaves it: with a record, in place or by reference."""
    info = site / "demo_skills-1.2.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text("Name: demo-skills\nVersion: 1.2.0\n")
    root = tree / "demo_skills"
    if editable:
        (info / "RECORD").write_text("__editable__.demo_skills-1.2.0.pth,,\n")
        (site / "__editable__.demo_skills-1.2.0.pth").write_text(str(tree))
    else:
        root = Path(shutil.copytree(root, site / "demo_skills"))
        files = [f for f in root.rglob("*") if f.is_file()]
        record = "".join(f"{f.relative_to(site).as_posix()},,\n" for f in files)
        (info / "RECORD").write_text(record)
    return ConnectorContent("demo-skills", root, "1.2.0", "demo-skills")


def test_an_installed_wheel_is_read_without_its_content_files(
    tree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(tmp_path / "site"))
    content = _install(tree, tmp_path / "site", editable=False)
    read: list[Path] = []

    def files(root: Path) -> list[Path]:
        read.append(root)
        return []

    monkeypatch.setattr("scion_sdk.artifacts.content_pack.content_files", files)
    assert read_content_pack(content).connector == "demo-skills"
    assert read == []
    # The same record says nothing about a checkout elsewhere.
    with pytest.raises(DeliveredPackError, match="PACK_STALE"):
        read_content_pack(tree_content(tree))
    assert read == [tree / "demo_skills"]


def test_an_editable_installation_is_compared_with_its_files(
    tree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(tmp_path / "site"))
    content = _install(tree, tmp_path / "site", editable=True)
    assert read_content_pack(content).connector == "demo-skills"
    _changed_skill(tree)
    with pytest.raises(DeliveredPackError, match="PACK_STALE"):
        read_content_pack(content)


def test_content_that_cannot_be_packed_stops_the_release(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    tree = _tree(tmp_path / "tree")
    skill = tree / "demo_skills" / "skills" / "first-skill" / "SKILL.md"
    skill.write_text("no frontmatter\n")
    assert pack_cli.main([str(tree), "--content"]) == 2
    assert "first-skill" in caplog.text
    assert not (tree / "demo_skills" / CONTENT_PACK_FILE).exists()


def test_content_with_a_retired_address_is_not_released(tmp_path: Path) -> None:
    tree = _tree(tmp_path / "tree")
    ontology = tree / "demo_skills" / "ontology" / "demo.ttl"
    ontology.write_text(_ONTOLOGY.replace("core#Widget", "catalog#Team"))
    with pytest.raises(PackBuildError, match="RETIRED_ADDRESS"):
        build_content_document(tree_content(tree))


async def test_current_addresses_pass(tree: Path) -> None:
    require_current_addresses(read_content_pack(tree_content(tree)))


def test_a_host_without_a_connector_has_content_too(tmp_path: Path) -> None:
    tree = _tree(tmp_path / "tree")
    (tree / "pyproject.toml").write_text(
        '[project]\nname = "demo-skills"\nversion = "2.0"\n'
    )
    assert tree_content(tree) == ConnectorContent(
        "demo-skills", tree / "demo_skills", "2.0", "demo-skills"
    )


def test_a_version_in_a_module_is_read_and_not_run(tmp_path: Path) -> None:
    tree = _tree(tmp_path / "tree")
    (tree / "pyproject.toml").write_text(
        '[project]\nname = "demo-skills"\ndynamic = ["version"]\n'
        '[tool.setuptools.dynamic]\nversion = { attr = "demo_skills.about.VERSION" }\n'
    )
    about = tree / "demo_skills" / "about.py"
    about.write_text('VERSION = "3.1"\nraise RuntimeError\n')
    assert tree_content(tree).package_version == "3.1"
    about.write_text("OTHER = 1\n")
    with pytest.raises(PackBuildError, match="declares no package of content"):
        tree_content(tree)
