"""The README and the declaration of a generated connector (SCION-CONNECTOR-BUILDER-R017.4, R022, R047).

The README follows the approved front page: title, the three pointers, badges, one sentence,
What you can ask, Use it through Arbora, Example, Tools by purpose, Settings, Development and
License. The profile that fills it is typed code in `<package>/connector_declaration.py`, derived
here from the tools the tree serves, so the README names exactly what the tree serves.
"""

from __future__ import annotations

from dataclasses import replace

from .api_surface import SurfaceError
from .readme_profile import declaration_module, default_profile, profile_settings
from .readme_render import ToolRecord, render_readme
from .readme_tools import static_api_tools

__all__ = ["CANOPY_PAGE", "ORG_PAGE", "check_front_door", "front_page"]

ORG_PAGE = "https://knuckles-team.github.io/"
CANOPY_PAGE = "https://knuckles-team.github.io/architecture/"


def check_front_door(text: str, fleet: str) -> None:
    """Refuse a README whose first block after the title lacks the three pointers.

    `README_HEADER_MISSING` when no block follows the title, and
    `README_HEADER_INCOMPLETE` naming every pointer the block lacks.
    """
    lines = text.splitlines()
    if not lines or not lines[0].startswith("# "):
        raise SurfaceError("README_HEADER_MISSING", "the README has no title line")
    rest = "\n".join(lines[1:]).lstrip("\n")
    block = rest.split("\n\n", 1)[0] if rest else ""
    if not block.strip():
        raise SurfaceError("README_HEADER_MISSING", "no header block follows the title")
    wanted = {
        "pages": f"](https://knuckles-team.github.io/{fleet}/)",
        "canopy": f"]({CANOPY_PAGE}#repo={fleet})",
        "organization": f"]({ORG_PAGE})",
    }
    absent = [name for name, link in wanted.items() if link not in block]
    if absent == list(wanted):
        raise SurfaceError("README_HEADER_MISSING", "the first block names no pointer")
    if absent:
        raise SurfaceError(
            "README_HEADER_INCOMPLETE",
            f"the header lacks the {', '.join(absent)} pointer",
        )


#: The setting rows every variant of an API connector carries: (suffix, kind, meaning).
API_SETTINGS = (
    ("BASE_URL", "Endpoint", "The {Display} API base URL."),
    (
        "TOKEN",
        "Credential (server-side only)",
        "The bearer token the SDK sends; replace the scheme in `{pkg}/auth.py` to match the provider.",
    ),
)
WRAP_SETTINGS = (
    (
        "UPSTREAM_URL",
        "Endpoint",
        "The provider MCP server the connector wraps; unset declares no upstream.",
    ),
    (
        "TOKEN",
        "Credential (server-side only)",
        "The credential the SDK resolves per upstream call.",
    ),
    (
        "ALLOWED_SCOPES",
        "Policy",
        "Comma-separated scopes a call may name; a call outside the list is refused.",
    ),
    (
        "UPSTREAM_FINGERPRINT",
        "Policy",
        "The expected tool-list fingerprint; a different one refuses the upstream.",
    ),
    (
        "TLS_PROFILE",
        "Policy",
        "A TLS profile from the SDK catalog; unset uses the system trust store.",
    ),
)
PROXY_SETTINGS = (
    (
        "UPSTREAM_PROXY",
        "Switch",
        "Serve the provider's own MCP server beside the API tools; off by default.",
    ),
    (
        "UPSTREAM_URL",
        "Endpoint",
        "The provider MCP server to serve while the switch is on.",
    ),
    (
        "UPSTREAM_FINGERPRINT",
        "Policy",
        "The expected tool-list fingerprint; a different one refuses the upstream.",
    ),
    (
        "TLS_PROFILE",
        "Policy",
        "A TLS profile from the SDK catalog; unset uses the system trust store.",
    ),
)
#: The governance tools of a wrapped-upstream connector and the effect each declares.
WRAP_TOOLS = (
    (
        "connector_refusal_codes",
        "List the typed refusal codes the governance returns.",
        "read",
    ),
    ("registry_list_namespaces", "List the mounted upstream namespaces.", "read"),
    ("registry_status", "Read the state of one upstream namespace.", "read"),
    (
        "registry_activate",
        "Activate one upstream namespace; asks for approval.",
        "write",
    ),
    (
        "registry_deactivate",
        "Deactivate one upstream namespace; asks for approval.",
        "write",
    ),
)


def _rows(
    n: dict[str, str], settings: tuple[tuple[str, str, str], ...]
) -> list[tuple[str, str, str]]:
    return [
        (
            f"{n['upper']}_{suffix}",
            kind,
            meaning.format(Display=n["Display"], pkg=n["pkg"]),
        )
        for suffix, kind, meaning in settings
    ]


def front_page(
    n: dict[str, str], out: dict[str, str], *, wrap: bool, proxy: bool
) -> tuple[str, str]:
    """The README text and the `connector_declaration.py` text for the generated tree `out`."""
    fleet, pkg, prefix = n["fleet"], n["pkg"], n["short_snake"]
    if wrap:
        tools = [ToolRecord(name, text, effect) for name, text, effect in WRAP_TOOLS]
        tools.append(
            ToolRecord(
                f"{prefix}_<tool>",
                "Every tool of the provider MCP server, behind the governance middleware",
                "write",
            )
        )
        settings: tuple[tuple[str, str, str], ...] = WRAP_SETTINGS
        summary = (
            f"Use the {n['Display']} MCP server behind one governance layer: typed refusals, "
            "write approval, a scope allow list and an audit record on every call."
        )
    else:
        tools = [
            replace(tool, summary=tool.summary.split(": ", 1)[-1].rstrip("."))
            for tool in static_api_tools(
                out[f"{pkg}/api/api_client_operations.py"], prefix
            )
        ]
        settings = API_SETTINGS + (PROXY_SETTINGS if proxy else ())
        summary = f"MCP connector for {n['Display']}."
    profile = default_profile(
        title=n["Display"],
        summary=summary,
        short=prefix,
        tools=tools,
        settings=profile_settings(_rows(n, settings)),
    )
    if wrap:
        profile = _wrap_purposes(profile, prefix)
    readme = render_readme(
        title=n["Display"], dist=fleet, profile=profile, tools=tools, regenerate=False
    )
    check_front_door(readme, fleet)
    return readme, declaration_module(n["spec_id"], n["Display"], profile)


def _wrap_purposes(profile, prefix: str):  # type: ignore[no-untyped-def]
    """Two purposes for a wrapped upstream: its own tools, and the governance around them."""
    from scion_sdk.manifest.connector_profile import ProfileExample, ProfilePurpose

    return profile.model_copy(
        update={
            "purposes": (
                ProfilePurpose(
                    purpose="Provider tools",
                    can_do="Call any tool of the wrapped provider; each call is governed and audited.",
                    tools=(f"{prefix}_<tool>",),
                ),
                ProfilePurpose(
                    purpose="Governance",
                    can_do="Read the refusal codes and the mounted namespaces, and activate or deactivate one.",
                    tools=("connector_*", "registry_*"),
                ),
            ),
            "example": ProfileExample(
                tool="registry_list_namespaces",
                arguments={},
                text="List the upstream namespaces the connector mounts. Reads only; nothing changes.",
            ),
        }
    )
