"""Browser tests: a real server process (fixture backend) with the plugin in `[plugins] paths`,
the stand-in bridge over the synthetic data, and an agent folder for the files to send."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from agentctl_core.testing import browser

pytest.importorskip("playwright.sync_api")

sys.path.insert(0, str(Path(__file__).parent))  # for `ui` and `support`

import ui
from support import SOURCE, Server, serve


def pytest_collection_modifyitems(items):
    here = Path(__file__).parent
    for item in items:
        if here in item.path.parents:
            item.add_marker(pytest.mark.e2e)


@pytest.fixture(scope="module", autouse=True)
def one_browser():
    """One browser a module; a test may then open a second page beside the first."""
    with browser.shared_browsers():
        yield


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("ACTL_HOME", str(tmp_path / "server"))
    running, work, home = serve(tmp_path, SOURCE)
    with running:
        yield Server(running, work, home)


@pytest.fixture
def bare_server(tmp_path, monkeypatch):
    """No document source is set."""
    monkeypatch.setenv("ACTL_HOME", str(tmp_path / "server"))
    running, work, home = serve(tmp_path, "")
    with running:
        yield Server(running, work, home)


@pytest.fixture
def desktop(server):
    with ui.opened(server, ui.DESKTOP) as page:
        yield page


@pytest.fixture
def phone(server):
    with ui.opened(server, ui.PHONE) as page:
        yield page
