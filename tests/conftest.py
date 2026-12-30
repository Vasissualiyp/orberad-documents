"""Shared by all tests: core's isolation, where the bridge is, a stand-in bridge, an archive over
it and an agent folder for the send policy. A fresh clone needs core (with its dev extra) and no
PYTHONPATH."""

from __future__ import annotations

import os
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _checkout() -> Path | None:
    """The command-bridge checkout ORBERAD_BRIDGE names, else the one beside this clone."""
    named = os.environ.get("ORBERAD_BRIDGE") or ROOT.parent / "orberad-command-bridge"
    path = Path(named).expanduser().resolve()
    return path if (path / "src").is_dir() else None


BRIDGE = _checkout()
NO_BRIDGE = (
    "This test needs the command-bridge plugin: clone orberad-command-bridge beside this clone, "
    "or set ORBERAD_BRIDGE."
)
sys.path[:0] = [str(t / "src") for t in (ROOT, BRIDGE) if t]

pytest_plugins = ["orberad.testing.isolation"]

from orberad.kernel.clock import SystemClock  # noqa: E402 - the path is set above
from orberad.kernel.store import JsonStore  # noqa: E402

from helpers import KEY_HEADER, ODT, UPLOAD, _put, zip_bytes  # noqa: E402
from orberad_documents.archive import Archive  # noqa: E402
from orberad_documents.bridge import BridgeSource  # noqa: E402
from orberad_documents.links import Links  # noqa: E402
from orberad_documents.stage import Stage, ThumbCache  # noqa: E402
from orberad_documents.testing import data  # noqa: E402
from orberad_documents.testing.standin import StandinClient  # noqa: E402

if BRIDGE:
    from orberad_command_bridge.testing.pytest_plugin import fake_bridge  # noqa: F401


@pytest.fixture
def bridge_tree() -> Path:
    if BRIDGE is None:
        pytest.skip(NO_BRIDGE)
    return BRIDGE


@pytest.fixture(autouse=True)
def own_records(monkeypatch):
    """Core keeps the records context of the first ORBERAD_HOME it saw; each test has its own."""
    from orberad.agents import records

    monkeypatch.setattr(records, "_current", None)


@pytest.fixture
def standin(tmp_path) -> StandinClient:
    return StandinClient(tmp_path / "standin")


@dataclass
class Bridge:
    """One way of being command-bridge.client: `mode(verb, mode)` makes the program fail."""

    name: str
    client: object
    mode: object


@pytest.fixture(params=["standin", "real"])
def bridge_kind(request, standin):
    if request.param == "standin":
        return Bridge("standin", standin, standin.mode)
    request.getfixturevalue("bridge_tree")
    fake = request.getfixturevalue("fake_bridge")
    fake.area("docs", "orberad_documents.testing.fake_docs")
    return Bridge("real", fake.client(), fake.mode)


@dataclass
class World:
    archive: Archive
    client: StandinClient
    links: Links
    stage: Stage
    thumbs: ThumbCache
    settings: dict = field(default_factory=dict)


@pytest.fixture
def world(tmp_path, standin) -> World:
    settings = {"source": "bridge"}
    links = Links(JsonStore(tmp_path / "plugin-state" / "links.json"), SystemClock())
    stage = Stage(tmp_path / "cache" / "stage")
    thumbs = ThumbCache(tmp_path / "cache" / "thumbs", 1024 * 1024)
    source = BridgeSource(lambda: standin)
    archive = Archive(
        sources=lambda: [source],
        settings=lambda: settings,
        links=links,
        stage=stage,
        thumbs=thumbs,
    )
    return World(archive, standin, links, stage, thumbs, settings)


@dataclass
class Folder:
    work: Path
    outside: Path
    exports: Path
    state: Path
    key: str = "fake-0a1b2c3d4e5f"

    def subject(self, cwd: Path | str | None = None):
        from orberad_documents.sendpolicy import Subject

        return Subject(self.key, str(self.work if cwd is None else cwd), str(self.state))


@pytest.fixture
def api(monkeypatch):
    """The plugin in a web server with the fixture backend; its agents are on box1."""
    from web_server import Api

    monkeypatch.setenv("ORBERAD_HOST_NAME", "box1")
    found = Api()
    yield found
    found.stop()


@pytest.fixture
def agent_folder(tmp_path) -> Folder:
    """A git repository with every kind of file the send policy has an opinion on."""
    work, outside, exports = tmp_path / "work", tmp_path / "outside", tmp_path / "exports"
    folder = Folder(work, outside, exports, tmp_path / "state")
    _put(work / ".git" / "config", b"[core]\n")
    _put(outside / "secret.pdf", data.pdf_bytes(1))
    _put(exports / "letter.pdf", data.pdf_bytes(1))
    files = {
        "report.pdf": data.pdf_bytes(2),
        "notes.md": b"# Notes\n\nplain text\n",
        "table.csv": b"a,b\n1,2\n",
        "photo.png": data.png_bytes(),
        "slides.pptx": zip_bytes({"[Content_Types].xml": b"<x/>", "ppt/slide1.xml": b"<x/>"}),
        "doc.odt": zip_bytes({"mimetype": ODT.encode()}),
        "fake.pdf": b"only text\n",
        "renamed.txt": data.pdf_bytes(1),
        ".env": b"A=1\n",
        "id_ed25519": b"x\n",
        "server.key": b"x\n",
        "notes_secret.txt": b"x\n",
        "key.txt": b"a\n" + KEY_HEADER + b"\nabc\n",
        "empty.pdf": b"",
        "bomb.odt": zip_bytes({"mimetype": b"A" * (1 << 20)}, compress=zipfile.ZIP_DEFLATED),
        ".ssh/x.pdf": data.pdf_bytes(1),
        UPLOAD: b"text of a document\n",
        ".orberad/outbox/summary.pdf": data.pdf_bytes(1),
        ".orberad/other/x.pdf": data.pdf_bytes(1),
    }
    for name, body in files.items():
        _put(work / name, body)
    with open(work / "big.pdf", "wb") as handle:  # sparse, one MiB over the default limit
        handle.write(b"%PDF-1.4\n")
        handle.truncate(51 * 1024 * 1024)
    os.mkfifo(work / "fifo")
    (work / "dir").mkdir()
    (work / "link-out.pdf").symlink_to(outside / "secret.pdf")
    (work / "linkdir").symlink_to(outside, target_is_directory=True)
    (work / "inside-link.pdf").symlink_to(work / "report.pdf")
    os.link(outside / "secret.pdf", work / "hard.pdf")
    return folder
