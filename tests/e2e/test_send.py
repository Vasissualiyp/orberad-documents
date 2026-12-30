"""Filing an agent's file into the archive: from the chat tab and by a drag, after the sheet; a
refused path shows the constant text and no sheet."""

from __future__ import annotations

import pytest
import ui
from playwright.sync_api import expect
from support import AGENT

from orberad_documents import sendpolicy


def uploads(server) -> int:
    import json

    state = server.work.parent / "archive" / "docs.json"
    return len(json.loads(state.read_text())["tasks"]) if state.is_file() else 0


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desktop", "phone"])
def test_send_from_chat_tab(server, size, theme):
    with ui.opened(server, ui.SIZES[size], theme) as page:
        ui.chat_tab(page, server, AGENT)
        page.get_by_test_id("dtab-path").fill("report.pdf")
        page.get_by_test_id("dtab-check").click()
        sheet = page.get_by_test_id("dsend-sheet")
        expect(sheet.get_by_test_id("dsend-title")).to_have_value("Report")
        expect(sheet).to_contain_text("application/pdf")
        expect(sheet).to_contain_text("sha256")
        sheet.get_by_test_id("dsend-tag").fill("demo-project")
        sheet.get_by_test_id("dsend-tag").press("Enter")
        expect(sheet.get_by_role("button", name="Remove the tag demo-project")).to_be_visible()
        ui.no_sideways_scroll(page)
        if size == "phone":
            assert ui.small_targets(page, "dialog.sheet") == []
        ui.shot(page, f"send-{size}-{theme}")
        sheet.get_by_test_id("dsend-ok").click()
        expect(page.get_by_test_id("dsend-progress")).to_have_text("Filed as #113")
        ui.shot(page, f"filed-{size}-{theme}")


def test_send_an_outbox_file_and_a_duplicate_warning(server, desktop):
    ui.chat_tab(desktop, server, AGENT)
    row = desktop.locator('[data-testid="dtab-file"][data-path=".orberad/outbox/report.md"]')
    row.get_by_test_id("dtab-send").click()
    sheet = desktop.get_by_test_id("dsend-sheet")
    sheet.get_by_test_id("dsend-title").fill("")
    sheet.get_by_test_id("dsend-ok").click()
    expect(sheet.get_by_role("alert")).to_have_text("A title is needed.")
    sheet.get_by_role("button", name="Cancel").click()
    expect(desktop.get_by_test_id("dsend-sheet")).to_have_count(0)
    (server.work / "Status report draft.pdf").write_bytes((server.work / "report.pdf").read_bytes())
    desktop.get_by_test_id("dtab-path").fill("Status report draft.pdf")
    desktop.get_by_test_id("dtab-path").press("Enter")
    expect(sheet).to_contain_text("#104 Status report draft has the same title.")
    ui.shot(desktop, "duplicate-desktop-light")


@pytest.mark.parametrize("size", ["desktop", "phone"])
def test_send_refused_path(server, size):
    with ui.opened(server, ui.SIZES[size]) as page:
        page.watch.allow("409")
        ui.chat_tab(page, server, AGENT)
        page.get_by_test_id("dtab-path").fill(".env")
        page.get_by_test_id("dtab-check").click()
        expect(page.get_by_test_id("dtab-refused")).to_have_text(sendpolicy.R_SECRET)
        expect(page.get_by_test_id("dsend-sheet")).to_have_count(0)
        ui.no_sideways_scroll(page)
        ui.shot(page, f"refused-{size}-light")


def test_a_file_that_changed_is_not_filed(server, desktop):
    desktop.watch.allow("409")
    ui.chat_tab(desktop, server, AGENT)
    desktop.get_by_test_id("dtab-path").fill("report.pdf")
    desktop.get_by_test_id("dtab-check").click()
    sheet = desktop.get_by_test_id("dsend-sheet")
    expect(sheet.get_by_test_id("dsend-ok")).to_be_visible()
    (server.work / "report.pdf").write_bytes(b"%PDF-1.4\nchanged\n")
    sheet.get_by_test_id("dsend-ok").click()
    expect(sheet.get_by_role("alert")).to_contain_text("changed")
    assert uploads(server) == 0


def test_drag_a_file_of_the_agent_onto_the_zone(server, desktop):
    ui.chat_tab(desktop, server, AGENT)
    desktop.get_by_role("tab", name="Conversation").click()
    desktop.locator(".outbox-chip").click()
    row = desktop.locator(".outbox-row").filter(has_text="report.md")
    start = ui.centre(desktop, row)
    ui.drag_start(desktop, start)
    zone = desktop.get_by_test_id("docs-zone-float")
    expect(zone).to_be_visible()
    ui.shot(desktop, "drag-file-desktop-light", keep_pointer=True)
    ui.drag_end(desktop, ui.centre(desktop, zone))
    expect(desktop.get_by_test_id("dsend-sheet")).to_be_visible()
    assert uploads(server) == 0, "the sheet comes before any send"
    desktop.get_by_test_id("dsend-ok").click()
    expect(desktop.get_by_test_id("dsend-progress")).to_have_text("Filed as #113")
    assert uploads(server) == 1
