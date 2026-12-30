"""The plugin on a real server: real backend, real command-bridge with its fake program, real
tmux and the fake agent. Core's references, card fields, workers and the fleet tool are real."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from orberad.agents import records
from orberad.testing import plugins, web

from orberad_documents import agentview, sendpolicy
from orberad_documents.testing import data
from process_helpers import Mcp, orberad, wait_for

ROOT = Path(__file__).resolve().parents[1]
BASE = "/api/x/documents/"


@pytest.fixture
def server(bridge_tree, real_tmux_bin, request, tmp_path, monkeypatch):
    fake = request.getfixturevalue("fake_bridge")  # there only with the bridge
    fake.area("docs", "orberad_documents.testing.fake_docs")
    home = plugins.home_with([ROOT, bridge_tree], tmp_path / "orberad-server")
    (home / "config" / "config.toml").write_text('[plugins.documents]\nsource = "bridge"\n')
    fake.write_config(home)
    env = {"ORBERAD_HOME": str(home)}
    monkeypatch.setenv("ORBERAD_HOME", str(home))
    with web.ServerProcess(env=env) as running:
        running.http = web.pair(running.url, running.pair_link)
        running.env, running.home, running.fake = env, home, fake
        try:
            yield running
        finally:
            records.context().tmux().kill_server()


def _start(server, work: Path) -> str:
    """An agent of kind fake in `work`; returns its ref."""
    before = _refs(server)
    done = orberad(server.env, "new", "-k", "fake", "-C", str(work), "hello")
    assert done.returncode == 0, done.stderr
    return wait_for(lambda: next(iter(_refs(server) - before), None))


def _refs(server) -> set[str]:
    found = server.http.get("/api/fleet").json()
    return {card["ref"] for card in found["cards"]}


def test_documents_on_a_real_server(server, tmp_path):
    http = server.http

    def get(path: str) -> dict:
        reply = http.get(BASE + path)
        assert reply.status == 200, (path, reply.status, reply.body, server.stderr)
        return reply.json()

    def post(path: str, body: dict, status: int = 200) -> dict:
        reply = http.post(path, {"via": "click", **body})
        assert reply.status == status, (path, reply.status, reply.body, server.stderr)
        return reply.json()

    def card(ref: str) -> dict:
        return http.get(f"/api/agents/{ref}").json()["card"]

    def badge(ref: str) -> int:
        return card(ref)["x"].get("documents", {}).get("n", 0)

    work, other_work = tmp_path / "work", tmp_path / "other"
    for folder in (work, other_work):
        folder.mkdir()
    (work / "report.pdf").write_bytes(data.pdf_bytes(2))
    (work / ".env").write_text("A=1\n")
    mine, other = _start(server, work), _start(server, other_work)

    # search, through the real bridge and its fake program
    assert [d["id"] for d in get("docs?q=cleaning")["docs"]] == ["101"]
    assert http.get(BASE + "docs/101/thumb").body == data.png_bytes()

    # attach: the files arrive in the upload folder, the link is kept, the card shows it
    attached = post(f"{BASE}docs/101/attach", {"agent": mine, "with_file": True, "confirm": True})
    text_file, pdf_file = (work / f["rel"] for f in attached["files"])
    assert text_file.name == "document-101.txt"
    assert text_file.read_text().startswith("Document 101 from your archive")
    assert pdf_file.read_bytes() == data.pdf_bytes(3)
    links = json.loads((server.home / "state" / "plugins" / "documents" / "links.json").read_text())
    assert [e["id"] for e in links["agents"][mine]] == ["101"]
    wait_for(lambda: badge(mine) == 1)
    assert badge(other) == 0

    # the fleet tool: that agent reads it, another one gets the constant refusal
    withheld = {"error": agentview.WITHHELD, "note": agentview.DATA_NOTE}
    reader = Mcp(server.env, mine.split("/")[1])
    stranger = Mcp(server.env, other.split("/")[1])
    try:
        names = {t["name"] for t in reader.ask("tools/list")["tools"]}
        assert "documents_read" in names
        got = reader.read(ref="@doc:101")
        assert got["doc"]["title"] == "Cleaning agreement" and "Three visits" in got["text"], got
        assert stranger.read(ref="@doc:101") == withheld
        assert stranger.read(query="cleaning") == withheld
        assert reader.read(ref="@doc:102") == withheld

        # a person's message with a token hands that document over
        wait_for(lambda: card(mine)["state"] in ("done", "idle"))
        sent = post(f"/api/agents/{mine}/send", {"text": "please read @doc:102."})
        assert sent["refs"] == {"added": ["@doc:102"], "failed": []}
        wait_for(lambda: badge(mine) == 2)
        assert reader.read(ref="@doc:102")["doc"]["id"] == "102"
        assert stranger.read(ref="@doc:102") == withheld

        # withdraw
        post(f"{BASE}unlink", {"agent": mine, "id": "101"})
        wait_for(lambda: badge(mine) == 1)
        assert reader.read(ref="@doc:101") == withheld
        assert text_file.exists()
    finally:
        reader.close()
        stranger.close()

    # check, preview and send a file
    checked = post(f"{BASE}agents/check", {"agent": mine, "paths": ["report.pdf", ".env"]})
    assert checked["paths"]["report.pdf"]["ok"]
    assert checked["paths"][".env"] == {"ok": False, "why": sendpolicy.R_SECRET}
    refused = post(f"{BASE}agents/preview", {"agent": mine, "path": ".env"}, 409)
    assert refused["error"] == sendpolicy.R_SECRET
    shown = post(f"{BASE}agents/preview", {"agent": mine, "path": "report.pdf"})
    body = {
        "agent": mine,
        "path": "report.pdf",
        "sha256": shown["sha256"],
        "title": shown["suggestion"]["title"],
        "tags": shown["suggestion"]["tags"],
        "confirm": True,
    }
    (work / "report.pdf").write_bytes(data.pdf_bytes(3))
    assert post(f"{BASE}agents/send", body, 409)["code"] == "changed"
    assert not [c for c in server.fake.calls() if c["verb"] == "docs.upload"]
    (work / "report.pdf").write_bytes(data.pdf_bytes(2))
    done = post(f"{BASE}agents/send", body)
    upload = [c for c in server.fake.calls() if c["verb"] == "docs.upload"]
    assert len(upload) == 1 and upload[0]["upload_bytes"] == len(data.pdf_bytes(2))
    ends = wait_for(lambda: _ended(get(f"tasks/{done['task_id']}")))
    assert ends == {"id": done["task_id"], "status": "success", "document_id": "113", "error": ""}

    # no title or text of the archive in the logs, the journal or the audit log
    state = server.home / "state"
    kept = [
        f
        for f in state.rglob("*")
        if f.is_file() and ("journal" in f.parts[-2] or "audit" in f.name)
    ]
    assert kept
    written = server.stderr + "".join(f.read_text(errors="replace") for f in kept)
    assert "document-101.txt" in written  # core's own event of an upload is among the lines
    for private in ("Cleaning agreement", "Three visits", "cleaning-agreement"):
        assert private not in written, private

    # the command line is closed to an agent
    inside = orberad({**server.env, "ORBERAD_AGENT": mine.split("/")[1]}, "documents", "ls")
    assert inside.returncode == 3 and "Cleaning agreement" not in inside.stdout


def _ended(task: dict) -> dict | None:
    return task if task["status"] in ("success", "failure") else None
