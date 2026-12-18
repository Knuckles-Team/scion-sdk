"""Run a connector's server entry point in a child process with the approval test verifier.

For a connector test that serves the real server as a subprocess (stdio or HTTP) and
calls approval-required tools. The test starts ``python -m
scion_sdk.testing.approval_launch package.module:function [args...]`` with
``SCION_TEST_APPROVAL_KEY`` set to the hex key it also gives
``approval_verifier`` (``ApprovalTestVerifier(bytes.fromhex(key))``), so proofs the
test issues verify in the child. Test-only: it needs pytest importable, no
production entry point names it, and a host's own configuration cannot select it.
"""

from __future__ import annotations

import importlib
import os
import sys

import pytest  # noqa: F401  (the test verifier refuses to exist outside a pytest run)

from scion_sdk.mcp.approval import set_approval_verifier
from scion_sdk.testing.approval import ApprovalTestVerifier

__all__ = ["main"]

KEY_ENV = "SCION_TEST_APPROVAL_KEY"


def main(argv: list[str] | None = None) -> None:
    """Install the verifier from the key in the environment, then run the entry point."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or ":" not in args[0]:
        raise SystemExit("usage: approval_launch package.module:function [args...]")
    key = os.environ.get(KEY_ENV, "")
    if not key:
        raise SystemExit(f"{KEY_ENV} is not set")
    set_approval_verifier(ApprovalTestVerifier(bytes.fromhex(key)))
    module, _, name = args[0].partition(":")
    entry = getattr(importlib.import_module(module), name)
    sys.argv = [name, *args[1:]]
    entry()


if __name__ == "__main__":
    main()
