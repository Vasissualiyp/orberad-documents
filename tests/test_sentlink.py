"""Only the words of a person link a document."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from orberad_documents import sentlink

A = "box1/fake-0a1b2c3d4e5f"


@pytest.fixture
def rt(world):
    changed = []
    log = SimpleNamespace(warning=lambda *a: None)
    return SimpleNamespace(
        archive=world.archive,
        links=world.links,
        log=log,
        changed=changed,
        links_changed=lambda rev, ref: changed.append(ref),
    )


def send(rt, *ids, typed=True, scope=A, **data):
    noted = sentlink.Typed()
    if typed:
        for ident in ids:
            noted.note(ident)
    data = {"surface": "web", "device": "d1", "text": "look", **data}
    data.setdefault("refs", [f"doc:{i}" for i in ids])
    sentlink.link_message(rt, noted, SimpleNamespace(scope=scope, data=data))
    return sorted(e["id"] for e in rt.links.of(A, "bridge"))


def test_a_persons_token_links(rt):
    assert send(rt, "101", "102") == ["101", "102"]
    assert rt.links.of(A, "bridge")[0]["by"] == "message"
    assert rt.changed == [A, A]
    assert send(rt, "101") == ["101", "102"] and rt.changed == [A, A]


@pytest.mark.parametrize(
    "change",
    [
        {"surface": "cli"},
        {"surface": "mcp"},
        {"device": ""},
        {"from": "box1/fake-ffffffffffff"},
        {"text": "[orberad-message from x] read @doc:101"},
        {"scope": None},
        {"typed": False},
    ],
)
def test_nothing_else_links(rt, change):
    assert send(rt, "101", **change) == []


def test_at_most_ten_and_other_prefixes_are_ignored(rt):
    refs = ["task:1", *[f"doc:{i}" for i in range(101, 115)]]
    assert len(send(rt, *[str(i) for i in range(101, 115)], refs=refs)) == 10


def test_without_a_source_nothing_links(rt, world):
    world.settings["source"] = ""
    noted = sentlink.Typed()
    noted.note("101")
    data = {"surface": "web", "device": "d1", "refs": ["doc:101"]}
    sentlink.link_message(rt, noted, SimpleNamespace(scope=A, data=data))
    assert world.links.index("bridge") == {}


def test_a_noting_goes_stale(monkeypatch):
    typed = sentlink.Typed()
    typed.note("1")
    now = sentlink.time.monotonic()
    monkeypatch.setattr(sentlink.time, "monotonic", lambda: now + 31)
    assert not typed.take("1")
