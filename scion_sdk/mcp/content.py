"""Serve a connector's declarative content as native MCP primitives.

RF-ADR-009 section 2.1: skills, prompts, ontologies, SHACL shapes and the
data-source declaration reach medulla through the MCP primitives the server
already serves. Registered from the connector package layout:

==================================  ==============================================
Package path                        Served as
==================================  ==============================================
``skills/<name>/SKILL.md``          ``skill://<name>/SKILL.md`` (skills provider)
``prompts/<name>.json``             MCP prompt ``<name>`` (``prompts/list``)
``ontology/<file>.ttl``             ``ontology://<connector>/<file>.ttl``
``ontology/shapes/<file>.ttl``      ``shapes://<connector>/<file>.ttl``
``connector_contracts.py``          ``seed://<connector>/catalog.ttl`` (the ``catalog`` seed part)
``seed/<part>/*.ttl``               ``seed://<connector>/<part>.ttl``
(tool ``meta`` via ``source_meta``)   ``connector://resources``
==================================  ==============================================

Replaces ``_register_skill_providers`` and ``_register_prompt_providers`` in
``agent_utilities.mcp.server_factory``, which resolved providers through AU's
install state and served prompts as ``prompt://`` resources rather than MCP
prompts. A malformed content file is an error, not a skipped warning: serving
less than the package declares is how provisioning drifts.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache, partial
from pathlib import Path
from typing import Any
from weakref import WeakKeyDictionary

from fastmcp.resources import Resource, TextResource
from fastmcp.skills.provider import SkillsDirectoryProvider
from pydantic import AnyUrl, Field

from scion_sdk.manifest.prompt_source import prompt_document
from scion_sdk.manifest.release_digest import (
    ReleaseDigestError,
    ReleaseEvidence,
    installed_release_evidence,
)
from scion_sdk.manifest.seed_graph import (
    SEED_PARTS,
    SeedGraphDeclaration,
    SeedTriple,
)
from scion_sdk.mcp._content_descriptors import resource_descriptor_source
from scion_sdk.mcp._content_prompts import (
    PROMPT_META_KEY,
    _register_prompt,
)
from scion_sdk.mcp._content_seed_files import check_seed_predicates, seed_file_triples
from scion_sdk.mcp._described import _DescribedFile, _DescribedText
from scion_sdk.mcp.agent_groups import (
    AgentGroups,
    ExactAgents,
    agent_groups,
    remember_groups,
    write_exact_names,
)
from scion_sdk.mcp.prompt_pack_meta import ContentError
from scion_sdk.mcp.seed_machine import SeedState, ServerSeed
from scion_sdk.pack_place import MAX_FILE_BYTES, PACK_FILE, PACK_URI

__all__ = [
    "DIGEST_META_KEY",
    "PROMPT_META_KEY",
    "RELEASE_URI",
    "SEED_PART_URI",
    "SEED_SUB_PART_URI",
    "ConnectorContent",
    "ContentError",
    "ContentRegistration",
    "finish_seed",
    "install_pending_seed",
    "ontology_resources",
    "refresh_seed_resource",
    "register_connector_content",
    "register_ontology_resources",
    "register_pack_resource",
    "register_release_resource",
    "register_seed_resource",
    "seed_declaration",
    "seed_failure",
]

#: The wheel content digest resource (SCION-CONNECTOR-CONTROL-R650.1.1).
RELEASE_URI = "connector://release"


#: One seed part resource of a connector (R068.1, R936.1): ``identity``, ``catalog`` or ``references``.
SEED_PART_URI = "seed://{connector}/{part}.ttl"
#: Sub-part ``n`` of a part held in several bodies (R936.7).
SEED_SUB_PART_URI = "seed://{connector}/{part}/{n}.ttl"


@dataclass(frozen=True)
class ConnectorContent:
    """Where a connector's content lives.

    Args:
        connector: The connector package name used in resource URIs.
        package_root: The package directory holding ``skills/``, ``prompts/``
            and ``ontology/``.
        package_version: The publisher version recorded on ConnectorPack import.
        distribution: The installed distribution that ships the package, when
            its import name is not the package directory name. The bundled
            fixture fleet ships inside ``scion-sdk`` and names it here
            (SCION-CONNECTOR-CONTROL-R932.1).
    """

    connector: str
    package_root: Path
    package_version: str
    distribution: str | None = None

    def __post_init__(self) -> None:
        if not self.connector.strip() or not self.package_version.strip():
            raise ValueError("connector and package_version are required")

    @classmethod
    def for_package(
        cls,
        package: str,
        package_root: Path,
        package_version: str,
    ) -> ConnectorContent:
        """Build the content of ``package`` under its declared fleet name.

        The connector name comes from
        :func:`scion_sdk.connector_identity.connector_name`; a connector passes
        no name literal.
        """
        from scion_sdk.connector_identity import connector_name

        return cls(
            connector=connector_name(package),
            package_root=package_root,
            package_version=package_version,
        )


@dataclass(frozen=True)
class ContentRegistration:
    """Counts of what was registered."""

    skills: int
    prompts: int
    resources: int
    data_resources: int = 0
    seed: bool = False


def _register_skills(mcp: Any, skills_root: Path) -> int:
    count = sum(1 for _ in skills_root.glob("*/SKILL.md"))
    if count:
        mcp.add_provider(SkillsDirectoryProvider(skills_root))
    return count


def _file_resource(uri: str, path: Path, mime_type: str) -> Resource:
    return _DescribedFile(
        uri=AnyUrl(uri), path=path.resolve(), name=uri, mime_type=mime_type
    )


def ontology_resources(connector: str, ontology_dir: Path) -> list[Resource]:
    """Build the ``ontology://`` and ``shapes://`` resources of one ontology directory.

    ``ontology_dir/*.ttl`` become ``ontology://<connector>/<file>.ttl`` and
    ``ontology_dir/shapes/*.ttl`` become ``shapes://<connector>/<file>.ttl``.
    A missing directory yields no resources. What the engine refuses in a text is
    left out of it (SCION-CONNECTOR-CONTROL-R999.15).
    """
    from scion_sdk.ontology.served_ontology import (
        read_ontology_files,
        served_ontologies,
    )

    files = read_ontology_files(ontology_dir)
    served = served_ontologies(connector, files)
    found: list[Resource] = []
    for name, text in files.items():
        scheme = "shapes" if name.startswith("shapes/") else "ontology"
        uri = f"{scheme}://{connector}/{name.removeprefix('shapes/')}"
        found.append(
            _file_resource(uri, ontology_dir / name, "text/turtle")
            if served[name] == text
            else _DescribedText(
                uri=AnyUrl(uri), name=uri, text=served[name], mime_type="text/turtle"
            )
        )
    return found


def register_ontology_resources(mcp: Any, connector: str, ontology_dir: Path) -> int:
    """Register one ontology directory's resources on ``mcp``; return the count.

    The host-side half of :func:`register_connector_content` for servers that
    already serve skills and prompts through their own providers.
    """
    resources = ontology_resources(connector, ontology_dir)
    for resource in resources:
        mcp.add_resource(resource)
    return len(resources)


def register_release_resource(
    mcp: Any,
    content: ConnectorContent,
    *,
    evidence: Callable[[str], ReleaseEvidence] | None = None,
) -> bool:
    """Serve the installed wheel's content digest as ``connector://release``.

    The digest is computed from the installed distribution on every server
    start, never read from a file shipped inside the wheel. A distribution that
    is not installed (a source checkout) serves nothing, and the runner refuses it.
    """
    read = evidence if evidence is not None else installed_release_evidence
    try:
        report = read(_distribution_name(content))
    except ReleaseDigestError:
        return False
    mcp.add_resource(
        TextResource(
            uri=AnyUrl(RELEASE_URI),
            name=RELEASE_URI,
            text=json.dumps(
                {
                    "distribution": report.distribution,
                    "version": report.version,
                    "content_sha256": report.content_sha256,
                },
                sort_keys=True,
            ),
            mime_type="application/json",
        )
    )
    return True


class _PackResource(Resource):
    """The pack file of the installed package, read when somebody asks for it."""

    file: Path = Field(exclude=True)

    async def read(self) -> bytes:
        return await asyncio.to_thread(self.file.read_bytes)


def register_pack_resource(mcp: Any, content: ConnectorContent) -> bool:
    """Serve the pack that the release built into the package as ``connector://pack``.

    A host takes it with one request instead of reading every entry. It trusts none of
    it before the digest agrees with the release record (SCION-CONNECTOR-CONTROL-R650.1.6).
    A checkout holds no such file, and neither does a package whose wheel brings none.
    """
    file = content.package_root / PACK_FILE
    if not file.is_file() or file.stat().st_size > MAX_FILE_BYTES:
        return False
    mcp.add_resource(
        _PackResource(
            uri=AnyUrl(PACK_URI),
            name=PACK_URI,
            mime_type="application/gzip",
            file=file,
        )
    )
    return True


def _distribution_name(content: ConnectorContent) -> str:
    """The distribution that ships the package: the one named, else from the import name."""
    if content.distribution:
        return content.distribution
    from importlib.metadata import (
        PackageNotFoundError,
        distribution,
    )

    from scion_sdk.installed_packages import distributions_of

    package = content.package_root.name
    for name in (content.connector, package):
        # One lookup when the name is the distribution's; the scan of every
        # installed distribution takes most of a second.
        try:
            files = distribution(name).files or ()
        except (PackageNotFoundError, ValueError):
            continue
        if any(file.parts[0] == package for file in files):
            return name
    found = distributions_of(package)
    return found[0] if found else content.connector


def register_connector_content(
    mcp: Any,
    content: ConnectorContent,
    *,
    release_evidence: Callable[[str], ReleaseEvidence] | None = None,
) -> ContentRegistration:
    """Register the connector's skills, prompts and content resources on ``mcp``.

    Raises:
        ContentError: a prompt is malformed.
    """
    skill_count = _register_skills(mcp, content.package_root / "skills")
    prompt_paths = sorted(
        path
        for path in (content.package_root / "prompts").glob("*.json")
        if not path.name.startswith("_")
    )
    for path in prompt_paths:
        _register_prompt(mcp, path)
    remember_groups(mcp, content.connector, content.package_root)
    resources = ontology_resources(content.connector, content.package_root / "ontology")
    for resource in resources:
        mcp.add_resource(resource)
    source = resource_descriptor_source(mcp, content)
    if source is None and _has_instance_data(content):
        source = list  # no data descriptors: the seed still carries the instance data
    seed = source is not None and register_seed_resource(mcp, content, source)
    register_release_resource(mcp, content, evidence=release_evidence)
    register_pack_resource(mcp, content)
    from scion_sdk.mcp.derived_ontology import register_derived_ontology

    register_derived_ontology(mcp, content)
    return ContentRegistration(
        skills=skill_count,
        prompts=len(prompt_paths),
        resources=len(resources),
        data_resources=0 if source is None else 1,
        seed=seed,
    )


#: Metadata key carrying a served contract resource's SHA-256 digest (R068.5).
DIGEST_META_KEY = "scion/digest"
_SEED_NS = "urn:scion:seed:"
#: The seed of each server that declares one.
_SEEDS: WeakKeyDictionary[Any, ServerSeed] = WeakKeyDictionary()


def _has_instance_data(content: ConnectorContent) -> bool:
    """Whether the package declares surface contracts or seed Turtle files."""
    root = content.package_root
    return (root / "connector_contracts.py").is_file() or any(
        (root / "seed").glob("*/*.ttl")
    )


