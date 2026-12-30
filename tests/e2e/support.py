"""The server of the browser tests and what it is made of. (Not in conftest.py: a test must be
able to import it by a name of its own.)"""

from __future__ import annotations

from pathlib import Path

from orberad.kernel.paths import Paths
from orberad.testing import plugins, web
from orberad.web.fixture import agent_refs

from orberad_documents.testing import data

ROOT = Path(__file__).resolve().parents[2]
STANDIN = "orberad_documents.testing.standin:STANDIN"
REFS = agent_refs()
AGENT = REFS["unseen"]  # done, with outbox files; box1 is this machine


class Server:
    def __init__(self, running: web.ServerProcess, work: Path, home: Path) -> None:
        self.running, self.url, self.work, self.home = running, running.url, work, home
        self.http = web.pair(running.url, running.pair_link)

    def link(self, **extra) -> str:
        return self.http.post("/api/pair", {"via": "click", **extra}).json()["link"]

    def get(self, path: str) -> dict:
        reply = self.http.get("/api/x/documents/" + path)
        assert reply.status == 200, (path, reply.body, self.running.stderr)
        return reply.json()

    def post(self, path: str, body: dict) -> dict:
        reply = self.http.post("/api/x/documents/" + path, {"via": "click", **body})
        assert reply.status == 200, (path, reply.body, self.running.stderr)
        return reply.json()

    def give(self, doc: str, agent: str = AGENT) -> None:
        self.post(f"docs/{doc}/attach", {"agent": agent, "confirm": True})

    def given(self, agent: str = AGENT) -> list[str]:
        found = self.get(f"links?agent={agent}")
        return [e["id"] for e in found.get("agents", {}).get(agent, [])]


def agent_folder(tmp_path: Path) -> Path:
    """The folder of the agent the files are sent from: its outbox holds what the fixture names."""
    work = tmp_path / "work"
    (work / ".orberad" / "outbox").mkdir(parents=True)
    (work / "report.pdf").write_bytes(data.pdf_bytes(2))
    (work / ".env").write_text("A=1\n")
    (work / ".orberad" / "outbox" / "report.md").write_text("# Report\n\nalice\n")
    (work / ".orberad" / "outbox" / "results.csv").write_text("name,value\nalice,1\n")
    return work


def record(paths, ref: str, cwd: Path) -> None:
    """A record of an agent of this machine, as core keeps one (the fixture's agents have none)."""
    from orberad.model.agent import Agent
    from orberad.model.records import RecordStore

    host, key = ref.split("/")
    RecordStore(paths, host=host).create(Agent(key=key, host=host, kind="fake", cwd=str(cwd)))


def serve(tmp_path: Path, config: str, *, trees=(ROOT,), env=None):
    home = plugins.home_with(list(trees), tmp_path / "server")
    (home / "config" / "config.toml").write_text(config)
    work = agent_folder(tmp_path)
    record(Paths.from_env({"ORBERAD_HOME": str(home)}), AGENT, work)
    (tmp_path / "archive").mkdir()
    environment = {
        "ORBERAD_HOME": str(home),
        "ORBERAD_CONTRIB": STANDIN,
        "ORBERAD_DOCUMENTS_STANDIN_STATE": str(tmp_path / "archive"),
        "ORBERAD_HOST_NAME": "box1",
        **(env or {}),
    }
    return web.ServerProcess("--fixture", "--seed", "0", env=environment), work, home


SOURCE = '[plugins.documents]\nsource = "bridge"\n'
