"""SCION-QUALITY-RELEASE-R008: the release build exports one commit and checks what it packs."""

from __future__ import annotations

import hashlib
import io
import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import check_distribution_files as check  # noqa: E402
import normalize_sdist  # noqa: E402
import tested_bytes  # noqa: E402

from scion_sdk.manifest.release_digest import wheel_release_evidence  # noqa: E402

#: The finished content pack and its digest (SCION-CONNECTOR-CONTROL-R650.1.8).
PACK_ENDS = ("/content_pack.gz", "/content_pack.digest")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.test",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    _git(repo, "init", "-q")
    (repo / "pkg" / "__init__.py").write_text("x = 1\n")
    _git(repo, "add", "--", "pkg/__init__.py")
    _git(repo, "commit", "-q", "-m", "c")
    return repo


def _wheel(path: Path, names: list[str]) -> Path:
    with zipfile.ZipFile(path, "w") as wheel:
        for name in names:
            wheel.writestr(name, "x")
    return path


@pytest.mark.spec("SCION-QUALITY-RELEASE-R008")
def test_a_tracked_file_and_the_build_metadata_pass(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    tracked = check.tracked_files("HEAD", repo)
    wheel = _wheel(
        tmp_path / "p-1-py3-none-any.whl",
        ["pkg/__init__.py", "p-1.dist-info/METADATA", "p-1.dist-info/RECORD"],
    )
    assert check.untracked_members(wheel, tracked) == []


@pytest.mark.spec("SCION-QUALITY-RELEASE-R008")
def test_bytecode_and_an_unknown_file_are_reported(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    tracked = check.tracked_files("HEAD", repo)
    wheel = _wheel(
        tmp_path / "p-1-py3-none-any.whl",
        [
            "pkg/__init__.py",
            "pkg/__pycache__/__init__.cpython-314-pytest-9.pyc",
            "pkg/stray.py",
            "p-1.dist-info/__pycache__/x.pyc",
        ],
    )
    assert check.untracked_members(wheel, tracked) == [
        "p-1.dist-info/__pycache__/x.pyc",
        "pkg/__pycache__/__init__.cpython-314-pytest-9.pyc",
        "pkg/stray.py",
    ]


@pytest.mark.spec("SCION-QUALITY-RELEASE-R008")
@pytest.mark.heavy
def test_a_stray_bytecode_file_in_the_working_tree_never_reaches_the_wheel(
    tmp_path: Path,
) -> None:
    """The failure that shipped one: a pytest-compiled .pyc sat in an ignored directory."""
    stray_dir = ROOT / "scion_sdk" / "skills" / "__pycache__"
    stray = stray_dir / "zz_release_build_probe.cpython-314.pyc"
    stray_dir.mkdir(exist_ok=True)
    stray.write_bytes(b"\0")
    try:
        out = tmp_path / "dist"
        script = ROOT / "scripts" / "release_build.sh"
        subprocess.run(
            ["bash", str(script), "HEAD", os.path.relpath(out, ROOT)],
            check=True,
            cwd=ROOT,
            capture_output=True,
            env=os.environ | {"PACK_PYTHONS": f"{sys.executable} {sys.executable}"},
        )
        (wheel,) = out.glob("*.whl")
        with zipfile.ZipFile(wheel) as built:
            assert not [n for n in built.namelist() if n.endswith(".pyc")]
            links = built.read(
                next(n for n in built.namelist() if n.endswith("/METADATA"))
            )
            held = {n for n in built.namelist() if n.endswith(PACK_ENDS)}
        assert held == {f"scion_sdk{end}" for end in PACK_ENDS}
        # What Arbora records a release from: the source commit and the digest.
        assert f"/commit/{_git(ROOT, 'rev-parse', 'HEAD').strip()}\n" in links.decode()
        assert wheel_release_evidence(wheel).distribution == "scion-sdk"
        (sdist,) = out.glob("*.tar.gz")
        tested = (out / "package.sha256").read_text()
        assert tested_bytes.problem(tested, [wheel, sdist]) is None
        with tarfile.open(sdist) as source:
            assert not [n for n in source.getnames() if n.endswith(".pyc")]
    finally:
        stray.unlink(missing_ok=True)


@pytest.mark.spec("SCION-QUALITY-RELEASE-R008")
def test_a_normalized_sdist_is_the_same_bytes_whatever_the_builder_and_time(
    tmp_path: Path,
) -> None:
    import time

    def archive(name: str, mtime: int, uid: int, user: str) -> Path:
        path = tmp_path / name
        with tarfile.open(path, "w:gz") as sdist:
            for member, body in (("p-1/b.py", b"b"), ("p-1/a.py", b"a")):
                info = tarfile.TarInfo(member)
                info.size, info.mtime, info.uid, info.uname = (
                    len(body),
                    mtime,
                    uid,
                    user,
                )
                info.mode = 0o664
                sdist.addfile(info, io.BytesIO(body))
        return path

    first = archive("one.tar.gz", int(time.time()), os.getuid(), "alice")
    second = archive("two.tar.gz", 12345, 4242, "bob")
    for path in (first, second):
        normalize_sdist.normalize(path)
    digest = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (first, second)]
    assert digest[0] == digest[1]
    with tarfile.open(first) as sdist:
        assert sdist.getnames() == ["p-1/a.py", "p-1/b.py"]
        assert {(m.uid, m.gid, m.uname, m.mtime) for m in sdist.getmembers()} == {
            (0, 0, "", 0)
        }


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R650.1.8")
def test_there_is_no_release_without_a_content_pack(tmp_path: Path) -> None:
    script = ROOT / "scripts" / "release_build.sh"
    environment = {k: v for k, v in os.environ.items() if k != "PACK_PYTHONS"}
    ended = subprocess.run(
        ["bash", str(script), "HEAD", str(tmp_path / "dist")],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ended.returncode != 0
    assert "the interpreters that build the content pack" in ended.stderr
    assert not (tmp_path / "dist").exists()