@lru_cache(maxsize=8)
def _surface_triples(
    content: ConnectorContent, exact: ExactAgents = ()
) -> tuple[SeedTriple, ...]:
    """The surface contracts of the package as seed triples (R936.2); none without a declaration."""
    from scion_sdk.surface_contracts import load_surface, surface_seed_triples

    if not (content.package_root / "connector_contracts.py").is_file():
        return ()
    declaration = load_surface(content.package_root.name, connector=content.connector)
    if declaration is None:
        return ()
    prompts = {
        path.stem: prompt_document(path)
        for path in sorted((content.package_root / "prompts").glob("*.json"))
        if not path.name.startswith("_")
    }
    prompts.update((name, json.loads(document)) for name, document in exact)
    return surface_seed_triples(declaration, prompts)


def seed_declaration(
    content: ConnectorContent,
    descriptors: list[dict[str, Any]],
    exact: ExactAgents = (),
) -> SeedGraphDeclaration:
    """The seed of one connector.

    Identity and references from the descriptors, plus the instance data of the
    package: the rendered surface contracts and the ``seed/<part>/*.ttl`` files
    (SCION-CONNECTOR-CONTROL-R999.2).
    """
    instance = f"seed://{content.connector}/instance"
    identity = [
        SeedTriple(instance, f"{_SEED_NS}connector", content.connector, literal=True),
        SeedTriple(
            instance, f"{_SEED_NS}version", content.package_version, literal=True
        ),
    ]
    catalog: list[SeedTriple] = list(_surface_triples(content, exact))
    references: list[SeedTriple] = []
    for descriptor in descriptors:
        resource = f"seed://{content.connector}/resource/{descriptor['name']}"
        catalog.append(SeedTriple(instance, f"{_SEED_NS}hasResource", resource))
        if descriptor.get("ontology_class"):
            references.append(
                SeedTriple(
                    resource, f"{_SEED_NS}class", str(descriptor["ontology_class"])
                )
            )
    identity.extend(seed_file_triples(content.package_root, "identity"))
    catalog.extend(seed_file_triples(content.package_root, "catalog"))
    references.extend(seed_file_triples(content.package_root, "references"))
    declaration = SeedGraphDeclaration(
        instance, tuple(identity), tuple(catalog), tuple(references)
    )
    check_seed_predicates(content.package_root, declaration)
    return declaration


