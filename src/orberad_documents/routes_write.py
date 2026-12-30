"""The POST routes. What moves bytes or changes links needs a person's click (policy `human`)."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from . import actions, runtime
from .httpmap import audit, guard
from .model import DocError

_SEND = (
    "agent",
    "path",
    "sha256",
    "title",
    "tags",
    "correspondent",
    "document_type",
    "created",
    "create_missing_tags",
    "confirm",
)


def rt() -> Any:
    return runtime.current()


def _body(req: Any, allowed: Collection[str], required: Collection[str]) -> dict:
    found = req.json
    if not isinstance(found, dict):
        raise DocError("bad_request", "the body must be a JSON object")
    found = {key: value for key, value in found.items() if key != "via"}
    if extra := sorted(set(found) - set(allowed)):
        raise DocError("bad_request", f"unexpected field: {extra[0][:40]}")
    if missing := [key for key in required if key not in found]:
        raise DocError("bad_request", f"{missing[0]}: required")
    return found


def _confirmed(found: dict) -> None:
    if found.get("confirm") is not True:
        raise DocError("bad_request", "confirm is required")


def _flag(found: dict, name: str) -> bool:
    value = found.get(name, False)
    if not isinstance(value, bool):
        raise DocError("bad_request", f"bad {name}")
    return value


@guard
def post_attach(req: Any) -> dict:
    rt().archive.require("show")
    found = _body(req, ("agent", "with_file", "original", "confirm"), ("agent",))
    _confirmed(found)
    done = actions.attach(
        rt(),
        req.app.backend,
        found["agent"],
        req.params["id"],
        with_file=_flag(found, "with_file"),
        original=_flag(found, "original"),
        actor=req.actor,
    )
    mode = done.pop("mode")
    sizes = sum(f["bytes"] for f in done["files"])
    args = {"bytes": sizes, "files": len(done["files"]), "mode": mode}
    audit(req, "documents.attach", found["agent"], args)
    return done


@guard
def post_unlink(req: Any) -> dict:
    found = _body(req, ("agent", "id"), ("agent", "id"))
    rev = actions.unlink(rt(), found["agent"], found["id"])
    audit(req, "documents.unlink", found["agent"], {})
    return {"links_rev": rev}


@guard
def post_check(req: Any) -> dict:
    rt().archive.require("show")
    found = _body(req, ("agent", "paths"), ("agent", "paths"))
    paths = found["paths"]
    if not isinstance(paths, list) or not 0 < len(paths) <= 20:
        raise DocError("bad_request", "bad paths")
    if not all(isinstance(p, str) and 0 < len(p) <= 1024 for p in paths):
        raise DocError("bad_request", "bad paths")
    card = actions.card_of(req.app.backend, found["agent"])
    actions.refuse_card(card)
    return {"paths": actions.files(rt()).check(card, paths, req.actor)}


@guard
def post_preview(req: Any) -> dict:
    found = _body(req, ("agent", "path"), ("agent", "path"))
    return actions.preview(rt(), req.app.backend, found["agent"], found["path"], actor=req.actor)


@guard
def post_send(req: Any) -> dict:
    found = _body(req, _SEND, ("agent", "path", "sha256", "title"))
    _confirmed(found)
    done = actions.send(rt(), req.app.backend, found["agent"], found, actor=req.actor)
    args = {key: done[key] for key in ("bytes", "mime", "sha12")} | {"task": done["task_id"]}
    audit(req, "documents.send", found["agent"], args)
    return done
