"""Render the README of a connector from its profile and the tools it serves (SCION-CONNECTOR-BUILDER-R047).

The profile is typed code in the connector's declaration; the tools and their
effects come from the connector itself (live) or, while the tree is being
generated, from the source text of its client (static). Both feed this one
function, so a committed README is reproducible byte for byte.
"""

from __future__ import annotations

import fnmatch
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from scion_sdk.manifest.connector_profile import ConnectorProfile, profile_problems

from .api_surface import SurfaceError

__all__ = ["HARNESSES", "ToolRecord", "render_readme"]

#: The harnesses `arbora plugin install` accepts.
HARNESSES = ("claude-code", "opencode", "codex", "grok")
_EFFECTS = frozenset({"read", "write", "destructive"})
_SETTINGS_NOTE = (
    "Transport, port, TLS profile and telemetry settings that every connector shares come from "
    "the SDK (`SCION_*` and `MCP_*`; see the scion-sdk documentation). Secrets are never written to logs."
)


@dataclass(frozen=True)
class ToolRecord:
    """One served tool: its name, what it does, its declared effect and its required arguments."""

    name: str
    summary: str
    effect: str | None
    required: tuple[str, ...] = ()
    sample: tuple[tuple[str, Any], ...] = ()


def _check(profile: ConnectorProfile, tools: Sequence[ToolRecord]) -> None:
    undeclared = [t.name for t in tools if t.effect not in _EFFECTS]
    if undeclared:
        raise SurfaceError(
            "README_EFFECT_UNDECLARED",
            "these served tools declare no effect (read, write or destructive): "
            + ", ".join(sorted(undeclared)),
        )
    problems = profile_problems(profile, {t.name: t.required for t in tools})
    if problems:
        raise SurfaceError("README_PROFILE_CONTRADICTS_TOOLS", "; ".join(problems))


def _purpose_rows(profile: ConnectorProfile, tools: Sequence[ToolRecord]) -> list[str]:
    rows = []
    for purpose in profile.purposes:
        owned = [
            t
            for t in tools
            if any(fnmatch.fnmatchcase(t.name, p) for p in purpose.tools)
        ]
        changing = [f"`{t.name}`" for t in owned if t.effect != "read"]
        rows.append(
            f"| {purpose.purpose} | {purpose.can_do} | {', '.join(changing) or 'none'} |"
        )
    return rows


def _systems(profile: ConnectorProfile) -> list[str]:
    """Which systems the connector calls, and that they are not part of it."""
    if not profile.systems:
        return []
    *before, last = profile.systems
    names = f"{', '.join(before)} and {last}" if before else last
    operators = "their operators" if before else "its operator"
    return [
        f"It calls {names}. This connector is an independent project and is not "
        f"affiliated with {operators}.",
        "",
    ]


def _start_command(profile: ConnectorProfile, dist: str) -> str:
    required = [f"{s.name}={s.example}" for s in profile.settings if s.required]
    return " ".join([*required, dist, "--transport", "stdio"])


def render_readme(
    *,
    title: str,
    dist: str,
    profile: ConnectorProfile,
    tools: Sequence[ToolRecord],
    license_name: str = "MIT",
    regenerate: bool = False,
    published: bool = False,
) -> str:
    """The README text; refuses a served tool with no declared effect or a profile the tools contradict."""
    tools = sorted(tools, key=lambda tool: tool.name)
    _check(profile, tools)
    example = profile.example
    changing = sum(1 for t in tools if t.effect != "read")
    arguments = json.dumps(example.arguments)
    lines = [
        f"# {title}",
        "",
        f"[Pages](https://knuckles-team.github.io/{dist}/) | "
        f"[Canopy](https://knuckles-team.github.io/architecture/#repo={dist}) | "
        "[Organization](https://knuckles-team.github.io/)",
        "",
        f"[![PyPI](https://img.shields.io/pypi/v/{dist})](https://pypi.org/project/{dist}/) "
        f"[![License](https://img.shields.io/pypi/l/{dist})](LICENSE) "
        f"[![CI](https://github.com/Knuckles-Team/{dist}/actions/workflows/connector.yml/badge.svg)]"
        f"(https://github.com/Knuckles-Team/{dist}/actions/workflows/connector.yml)",
        "",
        profile.sentence,
        "",
        *_systems(profile),
        "## What you can ask",
        "",
        *[f"- {ask}" for ask in profile.asks],
        "",
        "## Use it through Arbora",
        "",
        "```bash",
        "arbora plugin install --harness <harness>",
        "```",
        "",
        f"`<harness>` is one of {', '.join(f'`{h}`' for h in HARNESSES)}. "
        f'Then ask your harness to find the tools: `find(intent="{title} tools")`. '
        f"Arbora serves this connector as the fleet server `{dist}`.",
        "",
        f"If `find` does not list the tools, the connector is not enabled in your Arbora yet. "
        f"Ask the operator of your Arbora to enable `{dist}`, or start it yourself as below.",
        "",
        "Without Arbora, install the package and start the server yourself:",
        "",
        "```bash",
        # A name nobody published yet can be taken by anybody: install the source.
        f"pip install {dist}"
        if published
        else f'pip install "git+https://github.com/Knuckles-Team/{dist}"',
        _start_command(profile, dist),
        "```",
        "",
        "## Example",
        "",
        example.text,
        "",
        "```python",
        "act(",
        '    op="fleet.call",',
        "    params={",
        f'        "server": "{dist}",',
        f'        "tool": "{example.tool}",',
        f'        "arguments": {arguments},',
        "    },",
        ")",
        "```",
        "",
        "## Tools by purpose",
        "",
        f"{len(tools)} tools; {len(tools) - changing} only read and change nothing. "
        "The last column names every tool that changes or removes data.",
        "",
        "| Purpose | What you can do | Tools that change or remove data |",
        "|---|---|---|",
        *_purpose_rows(profile, tools),
        "",
        "## Settings",
        "",
        "| Setting | Required | What it does |",
        "|---|---|---|",
        *[
            f"| `{s.name}` | {'yes' if s.required else 'no'} | {s.meaning} |"
            for s in profile.settings
        ],
        "",
        _SETTINGS_NOTE,
        "",
        "## Development",
        "",
        "```bash",
        "scripts/bootstrap.sh",
        "uv run pytest",
        "```",
        "",
        "Architecture and the full environment-variable reference are in [`docs/`](docs/).",
    ]
    if regenerate:
        lines += [
            "",
            "Regenerate this tree from its committed brief with `scion-connector regenerate .`.",
        ]
    lines += ["", "## License", "", f"{license_name}. See [LICENSE](LICENSE).", ""]
    return "\n".join(lines)
