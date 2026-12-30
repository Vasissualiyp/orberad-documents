"""The fleet tool: the rate, the caller and the constant refusal."""

from __future__ import annotations

from types import SimpleNamespace

from orberad_documents import agentview, mcptool
from orberad_documents.sentlink import Typed

A = "box1/fake-0a1b2c3d4e5f"


def tool(world, **settings):
    rt = SimpleNamespace(archive=world.archive, settings=SimpleNamespace(values=lambda: settings))
    return mcptool.Reads(rt).handle


def caller(ref):
    return SimpleNamespace(ref=ref)


def test_given_and_withheld(world):
    world.links.add(A, "bridge", "101", by="web")
    read = tool(world)
    assert read({"ref": "@doc:101"}, caller(A))["doc"]["id"] == "101"
    withheld = {"error": agentview.WITHHELD, "note": agentview.DATA_NOTE}
    assert read({"ref": "@doc:101"}, caller(None)) == withheld
    assert read({"ref": "@doc:102"}, caller(A)) == withheld
    assert read({}, caller(None))["docs"] == []


def test_the_rate_is_per_caller(world):
    read = tool(world)
    for _ in range(mcptool.RATE[0]):
        read({}, caller(A))
    assert read({}, caller(A)) == {"error": mcptool.TOO_MANY}
    assert read({}, caller("box1/fake-ffffffffffff"))["docs"] == []


def test_the_resolver_notes_the_person_and_names_no_title():
    typed = Typed()
    found = mcptool.resolver(typed)
    got = found.resolve("101")
    assert found.prefix == "doc" and got["label"] == "document 101"
    assert "documents_read" in got["instruction"] and "@doc:101" in got["instruction"]
    assert typed.take("101") and not typed.take("101")
