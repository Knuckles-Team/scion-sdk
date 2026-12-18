"""Run a connector's server entry point in a child process with the approval test verifier.

For a connector test that serves the real server as a subprocess (stdio or HTTP) and
calls approval-required tools. The test starts ``python -m
scion_sdk.testing.approval_launch HEXKEY package.module:function [args...]``, where
``HEXKEY`` is the key the test also gives ``installed_approval_verifier(bytes.fromhex(key))``,
so proofs the test issues verify in the child. Test-only: it needs pytest importable, no
production entry point names it, and a host's own configuration cannot select it.
"""

from __future__ import annotations

import importlib
import sys

import pytest  # noqa: F401  (the test verifier refuses to exist outside a pytest run)

from scion_sdk.mcp.approval import set_approval_verifier
from scion_sdk.testing.approval import ApprovalTestVerifier

__all__ = ["main"]

USAGE = "usage: approval_launch HEXKEY package.module:function [args...]"


def main(argv: list[str] | None = None) -> None:
    """Install the verifier from the key on the command line, then run the entry point."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2 or ":" not in args[1]:
        raise SystemExit(USAGE)
    try:
        key = bytes.fromhex(args[0])
    except ValueError:
        raise SystemExit(USAGE) from None
    if not key:
        raise SystemExit(USAGE)
    set_approval_verifier(ApprovalTestVerifier(key))
    module, _, name = args[1].partition(":")
    entry = getattr(importlib.import_module(module), name)
    sys.argv = [name, *args[2:]]
    entry()


if __name__ == "__main__":
    main()
