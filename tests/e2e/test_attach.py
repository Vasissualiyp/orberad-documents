"""Giving documents to agents: from the page, with a message, from the message box, by a drag; the
chat tab and withdrawing. Nothing moves before the sheet is confirmed."""

from __future__ import annotations

import re

import pytest
import ui
from playwright.sync_api import expect
from support import AGENT, REFS


def open_sheet(page, doc: str, agent: str = AGENT):
    ui.card(page, doc).get_by_role("button", name=re.compile("Actions")).click()
    page.get_by_role("menuitem", name="Give to agent…").click()
    page.locator(f'[data-testid="dpick-agent"][data-agent="{agent}"]').click()
    sheet = page.get_by_test_id("attach-sheet")
    expect(sheet.get_by_test_id("attach-ok")).to_be_visible()
    return sheet


def agent_name(server) -> str:
    cards = server.http.get("/api/fleet").json()["cards"]
    card = next(c for c in cards if c["ref"] == AGENT)
    return card.get("name") or card.get("title") or card["sid"]


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desktop", "phone"])
def test_attach_from_page(server, size, theme):
    with ui.opened(server, ui.SIZES[size], theme) as page:
        ui.documents(page, server)
        sheet = open_sheet(page, "101")
        expect(sheet.get_by_test_id("attach-what")).to_contain_text("#101 Cleaning agreement")
        expect(sheet.get_by_test_id("attach-what")).to_contain_text(agent_name(server))
        expect(sheet.get_by_test_id("attach-what")).not_to_contain_text(AGENT.split("/")[1])
        expect(sheet.get_by_test_id("attach-send")).to_be_disabled()
        ui.no_sideways_scroll(page)
        if size == "phone":
            assert ui.small_targets(page, "dialog.sheet") == []
        ui.shot(page, f"attach-{size}-{theme}")
        assert server.given() == [], "nothing moves before the sheet is confirmed"
        sheet.get_by_test_id("attach-ok").click()
        ui.toast(page, f"Gave 1 file to {agent_name(server)}")
        assert server.given() == ["101"]
        expect(ui.card(page, "101").locator(".dag")).to_contain_text(agent_name(server))

        ui.chat_tab(page, server, AGENT)
        row = page.locator('[data-testid="dtab-given"][data-doc-id="101"]')
        expect(row).to_contain_text("Cleaning agreement")
        expect(page.get_by_test_id("dtab-files")).to_contain_text("Cleaning agreement (txt)")
        ui.no_sideways_scroll(page)
        if size == "phone":
            assert ui.small_targets(page, ".dtab") == []
        ui.shot(page, f"chattab-{size}-{theme}")


def test_the_file_too_and_a_document_without_text(server, desktop):
    ui.documents(desktop, server)
    sheet = open_sheet(desktop, "106")
    expect(sheet.get_by_test_id("attach-file")).to_be_checked()
    expect(sheet.get_by_test_id("attach-file")).to_be_disabled()
    expect(sheet).to_contain_text("This document has no text")
    ui.shot(desktop, "attach-photo-desktop-light")
    desktop.keyboard.press("Escape")
    sheet = open_sheet(desktop, "102")
    sheet.get_by_test_id("attach-file").check()
    sheet.get_by_test_id("attach-ok").click()
    ui.toast(desktop, "Gave 2 files")
    sheet = open_sheet(desktop, "103")
    expect(sheet.get_by_test_id("attach-file")).to_be_checked()  # remembered on this device


def test_a_refusal_is_said_in_the_sheet(server, desktop):
    desktop.watch.allow("413")
    ui.documents(desktop, server)
    sheet = open_sheet(desktop, "109")
    sheet.get_by_test_id("attach-file").check()
    sheet.get_by_test_id("attach-ok").click()
    expect(sheet.get_by_role("alert")).to_contain_text("too large")
    assert server.given() == []


def test_attach_and_send(server, desktop):
    sent = []
    desktop.on("request", lambda r: r.url.endswith("/send") and sent.append(r.post_data_json))
    ui.documents(desktop, server)
    sheet = open_sheet(desktop, "101")
    sheet.get_by_test_id("attach-message").fill("read it")
    sheet.get_by_test_id("attach-send").click()
    ui.toast(desktop, "sent the message")
    [body] = sent
    assert body["text"] == "read it"
    [attached] = body["attachments"]
    assert attached["rel"].endswith("/document-101.txt")
    ui.chat(desktop, server, AGENT)
    expect(desktop.locator(".turn").filter(has_text="read it").last).to_be_visible()


