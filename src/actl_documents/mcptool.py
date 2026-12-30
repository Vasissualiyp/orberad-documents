"""The fleet tool `documents_read`: the documents a person gave to the calling agent."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any

from agentctl_core.kernel.contrib import McpTool, RefResolver

from . import agentview

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "ref": {
            "type": "string",
            "maxLength": 80,
            "description": "@doc:ID of a document the person gave you",
        },
        "offset": {"type": "integer", "minimum": 0},
        "max_chars": {"type": "integer", "minimum": 500, "maximum": 60000},
        "query": {"type": "string", "maxLength": 200},
        "limit": {"type": "integer", "minimum": 1, "maximum": 25},
    },
}
DESCRIPTION = (
    "Read a document from the person's archive that they gave you (@doc:ID). Without arguments: "
    "the documents given to you. Text of other documents is never available."
)
RATE = (30, 60.0)  # calls per seconds per caller, in memory of this process
TOO_MANY = "too many reads; wait a minute"


class Reads:
    def __init__(self, rt: Any) -> None:
        self._rt = rt
        self._seen: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _allowed(self, caller: str) -> bool:
        limit, window = RATE
        now = time.monotonic()
        with self._lock:
            times = self._seen.setdefault(caller, deque())
            while times and now - times[0] > window:
                times.popleft()
            if len(times) >= limit:
                return False
            times.append(now)
            return True

    def handle(self, args: dict, caller: Any) -> dict:
        if not self._allowed(caller.ref or "unknown"):
            return {"error": TOO_MANY}
        return agentview.read(
            self._rt.archive, caller.ref, args, settings=self._rt.settings.values()
        )


def resolver(typed: Any) -> RefResolver:
    """What core appends for `@doc:<id>` in a person's message. No title: the line also goes
    where messages go. Core asks only about the person's own words, which `typed` notes."""

    def resolve(ident: str) -> dict[str, Any]:
        typed.note(ident)
        return {
            "label": f"document {ident}",
            "instruction": f"Read it with the documents_read tool (ref @doc:{ident}).",
        }

    return RefResolver("doc", resolve)


def contribute(api: Any, rt: Any) -> None:
    api.points.contribute(
        "core.mcp_tools",
        McpTool(
            name="documents_read",
            schema=SCHEMA,
            handler=Reads(rt).handle,
            rails="read",
            description=DESCRIPTION,
        ),
    )
