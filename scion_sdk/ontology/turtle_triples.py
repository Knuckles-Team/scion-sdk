"""A fast reader of Turtle that keeps the place of each term.

It reads the W3C grammar of Turtle and knows no graph: it gives the statements in
the order of the text. Counting the triples of a seed and taking a statement out of
an ontology need no more (SCION-CONNECTOR-CONTROL-R999.15). Work that asks what a
graph holds stays with rdflib.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from urllib.parse import urljoin

__all__ = ["TurtleSyntaxError", "count_triples", "read_statements"]

_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
#: A character by its number: no surrogate, and none over U+10FFFF.
_ESCAPE = (
    r"\\u(?![dD][89a-fA-F])[0-9A-Fa-f]{4}"
    r"|\\U(?!0000[dD][89a-fA-F])00(?:0[0-9A-Fa-f]|10)[0-9A-Fa-f]{4}"
)
_CHAR = rf"\\[tbnrf\"'\\]|{_ESCAPE}"
_LOCAL = r"[\w:\-·]|%[0-9A-Fa-f]{2}|\\[_~.\-!$&'()*+,;=/?#@%]"
_TOKEN = re.compile(
    r"(?:[ \t\r\n]+|\#[^\r\n]*)*+(?:"
    rf"(?P<iri><(?:[^\x00-\x20<>\"{{}}|^`\\]|{_ESCAPE})*>)"
    rf'|(?P<text>"""(?:"{{0,2}}(?:[^"\\]|{_CHAR}))*"""'
    rf"|'''(?:'{{0,2}}(?:[^'\\]|{_CHAR}))*'''"
    rf'|"(?!"")(?:[^"\\\r\n]|{_CHAR})*"'
    rf"|'(?!'')(?:[^'\\\r\n]|{_CHAR})*')"
    r"|(?P<directive>@(?:prefix|base)\b)"
    r"|(?P<lang>@[A-Za-z]+(?:-[A-Za-z0-9]+)*)"
    r"|(?P<number>[+-]?(?:[0-9]+\.[0-9]*[eE][+-]?[0-9]+|\.?[0-9]+[eE][+-]?[0-9]+"
    r"|[0-9]*\.[0-9]+|[0-9]+)(?![\w:]))"
    r"|(?P<blank>_:\w(?:[\w\-·]|\.+(?=[\w\-·]))*)"
    rf"|(?P<name>(?:[^\W\d_](?:[\w\-·]|\.+(?=[\w\-·]))*)?:"
    rf"(?:(?:{_LOCAL})(?:{_LOCAL}|\.+(?=[\w:%\\\-·]))*)?)"
    r"|(?P<word>[A-Za-z]+)"
    r"|(?P<typed>\^\^)"
    r"|(?P<mark>[.;,\[\]()])"
    r"|(?P<end>\Z))",
    re.DOTALL,
)
_CODE = re.compile(_ESCAPE)
_LOCAL_ESCAPE = re.compile(r"\\([^uU])")
_NOT_IN_IRI = re.compile(r"[\x00-\x20<>\"{}|^`\\]")
_SURROGATE = re.compile(r"[\ud800-\udfff]")
#: Terms inside terms. Every reader of a term walks it by recursion.
_MAX_DEPTH = 64


class TurtleSyntaxError(ValueError):
    """The text is no Turtle; the message names the place and never the text."""


@dataclass(slots=True)
class Term:
    """One term: its place, and its IRI when it is one."""

    start: int
    end: int
    iri: str | None = None
    #: What a blank node in brackets states about itself.
    inner: list[Verb] = field(default_factory=list)
    #: The members of a collection.
    members: list[Term] | None = None
    #: Whether it is the plain word ``false``.
    is_false: bool = False


@dataclass(slots=True)
class Verb:
    """One predicate with its objects."""

    predicate: Term
    objects: list[Term]


@dataclass(slots=True)
class Statement:
    """One subject with everything one sentence states about it."""

    start: int
    end: int
    subject: Term
    verbs: list[Verb]


class _Reader:
    def __init__(self, text: str) -> None:
        if _SURROGATE.search(text):
            raise TurtleSyntaxError("not UTF-8")
        self._tokens = self._split(text)
        self._depth = 0
        self._at = 0
        self._text = text
        self._prefixes: dict[str, str] = {}
        self._base = ""

    @staticmethod
    def _split(text: str) -> list[tuple[str, int, int]]:
        found = []
        place = 0
        for token in _TOKEN.finditer(text):
            if token.start() != place:
                break
            kind = token.lastgroup or ""
            start, place = token.span(kind)
            found.append((text[start] if kind == "mark" else kind, start, place))
            if kind == "end":
                return found
        raise TurtleSyntaxError(f"no Turtle token at character {place}")

    def _fail(self) -> TurtleSyntaxError:
        return TurtleSyntaxError(
            f"unexpected token at character {self._tokens[self._at][1]}"
        )

    def _take(self, kind: str) -> tuple[str, int, int]:
        token = self._tokens[self._at]
        if token[0] != kind:
            raise self._fail()
        self._at += 1
        return token

    def _iri(self, start: int, end: int) -> str:
        text = self._text[start + 1 : end - 1]
        if "\\" in text:
            text = _CODE.sub(lambda m: chr(int(m[0][2:], 16)), text)
            if _NOT_IN_IRI.search(text):
                raise TurtleSyntaxError(f"no IRI at character {start}")
        return urljoin(self._base, text) if self._base else text

    def _name(self, start: int, end: int) -> str:
        prefix, _, local = self._text[start:end].partition(":")
        if prefix not in self._prefixes:
            raise TurtleSyntaxError(f"a prefix without a declaration at {start}")
        if "\\" in local:
            local = _LOCAL_ESCAPE.sub(r"\1", local)
        return self._prefixes[prefix] + local

    def statements(self) -> Iterator[Statement]:
        tokens = self._tokens
        while (token := tokens[self._at])[0] != "end":
            if token[0] in {"directive", "word"}:
                self._declare(token)
                continue
            subject = self._term(subject=True)
            alone = bool(subject.inner) and tokens[self._at][0] == "."
            verbs = [] if alone else self._verbs()
            _, _, end = self._take(".")
            yield Statement(token[1], end, subject, verbs)

    def _declare(self, token: tuple[str, int, int]) -> None:
        kind, start, end = token
        word = self._text[start:end].lower().lstrip("@")
        if word not in {"prefix", "base"}:
            raise self._fail()
        self._at += 1
        name = ""
        if word == "prefix":
            _, first, last = self._take("name")
            name = self._text[first:last]
            if name.index(":") != len(name) - 1:
                raise self._fail()
        _, first, last = self._take("iri")
        if word == "prefix":
            self._prefixes[name[:-1]] = self._iri(first, last)
        else:
            self._base = self._iri(first, last)
        if kind == "directive":
            self._take(".")

    def _verbs(self) -> list[Verb]:
        tokens, found = self._tokens, []
        while True:
            kind, start, end = tokens[self._at]
            if kind == "word" and self._text[start:end] == "a":
                self._at += 1
                predicate = Term(start, end, f"{_RDF}type")
            elif kind in {"iri", "name"}:
                predicate = self._term()
            else:
                raise self._fail()
            objects = [self._term()]
            while tokens[self._at][0] == ",":
                self._at += 1
                objects.append(self._term())
            found.append(Verb(predicate, objects))
            if tokens[self._at][0] != ";":
                return found
            while tokens[self._at][0] == ";":
                self._at += 1
            if tokens[self._at][0] in {".", "]"}:
                return found

    def _term(self, *, subject: bool = False) -> Term:
        kind, start, end = self._tokens[self._at]
        self._at += 1
        if kind == "name":
            return Term(start, end, self._name(start, end))
        if kind == "iri":
            return Term(start, end, self._iri(start, end))
        if kind == "blank":
            return Term(start, end)
        if kind in {"[", "("}:
            return self._nested(kind, start)
        if not subject:
            if kind == "text":
                return self._literal(start, end)
            if kind == "number":
                return Term(start, end)
            if kind == "word" and self._text[start:end] in {"true", "false"}:
                return Term(start, end, is_false=self._text[start:end] == "false")
        self._at -= 1
        raise self._fail()

    def _nested(self, kind: str, start: int) -> Term:
        self._depth += 1
        if self._depth > _MAX_DEPTH:
            raise TurtleSyntaxError(f"terms are nested too deeply at character {start}")
        inner: list[Verb] = []
        members: list[Term] | None = None
        if kind == "[":
            inner = [] if self._tokens[self._at][0] == "]" else self._verbs()
        else:
            members = []
            while self._tokens[self._at][0] != ")":
                members.append(self._term())
        _, _, end = self._take("]" if kind == "[" else ")")
        self._depth -= 1
        return Term(start, end, inner=inner, members=members)

    def _literal(self, start: int, end: int) -> Term:
        kind, _, last = self._tokens[self._at]
        if kind == "lang":
            self._at += 1
            return Term(start, last)
        if kind != "typed":
            return Term(start, end)
        self._at += 1
        if self._tokens[self._at][0] not in {"iri", "name"}:
            raise self._fail()
        return Term(start, self._term().end)


def read_statements(text: str) -> Iterator[Statement]:
    """The statements of ``text`` in their order.

    Raises:
        TurtleSyntaxError: the text is no Turtle.
    """
    yield from _Reader(text).statements()


def _in_term(term: Term) -> int:
    found = sum(map(_in_verb, term.inner))
    if term.members is not None:
        found += sum(2 + _in_term(member) for member in term.members)
    return found


def _in_verb(verb: Verb) -> int:
    return len(verb.objects) + sum(
        _in_term(term)
        for term in verb.objects
        if term.inner or term.members is not None
    )


def count_triples(text: str) -> int:
    """How many triples ``text`` states; one stated twice counts twice.

    Raises:
        TurtleSyntaxError: the text is no Turtle.
    """
    return sum(
        _in_term(each.subject) + sum(map(_in_verb, each.verbs))
        for each in read_statements(text)
    )
