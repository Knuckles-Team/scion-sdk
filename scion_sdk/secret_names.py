"""The one list of names that say: the value is a secret (SCION-CONNECTOR-CONTROL-R025.7.2).

The fields of a record, the assignments in a text, the names of tools and the check of
answers read this list, so none of them knows a name that another one lacks.
"""

from __future__ import annotations

import re
from typing import Final

__all__ = [
    "KEY_HOLDERS",
    "KEY_KINDS",
    "OPENING_WORD",
    "SECRET_WORDS",
    "can_be_plain",
    "is_certain_secret",
    "is_secret_field",
    "is_secret_list",
    "joined_names",
    "opens_by_name",
    "outweighs_a_type",
    "spelled_names",
]

#: A key is a secret by the word before it: ``primary_key`` is none.
KEY_KINDS: Final = (
    "access",
    "account",
    "activation",
    "api",
    "auth",
    "deploy",
    "encryption",
    "host_config",
    "licen[sc]e",
    "master",
    "private",
    "recovery",
    "registration",
    "secret",
    "secret_access",
    "session",
    "signing",
    "stream",
)
#: Words that name a secret alone and at the end of a longer name.
SECRET_WORDS: Final = (
    "token",
    "secret",
    "password",
    "passwd",
    "passcode",
    "passphrase",
    "pgpassword",
    "psk",
    "jwt",
    "otp",
    "pwd",
)
#: Names that have no plural form of their own.
_OTHERS = (
    "auth_header",
    "authorization",
    "authorization_header",
    "connection_string",
    "cookie",
    "credential",
    "credentials",
    "dsn",
    "key_value",
    "mfa_recovery",
    "otp_seed",
    "p256dh",
    "private_key_pem",
    "recovery_codes?",
    "secret_data",
    "secret_id",
    "secret_text",
    "totp",
    "webhook",
    "webhook_url",
)


def _apart(names: tuple[str, ...], between: str) -> str:
    return "|".join(name.replace("_", between) for name in names)


def spelled_names(between: str = "_?") -> str:
    """The words and keys as one pattern in the singular, ``between`` for each ``_``."""
    return (
        f"{_apart(SECRET_WORDS, between)}|(?:{_apart(KEY_KINDS, between)}){between}key"
    )


def joined_names() -> str:
    """The same as a pattern of names written together: ``Token``, ``SigningKey``."""

    def capital(name: str) -> str:
        return "".join(part[:1].upper() + part[1:] for part in name.split("_"))

    words = "|".join(map(capital, SECRET_WORDS))
    return f"{words}|(?:{'|'.join(map(capital, KEY_KINDS))})Key"


#: Records that hold a secret under an innocent name: a store of named values, the
#: call-back key of a job, the keys of a browser, the header of a call-back.
KEY_HOLDERS: Final = (
    "preferences?",
    "job[_ -]?templates?",
    "push[_-]?subscriptions?",
    "webhooks?",
)

# Without separators, so that ``apikey`` and ``api_key`` are one name.
_NAME = re.compile(
    rf"(?:{spelled_names('')}|{_apart(_OTHERS, '')})(?:value|plaintext|raw)?$"
)
#: Whatever stands under these is a secret, also a number or an object.
_CERTAIN = re.compile(
    r"(?:^|_)(?:token|secret|password|passwd|passcode|passphrase|api_?key|private_key"
    r"|access_key|secret_key|session_key|credentials|connection_string|dsn"
    r"|auth_header|authorization(?:_header)?|cookie|secret_data)"
    r"(?:_(?:value|plaintext|raw))?$"
)
_LIST = re.compile(
    rf"(?:{spelled_names('')}|authheader|connectionstring|cookie|credential|dsn"
    r"|privatekeypem|recoverycode|secret(?:data|id|text)|totp|webhookurl)s$"
)
#: ``api_key_1`` is an ``api_key``.
_NUMBER = re.compile(r"_?\d+$")
#: A cursor or a coordination token, and a flag about a secret, hold no secret value.
_NO_SECRET = re.compile(
    r"(?:^|_)(?:continuation|page|fencing|cancellation|next|sync|cursor)_tokens?$"
    r"|^(?:has|is)_"
)


