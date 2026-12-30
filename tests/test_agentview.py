"""The agent access rule and the fencing of what an agent reads."""

from __future__ import annotations

import json

import pytest

from orberad_documents import agentview
from orberad_documents.testing import data

A, B = "box1/fake-0a1b2c3d4e5f", "box1/fake-ffffffffffff"
NARROW = {"agent_tools": False}
WIDE = {"agent_tools": True}


def read(world, args, caller=A, settings=NARROW):
    return agentview.read(world.archive, caller, args, settings=settings)


@pytest.fixture
def given(world):
    world.links.add(A, "bridge", "101", by="web", files=[".orberad/uploads/x/101.txt"])
    world.links.add(A, "bridge", "107", by="web")
    return world


@pytest.mark.parametrize(
    ("caller", "args"),
    [
        (None, {"ref": "@doc:101"}),
        (B, {"ref": "@doc:101"}),
        (A, {"ref": "@doc:102"}),
        (A, {"ref": "@doc:999"}),
        (A, {"ref": "not a ref"}),
        (A, {"query": "cleaning"}),
        (A, {"ref": "@doc:101", "query": "cleaning"}),
        (None, {"query": "cleaning"}),
    ],
)
def test_one_constant_refusal_and_no_call(given, caller, args):
    got = read(given, args, caller)
    assert got == {"error": agentview.WITHHELD, "note": agentview.DATA_NOTE}
    assert [c for c in given.client.calls if c[0] != "describe"] == []


def test_a_given_document(given):
    got = read(given, {"ref": "@doc:101", "max_chars": 500})
    assert got["doc"]["title"] == "Cleaning agreement"
    assert got["files"] == [".orberad/uploads/x/101.txt"]
    assert got["offset"] == 0 and got["total"] == 2000 and got["more"] is True
    assert got["text"] == agentview.fence(data.TEXTS["101"][:500])
    last = read(given, {"ref": 101, "offset": 1900, "max_chars": 500})
    assert last["more"] is False and last["offset"] == 1900
    assert got["note"] == agentview.DATA_NOTE


def test_hostile_text_is_redacted_and_fenced(given):
    got = read(given, {"ref": "@doc:107"})
    text = json.dumps(got)
    assert "hunter2222" not in text and "a" * 36 not in text
    assert got["text"].startswith("``````\n") and got["text"].endswith("\n``````")


def test_the_list_of_given_documents(given):
    got = read(given, {})
    assert [d["token"] for d in got["docs"]] == ["@doc:107", "@doc:101"]
    assert got["docs"][1]["title"] == "Cleaning agreement" and got["docs"][1]["when"]
    assert set(got["docs"][0]) == {"token", "title", "when"}
    for caller in (B, None, "garbage"):
        assert read(given, {}, caller)["docs"] == []


def test_nobody_given_anything_asks_nothing(world):
    assert read(world, {}, B)["docs"] == []
    assert [c for c in world.client.calls if c[0] != "describe"] == []


def test_wide_access_reads_and_searches(given):
    assert read(given, {"ref": "@doc:102"}, None, WIDE)["doc"]["id"] == "102"
    got = read(given, {"query": "cleaning"}, B, WIDE)
    assert [d["id"] for d in got["docs"]] == ["101"] and "text" not in got["docs"][0]
    assert len(read(given, {"query": "e", "limit": 3}, B, WIDE)["docs"]) == 3
    assert read(given, {"ref": "bad ref"}, B, WIDE)["error"] == "bad document reference"
    assert read(given, {"ref": "@doc:999"}, B, WIDE)["error"] == "no such document"
    assert read(given, {}, B, WIDE)["docs"] == []


def test_without_a_source(given):
    given.settings["source"] = ""
    assert read(given, {"ref": "@doc:101"}) == {"error": agentview.NO_SOURCE}


def test_an_unreachable_archive(given):
    given.client.mode("*", "fail:unavailable")
    given.client.invalidate()
    assert "error" in read(given, {"ref": "@doc:101"})
    got = read(given, {})
    assert "docs" not in got or all(d["title"] == "" for d in got["docs"])


@pytest.mark.parametrize("cut", [500, 1000])
def test_a_secret_across_a_page_border_does_not_pass_in_halves(given, monkeypatch, cut):
    secret = "ghp_" + "Z9" * 18
    text = "word " * 400
    at = cut - 20
    monkeypatch.setitem(data.TEXTS, "101", text[:at] + " " + secret + " " + text[at:])
    pages = [
        read(given, {"ref": "@doc:101", "offset": start, "max_chars": 500})["text"]
        for start in (cut - 500, cut)
    ]
    joined = "".join(page.strip("`\n") for page in pages)
    assert "ghp_" not in joined and "Z9Z9" not in joined
    assert "‹redacted:github›" in joined


def test_a_secret_at_the_cut_of_a_title_is_redacted_whole():
    title = "x" * 190 + " ghp_" + "Z9" * 18
    got = agentview.agent_meta({"id": "1", "title": title})
    assert "ghp_" not in got["title"] and "Z9" not in got["title"]
