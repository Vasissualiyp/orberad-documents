"""With the planner installed: documents are a kind of item there, with a "Docs" tab in its page.
The planner is found by `ORBERAD_PLANNER` or beside this clone; without it these tests skip."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

import pytest
import ui
from playwright.sync_api import expect
from support import ROOT, SOURCE, Server, serve

DEMO = "g-demo-project"


# read now: core's test plugin takes ORBERAD_* out of the environment before a test runs
_NAMED = os.environ.get("ORBERAD_PLANNER")


def _planner() -> Path | None:
    named = _NAMED or ROOT.parent / "orberad-planner"
    path = Path(named).expanduser().resolve()
    return path if (path / "plugin.toml").is_file() else None


@pytest.fixture
def both(tmp_path, monkeypatch):
    planner = _planner()
    if planner is None:
        pytest.skip(
            "This test needs the planner plugin: clone orberad-planner beside this clone, "
            "or set ORBERAD_PLANNER."
        )
    monkeypatch.setenv("ORBERAD_HOME", str(tmp_path / "server"))
    running, work, home = serve(tmp_path, SOURCE, trees=(planner, ROOT))
    with running:
        yield Server(running, work, home)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desktop", "phone"])
def test_docs_tab_and_a_pinned_document(both, size, theme):
    pinned = both.http.post(
        f"/api/x/planner/items/{DEMO}",
        {"via": "click", "op": "add", "items": [{"kind": "doc", "id": "101"}]},
    )
    assert pinned.status == 200, (pinned.body, both.running.stderr)
    with ui.opened(both, ui.SIZES[size], theme) as page:
        page.goto(both.url.rstrip("/") + "/app/x/planner")
        page.get_by_test_id("pln-tab-documents").locator("xpath=..").click()
        expect(ui.cards(page)).to_have_count(12)
        expect(page.locator(".pln h1")).to_have_count(1)  # the planner's own, not a second one
        ui.no_sideways_scroll(page)
        ui.shot(page, f"planner-tab-{size}-{theme}")
        ui.card(page, "102").click()
        expect(page.get_by_test_id("doc-preview").locator("h3")).to_contain_text("Electricity")
        page.keyboard.press("Escape")
        page.goto(both.url.rstrip("/") + "/app/groups")
        pill = page.get_by_text("Cleaning agreement").first
        expect(pill).to_be_visible()
        ui.shot(page, f"planner-groups-{size}-{theme}")
        pill.click()
        expect(page.get_by_test_id("doc-preview").locator("h3")).to_have_text("Cleaning agreement")


def _graph(page, server):
    """The Agents page as the graph, at the zoom where pinned items are pills with words."""
    page.evaluate("localStorage.setItem('orberad.view', JSON.stringify('graph'))")
    page.goto(server.url.rstrip("/") + "/app/agents")
    disc = page.locator(f'.graph-svg .gc[data-gid="{DEMO}"] .disc')
    expect(disc).to_be_visible()
    box = disc.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, -1)
    page.wait_for_timeout(100)
    k = page.evaluate("JSON.parse(localStorage.getItem('orberad.graph.view') || 'null')?.k || 1")
    page.mouse.wheel(0, -math.log(1.0 / k) / 0.0015)
    page.wait_for_timeout(600)


def test_a_document_dropped_on_an_agent_opens_the_attach_sheet(both):
    """A document pinned on a group, dragged on the graph onto an agent: the planner's target on
    agents takes only the planner's own kinds, so this plugin's attach sheet opens and the
    planner links nothing. Pinning it on a group stays the planner's."""
    pinned = both.http.post(
        f"/api/x/planner/items/{DEMO}",
        {"via": "click", "op": "add", "items": [{"kind": "doc", "id": "101"}]},
    )
    assert pinned.status == 200, (pinned.body, both.running.stderr)
    with ui.opened(both, ui.DESKTOP) as page:
        _graph(page, both)
        pill = page.locator(
            f'.graph-svg [data-testid="pln-pill"][data-item="doc:101"][data-group="{DEMO}"]'
        )
        expect(pill).to_be_visible()
        node = page.locator(".graph-svg g.nd[data-ref]").first
        ref = node.get_attribute("data-ref")
        ui.drag_start(page, ui.centre(page, pill))
        ui.drag_end(page, ui.centre(page, node))
        sheet = page.get_by_test_id("attach-sheet")
        expect(sheet.get_by_test_id("attach-ok")).to_be_visible()
        ui.shot(page, "planner-drop-on-agent-desktop-light")
        links = both.http.get(f"/api/x/planner/links?agents={ref}")
        assert links.status == 200, links.body
        assert '"doc"' not in json.dumps(links.json()), links.json()
        assert both.given(ref) == [], "nothing is given before the sheet is confirmed"
        sheet.get_by_test_id("attach-ok").click()
        ui.toast(page, "Gave 1 file")
        assert both.given(ref) == ["101"]
