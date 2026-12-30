"""The node operation: modes, actor rules, and that only this machine's record counts."""

from __future__ import annotations

import base64
import hashlib

import pytest
from agentctl_core.kernel.errors import Refused
from agentctl_core.kernel.paths import Paths

from actl_documents import nodeop, sendpolicy
from actl_documents.settings import Settings
from helpers import record

REF = "box1/fake-0a1b2c3d4e5f"
PERSON = {"surface": "web", "human": True, "agent": None, "role": "owner"}
AGENT = {"surface": "mcp", "human": False, "agent": "box1/fake-ffffffffffff", "role": "owner"}


@pytest.fixture
def ask(agent_folder):
    paths = Paths.from_env()
    paths.ensure()
    record(paths, REF, agent_folder.work)
    settings = Settings({}, lambda: {})

    def call(mode, actor=PERSON, ref=REF, **payload):
        sent = {"mode": mode, "ref": ref, "actor": actor, "from": "box2", **payload}
        return nodeop.handle(sent, paths=paths, own="box1", settings=settings)

    return call


def test_check_hash_read(ask, agent_folder):
    found = ask("check", paths=["report.pdf", ".env"])["paths"]
    assert found["report.pdf"]["ok"] and found[".env"] == {"ok": False, "why": sendpolicy.R_SECRET}
    body = (agent_folder.work / "report.pdf").read_bytes()
    info = ask("hash", path="report.pdf")["info"]
    assert info["sha256"] == hashlib.sha256(body).hexdigest() and info["bytes"] == len(body)
    got = ask("read", path="report.pdf", offset=5, length=7, size=len(body))
    assert base64.b64decode(got["data"]) == body[5:12] and got["size"] == len(body)
    assert ask("hash", path=".env")["info"] == {"ok": False, "why": sendpolicy.R_SECRET}


def code(call) -> str:
    with pytest.raises(Refused) as error:
        call()
    return error.value.code


def test_an_agent_may_not_hash_or_read(ask):
    assert code(lambda: ask("hash", actor=AGENT, path="report.pdf")) == "denied"
    assert code(lambda: ask("read", actor=AGENT, path="report.pdf")) == "denied"
    assert code(lambda: ask("hash", actor=None, path="report.pdf")) == "denied"
    liar = {**AGENT, "human": True}
    assert code(lambda: ask("hash", actor=liar, path="report.pdf")) == "denied"


def test_an_unknown_agent_or_another_machine(ask):
    for ref in ("box1/fake-000000000000", "box2/fake-0a1b2c3d4e5f", "nonsense", None):
        assert code(lambda ref=ref: ask("check", ref=ref, paths=["a"])) == "not_found"


@pytest.mark.parametrize(
    ("mode", "payload"),
    [
        ("odd", {}),
        ("check", {"paths": []}),
        ("check", {"paths": ["a"] * 21}),
        ("check", {"paths": [1]}),
        ("hash", {}),
        ("read", {"path": "report.pdf", "offset": -1, "length": 1, "size": 10}),
        ("read", {"path": "report.pdf", "offset": 0, "length": 0, "size": 10}),
        ("read", {"path": "report.pdf", "offset": 0, "length": nodeop.CHUNK + 1, "size": 10}),
    ],
)
def test_bad_requests(ask, mode, payload):
    assert code(lambda: ask(mode, **payload)) == "bad_request"


def test_a_size_that_no_longer_holds(ask):
    with pytest.raises(Refused) as error:
        ask("read", path="report.pdf", offset=0, length=4, size=3)
    assert str(error.value) == sendpolicy.R_NOTREG
