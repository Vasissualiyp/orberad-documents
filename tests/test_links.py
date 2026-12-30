"""The links of documents to agents."""

from __future__ import annotations

import pytest
from orberad.kernel.store import JsonStore

from orberad_documents import links as module
from orberad_documents.links import Links
from orberad_documents.model import DocError

A, B = "box1/fake-0a1b2c3d4e5f", "box1/fake-ffffffffffff"


class Clock:
    def __init__(self):
        self.t = 1_893_456_000.0  # 2030

    def now(self):
        self.t += 1
        return self.t


@pytest.fixture
def links(tmp_path):
    return Links(JsonStore(tmp_path / "links.json"), Clock())


def test_add_merges_and_orders(links):
    first = links.add(A, "bridge", "101", by="web", files=["a"])
    links.add(A, "bridge", "102", by="cli")
    assert links.add(A, "bridge", "101", by="web", files=["b", "a"]) > first
    got = links.of(A, "bridge")
    assert [e["id"] for e in got] == ["101", "102"]
    assert got[0]["files"] == ["a", "b"]
    assert links.of(A, "other") == []


def test_remove_index_all_and_forget(links):
    links.add(A, "bridge", "101", by="web")
    links.add(B, "bridge", "101", by="web")
    assert links.index("bridge") == {"101": [A, B]}
    rev = links.all("bridge")["rev"]
    assert links.remove(A, "bridge", "999") == rev
    links.remove(A, "bridge", "101")
    assert links.index("bridge") == {"101": [B]} and not links.has(A, "bridge", "101")
    links.forget_agent(B)
    assert links.all("bridge")["agents"] == {}


def test_caps(links, monkeypatch):
    monkeypatch.setattr(module, "MAX_PER_AGENT", 3)
    monkeypatch.setattr(module, "MAX_FILES", 2)
    for i in range(5):
        links.add(A, "bridge", str(i), by="web")
    assert [e["id"] for e in links.of(A, "bridge")] == ["4", "3", "2"]
    links.add(A, "bridge", "4", by="web", files=["a", "b", "c"])
    assert links.of(A, "bridge")[0]["files"] == ["b", "c"]


@pytest.mark.parametrize("ref", ["fake-0a1b", "", None, "box1/a/b", "bad host/x"])
def test_bad_agent(links, ref):
    with pytest.raises(DocError):
        links.add(ref, "bridge", "101", by="web")


def test_bad_origin_and_id(links):
    with pytest.raises(DocError):
        links.add(A, "bridge", "101", by="mcp")
    with pytest.raises(DocError):
        links.add(A, "bridge", "a/b", by="web")


def test_a_corrupt_file_is_set_aside(tmp_path):
    path = tmp_path / "links.json"
    path.write_text("{not json")
    links = Links(JsonStore(path), Clock())
    assert links.index("bridge") == {}
    assert list(tmp_path.glob("links.json.corrupt*"))
    links.add(A, "bridge", "101", by="web")
    assert links.has(A, "bridge", "101")
