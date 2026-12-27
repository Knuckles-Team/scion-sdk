"""Which code can send a request: the closed facts :mod:`scion_sdk.connector_builder.verb_trace` reads."""

from __future__ import annotations

import ast
import builtins
import dataclasses
import enum
import inspect
import sys
import textwrap
from collections.abc import Iterable
from functools import lru_cache
from types import FunctionType
from typing import Any

import httpx
from pydantic import BaseModel

READ_VERBS = ("GET", "HEAD", "OPTIONS")
WRITE_VERBS = ("DELETE", "POST", "PATCH", "PUT")
VERBS = (*READ_VERBS, *WRITE_VERBS)
#: The statement of a fixed GraphQL document that holds queries only.
GRAPHQL_QUERY = "QUERY"
#: The methods of the SDK's GraphQL client that send the document they are given.
GRAPHQL_SENDERS = frozenset(
    f"GraphQLClient.{name}" for name in ("execute", "execute_async", "paginate")
)
#: Libraries whose module functions and sessions send one request per call.
HTTP_LIBRARIES = frozenset({"requests", "httpx", "aiohttp"})
#: Generated clients that build an address attribute by attribute; the last call,
#: ``client.users.by_user_id(x).get()``, is the HTTP method.
BUILDER_LIBRARIES = frozenset({"kiota_abstractions", "kiota_http", "msgraph"})
#: Code that says it is of one of these is not followed as code of the connector.
_UNFOLLOWED = HTTP_LIBRARIES | BUILDER_LIBRARIES | {"builtins", "fastmcp", "scion_sdk"}
_SESSIONS = frozenset(
    {
        ("requests.sessions", "Session"),
        ("aiohttp.client", "ClientSession"),
    }
)
#: Attributes of a session that hold plain values.
SESSION_DATA = frozenset(
    {
        "auth",
        "base_url",
        "cert",
        "cookies",
        "event_hooks",
        "headers",
        "hooks",
        "is_closed",
        "params",
        "proxies",
        "timeout",
        "verify",
    }
)
#: Modules of the SDK whose requests, if any, are a sign-in or read a setting.
SDK_LOCAL = (
    "scion_sdk.auth",
    "scion_sdk.config",
    "scion_sdk.connector_identity",
    "scion_sdk.credentials",
    "scion_sdk.entitlements",
    "scion_sdk.exceptions",
    "scion_sdk.http.bodies",
    "scion_sdk.http.errors",
    "scion_sdk.http.options",
    "scion_sdk.http.paths",
    "scion_sdk.http.problems",
    "scion_sdk.http.redaction",
    "scion_sdk.http.responses",
    "scion_sdk.http.retry",
    "scion_sdk.httpsupport.auth",
    "scion_sdk.identity",
    "scion_sdk.mcp.concurrency",
    "scion_sdk.privacy",
    "scion_sdk.request_paths",
    "scion_sdk.surface_contracts",
    "scion_sdk.tls",
    "scion_sdk.utilities",
    "scion_sdk.utc_records",
)
#: Standard modules that can reach a network, start a program or load code.
_CAPABLE = frozenset(
    {
        "_posixsubprocess",
        "_socket",
        "ctypes",
        "ftplib",
        "http",
        "imaplib",
        "importlib",
        "multiprocessing",
        "nt",
        "os",
        "poplib",
        "posix",
        "pty",
        "runpy",
        "smtplib",
        "socket",
        "socketserver",
        "ssl",
        "subprocess",
        "urllib",
        "webbrowser",
        "xmlrpc",
    }
)
#: Names inside those modules that only compute or read this machine.
_LOCAL = frozenset(
    {
        "http.HTTPStatus",
        "os.environ",
        "os.fspath",
        "os.getcwd",
        "os.getenv",
        "os.getpid",
        "os.urandom",
        "posix.fspath",
        "posix.getcwd",
        "posix.getpid",
        "posix.urandom",
    }
)
_LOCAL_MODULES = (
    "http.cookies",
    "importlib.metadata",
    "importlib.resources",
    "urllib.parse",
)
_ASYNC_CAPABLE = (
    "create_subprocess",
    "open_connection",
    "open_unix_connection",
    "start_server",
)
#: Libraries that only change values in memory.
VALUE_LIBRARIES = frozenset(
    {
        "annotated_types",
        "bs4",
        "cryptography",
        "dateutil",
        "defusedxml",
        "orjson",
        "pydantic",
        "pydantic_core",
        "typing_extensions",
        "yaml",
    }
)
_UNSAFE_BUILTINS = frozenset({"__import__", "compile", "eval", "exec"})


#: Libraries whose decorators only call again what they wrap.
WRAPPING_LIBRARIES = frozenset({"backoff", "pydantic", "tenacity"})
#: Classes that hand out an object that somebody else put in.
_HOLDERS = frozenset(
    {
        "_contextvars.ContextVar",
        "_queue.SimpleQueue",
        "_thread._local",
        "asyncio.futures.Future",
        "asyncio.queues.Queue",
        "concurrent.futures._base.Future",
        "queue.Queue",
        "types.SimpleNamespace",
        "weakref.WeakKeyDictionary",
        "weakref.WeakValueDictionary",
    }
)
_HOLDER_NAMES = frozenset(name.rpartition(".")[2] for name in _HOLDERS)


def holds_objects(klass: type) -> bool:
    """Whether the class only keeps objects, so their kind is not known."""
    return any(
        each.__name__ in _HOLDER_NAMES
        and each.__module__.partition(".")[0].lstrip("_") in _HOLDER_ROOTS
        for each in klass.__mro__
    )