def _seed_resources(
    content: ConnectorContent,
    groups: AgentGroups | None,
    descriptors: list[dict[str, Any]],
) -> tuple[list[_DescribedText], str]:
    from scion_sdk.manifest.seed_graph import emit_seed_turtle

    emitted = emit_seed_turtle(
        seed_declaration(content, descriptors, groups.written if groups else ())
    )
    resources = []
    for part in SEED_PARTS:
        bodies = emitted.sub_parts[part]
        digests = emitted.sub_digests[part]
        for number, body in enumerate(bodies):
            if len(bodies) == 1 and not body:
                continue
            uri = (
                SEED_PART_URI.format(connector=content.connector, part=part)
                if len(bodies) == 1
                else SEED_SUB_PART_URI.format(
                    connector=content.connector, part=part, n=number
                )
            )
            resources.append(
                _DescribedText(
                    uri=AnyUrl(uri),
                    name=uri,
                    text=body,
                    mime_type="text/turtle",
                    meta={DIGEST_META_KEY: digests[number]},
                )
            )
    return resources, emitted.digest


def register_seed_resource(
    mcp: Any, content: ConnectorContent, source: Callable[[], list[dict[str, Any]]]
) -> bool:
    """Serve ``seed://<connector>/<part>.ttl`` for each non-empty part (R068.3, R936.3).

    Content registers before the connector's tools. While a declared tool is not
    registered yet the descriptors cannot be built, so the source is remembered and
    ``install_pending_seed`` serves the seed once the tool surface is registered.
    Returns whether the seed is served now.
    """
    seed = _SEEDS.setdefault(mcp, ServerSeed())
    seed.declare(source, partial(_seed_resources, content, agent_groups(mcp)))
    return seed.install(mcp, last=False)


