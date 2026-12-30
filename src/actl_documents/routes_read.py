"""The GET routes. Every one needs an owner device: titles and thumbnails are private."""

from __future__ import annotations

from typing import Any

from agentctl_core.model.codec import to_dict
from agentctl_core.web.http import HttpError, Response

from . import actions, runtime
from .httpmap import guard, no_source
from .model import DocError, query_from


def rt() -> Any:
    return runtime.current()


def _source_or(req: Any) -> dict | None:
    """The NO_SOURCE answer, or None when a source is active."""
    status = rt().archive.status()
    return None if status["source"] else no_source(status["why"])


def _int(req: Any, name: str, default: int, low: int, high: int) -> int:
    value = req.arg(name)
    if value is None or value == "":
        return default
    if not (value.isascii() and value.isdigit() and len(value) <= 8):
        raise DocError("bad_request", f"bad {name}")
    number = int(value)
    if not low <= number <= high:
        raise DocError("bad_request", f"bad {name}")
    return number


@guard
def get_status(req: Any) -> dict:
    return {**rt().archive.status(), "agent_tools": rt().settings.get("agent_tools")}


@guard
def get_docs(req: Any) -> dict:
    if found := _source_or(req):
        return found
    params = {key: list(values) for key, values in req.query.items()}
    params["ids"] = ",".join(params.get("ids", []))
    linked = req.arg("linked") in ("1", "true")
    return rt().archive.list(query_from(params), linked=linked)


@guard
def get_meta(req: Any) -> Any:
    return _source_or(req) or to_dict(rt().archive.meta())


@guard
def get_doc(req: Any) -> dict:
    return _source_or(req) or rt().archive.show(req.params["id"])


@guard
def get_text(req: Any) -> dict:
    if found := _source_or(req):
        return found
    offset = _int(req, "offset", 0, 0, 2_000_000)
    limit = _int(req, "limit", 100_000, 1, 100_000)
    return rt().archive.text_page(req.params["id"], offset, limit)


@guard
def get_thumb(req: Any) -> Any:
    req.app.limiter.check(req.device.id if req.device else req.client, ["documents"])
    if found := _source_or(req):
        return found
    data, mime = rt().archive.thumb(req.params["id"])
    headers = {"x-content-type-options": "nosniff", "content-disposition": "inline"}
    return Response(200, data, mime, headers, inline=True)


@guard
def get_links(req: Any) -> dict:
    source = rt().archive.source()
    if source is None:
        return _source_or(req)
    agent = req.arg("agent")
    if not agent:
        return rt().links.all(source.id)
    entries = rt().links.of(agent, source.id)
    return {"rev": rt().links.all(source.id)["rev"], "agents": {agent: entries}}


@guard
def get_agent_files(req: Any) -> dict:
    ref = req.arg("agent")
    if not ref:
        raise HttpError(400, "bad_request", "agent: required")
    return actions.agent_files(rt(), req.app.backend, ref, actor=req.actor)


@guard
def get_task(req: Any) -> Any:
    return _source_or(req) or to_dict(rt().archive.task(req.params["task_id"]))
