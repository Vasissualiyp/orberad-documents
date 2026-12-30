"""What core's plugin check says, what the plugin registers, and the web's settings route."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from orberad.testing import plugins, web

from orberad_documents import sources
from orberad_documents.settings import SCHEMA

ROOT = Path(__file__).resolve().parents[1]
STANDIN = "orberad_documents.testing.standin:STANDIN"


def test_the_manifest_and_the_tree():
    assert plugins.contract(ROOT) == []


def boot(tmp_path, monkeypatch, config="", *, trees=(ROOT,), standin=True):
    home = plugins.home_with(list(trees), tmp_path / "boot")
    if config:
        (home / "config" / "config.toml").write_text(config)
    if standin:
        monkeypatch.setenv("ORBERAD_CONTRIB", STANDIN)
    return plugins.boot_with(list(trees), home=home)


def test_what_is_registered(tmp_path, monkeypatch):
    booted = boot(tmp_path, monkeypatch, '[plugins.documents]\nsource = "bridge"\n')
    status = {e.id: e.status for e in booted.report}
    assert status["documents"] == "ok", booted.report
    points = booted.points
    assert [s.id for s in points.items(sources.POINT)] == ["bridge"]
    assert booted.services.version("documents.archive") == "1.0"
    routes = [r for r in points.items("core.routes") if r.path.startswith("/api/x/documents/")]
    assert len(routes) == 14 and all(r.policy.role == "owner" for r in routes)
    assert "doc" in [r.prefix for r in points.items("core.refs")]
    assert "documents.file" in [o.op for o in points.items("core.node_ops")]
    assert "documents_read" in [t.name for t in points.items("core.mcp_tools")]
    assert booted.services.require("documents.archive").status()["source"] == "bridge"


def test_without_the_bridge(tmp_path, monkeypatch):
    booted = boot(tmp_path, monkeypatch, standin=False)
    assert {e.id: e.status for e in booted.report}["documents"] == "ok"
    assert booted.services.require("documents.archive").status()["source"] is None


def test_disabled(tmp_path, monkeypatch):
    booted = boot(tmp_path, monkeypatch, '[plugins]\ndisabled = ["documents"]\n')
    assert not [t for t in booted.points.items("core.mcp_tools") if t.name.startswith("documents")]
    assert booted.services.get("documents.archive") is None


def test_with_the_real_bridge(tmp_path, monkeypatch, bridge_tree, request):
    fake = request.getfixturevalue("fake_bridge")
    fake.area("docs", "orberad_documents.testing.fake_docs")
    config = '[plugins.documents]\nsource = "bridge"\n' + fake.config_toml()
    booted = boot(tmp_path, monkeypatch, config, trees=(ROOT, bridge_tree), standin=False)
    from orberad_documents.model import Query

    found = booted.services.require("documents.archive").list(Query())
    assert len(found["docs"]) == 12


FILE_ONLY = {
    "source": "bridge",
    "out_dirs": ["/"],
    "agent_tools": True,
    "attach_max_mb": 100,
    "send_max_mb": 200,
    "agent_text_chars": 60000,
}


@pytest.mark.parametrize("args", [("--fixture",), ()], ids=["fixture", "real"])
def test_the_web_refuses_every_file_only_setting(tmp_path, args):
    """What picks a source or a folder, or lets more out, is the config file's alone; on the
    fixture server and on a real one."""
    assert {k for k, r in SCHEMA["properties"].items() if r.get("x-file-only")} == set(FILE_ONLY)
    home = plugins.home_with(ROOT, tmp_path / "settings")
    env = {"ORBERAD_HOME": str(home), "ORBERAD_CONTRIB": STANDIN}
    with web.ServerProcess(*args, env=env) as server:
        http = web.pair(server.url, server.pair_link)

        def save(values: dict) -> int:
            body = {"via": "click", "owner": "documents", "values": values}
            return http.post("/api/settings", body).status

        for key, value in FILE_ONLY.items():
            assert save({key: value}) == 400, key
        assert save({"thumb_cache_mb": 7}) == 200
        held = http.get("/api/settings").json()["values"]["documents"]
        assert held == {"thumb_cache_mb": 7}
        assert http.get("/api/x/documents/status").json()["source"] is None


def test_the_flag_comes_from_the_config_file_only(tmp_path, monkeypatch):
    import json

    from orberad_documents import runtime

    home = plugins.home_with(ROOT, tmp_path / "boot")
    overlay = {"v": 1, "rev": 1, "items": {"documents": {"agent_tools": True, "source": "bridge"}}}
    (home / "state").mkdir(parents=True, exist_ok=True)
    (home / "state" / "settings.json").write_text(json.dumps(overlay))
    plugins.boot_with(ROOT, home=home)
    assert runtime.current().settings.get("agent_tools") is False
    assert runtime.current().settings.get("source") == ""


@pytest.mark.parametrize("flag", [True, False])
def test_the_flag_in_the_file(tmp_path, monkeypatch, flag):
    from orberad_documents import runtime

    boot(tmp_path, monkeypatch, f"[plugins.documents]\nagent_tools = {str(flag).lower()}\n")
    assert runtime.current().settings.get("agent_tools") is flag


def test_the_readme_names_every_setting_and_its_pictures_are_there():
    text = (ROOT / "README.md").read_text("utf-8")
    assert not [key for key in SCHEMA["properties"] if f"| `{key}` |" not in text]
    pictures = re.findall(r"docs/screenshots/[a-z-]+\.png", text)
    assert pictures and all((ROOT / name).is_file() for name in pictures)


def test_the_browser_code_is_whole(tmp_path, monkeypatch):
    """The bundle core serves names files that are there, and every import of them too."""
    booted = boot(tmp_path, monkeypatch)
    [bundle] = [b for b in booted.points.items("core.assets") if b.owner == "documents"]
    static = Path(bundle.directory)
    assert all((static / name).is_file() for name in (*bundle.entries, *bundle.css))
    for script in static.rglob("*.js"):
        for target in re.findall(r"(?:from |import\()'(\.[^']+)'", script.read_text("utf-8")):
            assert (script.parent / target).is_file(), (script.name, target)
