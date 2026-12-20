"""The README of a repository, rendered from its own declaration and served tools (SCION-CONNECTOR-BUILDER-R047).

`rendered_readme` builds the connector's server in process (no upstream call, no secret),
reads the tools and the effect each declares, and renders the README the profile states.
`check_readme` refuses a committed README that differs from it.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from .api_surface import SurfaceError
from .readme_render import render_readme
from .readme_tools import live_tools

__all__ = ["check_readme", "rendered_readme"]

BRIEF = Path("connector/brief.yml")


def rendered_readme(root: Path, package: str) -> str:
    """The README the declared profile and the served tools produce for the repository `root`."""
    from scion_sdk.ingest.live_declaration import load_connector_declaration

    try:
        declaration = load_connector_declaration(root / package)
        tools = live_tools(package)
    except ImportError as error:
        raise SurfaceError(
            "README_RENDER_UNAVAILABLE",
            f"the connector cannot be imported ({error}); install its dependencies "
            "(`uv sync --all-extras`) and run this from that environment",
        ) from None
    if declaration is None or declaration.profile is None:
        raise SurfaceError(
            "README_PROFILE_MISSING",
            f"{package}/connector_declaration.py declares no profile to render the README from",
        )
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    licence = project.get("license", "MIT")
    if isinstance(licence, dict):
        licence = licence.get("text", "MIT")
    return render_readme(
        title=declaration.title,
        dist=str(project["name"]),
        profile=declaration.profile,
        tools=tools,
        license_name=str(licence).split(" ")[0] or "MIT",
        regenerate=(root / BRIEF).is_file(),
    )


def check_readme(root: Path, package: str) -> None:
    """Refuse `README_DRIFT` when the committed README is not the rendered one."""
    committed = (root / "README.md").read_text(encoding="utf-8")
    if committed != rendered_readme(root, package):
        raise SurfaceError(
            "README_DRIFT",
            "README.md differs from the one the declared profile and the served tools "
            "render; run `scion-connector readme --write` and review the change",
        )
