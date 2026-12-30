"""The acts that move bytes: give a document to an agent, and file a file of an agent. The web
routes and the command line both use these; the caller has made sure a person is acting."""

from __future__ import annotations

import dataclasses
import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from agentctl_core.hosts import inventory, node

from .hostfiles import AgentFiles, refuse_card
from .model import DocError, doc_id, plain, postmeta_from, token
from .settings import MB

_SHA = re.compile(r"[0-9a-f]{64}")
_PIECE = 64 * 1024
_ORIGIN = {"web": "web", "cli": "cli"}


def files(rt: Any) -> AgentFiles:
    return AgentFiles(
        own_host=inventory.own(), paths=rt.paths, settings=rt.settings, node_call=node.call
    )


def card_of(backend: Any, ref: Any) -> Any:
    """The card of the agent; core answers 404 for one it does not have."""
    if not isinstance(ref, str) or not re.fullmatch(
        r"[A-Za-z0-9_.-]{1,64}/[A-Za-z0-9_.-]{1,120}", ref
    ):
        raise DocError("bad_request", "bad agent")
    return backend.agent(ref).card


def _chunks(path: Path) -> Iterator[bytes]:
    with open(path, "rb") as handle:
        while piece := handle.read(_PIECE):
            yield piece


def attach(
    rt: Any,
    backend: Any,
    ref: str,
    doc: str,
    *,
    with_file: bool,
    original: bool,
    actor: Any,
) -> dict:
    """Put the document into the agent's upload folder and remember that it was given."""
    ident = doc_id(doc)
    card = card_of(backend, ref)
    refuse_card(card)
    limit = rt.settings.get("attach_max_mb") * MB
    with rt.stage.scope() as made:
        staged, forced = rt.archive.stage_for_attach(
            ident, with_file=with_file, original=original, max_bytes=limit
        )
        made.extend(s.path for s in staged)
        source = rt.archive.require("show").id
        batch, delivered = None, []
        for item in staged:
            done = backend.upload(card.ref, item.name, _chunks(item.path), item.bytes, batch, actor)
            batch = done.dir
            delivered.append({"rel": done.rel, "bytes": done.bytes, "mime": done.mime})
    rels = [f["rel"] for f in delivered]
    rev = rt.links.add(card.ref, source, ident, by=_ORIGIN[actor.surface], files=rels)
    rt.journal("documents.attached", {"ref": card.ref, "id": ident}, card.ref)
    rt.links_changed(rev, card.ref)
    kinds = {s.kind for s in staged}
    mode = "text+file" if kinds == {"text", "file"} else kinds.pop()
    return {
        "batch": batch,
        "files": delivered,
        "token": token(ident),
        "forced_file": forced,
        "links_rev": rev,
        "mode": mode,
    }


def unlink(rt: Any, ref: str, doc: str) -> int:
    source = rt.archive.require("show").id
    rev = rt.links.remove(ref, source, doc_id(doc))
    rt.links_changed(rev, ref)
    return rev


def _pretty(name: str) -> str:
    words = re.sub(r"[\s_.-]+", " ", os.path.splitext(name)[0]).strip()
    return (words[:1].upper() + words[1:])[:200] or "Document"


def _group_name(backend: Any, card: Any) -> str:
    if not card.group_id:
        return ""
    groups = backend.groups().groups
    return next((g.name for g in groups if g.id == card.group_id), "")


def preview(rt: Any, backend: Any, ref: str, path: Any, *, actor: Any) -> dict:
    """What the person confirms before filing: the file, its sha256 and suggestions."""
    rt.archive.require("upload")
    card = card_of(backend, ref)
    refuse_card(card)
    info = files(rt).hash(card, _path(path), actor)
    title = _pretty(info["name"])
    return {
        "name": plain(info["name"], 200),
        "bytes": info["bytes"],
        "mime": info["mime"],
        "sha256": info["sha256"],
        "suggestion": {
            "title": title,
            "tags": rt.archive.suggest_tags(_group_name(backend, card)),
            "correspondent": "",
            "document_type": "",
        },
        "duplicate": rt.archive.duplicate(title),
    }


def _path(value: Any) -> str:
    if not isinstance(value, str) or not 0 < len(value) <= 1024:
        raise DocError("bad_request", "bad path")
    return value


def send(rt: Any, backend: Any, ref: str, body: dict, *, actor: Any) -> dict:
    """File the file whose sha256 the person saw. `body` holds path, sha256 and the fields."""
    rt.archive.require("upload")
    path, sha = _path(body.get("path")), body.get("sha256")
    if not isinstance(sha, str) or not _SHA.fullmatch(sha):
        raise DocError("bad_request", "bad sha256")
    meta = postmeta_from(body, name="file", mime="application/octet-stream")
    card = card_of(backend, ref)
    refuse_card(card)
    with rt.stage.scope() as made:
        dest = rt.stage.new(".send")
        made.append(dest)
        info = files(rt).pull(card, path, dest, expect_sha=sha, actor=actor)
        named = postmeta_from(body, name=info["name"], mime=info["mime"])
        task = rt.archive.upload(dest, dataclasses.replace(meta, name=named.name, mime=named.mime))
    rt.journal("documents.sent", {"ref": card.ref, "task": task}, card.ref)
    return {
        "task_id": task,
        "status": "pending",
        "bytes": info["bytes"],
        "mime": info["mime"],
        "sha12": sha[:12],
    }


def agent_files(rt: Any, backend: Any, ref: str, *, actor: Any) -> dict:
    """The files of an agent one may want to file: its outbox, and what it was given."""
    card = card_of(backend, ref)
    found = [
        {"path": f".actl/outbox/{f.name}", "name": f.name, "bytes": f.size, "from": "outbox"}
        for f in backend.outbox(card.ref)
    ]
    source = rt.archive.source()
    entries = rt.links.of(card.ref, source.id) if source else []
    rels = list(dict.fromkeys(rel for e in entries for rel in e.get("files", [])))[:20]
    try:
        refuse_card(card)
        sizes = files(rt).check(card, rels, actor)
    except DocError:
        sizes = {}
    for rel in rels:
        row = sizes.get(rel, {})
        name = os.path.basename(rel)
        found.append({"path": rel, "name": name, "bytes": row.get("bytes"), "from": "attached"})
    return {"files": found}
