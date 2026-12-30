"""The planner's kind `doc`, with and without the planner."""

from __future__ import annotations

import sys
import types
from dataclasses import dataclass
from typing import Any

from orberad_documents import plannerkind


def test_without_the_planner(world, monkeypatch):
    monkeypatch.setitem(sys.modules, "orberad_planner", None)
    assert plannerkind.item_kind(world.archive) is None


@dataclass(frozen=True)
class ItemKind:
    kind: str
    label: str
    token: str
    resolve: Any
    source_id: Any
    id_pattern: str
    series: bool
    prompt: Any
    aliases: tuple


def test_with_the_planner(world, monkeypatch):
    for name in ("orberad_planner", "orberad_planner.links"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    kinds = types.ModuleType("orberad_planner.links.kinds")
    kinds.ItemKind = ItemKind
    monkeypatch.setitem(sys.modules, "orberad_planner.links.kinds", kinds)
    kind = plannerkind.item_kind(world.archive)
    assert (kind.kind, kind.token, kind.prompt) == ("doc", "@doc:", None)
    assert kind.source_id() == "bridge"
    assert kind.resolve(["101"])["101"]["title"] == "Cleaning agreement"


def test_resolve(world):
    got = plannerkind.resolve(world.archive, ["101", "999", "bad id"])
    assert got["101"] == {
        "title": "Cleaning agreement",
        "when": "2030-01-22",
        "state": "ok",
        "url": "https://archive.example.com/documents/101/",
    }
    assert got["999"]["state"] == "gone" and got["bad id"]["state"] == "unknown"
    assert len([c for c in world.client.calls if c[0] == "docs.list"]) == 1


def test_resolve_never_raises(world):
    world.client.mode("docs.list", "fail:unavailable")
    assert plannerkind.resolve(world.archive, ["101"])["101"]["state"] == "unknown"
    world.settings["source"] = ""
    assert plannerkind.resolve(world.archive, ["101"])["101"]["state"] == "unknown"
    assert plannerkind.source_id(world.archive) == ""
