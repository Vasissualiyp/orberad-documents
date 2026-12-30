"""An agent's files, here or on another machine."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import pytest
from agentctl_core.kernel.errors import Refused
from agentctl_core.kernel.paths import Paths
from agentctl_core.model.types import Actor

from actl_documents import hostfiles, nodeop, sendpolicy
from actl_documents.hostfiles import AgentFiles, refuse_card
from actl_documents.model import DocError
from actl_documents.settings import Settings
from helpers import record

KEY = "fake-0a1b2c3d4e5f"
WEB = Actor("web", human=True)


@dataclass
class Card:
    host: str
    key: str = KEY
    sub: bool = False
    state: str = "idle"
    host_stale: bool = False

    @property
    def ref(self) -> str:
        return f"{self.host}/{self.key}"


class Remote:
    """A node call that runs the node op of "another machine" in this process."""

    def __init__(self, paths, settings):
        self.paths, self.settings = paths, settings
        self.calls, self.error, self.between = [], None, lambda payload: None

    def __call__(self, host, op, payload, timeout):
        self.calls.append(payload)
        assert op == nodeop.OP
        if self.error:
            raise self.error
        self.between(payload)
        return nodeop.handle(
            {**payload, "from": "box1"}, paths=self.paths, own=host, settings=self.settings
        )


@pytest.fixture
def setup(agent_folder, monkeypatch):
    monkeypatch.setattr(hostfiles, "CHUNK", 100)
    paths = Paths.from_env()
    paths.ensure()
    record(paths, f"box1/{KEY}", agent_folder.work)
    record(paths, "box2/fake-ffffffffffff", agent_folder.work)
    settings = Settings({}, lambda: {})
    remote = Remote(paths, settings)
    files = AgentFiles(own_host="box1", paths=paths, settings=settings, node_call=remote)
    return files, remote, agent_folder


LOCAL, FAR = Card("box1"), Card("box2", "fake-ffffffffffff")


@pytest.mark.parametrize("card", [LOCAL, FAR], ids=["here", "far"])
def test_check_hash_pull(setup, tmp_path, card):
    files, _, folder = setup
    body = (folder.work / "report.pdf").read_bytes()
    sha = hashlib.sha256(body).hexdigest()
    checked = files.check(card, ["report.pdf", "fifo"], WEB)
    assert checked["report.pdf"]["ok"] and checked["fifo"]["why"] == sendpolicy.R_NOTREG
    assert files.hash(card, "report.pdf", WEB) == {
        "name": "report.pdf",
        "bytes": len(body),
        "mime": "application/pdf",
        "sha256": sha,
    }
    dest = tmp_path / "got"
    info = files.pull(card, "report.pdf", dest, expect_sha=sha, actor=WEB)
    assert dest.read_bytes() == body and info["sha256"] == sha
    assert dest.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("card", [LOCAL, FAR], ids=["here", "far"])
def test_refusals_and_a_changed_file_leave_nothing(setup, tmp_path, card):
    files, _, _ = setup
    dest = tmp_path / "got"
    for path, sha, kind in (
        ("report.pdf", "0" * 64, "changed"),
        (".env", "0" * 64, "refused"),
    ):
        with pytest.raises(DocError) as error:
            files.pull(card, path, dest, expect_sha=sha, actor=WEB)
        assert error.value.kind == kind and not dest.exists()
    with pytest.raises(DocError) as error:
        files.hash(card, "gone.pdf", WEB)
    assert error.value.message == sendpolicy.R_MISSING


def test_the_far_file_is_read_in_pieces(setup, tmp_path):
    files, remote, folder = setup
    body = (folder.work / "report.pdf").read_bytes()
    files.pull(FAR, "report.pdf", tmp_path / "got", expect_sha=_sha(body), actor=WEB)
    reads = [c for c in remote.calls if c["mode"] == "read"]
    assert len(reads) == -(-len(body) // 100)
    assert all(c["actor"]["human"] for c in reads)


def _sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


@pytest.mark.parametrize("change", ["size", "content"])
def test_a_file_changed_during_the_read(setup, tmp_path, change):
    files, remote, folder = setup
    path = folder.work / "report.pdf"
    body = path.read_bytes()

    def between(payload):
        if payload["mode"] == "read" and payload["offset"] == 100:
            new = body + b"x" if change == "size" else body[:150] + b"#" + body[151:]
            path.write_bytes(new)

    remote.between = between
    dest = tmp_path / "got"
    with pytest.raises(DocError) as error:
        files.pull(FAR, "report.pdf", dest, expect_sha=_sha(body), actor=WEB)
    assert error.value.kind in ("changed", "refused") and not dest.exists()


@pytest.mark.parametrize(
    ("raised", "text"),
    [
        (Refused("host_down", "x"), "the machine of this agent is offline"),
        (Refused("unsupported", "x"), "the documents plugin is not installed on box2"),
        (Refused("internal", "/home/alice/secret"), "the machine of this agent did not answer"),
    ],
)
def test_a_machine_that_cannot(setup, raised, text):
    files, remote, _ = setup
    remote.error = raised
    with pytest.raises(DocError) as error:
        files.hash(FAR, "report.pdf", WEB)
    assert error.value.message == text


def test_what_a_far_machine_answers_is_not_trusted(setup):
    files, _, _ = setup
    files._call = lambda *a: {"info": {"ok": True, "bytes": -1, "mime": "text/x-evil"}}
    with pytest.raises(DocError):
        files.hash(FAR, "report.pdf", WEB)
    files._call = lambda *a: {"paths": {"a": {"ok": False, "why": "/etc/passwd said no"}}}
    assert files.check(FAR, ["a"], WEB)["a"]["why"] == sendpolicy.R_NOTREG


@pytest.mark.parametrize(
    ("card", "text"),
    [
        (Card("box1", sub=True), "a subagent cannot take files"),
        (Card("box1", state="dead"), "the agent has ended"),
        (Card("box1", host_stale=True), "the machine of this agent is offline"),
    ],
)
def test_cards_that_take_no_files(card, text):
    with pytest.raises(DocError) as error:
        refuse_card(card)
    assert error.value.message == text and error.value.kind == "refused"
