"""A person typed `@doc:ID` into a message to an agent: that gives it the document.

`agent.sent` names the tokens of the message as it was sent, which includes data that other
resolvers appended (titles written by anybody). So a token links only when core also asked our
resolver about it just before, which core does for the person's own words alone.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any

from orberad.kernel.errors import OrberadError

from .model import DocError, doc_id

_WINDOW_S = 30.0
_MAX = 10


class Typed:
    def __init__(self) -> None:
        self._seen: deque[tuple[float, str]] = deque(maxlen=100)
        self._lock = threading.Lock()

    def note(self, ident: str) -> None:
        with self._lock:
            self._seen.append((time.monotonic(), ident))

    def take(self, ident: str) -> bool:
        """True once for each noting that is still fresh."""
        with self._lock:
            for entry in self._seen:
                if entry[1] == ident and time.monotonic() - entry[0] <= _WINDOW_S:
                    self._seen.remove(entry)
                    return True
        return False


def _from_a_person(data: dict) -> bool:
    text = str(data.get("text") or "")
    return (
        data.get("surface") == "web"
        and bool(data.get("device"))
        and not data.get("from")
        and not text.startswith("[orberad-message")
    )


def _ids(data: dict) -> list[str]:
    found = []
    for ref in data.get("refs") or ():
        kind, _, ident = str(ref).partition(":")
        ident = ident.rstrip(".:/-")
        if kind == "doc" and ident not in found:
            found.append(ident)
    return found[:_MAX]


def link_message(rt: Any, typed: Typed, event: Any) -> None:
    """Handle `agent.sent`."""
    if not event.scope or not _from_a_person(event.data):
        return
    wanted = [i for i in _ids(event.data) if typed.take(i)]
    if not wanted:
        return
    source = rt.archive.source()
    if source is None:
        return
    for ident in wanted:
        try:
            if rt.links.has(event.scope, source.id, doc_id(ident)):
                continue
            rev = rt.links.add(event.scope, source.id, ident, by="message")
        except (DocError, OrberadError, OSError) as error:
            rt.log.warning("could not link a document: %s", type(error).__name__)
            continue
        rt.links_changed(rev, event.scope)
