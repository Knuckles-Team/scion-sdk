"""``python -m scion_sdk.refusals.conformance <specs dir>...`` (SCION-CONNECTOR-CONTROL-R025.10).

Reads every spec row whose ID starts with a prefix in the registry's ``rows`` list
and checks its ``Refuses:`` codes against the registry. The repository a row
belongs to is named by its ID prefix (``IDE-`` is arbora-ide), so a checkout's
directory name never matters. One line per defect; exit status 1 when any.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from scion_sdk.refusals import CLASSES, load_registry

__all__ = ["REPOSITORY_BY_ID_PREFIX", "check", "main"]

#: The ecosystem-boundaries spec prefixes, mapped to the repository that owns them.
REPOSITORY_BY_ID_PREFIX: Mapping[str, str] = {
    "ARBORA-": "arbora",
    "AXIL-": "axil",
    "CITY-": "arbora-city",
    "IDE-": "arbora-ide",
    "MEDULLA-": "medulla",
    "MERISTEM-": "meristem",
    "OVERSTORY-": "overstory",
    "PIPE-": "pipelines",
    "RM-": "repository-manager",
    "SCION-": "scion-sdk",
    "TUIG-": "tuig",
    "UNDERSTORY-": "understory",
    "US-": "universal-skills",
}

_ROW = re.compile(r"^\|\s*`([A-Z][A-Z0-9-]*-R\d[\w.]*|[A-Z][A-Z0-9-]+)`\s*\|(.*)$")
_REFUSES = re.compile(r"\bRefuses:\s*(.*?)(?:\.\s|\.?\s*\|\s*|\.?$)")
_CODE = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")
_CODE_SHAPE = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*$")


def _repository(row_id: str) -> str | None:
    for prefix in sorted(REPOSITORY_BY_ID_PREFIX, key=len, reverse=True):
        if row_id.startswith(prefix):
            return REPOSITORY_BY_ID_PREFIX[prefix]
    return None


def _registry_defects(registry: Mapping[str, Any]) -> list[str]:
    defects: list[str] = []
    seen = Counter(entry.get("code") for entry in registry["codes"])
    for entry in registry["codes"]:
        code = entry.get("code")
        if not isinstance(code, str) or not _CODE_SHAPE.match(code):
            defects.append(
                f"registry: code {code!r} is not upper-case words joined by underscores"
            )
        if seen[code] > 1:
            defects.append(f"registry: {code} has {seen[code]} entries")
            seen[code] = 0  # report once
        if not entry.get("owner"):
            defects.append(f"registry: {code} has no owner")
        if not entry.get("emitters"):
            defects.append(f"registry: {code} has no emitter")
        if entry.get("class") not in CLASSES:
            defects.append(
                f"registry: {code} has class {entry.get('class')!r} outside the set"
            )
        if len(str(entry.get("meaning", "")).split()) > 20:
            defects.append(f"registry: {code} has a meaning of more than 20 words")
    return defects


def _rows(
    specs_dirs: Iterable[Path], prefixes: Sequence[str]
) -> Iterable[tuple[Path, int, str, str]]:
    for directory in specs_dirs:
        for path in sorted(directory.rglob("*.md")):
            for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
                match = _ROW.match(line)
                if match and match.group(1).startswith(tuple(prefixes)):
                    yield path, number, match.group(1), match.group(2)


def check(specs_dirs: Iterable[Path]) -> list[str]:
    """Every defect found, one line each; empty when the specs and registry agree."""
    registry = load_registry()
    defects = _registry_defects(registry)
    entries = {entry["code"]: entry for entry in registry["codes"]}
    for path, number, row_id, text in _rows(specs_dirs, registry["rows"]):
        match = _REFUSES.search(text)
        if match is None:
            continue
        repository = _repository(row_id)
        for code in dict.fromkeys(_CODE.findall(match.group(1))):
            if code.startswith("ERR_"):
                continue
            where = f"{path}:{number}: {row_id}"
            entry = entries.get(code)
            if entry is None:
                defects.append(f"{where}: Refuses {code}, which the registry lacks")
            elif repository not in entry.get("emitters", []):
                defects.append(
                    f"{where}: Refuses {code}, but {repository} is not among its emitters"
                )
    return defects


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments:
        print(
            "usage: python -m scion_sdk.refusals.conformance <specs dir>...",
            file=sys.stderr,
        )
        return 2
    missing = [a for a in arguments if not Path(a).is_dir()]
    if missing:
        for argument in missing:
            print(f"{argument}: not a directory", file=sys.stderr)
        return 2
    defects = check(Path(a) for a in arguments)
    for defect in defects:
        print(defect)
    return 1 if defects else 0


if __name__ == "__main__":
    raise SystemExit(main())
