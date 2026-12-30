"""The plugin's errors as HTTP errors, and the audit line of a write."""

from __future__ import annotations

import functools
from collections.abc import Callable, Mapping
from typing import Any

from agentctl_core.web.http import HttpError

from .model import DocError

STATUS = {
    "bad_request": 400,
    "not_found": 404,
    "not_configured": 409,
    "unavailable": 503,
    "refused": 409,
    "too_large": 413,
    "changed": 409,
    "archive": 502,
    "unsupported": 409,
}


def http(error: DocError) -> HttpError:
    return HttpError(STATUS[error.kind], error.kind, error.message, **error.extra)


def guard(fn: Callable) -> Callable:
    """DocError becomes the HTTP error; core's own errors pass through."""

    @functools.wraps(fn)
    def handler(req: Any) -> Any:
        try:
            return fn(req)
        except DocError as error:
            raise http(error) from None

    return handler


def no_source(why: str) -> dict:
    return {"source": None, "why": why}


def audit(req: Any, action: str, target: str, args: Mapping[str, Any]) -> None:
    """`args` holds numbers, sizes, types and ids only: never a title, a name or a text."""
    req.app.audit.write(action, result="ok", actor=req.actor, target=target, args=dict(args))
