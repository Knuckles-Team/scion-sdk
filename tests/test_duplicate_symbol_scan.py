"""SCION-CONNECTOR-CONTROL-R015.1: detect a locally re-implemented manifest/certify symbol."""

from __future__ import annotations

from pathlib import Path

from scion_sdk.testing.duplicate_symbol_scan import (
    MANIFEST_AND_CERTIFY_SURFACE_SYMBOLS,
    DuplicateDefinitionResult,
    scan_for_duplicate_manifest_or_certify_definitions,
)


def _write(path: Path, source: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")


def test_the_tracked_surface_names_the_sdks_manifest_and_certify_exports() -> None:
    assert (
        frozenset({"ConnectorManifest", "CertificationReport", "certify_connector"})
        == MANIFEST_AND_CERTIFY_SURFACE_SYMBOLS
    )


def test_a_package_importing_the_sdk_symbol_is_clean(tmp_path: Path) -> None:
    _write(
        tmp_path / "clean_pkg" / "server.py",
        "from scion_sdk.manifest import ConnectorManifest\n",
    )

    result = scan_for_duplicate_manifest_or_certify_definitions(tmp_path / "clean_pkg")

    assert isinstance(result, DuplicateDefinitionResult)
    assert result.clean
    assert result.offending_files == ()


def test_a_locally_defined_class_is_caught(tmp_path: Path) -> None:
    _write(
        tmp_path / "legacy_pkg" / "schema.py",
        "class ConnectorManifest:\n    pass\n",
    )

    result = scan_for_duplicate_manifest_or_certify_definitions(tmp_path / "legacy_pkg")

    assert not result.clean
    assert result.offending_files == ("schema.py",)


def test_a_locally_defined_function_is_caught(tmp_path: Path) -> None:
    _write(
        tmp_path / "legacy_pkg" / "publisher.py",
        "def certify_connector(checkout):\n    ...\n",
    )

    result = scan_for_duplicate_manifest_or_certify_definitions(tmp_path / "legacy_pkg")

    assert not result.clean
    assert result.offending_files == ("publisher.py",)


def test_a_mention_in_a_string_or_comment_is_not_a_false_positive(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path / "clean_pkg" / "docs.py",
        '"""See ConnectorManifest in the SDK docs."""\n',
    )

    result = scan_for_duplicate_manifest_or_certify_definitions(tmp_path / "clean_pkg")

    assert result.clean


def test_a_file_that_fails_to_parse_is_skipped_not_fabricated_clean(
    tmp_path: Path,
) -> None:
    _write(tmp_path / "pkg" / "broken.py", "def broken(:\n")

    result = scan_for_duplicate_manifest_or_certify_definitions(tmp_path / "pkg")

    assert result.offending_files == ()
    assert result.unscanned_files == ("broken.py",)
    assert not result.clean


def test_incomplete_duplicate_scan_is_not_clean(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert not scan_for_duplicate_manifest_or_certify_definitions(empty).clean
    assert not scan_for_duplicate_manifest_or_certify_definitions(
        tmp_path / "missing"
    ).clean
    root = tmp_path / "pkg"
    _write(root / "good.py", "import httpx\n")
    (root / "invalid.py").write_bytes(b"\xff")
    (root / "linked.py").symlink_to(root / "good.py")
    result = scan_for_duplicate_manifest_or_certify_definitions(root)
    assert not result.clean
    assert result.unscanned_files == ("invalid.py", "linked.py")
