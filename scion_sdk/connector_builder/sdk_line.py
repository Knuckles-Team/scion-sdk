"""State the line of the SDK that a connector runs on, in one place and everywhere.

The range in ``pyproject.toml`` decides. The test that reads it, the spec row it is
bound to and a ``requirements.txt`` repeat it, and are changed with it
(SCION-CONNECTOR-BUILDER-R062.7).
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from .toml_entries import with_strings

__all__ = ["SdkLine", "require_sdk", "restate_line", "stated_line"]

#: The SDK as a requirement with a range; a reference to a file or a branch stays.
_REQUIREMENT = re.compile(
    r"(scion-sdk(?:\[[\w,\s-]*\])?)\s*([<>=~!][^;@]*?)(\s*;.*)?", re.IGNORECASE
)
_FLOOR = re.compile(r">=\s*(\d+)\.(\d+)((?:\.\d+)?)")
#: One test under two names; the name of a release in it goes out of date.
_TEST_NAME = re.compile(r"\btest_the_scion_sdk_\d+_\d+_line_is_served\b")
_TEST_FILE = re.compile(r"\btest_scion_\d+_\d+\.py\b")
#: How a row says what its test reads, whatever line it named when it was written.
_READS = re.compile(
    r"(\bleaves the |\bbelow the |\bholds the |\bfor the |scion-sdk of )\d+\.\d+(?:\.\d+)?"
    r"(?= line or the lock| floor\b| scion-sdk line\b| or newer\b)"
)


@dataclass(frozen=True)
class SdkLine:
    """A minor line of the SDK and its first accepted release."""

    major: int
    minor: int
    floor: str

    @property
    def name(self) -> str:
        return f"{self.major}.{self.minor}"

    @property
    def end(self) -> str:
        return f"{self.major}.{self.minor + 1}"


def _new(version: str) -> SdkLine:
    major, minor = (int(part) for part in version.split(".")[:2])
    return SdkLine(major, minor, f"{major}.{minor}.0")


def _change(entry: str, version: str) -> str:
    found = _REQUIREMENT.fullmatch(entry)
    if found is None:
        return entry
    new = _new(version)
    return f"{found[1]}>={new.floor},<{new.end}{found[3] or ''}"


def require_sdk(text: str, version: str, *, plain: bool = False) -> str:
    """``text`` whose requirement of the SDK admits the minor line of ``version``.

    An older range would install an SDK without the rules this command moves to.
    ``plain`` is the form of a ``requirements.txt``, one requirement on a line.
    """
    if plain:
        return "".join(
            _change(line.rstrip("\n"), version) + "\n" * line.endswith("\n")
            for line in text.splitlines(keepends=True)
        )
    return with_strings(text, lambda entry: _change(entry, version))


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        for each in value:
            yield from _strings(each)
    elif isinstance(value, str):
        yield value


def stated_line(pyproject: str) -> SdkLine | None:
    """The line that the first requirement of the SDK names."""
    for entry in _strings(tomllib.loads(pyproject)):
        found = _REQUIREMENT.fullmatch(entry)
        floor = _FLOOR.search(found[2]) if found else None
        if floor:
            major, minor, patch = int(floor[1]), int(floor[2]), floor[3]
            return SdkLine(major, minor, f"{major}.{minor}{patch}")
    return None


def restate_line(text: str, old: SdkLine, version: str) -> str:
    """The test or the spec text with the new line where it stated the old one.

    Only a text or a spec line that says "scion-sdk X.Y line" or names the whole old
    range is touched; what an earlier release did stays as it was.
    """
    new = _new(version)
    said = (f"scion-sdk {old.name} line", f">={old.floor},<{old.end}")
    text = _READS.sub(rf"\g<1>{new.name}", text)
    if not any(each in text for each in said):
        return text
    # A test is one statement as a whole; in a spec each line is one row.
    parts = text.splitlines(keepends=True) if text.startswith("#") else [text]
    names = {
        f"at the {old.floor} floor": f"at the {new.floor} floor",
        f"({old.major}, {old.minor})": f"({new.major}, {new.minor})",
        f">={old.floor}": f">={new.floor}",
        f"<{old.end}": f"<{new.end}",
        f"{old.name}.x": f"{new.name}.x",
        f'"{old.name}."': f'"{new.name}."',
        f"{old.name} line": f"{new.name} line",
        f"ships with {old.name}": f"ships with {new.name}",
        f"a {old.name} or newer": f"a {new.name} or newer",
    }
    out = []
    for part in parts:
        if any(each in part for each in said):
            for before, after in names.items():
                part = re.sub(rf"{re.escape(before)}(?!\d)", after, part)
        part = _TEST_NAME.sub("test_the_scion_sdk_line_is_served", part)
        out.append(_TEST_FILE.sub("test_scion_sdk_line.py", part))
    return "".join(out)
