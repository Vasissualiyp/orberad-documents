"""What the browser tests share: the two sizes, a paired page, real pointer and touch input, the
checks of a page and the screenshots."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from agentctl_core.testing import browser
from playwright.sync_api import Page, expect

DESKTOP = {"viewport": {"width": 1440, "height": 900}}
PHONE = browser.PHONE
SIZES = {"desktop": DESKTOP, "phone": PHONE}
SHOTS = Path(__file__).parent / "shots"


@contextmanager
def opened(server, size, theme: str = "light", link: str | None = None):
    """A paired page; on leaving, it must have reported no error."""
    with browser.browser_page(viewport=size, color_scheme=theme, timezone_id="UTC") as page:
        watch = browser.watch_console(page)
        browser.paired_page(server, page, link or server.link())
        page.watch = watch
        yield page
        browser.assert_clean(watch)


def documents(page: Page, server) -> Page:
    page.goto(server.url.rstrip("/") + "/app/x/documents")
    expect(page.get_by_test_id("docs-tab")).to_be_visible()
    return page


def cards(page: Page):
    return page.get_by_test_id("doc-card")


def card(page: Page, doc: str):
    return page.locator(f'[data-testid="doc-card"][data-doc-id="{doc}"]')


def chat(page: Page, server, ref: str) -> Page:
    page.goto(f"{server.url.rstrip('/')}/app/agents/{ref}")
    expect(page.locator(".composer textarea")).to_be_visible()
    return page


def chat_tab(page: Page, server, ref: str) -> Page:
    chat(page, server, ref)
    page.get_by_role("tab", name="Documents").click()
    expect(page.get_by_test_id("documents-tab")).to_be_visible()
    return page


def box(page: Page):
    return page.locator(".composer textarea")


def toast(page: Page, text: str) -> None:
    expect(page.locator(".toast").filter(has_text=text).first).to_be_visible()


def shot(page: Page, name: str, *, keep_pointer: bool = False) -> None:
    SHOTS.mkdir(exist_ok=True)
    if not keep_pointer:
        page.mouse.move(0, 0)
    # the thumbnails that are in view have arrived
    page.wait_for_function(
        """() => [...document.images].every((img) => {
          const r = img.getBoundingClientRect();
          return !r.width || r.top > innerHeight || r.bottom < 0 || img.complete;
        })"""
    )
    page.screenshot(path=SHOTS / f"{name}.png", animations="disabled")


def no_sideways_scroll(page: Page) -> None:
    wide = page.evaluate(
        """() => [...document.querySelectorAll('*')]
          .filter((el) => el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 0
            && ['auto', 'scroll'].includes(getComputedStyle(el).overflowX)
            && !el.matches('input, textarea'))
          .map((el) => el.className)"""
    )
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert wide == [], "something scrolls sideways"


def small_targets(page: Page, root: str) -> list[str]:
    """Controls under `root` that a finger would miss (smaller than 44 px either way)."""
    return page.evaluate(
        """(root) => [...document.querySelector(root).querySelectorAll(
            'button, a.btn, select, input, textarea, summary')]
          .filter((el) => el.getClientRects().length && getComputedStyle(el).opacity !== '0')
          .map((el) => {
            const hit = el.matches('input[type=checkbox]') ? el.closest('label') || el : el;
            const r = hit.getBoundingClientRect();
            return r.width >= 43.5 && r.height >= 43.5 ? '' :
              `${el.tagName} ${el.className} ${el.textContent.trim().slice(0, 20)} `
              + `${Math.round(r.width)}x${Math.round(r.height)}`;
          }).filter(Boolean)""",
        root,
    )


def centre(page: Page, locator) -> tuple[float, float]:
    expect(locator).to_be_visible()
    locator.scroll_into_view_if_needed()
    found = locator.bounding_box()
    return found["x"] + found["width"] / 2, found["y"] + found["height"] / 2


def drag_start(page: Page, start: tuple[float, float]) -> None:
    page.mouse.move(*start)
    page.mouse.down()
    page.mouse.move(start[0] + 4, start[1] + 12, steps=3)


def drag_end(page: Page, end: tuple[float, float]) -> None:
    page.mouse.move(*end, steps=8)
    page.mouse.up()


def long_press(page: Page, locator, ms: int = 700) -> None:
    """Real touch input through the browser's protocol."""
    x, y = centre(page, locator)
    cdp = page.context.new_cdp_session(page)
    point = [{"x": x, "y": y, "id": 1}]
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": point})
    page.wait_for_timeout(ms)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
