"""Which documents a person gave to which agent (`links.json` of the plugin's state)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from agentctl_core.kernel.clock import Clock, iso
from agentctl_core.kernel.store import JsonStore
from agentctl_core.model.ids import parse_ref, valid_host, valid_key

from .model import DocError, doc_id

BY = ("web", "cli", "message")
MAX_PER_AGENT = 200
MAX_FILES = 20


def _ref(ref: str) -> str:
    if isinstance(ref, str):
        host, key = parse_ref(ref)
        if host is not None and valid_host(host) and valid_key(key):
            return ref
    raise DocError("bad_request", "bad agent")


def _agents(data: dict) -> dict[str, list[dict]]:
    """The stored map, without anything that is not shaped like a link."""
    agents = data.get("agents")
    if not isinstance(agents, dict):
        return {}
    return {
        ref: [
            e
            for e in entries
            if isinstance(e, dict)
            and all(isinstance(e.get(k), str) for k in ("source", "id", "at"))
        ]
        for ref, entries in agents.items()
        if isinstance(entries, list)
    }


def _newest_first(entries: list[dict], source: str) -> list[dict]:
    mine = [e for e in reversed(entries) if e["source"] == source]
    return sorted(mine, key=lambda e: e["at"], reverse=True)


class Links:
    def __init__(self, store: JsonStore, clock: Clock) -> None:
        self._store, self._clock = store, clock

    def add(self, ref: str, source: str, doc: str, *, by: str, files: Sequence[str] = ()) -> int:
        """Give a document to an agent; a second time merges. Returns the new revision."""
        ref, doc = _ref(ref), doc_id(doc)
        if by not in BY:
            raise DocError("bad_request", "bad origin of a link")

        def change(data: dict) -> dict:
            agents = _agents(data)
            entries = agents.get(ref, [])
            old = next((e for e in entries if (e["source"], e["id"]) == (source, doc)), None)
            at, known = iso(clock=self._clock), []
            if old:
                entries.remove(old)
                at, known = max(at, old["at"]), list(old.get("files") or [])
            merged = list(dict.fromkeys([*known, *map(str, files)]))[-MAX_FILES:]
            entries.append({"source": source, "id": doc, "at": at, "by": by, "files": merged})
            agents[ref] = entries[-MAX_PER_AGENT:]
            return {**data, "agents": agents}

        return self._store.update(change)["rev"]

    def remove(self, ref: str, source: str, doc: str) -> int:
        ref, doc = _ref(ref), doc_id(doc)

        def change(data: dict) -> dict | None:
            agents = _agents(data)
            entries = agents.get(ref, [])
            kept = [e for e in entries if (e["source"], e["id"]) != (source, doc)]
            if len(kept) == len(entries):
                return None
            agents[ref] = kept
            if not kept:
                del agents[ref]
            return {**data, "agents": agents}

        return self._store.update(change)["rev"]

    def of(self, ref: str, source: str) -> list[dict]:
        """The agent's links of this source, newest first."""
        ref = _ref(ref)
        return _newest_first(_agents(self._store.read()).get(ref, []), source)

    def has(self, ref: str, source: str, doc: str) -> bool:
        return any(e["id"] == doc for e in self.of(ref, source))

    def index(self, source: str) -> dict[str, list[str]]:
        """Document id to the agents it was given to."""
        found: dict[str, list[str]] = {}
        for ref, entries in sorted(_agents(self._store.read()).items()):
            for entry in entries:
                if entry["source"] == source:
                    found.setdefault(entry["id"], []).append(ref)
        return found

    def all(self, source: str) -> dict[str, Any]:
        data = self._store.read()
        agents = {ref: _newest_first(e, source) for ref, e in _agents(data).items()}
        return {"rev": data["rev"], "agents": {ref: e for ref, e in agents.items() if e}}

    def forget_agent(self, ref: str) -> int:
        ref = _ref(ref)

        def change(data: dict) -> dict | None:
            agents = _agents(data)
            if agents.pop(ref, None) is None:
                return None
            return {**data, "agents": agents}

        return self._store.update(change)["rev"]