def test_cancel_attaches_nothing(server, desktop):
    posted = []
    desktop.on("request", lambda r: r.method == "POST" and posted.append(r.url))
    ui.documents(desktop, server)
    sheet = open_sheet(desktop, "101")
    sheet.get_by_role("button", name="Cancel").click()
    expect(desktop.get_by_test_id("attach-sheet")).to_have_count(0)
    desktop.wait_for_timeout(300)
    assert not [u for u in posted if "attach" in u]
    assert server.given() == []


@pytest.mark.parametrize("size", ["desktop", "phone"])
def test_composer_picker_inserts_token(server, size):
    with ui.opened(server, ui.SIZES[size]) as page:
        ui.chat(page, server, AGENT)
        page.get_by_test_id("documents-compose").click()
        page.get_by_test_id("dpicker-q").fill("electricity")
        row = page.locator('[data-testid="dpicker-doc"][data-doc-id="102"]')
        expect(page.get_by_test_id("dpicker-doc")).to_have_count(1)
        ui.no_sideways_scroll(page)
        ui.shot(page, f"picker-{size}-light")
        row.click()
        page.get_by_test_id("attach-ok").click()
        ui.toast(page, "Gave 1 file")
        expect(ui.box(page)).to_have_value("@doc:102 ")
        expect(page.locator(".composer")).to_contain_text("Electricity bill January 2030")
        ui.shot(page, f"composer-{size}-light")


def test_withdraw(server, desktop):
    server.give("101")
    server.give("102")
    ui.chat_tab(desktop, server, AGENT)
    rows = desktop.get_by_test_id("dtab-given")
    expect(rows).to_have_count(2)
    rows.filter(has_text="Cleaning agreement").get_by_test_id("dtab-withdraw").click()
    dialog = desktop.locator("dialog[open]")
    expect(dialog).to_contain_text("Files already in its folder stay")
    ui.shot(desktop, "withdraw-desktop-light")
    dialog.get_by_role("button", name="Withdraw").click()
    expect(rows).to_have_count(1)
    assert server.given() == ["102"]


def test_drag_a_document_onto_an_agent(server, desktop):
    ui.documents(desktop, server)
    expect(ui.cards(desktop)).to_have_count(12)
    zone = desktop.get_by_test_id("docs-agents-float")
    expect(zone).to_be_hidden()
    start = ui.centre(desktop, ui.card(desktop, "101").locator(".dtitle"))
    ui.drag_start(desktop, start)
    target = zone.locator(f'[data-dc-agent="{AGENT}"]')
    expect(target).to_have_text(agent_name(server))
    ui.shot(desktop, "drag-doc-desktop-light", keep_pointer=True)
    ui.drag_end(desktop, ui.centre(desktop, target))
    sheet = desktop.get_by_test_id("attach-sheet")
    expect(sheet.get_by_test_id("attach-ok")).to_be_visible()
    assert server.given() == [], "nothing moves before the sheet is confirmed"
    sheet.get_by_test_id("attach-ok").click()
    ui.toast(desktop, "Gave 1 file")
    assert server.given() == ["101"]


def test_refused_agents_are_not_offered(server, desktop):
    ui.documents(desktop, server)
    ui.card(desktop, "101").get_by_role("button", name=re.compile("Actions")).click()
    desktop.get_by_role("menuitem", name="Give to agent…").click()
    offered = desktop.get_by_test_id("dpick-agent")
    expect(offered.first).to_be_visible()
    refs = offered.evaluate_all("els => els.map((e) => e.dataset.agent)")
    assert AGENT in refs
    assert not {REFS["dead"], REFS["subagent"], REFS["stale"]} & set(refs)
    names = offered.all_inner_texts()
    assert not any(AGENT.split("/")[1] in name for name in names)
    assert not any("_" in name.partition("\n")[2] for name in names), "state ids shown"
    ui.shot(desktop, "pick-agent-desktop-light")
