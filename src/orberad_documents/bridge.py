"""The source `bridge`: documents of "your assistant", through the bridge area `docs`.

The only module that knows the bridge's shapes. Each method calls exactly one verb.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from orberad.model.codec import to_dict

from .model import (
    DocError,
    DocFull,
    DocPage,
    DocText,
    FileInfo,
    Meta,
    PostMeta,
    Query,
    TaskState,
    doc_id,
    full_from,
    named_list,
    plain,
    row_from,
)

AREA = "docs"
TTL = {"docs.list": 60, "docs.show": 300, "docs.text": 300, "docs.meta": 600}
THUMB_MAX = 512 * 1024
TEXT_MAX_CHARS = 2_000_000
CONTEXT = "documents"  # names the caller in the bridge's audit line

NOT_OFFERED = "your assistant does not offer documents"
OUTDATED = (
    "the command-bridge plugin is too old: version 0.2 or newer is needed "
    "(orberad plugin update command-bridge)"
)
_UNREACHABLE = "your archive cannot be reached right now"
_MALFORMED = "the archive sent a malformed answer"
_BASE_CAPS = ("list", "show", "text", "meta")
_OPTIONAL_CAPS = ("thumb", "file", "upload", "task")
_STATUSES = ("pending", "started", "success", "failure")
_ERRORS = {
    "not_found": ("not_found", "no such document"),
    "not_configured": ("not_configured", NOT_OFFERED),
    "unsupported": ("not_configured", NOT_OFFERED),
    "unavailable": ("unavailable", _UNREACHABLE),
    "upstream": ("unavailable", _UNREACHABLE),
    "lock": ("unavailable", _UNREACHABLE),
    "forbidden": ("refused", "your assistant refused this"),
    "usage": ("archive", "the archive refused the request"),
}
_UPLOAD_REFUSALS = ("usage", "forbidden", "not_found")


def map_error(exc: Exception) -> DocError:
    """A client error as ours. The client's own message is never passed on."""
    kind = getattr(exc, "kind", None)
    if kind == "upstream" and getattr(exc, "message", "") == "file too large":
        return DocError("too_large", "document too large")
    return DocError(*_ERRORS.get(kind, ("unavailable", _UNREACHABLE)))


def _upload_error(exc: Exception) -> DocError:
    """When the archive refuses an upload, the person sees its reason."""
    if getattr(exc, "kind", None) in _UPLOAD_REFUSALS:
        message = plain(getattr(exc, "message", ""), 300)
        return DocError("archive", message or "the archive refused the request")
    return map_error(exc)


