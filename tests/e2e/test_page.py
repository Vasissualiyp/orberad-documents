"""The Documents page: the list, search, facets, the preview, its empty and failed states, the
keys, the phone list and its long press, a viewer."""

from __future__ import annotations

import json

import pytest
import ui
from playwright.sync_api import expect
from support import AGENT


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desktop", "phone"])
def test_page_lists_searches_previews(server, size, theme):
    server.give("101")
    with ui.opened(server, ui.SIZES[size], theme) as page:
        ui.documents(page, server)
        expect(ui.cards(page)).to_have_count(12)
        expect(page.get_by_test_id("docs-note")).to_contain_text("12 documents · as of")
        expect(ui.card(page, "101").locator(".dag")).to_be_visible()
        expect(ui.card(page, "101")).not_to_contain_text(AGENT.split("/")[1])
        ui.no_sideways_scroll(page)
        if size == "phone":
            assert ui.small_targets(page, ".docs") == []
            expect(page.locator(".dgrid.list")).to_be_visible()
        ui.shot(page, f"page-{size}-{theme}")
        page.get_by_test_id("docs-q").fill("cleaning")
        expect(ui.cards(page)).to_have_count(1)
        ui.card(page, "101").click()
        preview = page.get_by_test_id("doc-preview")
        expect(preview.get_by_test_id("doc-text")).not_to_be_empty()
        expect(preview.locator("h3")).to_have_text("Cleaning agreement")
        expect(preview.get_by_role("link", name="Open in archive")).to_have_attribute(
            "href", "https://archive.example.com/documents/101/"
        )
        ui.no_sideways_scroll(page)
        if size == "phone":
            assert ui.small_targets(page, "dialog.sheet") == []
        ui.shot(page, f"preview-{size}-{theme}")
        assert server.given() == ["101"], "looking changes nothing"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_phone_folds_the_filters_and_marks_them(server, theme):
    """On a phone the filters fold behind one button, which says how many are set."""
    with ui.opened(server, ui.PHONE, theme) as page:
        ui.documents(page, server)
        expect(ui.cards(page)).to_have_count(12)
        fold, rest = page.get_by_test_id("docs-filters"), page.get_by_test_id("docs-filters-rest")
        mark = page.get_by_test_id("docs-filters-mark")
        expect(page.get_by_test_id("docs-q")).to_be_visible()
        expect(fold).to_be_visible()
        expect(rest).to_be_hidden()
        expect(mark).to_be_hidden()
        # the folded bar is one row: the first card starts high on the screen
        top = page.get_by_test_id("docs-grid").bounding_box()["y"]
        assert top < 844 * 0.3, top
        ui.shot(page, f"filters-folded-phone-{theme}")
        fold.click()
        expect(fold).to_have_attribute("aria-expanded", "true")
        expect(page.get_by_test_id("docs-tag")).to_be_visible()
        assert ui.small_targets(page, ".docs") == []
        page.get_by_test_id("docs-tag").select_option("home")
        page.get_by_test_id("docs-linked").check()
        expect(mark).to_have_text("2")
        expect(fold).to_have_attribute("aria-label", "Filters, 2 set")
        ui.no_sideways_scroll(page)
        ui.shot(page, f"filters-open-phone-{theme}")
        fold.click()
        expect(rest).to_be_hidden()
        expect(mark).to_be_visible()
        expect(mark).to_have_text("2")
        page.get_by_test_id("docs-filters").click()
        page.get_by_test_id("docs-linked").uncheck()
        page.get_by_test_id("docs-tag").select_option("")
        expect(mark).to_be_hidden()


def test_desktop_shows_the_filters_without_a_button(server, desktop):
    ui.documents(desktop, server)
    expect(desktop.get_by_test_id("docs-filters")).to_be_hidden()
    expect(desktop.get_by_test_id("docs-tag")).to_be_visible()
    expect(desktop.get_by_test_id("docs-linked")).to_be_visible()


def test_hostile_text_is_only_text(server, desktop):
    ui.documents(desktop, server)
    ui.card(desktop, "107").click()
    preview = desktop.get_by_test_id("doc-preview")
    expect(preview.get_by_test_id("doc-text")).to_contain_text("<script>alert(1)</script>")
    assert preview.locator("script").count() == 0


def test_long_text_comes_in_pieces(server, desktop):
    ui.documents(desktop, server)
    ui.card(desktop, "108").click()
    text = desktop.get_by_test_id("doc-text")
    expect(text).to_contain_text("Section 1.")
    before = len(text.inner_text())
    desktop.get_by_role("button", name="More text").click()
    expect(desktop.get_by_role("button", name="More text")).to_be_enabled()
    desktop.wait_for_function(
        "n => document.querySelector('[data-testid=doc-text]').textContent.length > n", arg=before
    )


def test_facets_dates_and_given(server, desktop):
    server.give("103")
    ui.documents(desktop, server)
    desktop.get_by_test_id("docs-tag").select_option("bills")
    expect(ui.cards(desktop)).to_have_count(1)
    desktop.get_by_test_id("docs-tag").select_option("")
    desktop.get_by_test_id("docs-type").select_option("Contract")
    expect(ui.cards(desktop)).to_have_count(2)
    desktop.get_by_test_id("docs-type").select_option("")
    desktop.get_by_test_id("docs-from").fill("2030-04-01")
    expect(ui.cards(desktop)).to_have_count(3)
    desktop.get_by_test_id("docs-from").fill("")
    desktop.get_by_test_id("docs-linked").check()
    expect(ui.cards(desktop)).to_have_count(1)
    expect(ui.card(desktop, "103")).to_be_visible()
    desktop.get_by_test_id("docs-q").fill("nothing like this")
    expect(desktop.get_by_text("No documents match.")).to_be_visible()


