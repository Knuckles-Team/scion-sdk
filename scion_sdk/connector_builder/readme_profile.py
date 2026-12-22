"""The first profile of a generated connector, and the module that declares it (SCION-CONNECTOR-BUILDER-R047).

The generated profile is derived from what the tree serves, so the README is true on the
day it is generated; the author edits the sentence, the questions, the example and the
purposes in `<package>/connector_declaration.py`, and the README follows.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from scion_sdk.manifest.connector_profile import (
    ConnectorProfile,
    ProfileExample,
    ProfilePurpose,
    ProfileSetting,
)

from .readme_render import ToolRecord

__all__ = ["declaration_module", "default_profile", "profile_settings"]

_VERBS = frozenset(
    {"get", "list", "create", "update", "patch", "post", "put", "delete", "remove"}
    | {"add", "set", "search", "find", "fetch", "read", "show", "info", "check"}
    | {"run", "start", "stop", "send"}
)
#: The column ruff format wraps at.
LINE = 88
_EXAMPLE_VALUES = {"Endpoint": "<base-url>", "Credential": "..."}


def _lower_first(text: str) -> str:
    text = text.strip().rstrip(".")
    return text[:1].lower() + text[1:] if text else text


def profile_settings(rows: Sequence[tuple[str, str, str]]) -> list[ProfileSetting]:
    """Typed settings from the rows (name, kind, meaning) the tree's configuration lists."""
    settings = []
    for name, kind, meaning in rows:
        group = kind.split(" ", 1)[0]
        required = group in _EXAMPLE_VALUES
        settings.append(
            ProfileSetting(
                name=name.strip("`"),
                required=required,
                meaning=" ".join(meaning.split()),
                example=_EXAMPLE_VALUES.get(group, "") if required else "",
            )
        )
    return settings


def _purpose_key(tool: str, prefix_tokens: int) -> str:
    tokens = tool.split("_")[prefix_tokens:]
    return next((t for t in tokens if t not in _VERBS), "general")


def default_profile(
    *,
    title: str,
    summary: str,
    short: str,
    tools: Sequence[ToolRecord],
    settings: Sequence[ProfileSetting],
    systems: Sequence[str] = (),
) -> ConnectorProfile:
    """A profile every served tool belongs to, with one purpose per resource the tools name."""
    prefix_tokens = len(short.split("_"))
    groups: dict[str, list[ToolRecord]] = {}
    for tool in tools:
        groups.setdefault(_purpose_key(tool.name, prefix_tokens), []).append(tool)
    purposes = [
        ProfilePurpose(
            purpose=key.replace("_", " ").capitalize(),
            can_do=("; ".join(_lower_first(t.summary) for t in owned[:3]) + ".")[:300],
            tools=tuple(t.name for t in owned),
        )
        for key, owned in groups.items()
    ]
    reads = [t for t in tools if t.effect == "read"]
    chosen = (reads or list(tools))[0]
    asks = [f"Can you {_lower_first(t.summary)}?" for t in list(tools)[:3]]
    while len(asks) < 3:
        asks.append(f"What can {title} tell me?")
    return ConnectorProfile(
        sentence=summary.strip()[:240],
        systems=tuple(systems),
        asks=tuple(asks),
        example=ProfileExample(
            tool=chosen.name,
            arguments=dict(chosen.sample),
            text=f"{_lower_first(chosen.summary).capitalize()}."
            + (" Reads only; nothing changes." if chosen.effect == "read" else ""),
        ),
        purposes=tuple(purposes),
        settings=tuple(settings),
    )


def _literal(value: Any, indent: str, lead: int = 0) -> str:
    """A ruff-format-stable Python literal: a trailing comma keeps it one element per line.

    A one-element tuple has no magic comma, so it stays inline while it fits the line.
    """
    inner = indent + "    "
    if isinstance(value, dict):
        if not value:
            return "{}"
        body = "".join(
            f"{inner}{json.dumps(k)}: {_literal(v, inner, len(inner) + len(json.dumps(k)) + 3)},\n"
            for k, v in value.items()
        )
        return "{\n" + body + indent + "}"
    if isinstance(value, (list, tuple)):
        if not value:
            return "()"
        if len(value) == 1:
            one = f"({_literal(value[0], indent)},)"
            if lead + len(one) + 1 <= LINE and "\n" not in one:
                return one
        body = "".join(f"{inner}{_literal(v, inner)},\n" for v in value)
        return "(\n" + body + indent + ")"
    return json.dumps(value) if isinstance(value, str) else repr(value)


def _call(name: str, fields: dict[str, Any], indent: str) -> str:
    inner = indent + "    "
    body = "".join(
        f"{inner}{k}={_literal(v, inner, len(inner) + len(k) + 1)},\n"
        for k, v in fields.items()
    )
    return f"{name}(\n{body}{indent})"


def declaration_module(
    spec_id: str, title: str, profile: ConnectorProfile, *, row: str = "R010"
) -> str:
    """`<package>/connector_declaration.py`: provides nothing, and the profile the README renders from."""
    purposes = ",\n".join(
        "        "
        + _call(
            "ProfilePurpose",
            {k: getattr(p, k) for k in ("purpose", "can_do", "tools")},
            "        ",
        )
        for p in profile.purposes
    )
    settings = ",\n".join(
        "        "
        + _call(
            "ProfileSetting",
            {k: getattr(s, k) for k in ("name", "required", "meaning", "example")}
            if s.example
            else {k: getattr(s, k) for k in ("name", "required", "meaning")},
            "        ",
        )
        for s in profile.settings
    )
    example = _call(
        "ProfileExample",
        {
            "tool": profile.example.tool,
            "arguments": profile.example.arguments,
            "text": profile.example.text,
        },
        "    ",
    )
    asks = _literal(list(profile.asks), "    ", len("    asks="))
    systems = _literal(profile.systems, "    ", len("    systems="))
    return (
        f'"""What {title} provides to the core and what its front page says ({spec_id}-{row}).\n\n'
        "Claim a capability only when a tool of this connector does what the core asks for;\n"
        "a sensitive capability needs the operator's explicit choice. Until then the\n"
        "connector says plainly that it provides nothing.\n\n"
        "The profile is the one source of the README and of the connector page: the sentence,\n"
        "three questions, one example that works on a fresh install, the purposes the tools\n"
        "serve (every served tool belongs to exactly one) and the settings it reads.\n"
        "Edit it here; the generated test fails when the README stops matching it.\n"
        '"""\n\n'
        "from scion_sdk.manifest.connector_declaration import ConnectorDeclaration\n"
        "from scion_sdk.manifest.connector_profile import (\n"
        "    ConnectorProfile,\n"
        "    ProfileExample,\n"
        "    ProfilePurpose,\n"
        "    ProfileSetting,\n"
        ")\n\n"
        "PROFILE = ConnectorProfile(\n"
        f"    sentence={json.dumps(profile.sentence)},\n"
        + (f"    systems={systems},\n" if profile.systems else "")
        + f"    asks={asks},\n"
        f"    example={example},\n"
        f"    purposes=(\n{purposes},\n    ),\n"
        f"    settings=(\n{settings},\n    ),\n"
        ")\n\n"
        "DECLARATION = ConnectorDeclaration.provides_nothing(\n"
        f"    title={json.dumps(title)},\n"
        "    profile=PROFILE,\n"
        ")\n"
    )