def install_pending_seed(mcp: Any) -> bool:
    """Serve the seed after the tool surface registers, when content deferred it."""
    seed = _SEEDS.get(mcp)
    if seed is None or seed.state is SeedState.SERVED:
        return False
    return seed.install(mcp, last=False)


def finish_seed(mcp: Any) -> str | None:
    """Build the seed once more when everything is registered (R999.11).

    Call it at the end of a server's start. A build that fails leaves the
    server serving its tools and no seed; the reason is logged as an error,
    added to the instructions the handshake sends and returned. Every call
    compares the descriptors, so a tool replaced under its name counts; the
    seed is emitted again only when they changed.
    """
    renamed = write_exact_names(mcp)
    seed = _SEEDS.get(mcp)
    if seed is not None:
        seed.install(mcp, last=True, again=renamed)
    return seed_failure(mcp)


def seed_failure(mcp: Any) -> str | None:
    """Why this server serves no seed, for clients; ``None`` when nothing failed."""
    seed = _SEEDS.get(mcp)
    return seed.failure.client if seed is not None and seed.failure else None


async def refresh_seed_resource(mcp: Any) -> bool:
    """Re-serve the seed; send one ``list_changed`` when its digest changed.

    A build that fails withdraws the seed, which is a change as well;
    ``seed_failure`` then names the reason, as after ``finish_seed``.

    Raises:
        LookupError: the server serves no seed resource.
    """
    from scion_sdk.mcp.change_events import announce_resources_changed

    seed = _SEEDS.get(mcp)
    if seed is None:
        raise LookupError("this server serves no seed resource")
    before = seed.digest
    seed.install(mcp, last=True, again=True)
    if seed.digest == before:
        return False
    await announce_resources_changed(mcp)
    return True
