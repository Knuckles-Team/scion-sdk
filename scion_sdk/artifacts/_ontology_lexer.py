"""Position-preserving Turtle lexing shared by the ontology import rewriters."""

from __future__ import annotations

import re

_OWL_IMPORTS_IRI = "http://www.w3.org/2002/07/owl#imports"
_PREDICATE = rf"(?:owl:imports|<{re.escape(_OWL_IMPORTS_IRI)}>)"
_PREDICATE_RE = re.compile(_PREDICATE)
_COMMA_RE = re.compile(",")
_SUBJECT_RE = re.compile(r"(?:<[^<>\s]*>|[A-Za-z0-9_.-]*:[A-Za-z0-9_.-]*)")
_IRI = re.compile(r"<([^<>\s]*)>")

_MASK = "\x00"

_LITERAL_BODY = r"(?:\\.|[^\\])*?"
_LITERAL_END = r"(?:\Z|\\?\Z)"

# One compiled alternation tiles every body: a comment, an IRI, a quoted
# literal, or a plain run between two tokens. Each scan step consumes one
# token, so the work tracks the token count, not the character count. Every
# literal branch ends at its closing delimiter, at the end of the text, or at
# a trailing backslash, so an unclosed literal masks to the end exactly as
# the character scan it replaces did.
_TOKEN_RE = re.compile(
    "|".join(
        (
            r"(?P<comment>#[^\n]*)",
            r"(?P<iri><[^>]*(?:>|\Z))",
            rf'(?P<long_dq>"""{_LITERAL_BODY}(?:"""|{_LITERAL_END}))',
            rf"(?P<long_sq>'''{_LITERAL_BODY}(?:'''|{_LITERAL_END}))",
            rf'(?P<short_dq>"{_LITERAL_BODY}(?:"|{_LITERAL_END}))',
            rf"(?P<short_sq>'{_LITERAL_BODY}(?:'|{_LITERAL_END}))",
            r"""(?P<plain>[^#<"'']+)""",
        )
    ),
    re.DOTALL,
)
_BLANK_RE = re.compile(r"[^\n]")
_MASKED_KINDS = frozenset({"long_dq", "long_sq", "short_dq", "short_sq"})


def _mask_turtle(text: str) -> str:
    """Mask comments and quoted literals while preserving every character offset.

    Import matching is deliberately done against this lexed view.  A plain
    regular expression over the served bytes can mistake documentation in a
    comment or literal for an RDF predicate/object pair.  IRIs remain visible,
    including ``#`` fragments, because they are RDF terms rather than comments.

    One compiled token pass tiles the body, so the scan step count tracks the
    token count, not the character count.  Newlines survive inside literals,
    ``#`` stays with its comment, and an unclosed literal masks to the end of
    the body.  A differential test over every TTL fixture proves the masked
    view stays byte-identical to the character scan it replaces.
    """
    masked = list(text)
    for match in _TOKEN_RE.finditer(text):
        kind = match.lastgroup
        start, end = match.span()
        if kind == "comment":
            masked[start + 1 : end] = " " * (end - start - 1)
        elif kind in _MASKED_KINDS:
            masked[start:end] = _BLANK_RE.sub(_MASK, text[start:end])
    return "".join(masked)
