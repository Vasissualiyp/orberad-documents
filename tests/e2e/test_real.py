"""The browser on a real server: real backend, real command-bridge with its fake program, real tmux
and the fake agent. Give a document from the page, then file a file of the agent."""

from __future__ import annotations

import pytest
import ui
from orberad.agents import records
from orberad.testing import plugins, web
from playwright.sync_api import expect
from support import ROOT, SOURCE

from orberad_documents.testing import data
from process_helpers import orberad, wait_for


class Real:
    def __init__(self, running: web.ServerProcess) -> None:
        self.running, self.url = running, running.url
        self.http = web.pair(running.url, running.pair_link)

    def link(self) -> str:
        return self.http.post("/api/pair", {"via": "click"}).json()["link"]

    def refs(self) -> set[str]:
        return {card["ref"] for card in self.http.get("/api/fleet").json()["cards"]}


@pytest.fixture
def real(bridge_tree, real_tmux_bin, request, tmp_path, monkeypatch):
    fake = request.getfixturevalue("fake_bridge")  # there only with the bridge
    fake.area("docs", "orberad_documents.testing.fake_docs")
    home = plugins.home_with([ROOT, bridge_tree], tmp_path / "orberad-real")
    (home / "config" / "config.toml").write_text(SOURCE)
    fake.write_config(home)
    env = {"ORBERAD_HOME": str(home)}
    monkeypatch.setenv("ORBERAD_HOME", str(home))
    with web.ServerProcess(env=env) as running:
        try:
            server = Real(running)
            server.env = env
            yield server
        finally:
            records.context().tmux().kill_server()


def test_give_and_file_on_a_real_server(real, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "report.pdf").write_bytes(data.pdf_bytes(2))
    done = orberad(real.env, "new", "-k", "fake", "-C", str(work), "hello")
    assert done.returncode == 0, done.stderr
    ref = wait_for(lambda: next(iter(real.refs()), None))

    with ui.opened(real, ui.DESKTOP) as page:
        ui.documents(page, real)
        ui.card(page, "101").get_by_role("button", name="Actions: Cleaning agreement").click()
        page.get_by_role("menuitem", name="Give to agent…").click()
        page.locator(f'[data-testid="dpick-agent"][data-agent="{ref}"]').click()
        page.get_by_test_id("attach-ok").click()
        ui.toast(page, "Gave 1 file")
        expect(ui.card(page, "101").locator(".dag")).to_be_visible()

        page.goto(real.url.rstrip("/") + "/app/agents")
        badge = page.locator(f'.list [data-ref="{ref}"] .badge').filter(has_text="▤")
        expect(badge).to_contain_text("1")
        ui.shot(page, "real-badge-desktop-light")

        ui.chat_tab(page, real, ref)
        expect(page.get_by_test_id("dtab-given")).to_contain_text("Cleaning agreement")
        ui.shot(page, "real-chattab-desktop-light")
        page.get_by_test_id("dtab-path").fill("report.pdf")
        page.get_by_test_id("dtab-check").click()
        page.get_by_test_id("dsend-ok").click()
        expect(page.get_by_test_id("dsend-progress")).to_have_text("Filed as #113")
    [attached] = work.glob(".orberad/uploads/*/document-101.txt")
    assert attached.read_text().startswith("Document 101 from your archive")
