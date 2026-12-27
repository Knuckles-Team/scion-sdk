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
    "SECRET_WORDS",
    "can_be_plain",
    "is_certain_secret",
    "is_secret_field",
    "is_secret_list",
    "joined_names",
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
    "recovery_codes?",
    "secret_data",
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
_LIST = re.compile(rf"(?:{spelled_names('')})s$")
#: A cursor or a coordination token, and a flag about a secret, hold no secret value.
_NO_SECRET = re.compile(
    r"(?:^|_)(?:continuation|page|fencing|cancellation|next|sync|cursor)_tokens?$"
    r"|^(?:has|is)_"
)


#: The words that also name an identifier; ``token`` of a job, a user or a file.
_AMBIGUOUS = re.compile(r"(?:^|_)(?:tokens?|webhooks?|credentials?)$")
#: A token that opens something is no identifier, whatever a connector says.
_OPENS = re.compile(
    r"(?:^|_)(?:access|api|auth|authorization|bearer|bot|csrf|deploy|id|jwt|login"
    r"|magic_link|oauth|refresh|registration|reset|runners?|secret|session|sign_?in"
    r"|webhook)_tokens?$"
)


def can_be_plain(field: str) -> bool:
    """Whether a normalized secret name can also be that of a harmless identifier."""
    return bool(_AMBIGUOUS.search(field)) and not _OPENS.search(field)


def is_certain_secret(field: str) -> bool:
    """Whether a secret name leaves no other meaning for its value, whatever its type."""
    return bool(_CERTAIN.search(field))


def is_secret_list(field: str) -> bool:
    """Whether a normalized name is the plural of a secret: ``api_keys``, ``tokens``.

    ``tokens`` is also a number of words, so only a text or a list of it is a secret.
    """
    return not _NO_SECRET.search(field) and bool(_LIST.search(field.replace("_", "")))


def is_secret_field(field: str) -> bool:
    """Whether a normalized field name ends in the name of a secret (R025.7.2)."""
    if _NO_SECRET.search(field):
        return False
    return (
        bool(_NAME.search(field.replace("_", "")))
        or is_secret_list(field)
        # ``pass`` only as a whole word: not ``passed``, ``passes``, ``bypass``.
        or field.split("_")[-1] == "pass"
    )
