"""Every route over core's web pipeline, with the fixture backend and the stand-in bridge."""

from __future__ import annotations

import pytest
from orberad.kernel.errors import Refused

from helpers import record
from orberad_documents import web
from orberad_documents.bridge import OUTDATED
from orberad_documents.testing import data
from orberad_documents.testing.standin import StandinBridge, StandinClient
from web_server import BASE, REFS, Api

TARGET = REFS["unseen"]


def test_status_and_reading(api):
    status = api.get("status")
    assert status["source"] == "bridge" and status["agent_tools"] is False
    assert "upload" in status["caps"]
    found = api.get("docs?q=cleaning")
    assert [d["id"] for d in found["docs"]] == ["101"] and found["docs"][0]["agents"] == []
    assert api.get("docs?tag=bills")["total"] == 1
    assert api.get("docs?ids=101,102&limit=1")["total"] == 2
    assert api.get("docs?linked=1")["docs"] == []
    assert api.get("meta")["tags"][0]["name"] == "home"
    assert api.get("docs/101")["doc"]["content_len"] == 2000
    assert api.get("docs/101/text?offset=10&limit=20")["text"] == data.TEXTS["101"][10:30]
    assert api.get("docs/999", 404)["code"] == "not_found"
    assert api.get("docs?limit=0", 400)["code"] == "bad_request"
    assert api.get("docs/101/text?limit=x", 400)["code"] == "bad_request"
    assert api.get("tasks/nothing", 404)["code"] == "not_found"


class OldBridge(StandinBridge):
    """The bridge before it passed on a verb's own switches."""

    def register(self, api):
        api.services.provide("command-bridge.client", StandinClient(), version="1.0")


def test_an_older_bridge_is_named_as_the_reason():
    api = Api(bridge=OldBridge())
    try:
        for path in ("status", "docs", "docs/101"):
            found = api.get(path)
            assert found["source"] is None and found["why"] == OUTDATED, path
        body = {"agent": TARGET, "confirm": True}
        assert api.post("docs/101/attach", body, 409)["error"] == OUTDATED
    finally:
        api.stop()


def test_the_thumbnail(api):
    reply = api.owner.get(BASE + "docs/101/thumb")
    assert reply.status == 200 and reply.body == data.png_bytes()
    assert reply.headers["content-type"] == "image/png"
    assert reply.headers["x-content-type-options"] == "nosniff"
    assert reply.headers["content-disposition"] == "inline"


def test_a_viewer_sees_nothing(api):
    viewer = api.server.session(role="viewer")
    for method, template, _, _ in web.ROUTES:
        path = template.replace("{id}", "101").replace("{task_id}", "task-1")
        if method == "GET":
            reply = viewer.get(BASE + path)
        else:
            reply = viewer.post(BASE + path, {"via": "click"})
        assert reply.status == 403, (method, path, reply.status)


def test_attach(api):
    done = api.post("docs/101/attach", {"agent": TARGET, "with_file": True, "confirm": True})
    assert done["token"] == "@doc:101" and done["forced_file"] is False
    rels = [f["rel"] for f in done["files"]]
    assert rels[0].endswith("/document-101.txt") and rels[1].endswith(".pdf")
    assert rels[0].split("/")[-2] == done["batch"] == rels[1].split("/")[-2]
    held = api.get(f"links?agent={TARGET}")["agents"][TARGET]
    assert [(e["id"], e["by"], e["files"]) for e in held] == [("101", "web", rels)]
    assert api.get("docs/101")["agents"] == [TARGET]
    assert api.get("docs?linked=1")["docs"][0]["id"] == "101"
    events = {e["name"]: e for e in api.lines("journal")}
    assert events["documents.attached"]["data"] == {"ref": TARGET, "id": "101"}
    assert events["documents.links"]["data"]["refs"] == [TARGET]
    line = [e for e in api.lines("audit") if e["action"] == "documents.attach"][-1]
    assert line["target"] == TARGET
    assert set(line["args"]) == {"bytes", "files", "mode"} and line["args"]["mode"] == "text+file"
    assert list(api.rt.stage.root.iterdir()) == []
    listed = api.get(f"agents/files?agent={TARGET}")["files"]
    assert {f["from"] for f in listed} == {"outbox", "attached"}
    card = api.backend.agent(TARGET).card
    assert api.rt.links.has(card.ref, "bridge", "101")
    api.post("unlink", {"agent": TARGET, "id": "101"})
    assert api.get("links")["agents"] == {}