def _object(value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise DocError("archive", _MALFORMED)
    return value


def _stale(envelope: Mapping[str, Any]) -> dict[str, str] | None:
    stale = envelope.get("stale")
    if not isinstance(stale, Mapping):
        return None
    return {key: plain(stale.get(key), 40) for key in ("since", "error")}


class BridgeSource:
    id = "bridge"
    label = "Your assistant"

    def __init__(
        self, client_getter: Callable[[], Any], outdated: Callable[[], bool] = lambda: False
    ) -> None:
        self._getter, self._outdated = client_getter, outdated

    def why(self) -> str:
        """The sentence for a person when the source is not available."""
        return OUTDATED if self._outdated() else NOT_OFFERED

    def _client(self) -> Any:
        client = self._getter()
        if client is None:
            raise DocError("not_configured", self.why())
        return client

    def _call(self, verb: str, params: dict, **kwargs: Any) -> Mapping[str, Any]:
        client = self._client()
        try:
            return _object(client.call(verb, params, context_source=CONTEXT, **kwargs))
        except client.Error as error:
            raise map_error(error) from None

    def _fetch(self, verb: str, params: dict, out: Path, max_bytes: int) -> FileInfo:
        client = self._client()
        try:
            envelope = _object(
                client.fetch(verb, params, out=out, max_bytes=max_bytes, context_source=CONTEXT)
            )
        except client.Error as error:
            raise map_error(error) from None
        size = envelope.get("bytes")
        return FileInfo(
            size if isinstance(size, int) else out.stat().st_size,
            plain(envelope.get("mime"), 100).lower(),
            plain(envelope.get("name"), 200),
        )

    def available(self) -> bool:
        client = self._getter()
        return client is not None and bool(client.available(AREA))

    def capabilities(self) -> frozenset[str]:
        caps = set(_BASE_CAPS)
        client = self._getter()
        if client is None:
            return frozenset(caps)
        caps.update(cap for cap in _OPTIONAL_CAPS if client.supports(f"{AREA}.{cap}"))
        if "file" in caps:
            try:
                entry = client.describe()["verbs"][f"{AREA}.file"]
            except client.Error:
                entry = {}
            if entry.get("original") is True:
                caps.add("original")
        return frozenset(caps)

    def list(self, q: Query) -> DocPage:
        params = {key: value for key, value in to_dict(q).items() if value not in ("", [])}
        answer = self._call("docs.list", params, ttl=TTL["docs.list"])
        docs, total, cursor = answer.get("docs"), answer.get("total"), answer.get("next")
        if not isinstance(docs, list):
            raise DocError("archive", _MALFORMED)
        return DocPage(
            docs=tuple(row_from(d) for d in docs[:100]),
            as_of=plain(answer.get("as_of"), 40),
            stale=_stale(answer),
            next=cursor if isinstance(cursor, str) and 0 < len(cursor) <= 200 else None,
            total=total if isinstance(total, int) else None,
        )

    def show(self, doc: str) -> DocFull:
        answer = self._call("docs.show", {"id": doc}, ttl=TTL["docs.show"])
        full = full_from(_object(answer.get("doc")))
        if full.id != doc:
            raise DocError("archive", _MALFORMED)
        return full

    def text(self, doc: str, *, max_chars: int) -> DocText:
        params = {"id": doc, "max_chars": max_chars}
        answer = self._call("docs.text", params, ttl=TTL["docs.text"])
        text = answer.get("text")
        if not isinstance(text, str):
            raise DocError("archive", _MALFORMED)
        truncated = answer.get("truncated") is True or len(text) > max_chars
        return DocText(doc, text[:max_chars], truncated)

    def meta(self) -> Meta:
        answer = self._call("docs.meta", {}, ttl=TTL["docs.meta"])
        return Meta(
            tags=named_list(answer.get("tags"), 1000),
            correspondents=named_list(answer.get("correspondents"), 1000),
            types=named_list(answer.get("types"), 1000),
            stale=_stale(answer),
        )

    def thumb(self, doc: str, out: Path) -> FileInfo:
        return self._fetch("docs.thumb", {"id": doc}, out, THUMB_MAX)

    def file(self, doc: str, out: Path, *, original: bool, max_bytes: int) -> FileInfo:
        return self._fetch("docs.file", {"id": doc, "original": original}, out, max_bytes)

    def upload(self, path: Path, meta: PostMeta) -> str:
        client = self._client()
        try:
            answer = _object(
                client.push("docs.upload", to_dict(meta), path, context_source=CONTEXT)
            )
        except client.Error as error:
            raise _upload_error(error) from None
        task = _object(answer.get("task"))
        ident = plain(task.get("id"), 80)
        if not ident:
            raise DocError("archive", _MALFORMED)
        return ident

    def task(self, task_id: str) -> TaskState:
        task = _object(self._call("docs.task", {"id": task_id}).get("task"))
        status, document = task.get("status"), task.get("document_id")
        if status not in _STATUSES:
            raise DocError("archive", _MALFORMED)
        if document is not None:
            try:
                document = doc_id(document)
            except DocError:
                raise DocError("archive", _MALFORMED) from None
        return TaskState(task_id, status, document, plain(task.get("error"), 300))
