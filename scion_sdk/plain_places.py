"""The places in an answer whose value the contract of the system calls an identifier.

A published API description gives an identifier and a credential different types, also
when both stand in fields of the same name. So a connector states types, and this module
finds each place in an answer schema that refers to one (SCION-CONNECTOR-CONTROL-R025.7.10).
In doubt a place is not plain: an unknown field, a bare text, a type that speaks of a
credential, and a place where one of the possible forms is something else.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from functools import cached_property
from itertools import product
from typing import Any, Final

from scion_sdk.secret_names import OPENING_WORD, opens_by_name, outweighs_a_type

__all__ = [
    "PlainPlaces",
    "opens_something",
]

#: Where a schema keeps its named types.
_HOLDERS = frozenset({"$defs", "definitions", "schemas"})
_TEXTS = ("title", "description", "format")
_SCALARS = frozenset({"integer", "null", "string"})
_NO_TEXTS = frozenset({"boolean", "integer", "null", "number", "object"})
#: A schema with more possible forms at one place than this is not read there.
_MOST_FORMS = 256
#: What gives a field another form that depends on the value.
_CONDITIONS = frozenset({"if", "then", "else", "dependentSchemas", "dependencies"})
_ENTRY: Final = "[]"

type _Key = tuple[tuple[tuple[int, ...], tuple[str, ...], bool], ...]
type _Path = tuple[str, ...]
_NO_PATHS: Final[frozenset[_Path]] = frozenset()


def _steps_of(path: str) -> _Path:
    """``files[].token`` as its steps, with one for each entry of a list."""
    return tuple(
        step
        for name in path.split(".")
        for step in (name.replace(_ENTRY, ""), *[_ENTRY] * name.count(_ENTRY))
        if step
    )


def _says_it_opens(schema: Mapping[str, Any]) -> bool:
    return any(OPENING_WORD.search(str(schema.get(name) or "")) for name in _TEXTS)


def opens_something(name: str, schema: Mapping[str, Any]) -> bool:
    """Whether a named type can be a credential, by its name or by its own text.

    A type without a text tells nothing, and neither does the bare name ``Token``.
    """
    return (
        not str(schema.get("description") or "").strip()
        or name.casefold() in {"token", "tokens"}
        or opens_by_name(name)
        or _says_it_opens(schema)
    )


@dataclass(frozen=True)
class _Form:
    """One form that the value at a place can have."""

    parts: tuple[Mapping[str, Any], ...] = ()
    types: tuple[str, ...] = ()
    known: bool = True

    def also(self, other: _Form) -> _Form:
        """The form that fulfils both."""
        return _Form(
            self.parts + other.parts,
            self.types + other.types,
            self.known and other.known,
        )

    @property
    def said(self) -> frozenset[str]:
        """The JSON types that the form names; empty when it names none."""
        found: set[str] = set()
        for part in self.parts:
            type_ = part.get("type")
            found |= {type_} if isinstance(type_, str) else {*(type_ or ())}
        return frozenset(found)

    def can_be(self, type_: str) -> bool:
        return not self.said or type_ in self.said

    def children(self, key: str) -> list[Any]:
        """The schemas of the field ``key``."""
        return [
            fields[key]
            for part in self.parts
            if isinstance(fields := part.get("properties"), Mapping) and key in fields
        ]

    def shuts_out(self, key: str) -> bool:
        """Whether the form says itself that it cannot hold the field ``key``."""
        return any(
            part.get("additionalProperties") is False
            and "patternProperties" not in part
            and key not in (part.get("properties") or {})
            for part in self.parts
        )

    @property
    def is_open(self) -> bool:
        """Whether the form says that it can hold fields that it does not name."""
        return not any("properties" in part for part in self.parts) or any(
            part.get("additionalProperties", False) is not False
            or "patternProperties" in part
            for part in self.parts
        )


_UNKNOWN = _Form(known=False)


class _Schema:
    """An answer schema and the types that the connector states."""

    def __init__(self, root: Mapping[str, Any], stated: Collection[str]) -> None:
        self.root = root
        self.stated = frozenset(stated)
        self.places: dict[tuple[_Key, frozenset[_Path]], PlainPlaces] = {}
        self._opening: dict[str, bool] = {}

    def forms(
        self, schema: Any, met: frozenset[str] = frozenset()
    ) -> tuple[_Form, ...]:
        """Each form that ``schema`` allows, with the names it goes through."""
        if not isinstance(schema, Mapping):
            return (_UNKNOWN,)
        found: tuple[_Form, ...] = (_Form((schema,)),)
        if isinstance(reference := schema.get("$ref"), str):
            found = _both(found, self._referred(reference, met))
        for name in ("anyOf", "oneOf"):
            if options := schema.get(name):
                found = _both(
                    found, tuple(f for each in options for f in self.forms(each, met))
                )
        for each in schema.get("allOf") or ():
            found = _both(found, self.forms(each, met))
        # Nobody reads here which form a condition leaves, so nothing below is certain.
        return (*found, _UNKNOWN) if _CONDITIONS & set(schema) else found

    def _referred(self, reference: str, met: frozenset[str]) -> tuple[_Form, ...]:
        steps = [
            step.replace("~1", "/").replace("~0", "~")
            for step in reference.removeprefix("#/").split("/")
        ]
        target: Any = self.root
        for step in steps:
            target = target.get(step) if isinstance(target, Mapping) else None
        if (
            not reference.startswith("#/")
            or reference in met
            or not isinstance(target, Mapping)
        ):
            return (_UNKNOWN,)
        named = len(steps) > 1 and steps[-2] in _HOLDERS
        name = steps[-1] if named else ""
        if name:
            self._opening[name] = opens_something(name, target)
        own = _Form(types=(name,) if name else ())
        return tuple(own.also(f) for f in self.forms(target, met | {reference}))

    def place(
        self, forms: tuple[_Form, ...], paths: frozenset[_Path] = _NO_PATHS
    ) -> PlainPlaces:
        """The place with ``forms``; the same one when a schema comes back to it.

        ``paths`` are the places stated by hand, from here on.
        """
        same = tuple((tuple(map(id, f.parts)), f.types, f.known) for f in forms)
        key = same, paths
        if key not in self.places:
            self.places[key] = PlainPlaces(schema=self, forms=forms, paths=paths)
        return self.places[key]

    def is_identifier(self, form: _Form) -> bool:
        """Whether ``form`` is a single value of a stated type, and nothing speaks against."""
        return (
            form.known
            and bool(form.said)
            and form.said <= _SCALARS
            and any(name in self.stated for name in form.types)
            and not any(self._opening[name] for name in form.types)
            and not any(map(_says_it_opens, form.parts))
        )


def _is_bare_text(form: _Form) -> bool:
    """Whether ``form`` is a text without a type of its own, and nothing speaks against."""
    return (
        form.known
        and "string" in form.said
        and form.said <= {"null", "string"}
        and not form.types
        and not any(map(_says_it_opens, form.parts))
    )


def _both(some: tuple[_Form, ...], others: tuple[_Form, ...]) -> tuple[_Form, ...]:
    if len(some) * len(others) > _MOST_FORMS:
        return (_UNKNOWN,)
    return tuple(one.also(other) for one, other in product(some, others))


class PlainPlaces:
    """What is stated as plain at one place of an answer and below it.

    ``names`` are fields that a person stated by hand for an answer without a schema. The
    rest comes from the answer schema: :meth:`field` and :meth:`entry` go one step down it.
    """

    def __init__(
        self,
        names: Collection[str] = (),
        *,
        schema: _Schema | None = None,
        forms: tuple[_Form, ...] = (),
        paths: frozenset[_Path] = _NO_PATHS,
    ) -> None:
        self.names = frozenset(names)
        self._schema = schema
        self._forms = forms
        self._paths_below = paths
        self._below: dict[str, PlainPlaces] = {}

    @classmethod
    def of(cls, stated: Collection[str] | PlainPlaces) -> PlainPlaces:
        """``stated`` as places; a collection holds names of fields."""
        return stated if isinstance(stated, PlainPlaces) else cls(stated)

    @classmethod
    def in_answer(
        cls,
        schema: Mapping[str, Any],
        types: Collection[str],
        by_hand: Collection[str] = (),
    ) -> PlainPlaces:
        """The places of an answer schema that refer to one of ``types``.

        ``by_hand`` holds full paths, as ``files[].token``. One counts only where the
        schema has a text without a type: where a type stands, the type alone decides.
        """
        read = _Schema(schema, types)
        return read.place(read.forms(schema), frozenset(map(_steps_of, by_hand)))

    @cached_property
    def is_plain(self) -> bool:
        """Whether every form of the value here is an identifier, or nothing."""
        return self.is_by_hand or (
            self._schema is not None
            and bool(self._held)
            and all(map(self._schema.is_identifier, self._held))
        )

    @cached_property
    def is_by_hand(self) -> bool:
        """Whether a person stated this place, and it is a text without a type."""
        return () in self._paths_below and self.is_bare_text

    @property
    def is_bare_text(self) -> bool:
        """Whether every form of the value here is a text without a type of its own."""
        return bool(self._held) and all(map(_is_bare_text, self._held))

    @property
    def is_known(self) -> bool:
        """Whether the schema says anything about this place."""
        return any(form.known for form in self._forms)

    @property
    def _held(self) -> list[_Form]:
        return [form for form in self._forms if form.said != {"null"}]

    def at(self, path: str) -> PlainPlaces:
        """The place at ``path`` below this one."""
        place = self
        for step in _steps_of(path):
            place = place.entry() if step == _ENTRY else place.field(step)
        return place

    def field(self, key: str) -> PlainPlaces:
        """The place of the field ``key`` of a record that stands here."""
        return self._step(key, "object")

    def entry(self) -> PlainPlaces:
        """The place of each entry of a list that stands here."""
        return self._step(_ENTRY, "array")

    def _step(self, key: str, holder: str) -> PlainPlaces:
        if self._schema is None:
            return self
        index = f"{holder}:{key}"
        if index in self._below:
            return self._below[index]
        found: tuple[_Form, ...] = ()
        for form in self._forms:
            found += self._forms_below(form, key, holder)
        if holder == "object" and self._is_doubted(key):
            found += (_UNKNOWN,)
        paths = frozenset(path[1:] for path in self._paths_below if path[:1] == (key,))
        place = self._schema.place(found, paths)
        if holder == "array" or any(form.children(key) for form in self._forms):
            # The keys of a map have no end, so only a known field is kept.
            self._below[index] = place
        return place

    def _is_doubted(self, key: str) -> bool:
        """Whether the type of the field ``key`` decides nothing here.

        Its name leaves no other meaning than a secret, a pattern can give it another
        type, or one of the forms of the record does not name it and could hold it.
        """
        records = [
            form
            for form in self._forms
            if form.can_be("object") and not form.shuts_out(key)
        ]
        naming = [form for form in records if form.children(key)]
        return bool(naming) and (
            outweighs_a_type(key)
            or len(naming) < len(records)
            or any("patternProperties" in p for form in naming for p in form.parts)
        )

    def _forms_below(self, form: _Form, key: str, holder: str) -> tuple[_Form, ...]:
        assert self._schema is not None
        if not form.known:
            return (_UNKNOWN,)
        if not form.can_be(holder):
            return ()
        if holder == "array":
            if any("prefixItems" in part for part in form.parts):
                return (_UNKNOWN,)
            schemas = [part["items"] for part in form.parts if "items" in part]
        else:
            schemas = form.children(key)
            if not schemas and not form.is_open:
                return ()
        if not schemas:
            return (_UNKNOWN,)
        found: tuple[_Form, ...] = (_Form(),)
        for schema in schemas:
            found = _both(found, self._schema.forms(schema))
        return found

    def _steps(self) -> Iterator[tuple[str, PlainPlaces]]:
        keys = {
            str(key)
            for form in self._forms
            for part in form.parts
            if isinstance(fields := part.get("properties"), Mapping)
            for key in fields
        }
        for key in sorted(keys):
            yield key, self.field(key)
        if any("items" in part for form in self._forms for part in form.parts):
            yield _ENTRY, self.entry()

    def _all(self) -> list[PlainPlaces]:
        """This place and every other below it, each once."""
        found, waiting = {id(self): self}, [self]
        while waiting:
            for _, place in waiting.pop()._steps():
                if id(place) not in found:
                    found[id(place)] = place
                    waiting.append(place)
        return list(found.values())

    @cached_property
    def shows_any(self) -> bool:
        """Whether anything here or below is plain by its type."""
        return any(place.is_plain for place in self._all())

    @cached_property
    def shown_names(self) -> frozenset[str]:
        """The fields that hold no secret at any place where they can hold a text."""
        shown, others = set(), set()
        for place in self._all():
            for key, below in place._steps():
                if key == _ENTRY:
                    continue
                if below.is_plain or below._lists_identifiers:
                    shown.add(key)
                elif below._can_hold_a_text:
                    others.add(key)
        return frozenset(shown - others)

    @property
    def _lists_identifiers(self) -> bool:
        said = {name for form in self._forms for name in form.said}
        return "array" in said and said <= {"array", "null"} and self.entry().is_plain

    @property
    def _can_hold_a_text(self) -> bool:
        return any(
            not form.known or not form.said or bool(form.said - _NO_TEXTS)
            for form in self._forms
            if not any(part.get("x-redacted") for part in form.parts)
        )

    def paths(self) -> Iterator[tuple[str, str]]:
        """Each plain place, as ``files[].owner.token``, with its type."""
        yield from self._paths("", ())

    def _paths(
        self, before: str, above: tuple[PlainPlaces, ...]
    ) -> Iterator[tuple[str, str]]:
        if any(self is each for each in above):
            return
        for key, place in self._steps() if self.shows_any else ():
            step = key if key == _ENTRY else f".{key}" if before else key
            path = before + step
            if place.is_plain:
                yield path, " or ".join(sorted(place._stated)) or "stated by hand"
            yield from place._paths(path, (*above, self))

    @property
    def _stated(self) -> set[str]:
        stated = self._schema.stated if self._schema else frozenset()
        return {t for form in self._forms for t in form.types if t in stated}

    def types(self) -> set[str]:
        """Every named type that the answer refers to."""
        return {t for place in self._all() for form in place._forms for t in form.types}

    def plain_types(self) -> set[str]:
        """The stated types of the plain places."""
        return {t for place in self._all() if place.is_plain for t in place._stated}

    @property
    def names_fields(self) -> bool:
        """Whether the schema names any field, except the one that wraps an answer."""
        wrapped = any(
            p.get("x-fastmcp-wrap-result") for f in self._forms for p in f.parts
        )
        start = self.field("result") if wrapped else self
        return any(key != _ENTRY for each in start._all() for key, _ in each._steps())
