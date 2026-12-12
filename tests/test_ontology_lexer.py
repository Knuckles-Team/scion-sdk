"""SCION-CONNECTOR-CONTROL-R022.1: the ontology lexer mask is byte-identical and linear.

The differential tests keep the old character-by-character scanner as the
reference: the new compiled token pass must mask every TTL fixture under
``tests/`` and every edge-case body to exactly the same bytes. The work-bound
test counts tokenizer steps with no clock: ``_mask_turtle`` performs one
masking step per ``_TOKEN_RE.finditer`` item, so counting finditer items
counts the production scan steps.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scion_sdk.artifacts._ontology_lexer import _TOKEN_RE, _mask_turtle

_TESTS = Path(__file__).resolve().parent

_TTL_PATHS = sorted(_TESTS.rglob("*.ttl"), key=lambda path: str(path))
_TTL_IDS = [str(path.relative_to(_TESTS)) for path in _TTL_PATHS]

_MASK = "\x00"


def _blank(text: str, masked: list[str], index: int) -> None:
    """Mask one character, keeping newlines so offsets and lines survive."""
    if text[index] != "\n":
        masked[index] = _MASK


def _mask_comment(text: str, masked: list[str], index: int) -> int:
    index += 1
    while index < len(text) and text[index] != "\n":
        masked[index] = " "
        index += 1
    return index


def _skip_iri(text: str, index: int) -> int:
    """Step past ``<...>``; IRIs (including ``#`` fragments) stay visible."""
    index += 1
    while index < len(text):
        if text[index] == ">":
            return index + 1
        index += 1
    return index


def _quote_delimiter(text: str, index: int) -> str | None:
    if text.startswith('"""', index) or text.startswith("'''", index):
        return text[index : index + 3]
    if text[index] in {'"', "'"}:
        return text[index]
    return None


def _mask_literal(text: str, masked: list[str], index: int, *, delimiter: str) -> int:
    width = len(delimiter)
    for offset in range(width):
        _blank(text, masked, index + offset)
    index += width
    while index < len(text):
        if text.startswith(delimiter, index):
            for offset in range(width):
                _blank(text, masked, index + offset)
            return index + width
        if text[index] == "\\" and index + 1 < len(text):
            masked[index] = _MASK
            _blank(text, masked, index + 1)
            index += 2
            continue
        _blank(text, masked, index)
        index += 1
    return index


def _scan(text: str, masked: list[str], index: int) -> int:
    char = text[index]
    if char == "#":
        return _mask_comment(text, masked, index)
    if char == "<":
        return _skip_iri(text, index)
    delimiter = _quote_delimiter(text, index)
    if delimiter is None:
        return index + 1
    return _mask_literal(text, masked, index, delimiter=delimiter)


def _character_scan_mask(text: str) -> str:
    """The pre-change character scanner, kept verbatim as the reference."""
    masked = list(text)
    index = 0
    while index < len(text):
        index = _scan(text, masked, index)
    return "".join(masked)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R022.1")
@pytest.mark.parametrize("path", _TTL_PATHS, ids=_TTL_IDS)
def test_mask_is_byte_identical_on_every_ttl_fixture(path: Path) -> None:
    with path.open("r", encoding="utf-8", newline="") as handle:
        text = handle.read()
    assert _mask_turtle(text) == _character_scan_mask(text)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R022.1")
def test_the_fixture_corpus_covers_the_recorded_connector_bodies() -> None:
    prefix = "fixtures/connector_ontologies/"
    relative = {path.relative_to(_TESTS).as_posix() for path in _TTL_PATHS}
    craft = {p for p in relative if p.startswith(f"{prefix}craft-suite-api/")}
    immich = {p for p in relative if p.startswith(f"{prefix}immich-api/")}
    assert craft, "the recorded craft-suite-api ontology bodies are missing"
    assert immich, "the recorded immich-api ontology bodies are missing"


_EDGE_CASES: dict[str, str] = {
    "long-double-literal": '"""a\n# not a comment\nb"""',
    "long-single-literal": "'''a\n# not a comment\nb'''",
    "long-literal-with-quotes": '"""say "hi" and \'lo\'"""',
    "escaped-quote": '"say \\"hi\\""',
    "escaped-quote-long": '"""say \\"hi\\""""',
    "escaped-backslash": '"a\\\\b"',
    "escaped-newline": '"a\\\nb"',
    "escaped-crlf": '"a\\\r\nb"',
    "hash-in-iri": "<http://x.example/a#b/c>",
    "hash-in-string": '"value #1"',
    "hash-in-long-string": '"""value #1"""',
    "hash-then-quote": '#"',
    "crlf-everywhere": '# c\r\n<iri>\r\n"s"\r\n',
    "crlf-in-long-literal": '"""a\r\nb"""',
    "crlf-comment": "# c\r\n",
    "unclosed-long-literal": '"""abc',
    "unclosed-short-literal": '"abc',
    "unclosed-iri": "<abc",
    "trailing-backslash-short": '"abc\\',
    "trailing-backslash-long": '"""abc\\',
    "trailing-backslash-plain": "abc\\",
    "empty-double-literal": '""',
    "empty-single-literal": "''",
    "four-quotes": '""""',
    "four-single-quotes": "''''",
    "escape-swallows-closer": '"""\\""""',
    "adjacent-literals": '"a" "b" "c"',
    "single-quote-literals": "'''a''' '''b'''",
    "comment-at-eof": "# trailing",
    "quote-in-iri": '<"a">',
    "backslash-plain": "a \\ b",
}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R022.1")
@pytest.mark.parametrize("body", list(_EDGE_CASES.values()), ids=list(_EDGE_CASES))
def test_mask_is_byte_identical_on_edge_case_bodies(body: str) -> None:
    assert _mask_turtle(body) == _character_scan_mask(body)


def _token_document(payload: int, tokens: int = 64) -> str:
    """A document with a fixed token count and a tunable per-token payload."""
    parts: list[str] = []
    for index in range(tokens):
        parts.append(f"# comment {index}\n")
        parts.append(f"<http://x.example/{index}>")
        parts.append('"' + "a" * payload + '"')
    return "".join(parts)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R022.1")
def test_scan_steps_track_tokens_not_characters() -> None:
    small = _token_document(1)
    large = _token_document(100_000)
    assert len(large) > 1_000 * len(small)
    small_steps = sum(1 for _ in _TOKEN_RE.finditer(small))
    large_steps = sum(1 for _ in _TOKEN_RE.finditer(large))
    tokens = 3 * 64
    # Every token is one step, plus at most one plain run between tokens.
    # The step count tracks the token count, never the payload size.
    assert small_steps == large_steps
    assert small_steps <= 2 * tokens
