"""The point `documents.sources`: what a provider of documents looks like.

A source raises `model.DocError` with the kinds of `model.ERROR_KINDS`, nothing else. A method whose
capability the source lacks raises DocError("unsupported", "not offered by this source").
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Protocol

from agentctl_core.kernel.errors import PointError

from .model import DocFull, DocPage, DocText, FileInfo, Meta, PostMeta, Query, TaskState

POINT = "documents.sources"
CAPS = frozenset({"list", "show", "text", "thumb", "file", "original", "meta", "upload", "task"})
REQUIRED_CAPS = frozenset({"list", "show", "text"})
_ID = re.compile(r"[a-z][a-z0-9-]{0,39}")
_METHODS = (
    "available",
    "capabilities",
    "list",
    "show",
    "text",
    "thumb",
    "file",
    "meta",
    "upload",
    "task",
)


class DocumentSource(Protocol):
    id: str
    label: str  # shown in Settings and the status route

    def available(self) -> bool: ...  # cheap; False = behave as "not configured"
    def capabilities(self) -> frozenset[str]: ...
    def list(self, q: Query) -> DocPage: ...
    def show(self, doc: str) -> DocFull: ...
    def text(self, doc: str, *, max_chars: int) -> DocText: ...
    def thumb(self, doc: str, out: Path) -> FileInfo: ...  # <= 512 KiB, webp, png or jpeg
    def file(self, doc: str, out: Path, *, original: bool, max_bytes: int) -> FileInfo: ...
    def meta(self) -> Meta: ...
    def upload(self, path: Path, meta: PostMeta) -> str: ...  # the task id
    def task(self, task_id: str) -> TaskState: ...


def validate(item: Any, owner: str) -> None:
    """The validator of the point; PointError refuses a contribution."""
    ident = getattr(item, "id", None)
    if not isinstance(ident, str) or not _ID.fullmatch(ident):
        raise PointError(f"{POINT}: {owner} contributed a source with a bad id")
    if not isinstance(getattr(item, "label", None), str):
        raise PointError(f"{POINT}: source {ident} has no label")
    for name in _METHODS:
        if not callable(getattr(item, name, None)):
            raise PointError(f"{POINT}: source {ident} has no method {name}")
    caps = frozenset(item.capabilities())
    if not caps <= CAPS or not caps >= REQUIRED_CAPS:
        raise PointError(f"{POINT}: source {ident} has bad capabilities")


def define(points: Any) -> None:
    points.define(POINT, None, key="id", validate=validate, doc="document sources")