def test_keys_and_the_list_toggle(server, desktop):
    desktop.keyboard.press("g")
    desktop.keyboard.press("Shift+D")
    expect(ui.cards(desktop)).to_have_count(12)
    desktop.get_by_test_id("docs-tab").locator("h1").click()
    desktop.keyboard.press("l")
    expect(ui.cards(desktop).nth(1)).to_have_class("dc sel")
    desktop.keyboard.press("Enter")
    expect(desktop.get_by_test_id("doc-preview").locator("h3")).to_be_visible()
    desktop.keyboard.press("Escape")
    expect(desktop.get_by_test_id("doc-preview")).to_have_count(0)
    desktop.keyboard.press("t")
    expect(desktop.locator(".dgrid.list")).to_be_visible()
    ui.shot(desktop, "page-list-desktop-light")
    desktop.keyboard.press("j")
    expect(ui.cards(desktop).nth(2)).to_have_class("dc sel")
    desktop.keyboard.press("a")
    expect(desktop.get_by_test_id("dpick-agent").first).to_be_visible()
    desktop.keyboard.press("Escape")
    desktop.keyboard.press("/")
    expect(desktop.get_by_test_id("docs-q")).to_be_focused()


def test_a_slow_answer_never_shows_under_new_words(server, desktop):
    ui.documents(desktop, server)
    expect(ui.cards(desktop)).to_have_count(12)
    held = []
    desktop.route("**/documents/docs?*q=cleaning*", lambda route: held.append(route))  # noqa: PLW0108
    desktop.get_by_test_id("docs-q").fill("cleaning")
    expect(ui.cards(desktop)).to_have_count(0)
    expect(desktop.get_by_text("Loading…")).to_be_visible()
    desktop.wait_for_timeout(600)
    assert held, "the search was asked"
    held[0].continue_()
    expect(ui.cards(desktop)).to_have_count(1)


def test_a_failed_load_is_not_an_empty_one(server, desktop):
    desktop.watch.allow("503")
    broken = {"error": "your archive cannot be reached right now", "code": "unavailable"}
    desktop.route(
        "**/documents/docs?*",
        lambda route: route.fulfill(status=503, json=broken),
    )
    ui.documents(desktop, server)
    expect(desktop.get_by_text("Your archive cannot be reached right now.")).to_be_visible()
    expect(desktop.get_by_text("No documents match.")).to_have_count(0)
    ui.shot(desktop, "page-unreachable-desktop-light")
    desktop.unroute("**/documents/docs?*")
    desktop.get_by_role("button", name="Try again").click()
    expect(ui.cards(desktop)).to_have_count(12)


def test_a_stale_list_says_since_when(server, desktop):
    stale = {
        "as_of": "2030-06-01T12:00:00+00:00",
        "stale": {"since": "2030-06-01T14:02:00+00:00", "error": "upstream"},
        "docs": json.loads(json.dumps(server.get("docs?limit=2")["docs"])),
        "next": None,
        "total": 2,
    }
    desktop.route("**/documents/docs?*", lambda route: route.fulfill(json=stale))
    ui.documents(desktop, server)
    expect(desktop.get_by_test_id("docs-note")).to_contain_text("out of date since 14:02")


@pytest.mark.parametrize("size", ["desktop", "phone"])
def test_page_without_source(bare_server, size):
    with ui.opened(bare_server, ui.SIZES[size]) as page:
        ui.documents(page, bare_server)
        expect(
            page.get_by_text("No document source. Set `[plugins.documents] source`")
        ).to_be_visible()
        expect(ui.cards(page)).to_have_count(0)
        ui.no_sideways_scroll(page)
        ui.shot(page, f"no-source-{size}-light")
        ui.chat(page, bare_server, AGENT)
        expect(page.get_by_test_id("documents-compose")).to_have_count(0)


def test_viewer_sees_nothing(server):
    with ui.opened(server, ui.DESKTOP, link=server.link(viewer=True)) as page:
        page.watch.allow("403")
        page.goto(server.url.rstrip("/") + "/app/x/documents")
        expect(page.locator(".rail")).to_be_visible()
        expect(page.get_by_test_id("doc-card")).to_have_count(0)
        expect(page.get_by_test_id("docs-tab")).to_have_count(0)
        refused = page.evaluate(
            "fetch('/api/x/documents/docs').then((r) => r.status)",
        )
        assert refused == 403


def test_phone_long_press(server, phone):
    ui.documents(phone, server)
    ui.long_press(phone, ui.card(phone, "102").locator(".dtitle"))
    expect(phone.get_by_role("menuitem", name="Give to agent…")).to_be_visible()
    expect(phone.get_by_role("menuitem", name="Copy @doc token")).to_be_visible()
    ui.shot(phone, "menu-phone-light")
    phone.get_by_role("menuitem", name="Give to agent…").click()
    pick = phone.locator(f'[data-testid="dpick-agent"][data-agent="{AGENT}"]')
    ui.no_sideways_scroll(phone)
    assert ui.small_targets(phone, "dialog.sheet") == []
    ui.shot(phone, "pick-agent-phone-light")
    pick.click()
    phone.get_by_test_id("attach-ok").click()
    ui.toast(phone, "Gave 1 file")
    assert server.given() == ["102"]
