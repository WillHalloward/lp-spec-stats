"""The admin page in a real browser. Skipped where Playwright or Chrome is missing:

    uv run --frozen --with 'playwright==1.57.0' python -m pytest -q
"""

import json

import pytest

import admin

LONG = "A made-up Mythic raid with a title that is much longer than a phone is wide, and then some"
EVENT = {"raid_id": "1", "unixtime": 1_790_000_000, "title": LONG, "leader_id": "9", "leader_name": "Averylongleadername-Averylongrealm",
         "difficulty": "Mythic", "series_suffix": None, "excluded": True, "wcl_codes": [], "notes": None}
REPORT = {"code": "aBcDeFgHiJkLmNoP", "start_time_ms": 1_790_000_000_000, "title": LONG, "zone_name": "z", "owner_name": "Averylongownername",
          "auto_raid_id": "1234567890123456789", "auto_difficulty": None, "roster_size": 20, "excluded": False, "forced_raid_id": None,
          "notes": None}
# Everything in the list with text or a button in it: inside the window, and not cut off by its own box.
CUT_OFF = """() => [...document.querySelectorAll('#list :not(option)')].filter(e => {
  const r = e.getBoundingClientRect(), s = getComputedStyle(e);
  if (!e.checkVisibility() || !r.width && !e.textContent.trim()) return false;
  return r.left < 0 || r.right > innerWidth + 1 || !r.width || (s.overflowX !== 'visible' && e.scrollWidth > e.clientWidth + 1
    && !['INPUT', 'SELECT', 'TEXTAREA'].includes(e.tagName));
}).map(e => e.outerHTML.slice(0, 120))"""


@pytest.fixture(scope="module")
def browser():
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as pw:
        try:
            chrome = pw.chromium.launch(channel="chrome")
        except api.Error as exc:
            pytest.skip(f"no Chrome: {str(exc).splitlines()[0]}")
        yield chrome
        chrome.close()


@pytest.mark.parametrize("width", (360, 390, 760, 1280))
def test_nothing_in_the_lists_is_hidden(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 800})
    answers = {"/api/admin/events": {"events": [EVENT]}, "/api/admin/wcl-reports": {"reports": [REPORT]}, "/api/admin/tabs": {"tabs": []}}

    def answer(route):
        path = route.request.url.removeprefix("http://admin.test")
        if path == "/admin":
            route.fulfill(content_type="text/html; charset=utf-8", body=admin.ADMIN_HTML_PATH.read_text(encoding="utf-8"))
        else:
            route.fulfill(content_type="application/json", body=json.dumps(answers.get(path, {})))
    page.route("**/*", answer)
    page.goto("http://admin.test/admin")
    page.fill("#token-input", "x")
    page.click("#auth-btn")
    for tab, row in (("events", ".row.events[data-event]"), ("wcl", ".row.wcl[data-report]")):
        page.click(f"[data-tab={tab}]")
        page.wait_for_selector(row)
        title = page.locator(f"{row} .title-cell")
        assert title.is_visible() and title.inner_text() == LONG
        assert page.locator(".row.head").is_visible() == (width > 760)  # the labels are in the rows instead
        if width <= 760:  # on a wide screen a long title may end in dots; the whole of it is in its tooltip
            assert page.evaluate(CUT_OFF) == []
        page.click(f"{row} button")
        page.wait_for_selector(".edit-panel")
        if width <= 760:
            assert page.evaluate(CUT_OFF) == []
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.close()


def test_a_login_that_has_to_wait_says_so(browser):
    page = browser.new_page()
    page.route("**/*", lambda route: route.fulfill(content_type="text/html; charset=utf-8", body=admin.ADMIN_HTML_PATH.read_text(encoding="utf-8"))
               if route.request.url.endswith("/admin") else route.fulfill(status=429, json={"detail": "Try again in 9 seconds"}))
    page.goto("http://admin.test/admin")
    page.fill("#token-input", "x")
    page.click("#auth-btn")
    page.get_by_text("Try again in 9 seconds").wait_for(timeout=5000)
    assert page.locator("#token-input").is_visible()
    page.close()
