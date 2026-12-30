"""The planner's item kind `doc`: documents pinned to groups show their titles there.

Only when the planner plugin is installed; its item type is imported from it."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .archive import Archive
from .model import ID_RE, DocError, Query, plain


def source_id(archive: Archive) -> str:
    source = archive.source()
    return source.id if source else ""


def resolve(archive: Archive, ids: Sequence[str]) -> dict[str, dict]:
    """One row per id, from one call of the source; never raises."""
    wanted = [i for i in dict.fromkeys(ids) if ID_RE.fullmatch(str(i))][:100]
    unknown = {i: {"title": "", "when": None, "state": "unknown"} for i in ids}
    if not wanted:
        return unknown
    try:
        found = archive.list(Query(ids=tuple(wanted), limit=100))["docs"]
    except DocError:
        return unknown
    rows = {d["id"]: d for d in found}
    out = dict(unknown)
    for ident in wanted:
        doc = rows.get(ident)
        if doc is None:
            out[ident] = {"title": "", "when": None, "state": "gone"}
            continue
        row = {"title": plain(doc["title"], 120), "when": doc["created"] or None, "state": "ok"}
        if doc["url"]:
            row["url"] = doc["url"]
        out[ident] = row
    return out


def item_kind(archive: Archive) -> Any | None:
    try:
        from orberad_planner.links.kinds import ItemKind
    except ImportError:
        return None
    return ItemKind(
        kind="doc",
        label="Document",
        token="@doc:",  # noqa: S106 - a reference prefix, not a secret
        resolve=lambda ids: resolve(archive, ids),
        source_id=lambda: source_id(archive),
        id_pattern=r"^[A-Za-z0-9_.-]{1,64}$",
        series=False,
        prompt=None,
        aliases=("@docs:",),
    )
