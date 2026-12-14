"""Link-key normalizers (SCION-SOURCE-INGEST-R926.1).

Both sides of a cross-connector join compute the same key string from their
own fields. A normalizer is a pure function from one raw value to the full key
(``<key kind>:<value>``); it raises ``ValueError`` when the value cannot be a
key. :func:`make_normalizer` builds one from a cleaning step and a pattern, so a
contract entry states its rule in one line and no entry hand-rolls validation.
"""

from __future__ import annotations

import re
from collections.abc import Callable

__all__ = [
    "MAX_KEY_LENGTH",
    "KeyNormalizer",
    "lower_trimmed",
    "make_normalizer",
    "upper_trimmed",
]

#: The longest key a contract may mint; bounds the work and the node id.
MAX_KEY_LENGTH = 512

KeyNormalizer = Callable[[str], str]


def lower_trimmed(raw: str) -> str:
    """The value with surrounding whitespace removed, lower-cased."""
    return raw.strip().lower()


def upper_trimmed(raw: str) -> str:
    """The value with surrounding whitespace removed, upper-cased."""
    return raw.strip().upper()


def make_normalizer(
    key_kind: str, clean: Callable[[str], str], pattern: str
) -> KeyNormalizer:
    """A normalizer minting ``<key_kind>:<clean(raw)>``.

    ``pattern`` must match the whole cleaned value, or the value is not a key.
    The pattern is compiled once, here, so the hot path pays one match per call.
    """
    compiled = re.compile(pattern)

    def normalize(raw: str) -> str:
        value = clean(raw)
        if len(value) > MAX_KEY_LENGTH or compiled.fullmatch(value) is None:
            raise ValueError(f"not a valid {key_kind} key")
        return f"{key_kind}:{value}"

    return normalize
