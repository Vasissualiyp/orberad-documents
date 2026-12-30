"""The data of the plugin: documents, queries, errors and the parsers that build them.

The JSON form of every dataclass is `agentctl_core.model.codec.to_dict`; the parsers accept that
form back from a source. They are tolerant about optional keys and strict about ids.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from agentctl_core.kernel.text import safe_name

ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
TOKEN_RE = re.compile(r"(?<![\w@])@docs?:([A-Za-z0-9_.-]{1,64})")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ERROR_KINDS = (
    "bad_request",
    "not_found",
    "not_configured",
    "unavailable",
    "refused",
    "too_large",
    "changed",
    "archive",
    "unsupported",
)

_ID_CHARS = re.compile(r"[A-Za-z0-9_.-]")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
_REF_PREFIXES = ("@doc:", "@docs:", "doc:")
_MALFORMED = "the archive sent a malformed answer"


class DocError(Exception):
    """Every error of the plugin. The message is for people and never holds document content."""

    def __init__(self, kind: str, message: str, **extra: Any) -> None:
        if kind not in ERROR_KINDS:
            raise ValueError(f"unknown error kind: {kind}")
        super().__init__(message)
        self.kind, self.message, self.extra = kind, message, extra


def doc_id(value: Any) -> str:
    """The id as a string, or DocError("bad_request")."""
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if isinstance(value, str) and ID_RE.fullmatch(value):
        return value
    raise DocError("bad_request", "bad document id")


def parse_ref(text: str) -> str | None:
    """ "@doc:101", "@docs:101", "doc:101" or "101" give "101"; anything else gives None."""
    if not isinstance(text, str):
        return None
    for prefix in _REF_PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix) :]
            break
    return text if ID_RE.fullmatch(text) else None


def tokens(text: str, limit: int = 10) -> list[str]:
    """Distinct ids of the @doc: tokens of a text, in order of appearance."""
    found: list[str] = []
    for match in TOKEN_RE.finditer(text or ""):
        if len(found) >= limit:
            break
        if _ID_CHARS.match(text, match.end()):
            continue  # longer than an id can be: not the document its first 64 characters name
        doc = match[1].rstrip(".")  # a full stop that ends a sentence is not part of the id
        if doc and doc not in found:
            found.append(doc)
    return found


def plain(value: Any, n: int) -> str:
    """Display text: control characters become a space, stripped, at most n characters."""
    return _CONTROL.sub(" ", str(value or "")).strip()[:n]


def token(doc: str) -> str:
    return f"@doc:{doc}"


@dataclass(frozen=True)
class Named:
    id: str
    name: str
    colour: str = ""  # "#rrggbb" or ""


@dataclass(frozen=True)
class DocRow:
    id: str
    title: str
    correspondent: Named | None = None
    document_type: Named | None = None
    tags: tuple[Named, ...] = ()
    created: str = ""  # YYYY-MM-DD or ""
    added: str = ""
    modified: str = ""  # keys the thumbnail cache
    pages: int | None = None
    mime: str = ""
    original_name: str = ""
    size: int | None = None  # bytes of the stored file
    url: str = ""  # http(s) only


@dataclass(frozen=True)
class DocFull(DocRow):
    content_len: int = 0  # characters of text; 0 = no text
    notes_n: int = 0
    custom_fields: tuple[tuple[str, str], ...] = ()
    has_archive: bool = False


@dataclass(frozen=True)
class Query:
    q: str = ""
    tags: tuple[str, ...] = ()
    correspondent: str = ""
    type: str = ""
    date_from: str = ""
    date_to: str = ""
    ids: tuple[str, ...] = ()
    cursor: str = ""
    limit: int = 25


@dataclass(frozen=True)
class DocPage:
    docs: tuple[DocRow, ...]
    as_of: str = ""
    stale: dict[str, str] | None = None  # {"since", "error"}
    next: str | None = None
    total: int | None = None


@dataclass(frozen=True)
class DocText:
    id: str
    text: str
    truncated: bool = False


@dataclass(frozen=True)
class FileInfo:
    bytes: int
    mime: str
    name: str = ""


@dataclass(frozen=True)
class Meta:
    tags: tuple[Named, ...] = ()
    correspondents: tuple[Named, ...] = ()
    types: tuple[Named, ...] = ()
    stale: dict[str, str] | None = None


@dataclass(frozen=True)
class PostMeta:
    title: str
    name: str
    mime: str
    tags: tuple[str, ...] = ()
    correspondent: str = ""
    document_type: str = ""
    created: str = ""
    create_missing_tags: bool = False


@dataclass(frozen=True)
class TaskState:
    id: str
    status: str  # "pending" | "started" | "success" | "failure"
    document_id: str | None = None
    error: str = ""


# Parsers of what a source sends.


def named_from(value: Any) -> Named | None:
    """A {"id", "name", "colour"} object, or a bare name; None when there is nothing to show."""
    if isinstance(value, str):
        value = {"id": value, "name": value}
    if not isinstance(value, Mapping):
        return None
    name = plain(value.get("name"), 100)
    if not name:
        return None
    ident = value.get("id")
    colour = str(value.get("colour") or "")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
        colour = ""
    return Named(plain(name if ident is None else ident, 100), name, colour)


def named_list(value: Any, limit: int) -> tuple[Named, ...]:
    items = value if isinstance(value, (list, tuple)) else ()
    return tuple(filter(None, map(named_from, items)))[:limit]


def _count(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def _day(value: Any) -> str:
    return value if isinstance(value, str) and DATE_RE.fullmatch(value) else ""


def _link(value: Any) -> str:
    url = plain(value, 2000)
    return url if url.lower().startswith(("http://", "https://")) and " " not in url else ""


def _row_fields(d: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(d, Mapping):
        raise DocError("archive", _MALFORMED)
    try:
        ident = doc_id(d.get("id"))
    except DocError:
        raise DocError("archive", _MALFORMED) from None
    title = plain(d.get("title"), 200)
    if not title:
        raise DocError("archive", _MALFORMED)
    return {
        "id": ident,
        "title": title,
        "correspondent": named_from(d.get("correspondent")),
        "document_type": named_from(d.get("document_type")),
        "tags": named_list(d.get("tags"), 20),
        "created": _day(d.get("created")),
        "added": plain(d.get("added"), 40),
        "modified": plain(d.get("modified"), 40),
        "pages": _count(d.get("pages")),
        "mime": plain(d.get("mime"), 100).lower(),
        "original_name": plain(d.get("original_name"), 200),
        "size": _count(d.get("size")),
        "url": _link(d.get("url")),
    }


def row_from(d: Mapping[str, Any]) -> DocRow:
    return DocRow(**_row_fields(d))


def full_from(d: Mapping[str, Any]) -> DocFull:
    return DocFull(
        **_row_fields(d),
        content_len=_count(d.get("content_len")) or 0,
        notes_n=_count(d.get("notes_n")) or 0,
        custom_fields=_custom_fields(d.get("custom_fields")),
        has_archive=d.get("has_archive") is True,
    )


def _custom_fields(value: Any) -> tuple[tuple[str, str], ...]:
    found = []
    for item in value if isinstance(value, (list, tuple)) else ():
        pair = (item.get("name"), item.get("value")) if isinstance(item, Mapping) else item
        if isinstance(pair, (list, tuple)) and len(pair) == 2 and plain(pair[0], 80):
            found.append((plain(pair[0], 80), plain(pair[1], 200)))
    return tuple(found[:20])


# Parsers of what a person sends.


def _bad(message: str) -> DocError:
    return DocError("bad_request", message)


def _first(params: Mapping[str, Any], *keys: str) -> Any:
    """The first value given under any of the names; a list (HTTP query) gives its first item."""
    for key in keys:
        value = params.get(key)
        if isinstance(value, (list, tuple)):
            value = value[0] if value else None
        if value is not None and value != "":
            return value
    return None


def _field(value: Any, name: str, n: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > n:
        raise _bad(f"bad {name}")
    return plain(value, n)


def _strings(value: Any, name: str, count: int, n: int) -> tuple[str, ...]:
    if value is None or value == "":
        return ()
    items = [value] if isinstance(value, str) else value
    if not isinstance(items, (list, tuple)) or len(items) > count:
        raise _bad(f"bad {name}")
    found: list[str] = []
    for item in items:
        text = _field(item, name, n)
        if not text:
            raise _bad(f"bad {name}")
        if text not in found:
            found.append(text)
    return tuple(found)


def _date(value: Any, name: str) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, str) and DATE_RE.fullmatch(value):
        try:
            date.fromisoformat(value)
            return value
        except ValueError:
            pass
    raise _bad(f"bad {name}, use YYYY-MM-DD")


def _ids(value: Any) -> tuple[str, ...]:
    parts: list[Any] = []
    for item in [value] if isinstance(value, (str, int)) else value or ():
        parts.extend(item.split(",") if isinstance(item, str) else [item])
    found = tuple(dict.fromkeys(doc_id(part) for part in parts if part != ""))
    if len(found) > 100:
        raise _bad("too many ids")
    return found


def _limit(value: Any) -> int:
    if value is None:
        return 25
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,3}", value):
        value = int(value)
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 100:
        return value
    raise _bad("bad limit")


def query_from(params: Mapping[str, Any]) -> Query:
    """From an HTTP query (lists of strings) or from CLI arguments."""
    return Query(
        q=_field(_first(params, "q"), "search text", 200),
        tags=_strings(params.get("tag") or params.get("tags"), "tag", 10, 64),
        correspondent=_field(_first(params, "correspondent"), "correspondent", 100),
        type=_field(_first(params, "type"), "type", 100),
        date_from=_date(_first(params, "from", "date_from"), "from date"),
        date_to=_date(_first(params, "to", "date_to"), "to date"),
        ids=_ids(params.get("ids")),
        cursor=_field(_first(params, "cursor"), "cursor", 200),
        limit=_limit(_first(params, "limit")),
    )


def postmeta_from(body: Mapping[str, Any], *, name: str, mime: str) -> PostMeta:
    """What the person typed in the send sheet, checked."""
    raw = body.get("title")
    title = plain(raw, 201) if isinstance(raw, str) else ""
    if not title:
        raise _bad("a title is required")
    if len(title) > 200:
        raise _bad("the title is too long")
    create = body.get("create_missing_tags", False)
    if not isinstance(create, bool):
        raise _bad("bad create_missing_tags")
    return PostMeta(
        title=title,
        name=safe_name(name),
        mime=mime,
        tags=_strings(body.get("tags"), "tags", 20, 64),
        correspondent=_field(body.get("correspondent"), "correspondent", 100),
        document_type=_field(body.get("document_type"), "type", 100),
        created=_date(body.get("created"), "date"),
        create_missing_tags=create,
    )
