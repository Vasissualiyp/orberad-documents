"""A web server in a thread with the plugin, a stand-in bridge and the fixture backend."""

from __future__ import annotations

import json
from typing import Any

from orberad.testing.web import InProcessServer
from orberad.web.fixture import FixtureBackend, agent_refs

from orberad_documents import contributor, runtime
from orberad_documents.testing.standin import StandinBridge

BASE = "/api/x/documents/"
REFS = agent_refs()


class Api:
    """The server and its owner session; `get` and `post` check the status and give the JSON."""

    def __init__(self, documents: dict | None = None, bridge: Any = None) -> None:
        settings = {"source": "bridge"} if documents is None else documents
        self.backend = FixtureBackend(seed=0)
        self.server = InProcessServer(
            [bridge or StandinBridge(), contributor],
            backend=self.backend,
            settings={"plugins": {"documents": settings}},
        )
        self.rt = runtime.current()
        self.client: Any = self.server.booted.services.require("command-bridge.client")
        self.owner = self.server.session()

    def get(self, path: str, status: int = 200, session: Any = None) -> Any:
        reply = (session or self.owner).get(BASE + path)
        assert reply.status == status, (path, reply.status, reply.body)
        return reply.json()

    def post(self, path: str, body: dict | None = None, status: int = 200, session: Any = None):
        sent = {"via": "click", **(body or {})}
        reply = (session or self.owner).post(BASE + path, sent)
        assert reply.status == status, (path, reply.status, reply.body)
        return reply.json()

    def lines(self, folder: str) -> list[dict]:
        """The lines of the journal ("journal") or the audit log ("audit")."""
        paths = self.server.booted.paths
        if folder == "audit":
            files = [paths.state_dir / "auth" / "audit.jsonl"]
        else:
            files = sorted(paths.journal_dir.glob("*"))
        found = []
        for file in files:
            if file.is_file():
                found += [json.loads(line) for line in file.read_text().splitlines() if line]
        return found

    def stop(self) -> None:
        self.server.stop()
