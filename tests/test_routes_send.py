"""Filing a file of an agent into the archive, over the routes."""

from __future__ import annotations

import hashlib
import time
from types import SimpleNamespace

import pytest

from helpers import record
from orberad_documents import actions, sendpolicy
from orberad_documents.testing import data
from web_server import BASE, REFS

TARGET = REFS["unseen"]


@pytest.fixture
def agent(api, agent_folder):
    record(api.server.booted.paths, TARGET, agent_folder.work)
    return agent_folder


def send_body(preview, **more):
    return {
        "agent": TARGET,
        "path": "report.pdf",
        "sha256": preview["sha256"],
        "title": preview["suggestion"]["title"],
        "tags": preview["suggestion"]["tags"],
        "confirm": True,
        **more,
    }


def preview(api, path="report.pdf", status=200):
    return api.post("agents/preview", {"agent": TARGET, "path": path}, status)


def test_check(api, agent):
    got = api.post("agents/check", {"agent": TARGET, "paths": ["report.pdf", ".env"]})["paths"]
    assert got["report.pdf"]["mime"] == "application/pdf"
    assert got[".env"] == {"ok": False, "why": sendpolicy.R_SECRET}


def test_preview_and_send(api, agent):
    shown = preview(api)
    body = (agent.work / "report.pdf").read_bytes()
    assert shown["sha256"] == hashlib.sha256(body).hexdigest()
    assert shown["suggestion"]["title"] == "Report" and shown["duplicate"] is None
    assert "agent" in shown["suggestion"]["tags"]
    done = api.post("agents/send", send_body(shown, created="2030-02-02"))
    assert done["status"] == "pending" and done["sha12"] == shown["sha256"][:12]
    _, params, _ = [c for c in api.client.calls if c[0] == "docs.upload"][-1]
    assert params["title"] == "Report" and params["name"] == "report.pdf"
    assert params["mime"] == "application/pdf" and params["created"] == "2030-02-02"
    assert api.get(f"tasks/{done['task_id']}")["status"] == "pending"
    assert api.get(f"tasks/{done['task_id']}")["document_id"] == "113"
    line = [e for e in api.lines("audit") if e["action"] == "documents.send"][-1]
    assert set(line["args"]) == {"bytes", "mime", "sha12", "task"}
    sent = [e for e in api.lines("journal") if e["name"] == "documents.sent"]
    assert sent[-1]["data"] == {"ref": TARGET, "task": done["task_id"]}
    assert list(api.rt.stage.root.iterdir()) == []


def test_a_duplicate_is_named(api, agent):
    (agent.work / "status-report-draft.pdf").write_bytes(data.pdf_bytes())
    shown = preview(api, "status-report-draft.pdf")
    assert shown["duplicate"] == {"id": "104", "title": "Status report draft"}


def test_a_file_changed_between_check_and_send(api, agent):
    shown = preview(api)
    time.sleep(0.01)
    (agent.work / "report.pdf").write_bytes(data.pdf_bytes(3))
    got = api.post("agents/send", send_body(shown), 409)
    assert got["code"] == "changed" and got["error"] == "the file changed, check again"
    assert not [c for c in api.client.calls if c[0] == "docs.upload"]
    assert list(api.rt.stage.root.iterdir()) == []


@pytest.mark.parametrize("path", [".env", "../outside/secret.pdf", "link-out.pdf", "hard.pdf"])
def test_a_refused_path(api, agent, path):
    got = preview(api, path, 409)
    assert got["code"] == "refused" and got["error"] in sendpolicy.REFUSALS
    body = send_body({"sha256": "0" * 64, "suggestion": {"title": "x", "tags": []}}, path=path)
    got = api.post("agents/send", body, 409)
    assert got["error"] in sendpolicy.REFUSALS
    assert not [c for c in api.client.calls if c[0] == "docs.upload"]


def test_bad_fields(api, agent):
    shown = preview(api)
    for change in (
        {"title": ""},
        {"created": "soon"},
        {"sha256": "nothex"},
        {"tags": "a" * 70},
        {"confirm": False},
        {"create_missing_tags": "yes"},
    ):
        got = api.post("agents/send", send_body(shown, **change), 400)
        assert got["code"] == "bad_request", change
    reply = api.owner.post(BASE + "agents/send", send_body(shown))
    assert reply.status == 403 and reply.json()["code"] == "human_only"
    assert api.owner.post(BASE + "agents/preview", {"agent": TARGET, "path": "a"}).status == 403


def test_the_archive_refuses(api, agent):
    shown = preview(api)
    api.client.mode("docs.upload", "fail:usage")
    got = api.post("agents/send", send_body(shown), 502)
    assert got["code"] == "archive" and got["error"].startswith("stand-in failure")
    assert list(api.rt.stage.root.iterdir()) == []


@pytest.mark.parametrize(
    ("kind", "status", "code"),
    [("forbidden", 502, "archive"), ("upstream", 503, "unavailable")],
)
def test_archive_failures_while_filing(api, agent, kind, status, code):
    shown = preview(api)
    api.client.mode("docs.upload", f"fail:{kind}")
    assert api.post("agents/send", send_body(shown), status)["code"] == code
    assert list(api.rt.stage.root.iterdir()) == []


@pytest.mark.parametrize(("group", "tags"), [("Home", ["home", "agent"]), ("Attic", ["agent"])])
def test_the_group_name_is_suggested_when_the_archive_has_the_tag(api, agent, group, tags):
    card = SimpleNamespace(group_id="g1")
    groups = SimpleNamespace(groups=[SimpleNamespace(id="g1", name=group)])
    name = actions._group_name(SimpleNamespace(groups=lambda: groups), card)
    assert api.rt.archive.suggest_tags(name) == tags


def test_no_title_text_or_name_reaches_journal_or_audit(api, agent):
    api.post("docs/101/attach", {"agent": TARGET, "confirm": True, "with_file": True})
    api.post("docs/107/attach", {"agent": TARGET, "confirm": True})
    shown = preview(api)
    api.post("agents/send", send_body(shown, title="Private words", correspondent="Quiet Co"))
    ours = [e for e in api.lines("journal") if e["name"].startswith("documents.")]
    audit = [e for e in api.lines("audit") if str(e.get("action", "")).startswith("documents.")]
    assert len(ours) >= 4 and len(audit) == 3
    text = repr(ours) + repr(audit)
    secrets = [d["title"] for d in data.DOCS] + [c["name"] for c in data.CORRESPONDENTS[:6]]
    secrets += [
        "Private words",
        "Quiet Co",
        "report.pdf",
        "cleaning-agreement",
        "hunter",
        "Three visits",
    ]
    assert [s for s in secrets if s in text] == []
    # what a browser is sent about links: the revision and nothing else
    points = api.server.booted.points
    frame = next(e for e in points.items("core.sse_events") if e.name == "documents.links")
    for event in ours:
        if event["name"] == "documents.links":
            sent = frame.project(SimpleNamespace(data=event["data"]))
            assert set(sent) == {"rev"}
