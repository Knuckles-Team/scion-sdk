"""Pure helpers for :mod:`scion_sdk.artifacts.prompts`."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import mcp_types
from pydantic import ValidationError

from scion_sdk.artifacts.common import server_uri
from scion_sdk.contracts import CapturedArtifact, ServerIdentity
from scion_sdk.manifest.prompt_source import (
    BLUEPRINT_META_KEY,
    MAX_BLUEPRINT_BYTES,
    task_slug,
)
from scion_sdk.ports.errors import MalformedArtifactError


def _definition(value: Any) -> mcp_types.Prompt:
    try:
        prompt = mcp_types.Prompt.model_validate(value)
    except ValidationError as exc:
        raise MalformedArtifactError("MCP prompt definition is malformed") from exc
    arguments = prompt.arguments or []
    names = [argument.name for argument in arguments]
    if not prompt.name.strip() or any(not name.strip() for name in names):
        raise MalformedArtifactError("MCP prompt requires nonempty names")
    if len(names) != len(set(names)):
        raise MalformedArtifactError(
            f"prompt {prompt.name!r} declares a duplicate argument name"
        )
    return prompt


def _served_body(prompt: mcp_types.Prompt) -> tuple[str | None, str]:
    """The blueprint body the listing carries, or ``None`` with the refusal code."""
    body = (prompt.meta or {}).get(BLUEPRINT_META_KEY)
    if not isinstance(body, str) or not body:
        return None, "PROMPT_BLUEPRINT_UNSERVED"
    if len(body.encode("utf-8")) > MAX_BLUEPRINT_BYTES:
        return None, "PROMPT_BLUEPRINT_TOO_LARGE"
    return body, ""


def _bounded_body(document: dict[str, Any], *, limit: int) -> str:
    chunks: list[str] = []
    size = 0
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    for chunk in encoder.iterencode(document):
        size += len(chunk)
        if size > limit:
            raise MalformedArtifactError(
                "MCP prompt capture exceeds the response byte bound"
            )
        chunks.append(chunk)
    return "".join(chunks)


def _prompt_uri(server: ServerIdentity, name: str) -> str:
    return server_uri("prompt", server, name)


def _refuse_equal_tasks(entries: Sequence[CapturedArtifact]) -> None:
    """Refuse two prompts whose names give the one task, naming both.

    Raises:
        MalformedArtifactError: ``PROMPT_TASK_COLLISION``.
    """
    taken: dict[str, str] = {}
    for entry in entries:
        task = json.loads(entry.body)["task"]
        if task != task_slug(entry.name):
            continue
        if task in taken:
            raise MalformedArtifactError(
                f"PROMPT_TASK_COLLISION: prompts {taken[task]!r} and {entry.name!r} "
                f"both become the task {task!r}; rename one"
            )
        taken[task] = entry.name
