"""pytest plugin generating connector conformance tests from the declaration.

Registered as the ``pytest11`` entry point ``scion_sdk``. When the
repository under test declares an ``scion_sdk.connector`` entry point
in its ``pyproject.toml``, the plugin adds one test per
:data:`~scion_sdk.testing.conformance.CHECKS` item, so the repository
copies none of them (SCION-QUALITY-RELEASE-R005.1). A repository without the
declaration, the SDK's own content-only declaration, and a run that names explicit
test node ids, get nothing added.

pytest loads this module in every run of an environment that has the SDK, so it
must import with the base install alone: what needs an extra is imported in the
fixture or hook that uses it.
Disable with ``-p no:scion_sdk``.
"""

from __future__ import annotations

import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from scion_sdk.connector_identity import CONNECTOR_ENTRY_POINT_GROUP
from scion_sdk.testing._conformance_static import ConformanceFailure
from scion_sdk.testing.conformance import CHECKS, Check
from scion_sdk.testing.conformance_run import run_checks

if TYPE_CHECKING:
    from scion_sdk.testing.approval import ApprovalTestVerifier

__all__ = ["ConformanceItem", "approval_verifier", "declared_package"]

#: The SDK declares itself a content-only connector so the arbora door serves the
#: skills it ships; it serves no tools, so its own run adds no conformance tests.
_SDK_PACKAGE = "scion_sdk"
_FOUND: pytest.StashKey[dict[str, str]] = pytest.StashKey()


@pytest.fixture
def approval_verifier() -> Iterator[ApprovalTestVerifier]:
    """The test verifier, installed for the test (SCION-CONNECTOR-CONTROL-R944).

    A connector's tests that call an approval-required or destructive tool take this
    fixture and pass ``approval_verifier.issue(tool, arguments)`` as the call's
    ``approval_ref``; the call then redeems through the production checks.
    """
    # Without the mcp extra this import says which extra to install.
    from scion_sdk.testing.approval import installed_approval_verifier

    with installed_approval_verifier() as verifier:
        yield verifier


@pytest.fixture(autouse=True)
def _every_sent_field_is_declared(request: pytest.FixtureRequest) -> Iterator[None]:
    """Fail a connector's test that ingests a field its pack does not declare."""
    if declared_package(request.config.rootpath) in (None, _SDK_PACKAGE):
        yield
        return
    try:  # ingest needs its extra; without it nothing is ingested
        from scion_sdk.ingest.unmapped import recording_unmapped
    except ImportError:
        yield
        return
    with recording_unmapped() as found:
        yield
    faults = {
        "the pack does not declare these ingested fields: ": found.unmapped,
        "the engine refuses the batch for these values: ": found.mistyped,
    }
    said = [text + ", ".join(sorted(names)) for text, names in faults.items() if names]
    if said:
        pytest.fail("; ".join(said))


def declared_package(root: Path) -> str | None:
    """The package ``root/pyproject.toml`` declares as the connector, or ``None``."""
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return None
    group = (
        tomllib.loads(pyproject.read_text(encoding="utf-8"))
        .get("project", {})
        .get("entry-points", {})
        .get(CONNECTOR_ENTRY_POINT_GROUP, {})
    )
    if len(group) != 1:
        return None
    value = str(next(iter(group.values())))
    package = value.split(":", 1)[0].strip().split(".", 1)[0]
    return None if package == _SDK_PACKAGE else package


class ConformanceItem(pytest.Item):
    """One generated conformance test."""

    def __init__(self, *, check: Check, package: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.check = check
        self.package = package
        self.add_marker(pytest.mark.spec(check.spec))

    def runtest(self) -> None:
        # One process runs every check of the session; none runs in this one.
        found = self.session.stash.get(_FOUND, None)
        if found is None:
            wanted = [
                item.check.name
                for item in self.session.items
                if isinstance(item, ConformanceItem)
            ]
            found = self.session.stash[_FOUND] = run_checks(self.package, wanted)
        if found[self.check.name]:
            raise ConformanceFailure(found[self.check.name])

    def reportinfo(self) -> tuple[Path, int, str]:
        return self.path, 0, f"connector conformance: {self.check.name}"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "spec(id): requirement the test is bound to")


def pytest_collection_modifyitems(
    session: pytest.Session, config: pytest.Config, items: list[pytest.Item]
) -> None:
    if any("::" in str(arg) for arg in config.args):
        return
    package = declared_package(config.rootpath)
    if package is None:
        return
    pyproject = config.rootpath / "pyproject.toml"
    for check in CHECKS:
        items.append(
            ConformanceItem.from_parent(
                session,
                name=f"connector_conformance::{check.name}",
                check=check,
                package=package,
                path=pyproject,
            )
        )
