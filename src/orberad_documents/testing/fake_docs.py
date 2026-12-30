"""The area `docs` of the bridge's fake program, over the synthetic data set.

`handle` returns an envelope, or an envelope and bytes for a download. What uploads change is kept
in `docs.json` of the fake's state directory.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from . import data

try:  # the bridge plugin ships the error its fake program understands
    from orberad_command_bridge.testing import FakeError
except ImportError:  # until it does
    from .standin import FakeError

VERBS: dict[str, dict[str, Any]] = {
    "list": {"ttl": 60},
    "show": {"ttl": 300},
    "text": {"ttl": 300},
    "meta": {"ttl": 600},
    "thumb": {"output": "bytes"},
    "file": {"output": "bytes", "original": True},
    "upload": {"write": True, "input": "bytes"},
    "task": {},
}
_FULL_ONLY = ("content_len", "notes_n", "custom_fields", "has_archive")


def handle(
    verb: str, request: dict, upload: bytes | None = None, state: Path | None = None
) -> dict | tuple[dict, bytes]:
    """One call of `docs.<verb>`. `state` defaults to ORBERAD_FAKE_BRIDGE_STATE."""
    params = request.get("params") or {}
    store = _Store(state)
    if verb == "list":
        return _list(params, store)
    if verb == "show":
        return {"ok": True, "as_of": data.AS_OF, "doc": _find(params, store)}
    if verb == "text":
        return _text(params, store)
    if verb == "meta":
        return {
            "ok": True,
            "tags": data.TAGS,
            "correspondents": data.CORRESPONDENTS,
            "types": data.TYPES,
        }
    if verb == "thumb":
        doc = _find(params, store)
        return {"ok": True, "mime": "image/png", "name": f"{doc['id']}.png"}, data.png_bytes()
    if verb == "file":
        return _file(params, store)
    if verb == "upload":
        return _upload(params, request, upload, store)
    if verb == "task":
        return _task(params, store)
    raise FakeError("unsupported", "unknown verb")


class _Store:
    def __init__(self, state: Path | None) -> None:
        root = state or os.environ.get("ORBERAD_FAKE_BRIDGE_STATE")
        self.path = Path(root) / "docs.json" if root else None

    def read(self) -> dict[str, Any]:
        if self.path and self.path.exists():
            return json.loads(self.path.read_text("utf-8"))
        return {"docs": [], "tasks": {}}

    def write(self, value: dict[str, Any]) -> None:
        if self.path is None:
            raise FakeError("upstream", "no state directory")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(value), "utf-8")


def _docs(store: _Store) -> list[dict[str, Any]]:
    return data.DOCS + store.read()["docs"]


def _find(params: dict, store: _Store) -> dict[str, Any]:
    for doc in _docs(store):
        if doc["id"] == str(params.get("id")):
            return doc
    raise FakeError("not_found", "no such document")


def _is(named: dict | None, wanted: str) -> bool:
    return bool(named) and wanted.casefold() in (named["id"].casefold(), named["name"].casefold())


def _matches(doc: dict, params: dict) -> bool:
    words = f"{doc['title']}\n{data.TEXTS.get(doc['id'], '')}".casefold()
    correspondent, kind = params.get("correspondent"), params.get("type")
    return (
        params.get("q", "").casefold() in words
        and all(any(_is(tag, want) for tag in doc["tags"]) for want in params.get("tags", []))
        and (not correspondent or _is(doc["correspondent"], correspondent))
        and (not kind or _is(doc["document_type"], kind))
        and doc["created"] >= params.get("date_from", "")
        and (not params.get("date_to") or doc["created"] <= params["date_to"])
        and (not params.get("ids") or doc["id"] in params["ids"])
    )


def _list(params: dict, store: _Store) -> dict:
    found = [doc for doc in _docs(store) if _matches(doc, params)]
    found.sort(key=lambda doc: (doc["created"], doc["id"]), reverse=True)
    start = int(params.get("cursor") or 0)
    end = start + int(params.get("limit") or 25)
    rows = [{k: v for k, v in doc.items() if k not in _FULL_ONLY} for doc in found[start:end]]
    return {
        "ok": True,
        "as_of": data.AS_OF,
        "docs": rows,
        "next": str(end) if end < len(found) else None,
        "total": len(found),
    }


def _text(params: dict, store: _Store) -> dict:
    doc = _find(params, store)
    text = data.TEXTS.get(doc["id"], "")
    limit = int(params.get("max_chars") or len(text))
    return {"ok": True, "id": doc["id"], "text": text[:limit], "truncated": len(text) > limit}


def _file(params: dict, store: _Store) -> tuple[dict, bytes]:
    doc = _find(params, store)
    if doc["id"] == data.LARGE_ID:
        raise FakeError("upstream", "file too large")
    image = doc["mime"] == "image/jpeg"
    body = data.jpeg_bytes() if image else data.pdf_bytes(doc["pages"] or 1)
    name = doc["original_name"] if params.get("original") else f"{doc['id']}-archived.pdf"
    return {"ok": True, "mime": doc["mime"], "name": name}, body


def _upload(params: dict, request: dict, upload: bytes | None, store: _Store) -> dict:
    if request.get("write") is not True:
        raise FakeError("usage", "a write needs write: true")
    if not upload or not params.get("title"):
        raise FakeError("usage", "a title and the file are required")
    state = store.read()
    ident = f"task-{len(state['tasks']) + 1}"
    state["tasks"][ident] = {"calls": 0, "params": params, "size": len(upload), "doc": None}
    store.write(state)
    return {"ok": True, "task": {"id": ident, "status": "pending"}}


def _task(params: dict, store: _Store) -> dict:
    state = store.read()
    ident = str(params.get("id"))
    task = state["tasks"].get(ident)
    if task is None:
        raise FakeError("not_found", "no such task")
    task["calls"] += 1
    answer: dict[str, Any] = {"id": ident, "status": "pending"}
    if task["calls"] > 1:
        if task["params"]["title"].startswith("FAIL"):
            answer.update(status="failure", error="duplicate document")
        else:
            task["doc"] = task["doc"] or _file_away(state, task)
            answer.update(status="success", document_id=task["doc"])
    store.write(state)
    return {"ok": True, "task": answer}


def _file_away(state: dict, task: dict) -> str:
    """The uploaded file becomes a document with the next free id."""
    params = task["params"]
    ident = str(len(data.DOCS) + len(state["docs"]) + 101)
    known = {tag["name"].casefold(): tag for tag in data.TAGS}
    tags = []
    for name in params.get("tags", []):
        if name.casefold() in known:
            tags.append(known[name.casefold()])
        elif params.get("create_missing_tags"):
            tags.append({"id": name, "name": name, "colour": ""})
    state["docs"].append(
        {
            "id": ident,
            "title": params["title"],
            "correspondent": params.get("correspondent") or None,
            "document_type": params.get("document_type") or None,
            "tags": tags,
            "created": params.get("created") or data.AS_OF[:10],
            "added": data.AS_OF,
            "modified": data.AS_OF,
            "pages": 1,
            "mime": params.get("mime", ""),
            "original_name": params.get("name", ""),
            "size": task["size"],
            "url": f"https://archive.example.com/documents/{ident}/",
            "content_len": 0,
            "notes_n": 0,
            "custom_fields": [],
            "has_archive": False,
        }
    )
    return ident
