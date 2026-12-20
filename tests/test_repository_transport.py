"""The repository transport batches source bytes and preserves native outcomes."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import StrEnum
from typing import cast

import pytest
from medulla.client import MedullaClient

from scion_sdk.repository import (
    RepositoryAuthentication,
    RepositoryBatchLimits,
    RepositoryBatchReceipt,
    RepositoryFile,
    RepositoryIndexReceipt,
    RepositoryPage,
    RepositoryRevision,
    RepositorySnapshotProvider,
    RepositoryTombstone,
    RepositoryTransportError,
    index_repository_snapshot,
)


def _digest(content: bytes) -> str:
    return f"sha256:{hashlib.sha256(content).hexdigest()}"


def _file(path: str, content: bytes) -> RepositoryFile:
    return RepositoryFile(path=path, blob_digest=_digest(content), content=content)


def _revision(tree: str = "b") -> RepositoryRevision:
    return RepositoryRevision(
        provider="git-forge",
        repository_id="team/project",
        revision_id="a" * 40,
        tree_id=tree * 40,
    )


class _Status(StrEnum):
    SUCCESS = "success"
    UNSUPPORTED = "unsupported"
    ERROR = "error"


@dataclass
class _Outcome:
    file_path: str
    verdict: _Status
    content_digest: str
    parser_capability_digest: str = f"sha256:{'c' * 64}"
    diagnostics: list[object] = field(default_factory=list)


@dataclass
class _Result:
    file_outcomes: list[_Outcome]
    nodes: list[dict[str, str]]


class _Graph:
    def __init__(self, statuses: dict[str, _Status] | None = None) -> None:
        self.calls: list[list[tuple[str, bytes]]] = []
        self.statuses = statuses or {}
        self.results: list[_Result] = []

    async def index_repository(self, files: list[tuple[str, bytes]]) -> _Result:
        self.calls.append(files)
        outcomes = [
            _Outcome(path, self.statuses.get(path, _Status.SUCCESS), _digest(content))
            for path, content in files
        ]
        result = _Result(outcomes, [{"native": "engine-owned"}])
        self.results.append(result)
        return result


@dataclass
class _Client:
    graph: object


def _client(graph: object) -> MedullaClient:
    return cast(MedullaClient, _Client(graph))


class _Provider:
    name = "git-forge"
    authentication = RepositoryAuthentication(
        provider=name,
        principal="service:repository-reader",
        mechanism="bearer",
        credential_reference_digest=f"sha256:{'d' * 64}",
    )

    def __init__(self, pages: list[RepositoryPage]) -> None:
        self.pages = pages
        self.calls: list[tuple[RepositoryRevision, str | None, int]] = []

    async def fetch_page(
        self,
        revision: RepositoryRevision,
        *,
        cursor: str | None,
        page_size: int,
    ) -> RepositoryPage:
        self.calls.append((revision, cursor, page_size))
        return self.pages[len(self.calls) - 1]


@pytest.mark.asyncio
@pytest.mark.spec("SCION-REPOSITORY-TRANSPORT-R001")
async def test_pages_are_combined_into_one_native_repository_batch() -> None:
    revision = _revision()
    provider = _Provider(
        [
            RepositoryPage(
                revision=revision,
                files=(_file("a.py", b"a = 1\n"),),
                next_cursor="page:2",
            ),
            RepositoryPage(
                revision=revision,
                files=(_file("b.rs", b"fn b() {}\n"),),
            ),
        ]
    )
    graph = _Graph()

    receipt = await index_repository_snapshot(provider, _client(graph), revision)

    assert isinstance(provider, RepositorySnapshotProvider)
    assert isinstance(receipt, RepositoryIndexReceipt)
    assert isinstance(receipt.batches[0], RepositoryBatchReceipt)
    assert graph.calls == [[("a.py", b"a = 1\n"), ("b.rs", b"fn b() {}\n")]]
    assert [call[1] for call in provider.calls] == [None, "page:2"]
    assert receipt.provider_pages == 2
    assert receipt.batches[0].result is graph.results[0]
    assert graph.results[0].nodes == [{"native": "engine-owned"}]


@pytest.mark.asyncio
async def test_typed_outcomes_tombstones_and_revision_metadata_are_preserved() -> None:
    revision = _revision()
    deleted = RepositoryTombstone(
        path="removed.py", prior_blob_digest=f"sha256:{'e' * 64}"
    )
    files = (
        _file("good.py", b"ok"),
        _file("notes.txt", b"plain"),
        _file("broken.py", b"bad"),
    )
    provider = _Provider(
        [RepositoryPage(revision=revision, files=files, tombstones=(deleted,))]
    )
    graph = _Graph({"notes.txt": _Status.UNSUPPORTED, "broken.py": _Status.ERROR})

    receipt = await index_repository_snapshot(provider, _client(graph), revision)

    outcomes = receipt.batches[0].result.file_outcomes
    assert [outcome.verdict for outcome in outcomes] == list(_Status)
    assert receipt.revision == revision
    assert receipt.authentication == provider.authentication
    assert receipt.manifest.tombstones == (deleted,)
    assert [item.path for item in receipt.manifest.files] == [
        "broken.py",
        "good.py",
        "notes.txt",
    ]
    assert receipt.manifest.fingerprint.startswith("sha256:")


@pytest.mark.asyncio
@pytest.mark.spec("SCION-REPOSITORY-TRANSPORT-R004")
@pytest.mark.spec("SCION-REPOSITORY-TRANSPORT-R005")
async def test_batch_limits_create_one_call_per_bounded_batch() -> None:
    revision = _revision()
    files = tuple(_file(f"{index}.py", b"xx") for index in range(3))
    provider = _Provider([RepositoryPage(revision=revision, files=files)])
    graph = _Graph()
    limits = RepositoryBatchLimits(
        max_files=2, max_bytes=4, max_file_bytes=2, provider_page_size=7
    )

    await index_repository_snapshot(provider, _client(graph), revision, limits=limits)

    assert [[path for path, _ in call] for call in graph.calls] == [
        ["0.py", "1.py"],
        ["2.py"],
    ]
    assert provider.calls[0][2] == 7


@pytest.mark.asyncio
@pytest.mark.spec("SCION-REPOSITORY-TRANSPORT-R004")
async def test_oversized_file_fails_before_engine_call() -> None:
    revision = _revision()
    provider = _Provider(
        [RepositoryPage(revision=revision, files=(_file("large.py", b"xxx"),))]
    )
    graph = _Graph()
    limits = RepositoryBatchLimits(
        max_files=2, max_bytes=2, max_file_bytes=2, provider_page_size=7
    )

    with pytest.raises(RepositoryTransportError, match=r"large\.py"):
        await index_repository_snapshot(
            provider, _client(graph), revision, limits=limits
        )

    assert graph.calls == []


@pytest.mark.spec("SCION-REPOSITORY-TRANSPORT-R006")
async def test_oversized_provider_page_refuses_before_page_submission() -> None:
    revision = _revision()
    tombstone = RepositoryTombstone(path="removed.py", prior_blob_digest=_digest(b"x"))
    provider = _Provider(
        [
            RepositoryPage(
                revision=revision, files=(_file("a.py", b"a"),), next_cursor="1"
            ),
            RepositoryPage(
                revision=revision, files=(_file("b.py", b"b"),), next_cursor="2"
            ),
            RepositoryPage(
                revision=revision, files=(_file("c.py", b"c"),), tombstones=(tombstone,)
            ),
        ]
    )
    graph = _Graph()
    limits = RepositoryBatchLimits(max_files=1, provider_page_size=1)

    with pytest.raises(RepositoryTransportError, match="page exceeds requested size"):
        await index_repository_snapshot(
            provider, _client(graph), revision, limits=limits
        )

    assert graph.calls == [[("a.py", b"a")]]


@pytest.mark.asyncio
async def test_revision_drift_fails_before_engine_call() -> None:
    requested = _revision()
    provider = _Provider([RepositoryPage(revision=_revision("f"))])
    graph = _Graph()

    with pytest.raises(RepositoryTransportError, match="changed immutable revision"):
        await index_repository_snapshot(provider, _client(graph), requested)

    assert graph.calls == []


@pytest.mark.asyncio
async def test_repeated_provider_cursor_fails_before_cyclic_page_effects() -> None:
    revision = _revision()
    provider = _Provider(
        [
            RepositoryPage(
                revision=revision,
                files=(_file("a.py", b"a"),),
                next_cursor="repeat",
            ),
            RepositoryPage(
                revision=revision,
                files=(_file("b.py", b"b"),),
                next_cursor="repeat",
            ),
        ]
    )
    graph = _Graph()

    with pytest.raises(RepositoryTransportError, match="cursor repeated"):
        await index_repository_snapshot(provider, _client(graph), revision)

    assert graph.calls == []


@pytest.mark.asyncio
@pytest.mark.spec("SCION-REPOSITORY-TRANSPORT-R004")
async def test_missing_per_file_outcomes_fail_closed() -> None:
    revision = _revision()
    provider = _Provider(
        [RepositoryPage(revision=revision, files=(_file("a.py", b"a"),))]
    )

    class _OldGraph:
        async def index_repository(self, files: list[tuple[str, bytes]]) -> object:
            return {"files_parsed": len(files)}

    with pytest.raises(RepositoryTransportError, match="lacks typed file_outcomes"):
        await index_repository_snapshot(provider, _client(_OldGraph()), revision)


@pytest.mark.asyncio
@pytest.mark.parametrize("initial_status", [_Status.ERROR, _Status.UNSUPPORTED])
async def test_failed_parse_remains_visible_and_is_resubmitted_on_replay(
    initial_status: _Status,
) -> None:
    revision = _revision()
    pages = [
        RepositoryPage(
            revision=revision,
            files=(_file("good.py", b"good"),),
            next_cursor="page:2",
        ),
        RepositoryPage(
            revision=revision,
            files=(_file("retry.py", b"retry"),),
        ),
    ]
    provider = _Provider(pages * 2)
    graph = _Graph({"retry.py": initial_status})
    client = _client(graph)
    limits = RepositoryBatchLimits(max_files=1)

    first = await index_repository_snapshot(provider, client, revision, limits=limits)
    failed_result = first.batches[1].result
    assert failed_result is graph.results[1]
    assert failed_result.file_outcomes[0].verdict == initial_status

    graph.statuses["retry.py"] = _Status.SUCCESS
    retried = await index_repository_snapshot(provider, client, revision, limits=limits)

    assert (
        graph.calls
        == [
            [("good.py", b"good")],
            [("retry.py", b"retry")],
        ]
        * 2
    )
    assert [call[1] for call in provider.calls] == [None, "page:2", None, "page:2"]
    assert retried.manifest == first.manifest
    assert retried.revision == first.revision == revision
    assert first.provider_pages == retried.provider_pages == 2
    assert all(
        batch.result.file_outcomes[0].verdict == _Status.SUCCESS
        for batch in retried.batches
    )
    assert retried.batches[1].result is graph.results[3]
    assert retried.batches[1].result is not failed_result
    assert failed_result.file_outcomes[0].verdict == initial_status


@pytest.mark.spec("SCION-REPOSITORY-TRANSPORT-R004")
def test_the_engines_own_outcome_model_passes_outcome_validation() -> None:
    from types import SimpleNamespace

    from medulla.generated.index_repository import IndexFileOutcome

    from scion_sdk.repository.indexing import _validate_outcomes

    digest = "sha256:" + "a" * 64
    # The wire keeps the field name `status`; the generated model reads it as `verdict`.
    real = IndexFileOutcome.model_validate(
        {
            "content_digest": digest,
            "diagnostics": [],
            "file_path": "a.py",
            "parser_capability_digest": "sha256:" + "c" * 64,
            "status": "success",
        }
    )
    files = (SimpleNamespace(path="a.py", blob_digest=digest),)
    _validate_outcomes(SimpleNamespace(file_outcomes=[real]), files)  # type: ignore[arg-type]