_HOLDER_ROOTS = frozenset(name.partition(".")[0].lstrip("_") for name in _HOLDERS) | {
    "threading"
}


def is_pure_module(module: str) -> bool:
    """Whether a standard module can reach no network, program or loader."""
    root = module.partition(".")[0]
    return root in sys.stdlib_module_names and root not in _CAPABLE


def top_package(value: Any) -> str:
    """The top package a function or class is defined in."""
    return actual_module(value).partition(".")[0]


#: Stands for a module that the code only claims to come from.
_CLAIMED = "claimed"
_HEAP_TYPE = 1 << 9


def actual_module(value: Any) -> str:
    """The module that ``value`` comes from; a claim that hides its code is not taken.

    ``__module__`` can be written. A function that claims to be of a library or of the
    SDK is the one of the module that its code belongs to. The claim of a decorated
    function to be of the connector stands: that code is followed.
    """
    claim = str(getattr(value, "__module__", "") or "")
    root = claim.partition(".")[0]
    if root and root not in _UNFOLLOWED | VALUE_LIBRARIES | sys.stdlib_module_names:
        return claim
    if isinstance(value, FunctionType):
        name = str(value.__globals__.get("__name__") or "")
        held = sys.modules.get(name)
        if held is None or vars(held) is not value.__globals__:
            return _CLAIMED
        return claim if name.partition(".")[0] == root else name
    if isinstance(value, type) and value.__flags__ & _HEAP_TYPE and root:
        found: Any = sys.modules.get(claim)
        for part in value.__qualname__.split("."):
            found = getattr(found, part, None)
        if found is not value and "<locals>" not in value.__qualname__:
            source = getattr(value, "__init__", None)
            if isinstance(source, FunctionType) and source.__qualname__.startswith(
                value.__qualname__
            ):
                return actual_module(source)
    return claim


#: What a caller may set on a generated operation without another request.
_SAFE_OPTIONS = frozenset({"_preload_content", "_request_timeout"})


def replaces_the_request(
    klass: type, name: str, positional: int, named: Iterable[str]
) -> bool:
    """Whether an argument gives a generated operation its headers, sign-in or host."""
    taken = inspect.unwrap(getattr(klass, name)).__code__.co_varnames
    given = {*taken[1 : positional + 1], *named}
    return any(each.startswith("_") for each in given - _SAFE_OPTIONS)


@lru_cache(maxsize=4096)
def generated_request(klass: type, name: str) -> tuple[str, str] | None:
    """The method and the address of an operation of a generated API client.

    A generator writes both as literal texts into the source of the operation, once. A
    connection, as for a shell in a container, is opened by GET and is no such request.
    """
    if name.startswith(("_", "connect")):
        return None
    found: set[tuple[str, str]] = set()
    for each in (f"_{name}_serialize", f"{name}_with_http_info"):
        function = getattr(klass, each, None)
        if not isinstance(function, FunctionType):
            continue
        try:
            tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
        except (OSError, SyntaxError):
            return None
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(
                node.func, ast.Attribute
            ):
                continue
            if node.func.attr == "param_serialize":
                given = {each.arg: each.value for each in node.keywords}
                pair = (given.get("method"), given.get("resource_path"))
            elif node.func.attr == "call_api" and len(node.args) > 1:
                pair = (node.args[1], node.args[0])
            else:
                continue
            texts = [each.value for each in pair if isinstance(each, ast.Constant)]
            if len(texts) != 2 or texts[0] not in VERBS:
                return None
            found.add((str(texts[0]), str(texts[1])))
    return found.pop() if len(found) == 1 else None


def is_session_class(klass: type) -> bool:
    """Whether instances of ``klass`` send HTTP requests by verb methods."""
    if issubclass(klass, httpx.Client | httpx.AsyncClient):
        return True
    return any((base.__module__, base.__name__) in _SESSIONS for base in klass.__mro__)


def is_request_builder(klass: Any) -> bool:
    """Whether attributes of ``klass`` collect an address and its verb method sends."""
    name = str(getattr(klass, "__name__", ""))
    return top_package(klass) in BUILDER_LIBRARIES and name.endswith(
        ("RequestBuilder", "ServiceClient")
    )


def is_harmless(value: Any) -> bool:
    """Whether calling ``value`` can send no request: values, errors and pure code."""
    if isinstance(value, type):
        if is_session_class(value):
            return False
        plain = (BaseException, BaseModel, enum.Enum)
        if issubclass(value, plain) or dataclasses.is_dataclass(value):
            return True
    module = actual_module(value)
    name = str(getattr(value, "__qualname__", "") or getattr(value, "__name__", ""))
    if module in ("", "builtins") or value in (getattr(builtins, name, None),):
        return name not in _UNSAFE_BUILTINS
    root = module.partition(".")[0]
    if root in VALUE_LIBRARIES or module.startswith(_LOCAL_MODULES):
        return True
    if root in HTTP_LIBRARIES and isinstance(value, type):
        return not name.endswith(("Transport", "Adapter", "Connector"))
    if root in BUILDER_LIBRARIES and isinstance(value, type):
        return not name.endswith(("Adapter", "Client", "RequestBuilder"))
    if module in ("posixpath", "ntpath") or f"{module}.{name}" in _LOCAL:
        return True
    if root == "asyncio":
        return not name.startswith(_ASYNC_CAPABLE)
    return root in sys.stdlib_module_names and root not in _CAPABLE