def test_attach_needs_confirm_a_person_and_an_agent(api):
    path = "docs/101/attach"
    assert api.post(path, {"agent": TARGET}, 400)["code"] == "bad_request"
    assert api.post(path, {"agent": TARGET, "confirm": "yes"}, 400)["code"] == "bad_request"
    api.post(path, {"agent": TARGET, "confirm": True, "with_file": 1}, 400)
    api.post(path, {"agent": TARGET, "confirm": True, "extra": 1}, 400)
    api.post(path, {"agent": "nonsense", "confirm": True}, 400)
    api.post(path, {"agent": "box1/claude-nothing", "confirm": True}, 404)
    reply = api.owner.post(BASE + path, {"agent": TARGET, "confirm": True})
    assert reply.status == 403 and reply.json()["code"] == "human_only"
    assert api.owner.post(BASE + "unlink", {"agent": TARGET, "id": "101"}).status == 403
    assert not [e for e in api.client.calls if e[0] == "docs.file"]


@pytest.mark.parametrize(
    ("who", "text"),
    [
        ("subagent", "a subagent cannot take files"),
        ("dead", "the agent has ended"),
        ("stale", "the machine of this agent is offline"),
    ],
)
def test_agents_that_cannot_take_files(api, who, text):
    for path, body in (
        ("docs/101/attach", {"confirm": True}),
        ("agents/check", {"paths": ["a.pdf"]}),
        ("agents/preview", {"path": "a.pdf"}),
    ):
        got = api.post(path, {"agent": REFS[who], **body}, 409)
        assert got["code"] == "refused" and got["error"] == text
    assert api.get("links")["agents"] == {}


def test_too_large(monkeypatch):
    monkeypatch.setenv("ORBERAD_HOST_NAME", "box1")
    server = Api({"source": "bridge", "attach_max_mb": 1})
    try:
        body = {"agent": TARGET, "confirm": True, "with_file": True}
        got = server.post("docs/109/attach", body, 413)
        assert got["error"] == "document too large to attach (limit 1 MB)"
        assert server.get("links")["agents"] == {}
        assert list(server.rt.stage.root.iterdir()) == []
    finally:
        server.stop()


def test_a_refusal_of_core_during_the_upload(api, monkeypatch):
    def full(*args):
        raise Refused("quota", "the upload folder is full")

    monkeypatch.setattr(api.backend, "upload", full)
    body = {"via": "click", "agent": TARGET, "confirm": True}
    reply = api.owner.post(BASE + "docs/101/attach", body)
    assert reply.status >= 400 and reply.json()["error"] == "the upload folder is full"
    assert api.get("links")["agents"] == {}
    assert list(api.rt.stage.root.iterdir()) == []


def test_the_rates():
    assert dict(web._RATES) == {
        "documents": 240,
        "documents-attach": 10,
        "documents-send": 6,
        "documents-check": 60,
    }


def test_without_a_source(monkeypatch):
    monkeypatch.setenv("ORBERAD_HOST_NAME", "box1")
    server = Api({})
    try:
        nothing = {"source": None, "why": "no document source is set"}
        for path in ("docs", "meta", "docs/101", "docs/101/text", "docs/101/thumb", "links"):
            assert server.get(path) == nothing, path
        assert server.get("tasks/task-1") == nothing
        assert server.get("status")["source"] is None
        for path, body in (
            ("docs/101/attach", {"agent": TARGET, "confirm": True}),
            ("unlink", {"agent": TARGET, "id": "101"}),
            ("agents/check", {"agent": TARGET, "paths": ["a"]}),
            ("agents/preview", {"agent": TARGET, "path": "a"}),
            ("agents/send", {"agent": TARGET, "path": "a", "sha256": "", "title": "t"}),
        ):
            sent = {**body, "confirm": True} if path == "agents/send" else body
            assert server.post(path, sent, 409)["code"] == "not_configured", path
        assert server.client.calls == []
    finally:
        server.stop()


def test_check_takes_at_most_twenty_paths(api):
    for bad in ([], "a", [1], ["a"] * 21, [""]):
        api.post("agents/check", {"agent": TARGET, "paths": bad}, 400)


def test_checks_spend_only_their_own_rate(api, tmp_path):
    record(api.server.booted.paths, TARGET, tmp_path)
    for _ in range(60):
        api.post("agents/check", {"agent": TARGET, "paths": ["a.pdf"]})
    api.post("agents/check", {"agent": TARGET, "paths": ["a.pdf"]}, 429)
    api.post("unlink", {"agent": TARGET, "id": "101"})


def test_a_card_without_a_record(api):
    got = api.post("agents/check", {"agent": TARGET, "paths": ["a.pdf"]}, 404)
    assert got["error"] == "no such agent"


def test_the_badge(api):
    record = type("Record", (), {"host": "box1", "key": TARGET.split("/")[1]})()
    assert web.badge(api.rt, record) is None
    api.rt.links.add(TARGET, "bridge", "101", by="web")
    api.rt.links.add(TARGET, "bridge", "102", by="web")
    assert web.badge(api.rt, record) == {"n": 2}
    assert api.client.calls == []