#: The records whose identifier a system can call a token. A name that is not here can
#: open something: a bare ``token`` or the token of a user, a vault or a build job.
_IDENTIFIERS = re.compile(
    r"(?:^|_)(?:album|batch|bookmark|category|comment|entity|entry|event|file|folder"
    r"|image|item|ledger|media|model|order|page_layout|picture|post|product|prompt"
    r"|record|refund|source|tag|task|track|video|weight)_tokens?$"
)


#: What the name or the text of a type, or the name of a field, says when the value opens
#: something. One list, so that a type and an entry by hand are judged alike.
OPENING_WORD: Final = re.compile(
    r"(?<![a-z])(?:o?auth(?![a-z])|authenticat|authori[sz]|bearer|cookie|credential|csrf"
    r"|jwt|log[ _-]?in(?![a-z])|otp(?![a-z])|passcode|passphrase|passw|secret|sign(?:ed|ing)"
    r"|totp|webhook|api[ _-]?keys?(?![a-z])|private[ _-]key)",
    re.IGNORECASE,
)
#: The same in a name only: ``session`` in a text can be about anything.
_OPENING_NAMES = frozenset(
    {"access", "activation", "admin", "api", "deploy", "id", "impersonation"}
    | {"invitation", "invite", "key", "magic", "magiclink", "mfa", "private"}
    | {"recovery", "refresh", "registration", "reset", "root", "runner", "session"}
    | {"vault", "verification"}
)
_SPLIT = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|[^A-Za-z0-9]+")


def _words(name: str) -> list[str]:
    return [word.casefold() for word in _SPLIT.split(name) if word]


def opens_by_name(name: str) -> bool:
    """Whether the name of a type or of a field says that its value opens something."""
    words = _words(name)
    # ``apitoken`` and ``ApiToken`` are one name, and so are ``key`` and ``keys``.
    bare = {word.removesuffix("s").removesuffix("token") for word in words} | {*words}
    return bool(_OPENING_NAMES & bare) or bool(OPENING_WORD.search("_".join(words)))


def outweighs_a_type(name: str) -> bool:
    """Whether a field is a secret whatever type its schema refers to.

    Every certain secret is one. Only for a ``token`` the type can tell the key of a
    record from a credential, and not for one whose name says what it opens.
    """
    field = "_".join(_words(name))
    is_token = _NUMBER.sub("", field).endswith(("token", "tokens"))
    return is_secret_field(field) and (
        opens_by_name(name) or (is_certain_secret(field) and not is_token)
    )


def can_be_plain(field: str) -> bool:
    """Whether a normalized secret name can also be that of a harmless identifier."""
    return bool(_IDENTIFIERS.search(field)) and not opens_by_name(field)


def is_certain_secret(field: str) -> bool:
    """Whether a secret name leaves no other meaning for its value, whatever its type."""
    return bool(_CERTAIN.search(_NUMBER.sub("", field)))


def is_secret_list(field: str) -> bool:
    """Whether a normalized name is the plural of a secret: ``api_keys``, ``tokens``.

    ``tokens`` is also a number of words, so a number under it is no secret.
    """
    field = _NUMBER.sub("", field)
    return not _NO_SECRET.search(field) and bool(_LIST.search(field.replace("_", "")))


def is_secret_field(field: str) -> bool:
    """Whether a normalized field name ends in the name of a secret (R025.7.2)."""
    field = _NUMBER.sub("", field)
    if _NO_SECRET.search(field):
        return False
    return (
        bool(_NAME.search(field.replace("_", "")))
        or is_secret_list(field)
        # ``pass`` only as a whole word: not ``passed``, ``passes``, ``bypass``.
        or field.split("_")[-1] == "pass"
    )
