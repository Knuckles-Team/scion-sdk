"""The front page of a connector, declared in typed code (SCION-CONNECTOR-BUILDER-R047).

One source feeds both the README and the connector's page: the sentence that says
what the connector is for, three questions a person can ask, one working example,
the purposes its tools serve, and the settings it reads. ``ConnectorDeclaration``
carries it as ``profile``; the SDK serves it in ``connector://resources`` and the
builder renders the README from it and from the tools the connector really serves.
"""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Collection, Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = [
    "ConnectorProfile",
    "ProfileExample",
    "ProfilePurpose",
    "ProfileSetting",
    "profile_problems",
]

_SETTING = r"^[A-Z][A-Z0-9]*(_[A-Z0-9]+)*$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ProfileExample(_Strict):
    """One call that works on a fresh install: a served tool, its arguments, what it shows."""

    tool: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)
    text: str = Field(min_length=1, max_length=300)


class ProfilePurpose(_Strict):
    """One purpose the tools serve: what a person can do, and which tools do it.

    ``tools`` holds served tool names or ``fnmatch`` patterns; every served tool
    belongs to exactly one purpose.
    """

    purpose: str = Field(min_length=1, max_length=80)
    can_do: str = Field(min_length=1, max_length=300)
    tools: tuple[str, ...] = Field(min_length=1)


class ProfileSetting(_Strict):
    """One environment setting the connector reads."""

    name: str = Field(pattern=_SETTING, max_length=64)
    required: bool
    meaning: str = Field(min_length=1, max_length=400)
    example: str = Field(default="", max_length=120)

    @model_validator(mode="after")
    def _shown(self) -> ProfileSetting:
        if self.required and not self.example:
            raise ValueError(
                f"required setting {self.name} needs an example value for the start command"
            )
        return self


class ConnectorProfile(_Strict):
    """What a person reads first about the connector."""

    sentence: str = Field(min_length=1, max_length=240)
    #: The systems of others that the connector calls, by the name a person knows.
    systems: tuple[str, ...] = ()
    asks: tuple[str, ...] = Field(min_length=3, max_length=3)
    example: ProfileExample
    purposes: tuple[ProfilePurpose, ...] = Field(min_length=1)
    settings: tuple[ProfileSetting, ...] = ()

    @model_validator(mode="after")
    def _unique(self) -> ConnectorProfile:
        names = [setting.name for setting in self.settings]
        if len(set(names)) != len(names):
            raise ValueError("a setting is declared once")
        purposes = [purpose.purpose for purpose in self.purposes]
        if len(set(purposes)) != len(purposes):
            raise ValueError("a purpose is declared once")
        return self


def _matches(patterns: Collection[str], tool: str) -> bool:
    return any(fnmatch.fnmatchcase(tool, pattern) for pattern in patterns)


def profile_problems(
    profile: ConnectorProfile, served: Mapping[str, Collection[str]]
) -> tuple[str, ...]:
    """What the profile says that the served tools contradict.

    ``served`` maps each served tool to the names of its required arguments.
    """
    found: list[str] = []
    example = profile.example
    if example.tool not in served:
        found.append(f"the example tool {example.tool!r} is not served")
    else:
        lacking = sorted(set(served[example.tool]) - set(example.arguments))
        if lacking:
            found.append(
                f"the example call to {example.tool!r} lacks the required arguments {lacking}"
            )
    for purpose in profile.purposes:
        if not any(_matches(purpose.tools, tool) for tool in served):
            found.append(f"the purpose {purpose.purpose!r} matches no served tool")
    for tool in sorted(served):
        owners = [p.purpose for p in profile.purposes if _matches(p.tools, tool)]
        if not owners:
            found.append(f"the tool {tool!r} belongs to no purpose")
        elif len(owners) > 1:
            found.append(f"the tool {tool!r} belongs to {len(owners)} purposes")
    for ask in profile.asks:
        if not re.search(r"\w", ask):
            found.append("a question is empty")
    return tuple(found)
