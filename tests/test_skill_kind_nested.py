"""A SKILL.md nested under a skill's folder is that skill's file, never a skill of its own."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from scion_sdk.artifacts.skills import SkillArtifactKind
from scion_sdk.contracts import ServerIdentity

_SKILL = "---\nname: website-cloner\ndescription: Clone a website.\n---\nBody\n"
_TEMPLATE = "---\nname: {{ name }}\n---\nA scaffold template, not a skill.\n"


class _Session:
    def __init__(self) -> None:
        self.bodies = {
            "skill://website-cloner/SKILL.md": _SKILL,
            "skill://website-cloner/assets/scaffold/.github/skills/clone-website/SKILL.md": _TEMPLATE,
            "skill://website-cloner/notes.md": "notes",
        }
        self.read: list[str] = []

    async def list_resources(self) -> list[Any]:
        return [SimpleNamespace(uri=uri) for uri in self.bodies]

    async def read_resource(self, uri: str) -> str:
        self.read.append(uri)
        return self.bodies[uri]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R075.5")
async def test_a_skill_md_nested_under_a_skills_assets_is_not_a_skill() -> None:
    session = _Session()
    kind = SkillArtifactKind()
    entries = await kind.list_entries(
        session,  # type: ignore[arg-type]
        ServerIdentity(name="universal-skills", version="1"),
    )
    assert [entry.uri for entry in entries] == ["skill://website-cloner/SKILL.md"]
    assert all("assets" not in uri for uri in session.read)
    for entry in entries:
        kind.validate(entry)
