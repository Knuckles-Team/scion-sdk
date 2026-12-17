"""The fleet-standard files every generated connector carries (SCION-CONNECTOR-BUILDER-R017).

The generated connector starts at the standard the existing fleet converges on:
one CI caller that is a byte copy of the pipelines template, the pytest
configuration and test extra CI needs to spawn pytest, and the licence text.
The files are read from `templates/` so a refresh of the pipelines template is a
file copy and never a code change.
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["TEST_EXTRA"]

_TEMPLATES = Path(__file__).resolve().parent / "templates"

#: The test extra: without it CI's `uv sync --all-extras` leaves pytest absent.
TEST_EXTRA = '["pytest>=9.1.1", "pytest-asyncio>=1.4.0", "pytest-timeout>=2.4.0"]'

PYTEST_INI = """[pytest]
timeout = 60
testpaths = tests
markers =
    spec(row_id): binds a test to a spec row
"""

#: The generated `.gitignore`: the computed spec status, plus the artifacts the
#: repository's own install, test and lint runs leave in the tree. Without the
#: second block an in-tree `pip install -e .` and a `pytest` run put files under
#: `git add`, and the repository's own `end-of-file-fixer` hook then reads them.
GITIGNORE = """# Spec status is computed at read time, never committed.
specs/*/status.json

# Python artifacts the repository's own install, test and lint runs leave behind.
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
.ruff_cache/
*.egg-info/
build/
dist/
"""


def connector_workflow() -> str:
    """The one connector workflow: the pipelines `templates/workflows/connector.yml`, byte for byte."""
    return (_TEMPLATES / "connector.yml").read_text(encoding="utf-8")


def license_text() -> str:
    """The MIT licence text the fleet ships."""
    return (_TEMPLATES / "LICENSE").read_text(encoding="utf-8")


def refusal_fields() -> dict[str, str]:
    """The text the generated id guard and its tests are formatted with (SCION-CONNECTOR-BUILDER-R017.5, R017.6).

    The typed refusal is the one refusal path of a generated tree: the guard
    imports `RefusalError` from `scion_sdk.exceptions` and raises it with the
    code the contract declares. No untyped fallback exists (hard cutover).
    """
    return {
        "refusal_import": "\n\nfrom scion_sdk.exceptions import RefusalError",
        "refusal_raise": 'raise RefusalError("NOT_FOUND", f"the {name} is empty, so no record has it")',
        "refusal_exception": "RefusalError",
        "refusal_assert": 'assert error.value.reason == "NOT_FOUND"',
    }


#: The standard section of AGENTS.md that every connector carries, between its markers
#: (the pipelines `agent-contract` check reads the labels and the organization link).
AGENT_CONTRACT = """<!-- agent-contract:start -->
## Agent contract

Tool-neutral rules for any AI agent or human working in this repository. This block is maintained by the fleet standard; edit outside the markers.

- **Owner boundary:** this repository owns one external system's calls, mappings and MCP tools (spec prefix `{spec_id}-`); it depends on the connector SDK only. Feature routing across repositories: [ecosystem boundaries](https://github.com/Knuckles-Team/pipelines/blob/main/reference/ecosystem-boundaries.md).
- **Setup:** run `scripts/bootstrap.sh`, which runs `uv sync --locked --all-extras` and installs the git hooks.
- **Gates:** `uvx pre-commit run --all-files` must pass before you push. Do not bypass hooks to get green.
- **Commits:** one logical change per commit with a `Spec: <ID>` trailer (or `Spec: none (<reason>)`), plus a `Co-Authored-By:` trailer naming the assisting agent. Stage explicit paths only; never `git add -A` or `git add .`. Use your own configured Git identity, never a tool or bot name.
- **Org rules:** [organization AGENTS.md](https://github.com/Knuckles-Team/.github/blob/main/AGENTS.md).
<!-- agent-contract:end -->
"""

#: One command from a clean checkout to a working environment; it fetches nothing it executes.
BOOTSTRAP = """#!/usr/bin/env bash
# One command from a clean checkout to a working environment: the locked
# dependencies with every extra, then the git hooks.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required: https://docs.astral.sh/uv/getting-started/installation/" >&2
  exit 1
fi
uv sync --locked --all-extras
uvx pre-commit install --hook-type pre-commit --hook-type pre-push
"""


#: The typed declaration of what the connector provides to the core. A generated connector
#: claims no capability until its author names one; the statement is explicit, never empty.
DECLARATION_MODULE = """\"\"\"What {Display} provides to the core, declared in typed code ({spec_id}-R010).

Claim a capability only when a tool of this connector does what the core asks for;
a sensitive capability needs the operator's explicit choice. Until then the
connector says plainly that it provides nothing.
\"\"\"

from scion_sdk.manifest.connector_declaration import ConnectorDeclaration

DECLARATION = ConnectorDeclaration.provides_nothing(title="{Display}")
"""

#: The generated test: the served connector passes the SDK's declaration certification.
DECLARATION_TEST = """\"\"\"The declaration the connector serves passes certification ({spec_id}-R010).\"\"\"

import asyncio

import pytest
from scion_sdk.certify.certification import certify_connector
from scion_sdk.connector._serve import build_server
from scion_sdk.ports.session import TransportEndpoint
from scion_sdk.transports.mcp import McpTransport

PACKAGE = "{pkg}"
COMMAND = ["--transport", "stdio"]


# spec: {spec_id}-R010
@pytest.mark.spec("{spec_id}-R010")
def test_the_served_declaration_has_no_defect():
    _, server = build_server(PACKAGE, command_args=COMMAND)
    report = asyncio.run(
        certify_connector(
            McpTransport(), TransportEndpoint(in_process=server), timeout_seconds=30
        )
    )
    assert report.declaration_defects == ()
"""
