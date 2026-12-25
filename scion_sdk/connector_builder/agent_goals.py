"""The goals of the first agents of a connector, from its records (SCION-CONNECTOR-CONTROL-R961.13).

A goal says what a person gets and on which records. The builder knows the record classes,
so it names them. A person replaces the sentence when the agent has a job of its own.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

__all__ = ["agent_goals", "spoken"]

_WORD = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
#: A goal names this many kinds of record; more make no readable sentence.
_NAMED = 4


def _plural(word: str) -> str:
    if word.endswith("y") and word[-2:-1] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("ss", "x", "ch", "sh")):
        return word + "es"
    return word if word.endswith("s") else word + "s"


def spoken(name: str, own: str = "") -> str:
    """``PartsbinStockItem`` as people say it: ``stock items``, without the system's name."""
    words = [
        w if w.isupper() and len(w) > 1 else w.lower() for w in _WORD.findall(name)
    ]
    system = re.sub(r"[^a-z0-9]", "", own.lower())
    for cut in range(1, len(words) + 1):
        if system and "".join(words[:cut]).lower() == system:
            words = words[cut:]
            break
    return " ".join([*words[:-1], _plural(words[-1])]) if words else "records"


def agent_goals(
    display: str, records: Sequence[str], *, own: str, changes: bool
) -> tuple[str, str]:
    """The goal of the operator and of the steward, from the record classes."""
    named = list(dict.fromkeys(spoken(name, own) for name in records))[:_NAMED]
    head, last = named[:-1], named[-1] if named else "records"
    what = f"{', '.join(head)} and {last}" if head else last
    operator = f"Find the {what} in {display} and name the source of each answer"
    if changes:
        operator += "; change one only after the user agrees"
    steward = (
        f"Find {what} in {display} that are missing, doubled or out of date, and "
        "propose the correction of each"
    )
    return f"{operator}.", f"{steward}."
