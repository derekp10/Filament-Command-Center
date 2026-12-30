"""Group 73's windows on dev's page, with the real Bootstrap and SweetAlert2: each ? is on top and
clear of the window's words, on a desktop and on a phone, and readable, plain and hovered; a press
opens that window's help over it, and Escape closes the help alone. What FCC answers them is made up here (help_windows_73.py), and
every write is answered in the browser. Offline, on the whole page: test_help_windows_73_js.py.
"""
from __future__ import annotations

import json
from urllib.parse import urlparse

import conftest
import pytest
from playwright.sync_api import Page, expect

from help_windows_73 import ANSWERS, IDS, POSTED, WINDOWS, open_window
from test_text_size_guard import READ_POSTS

LIST = "#fcc-shortcuts-overlay"

PLACE_JS = """(sel) => {
    const win = document.querySelector(sel);
    const q = Array.from(win.querySelectorAll('[data-fcc-help]')).find((b) => b.getClientRects().length);
    const r = q.getBoundingClientRect();
    const at = document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2);
    const under = [];
    const walk = document.createTreeWalker(win, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
        if (!n.nodeValue.trim() || q.contains(n)) continue;
        const range = document.createRange();
        range.selectNodeContents(n);
        if (Array.from(range.getClientRects()).some((t) => t.right > r.left + 1 && t.left < r.right - 1
            && t.bottom > r.top + 1 && t.top < r.bottom - 1)) under.push(n.nodeValue.trim().slice(0, 40));
    }
    return { on: at === q || q.contains(at), under, in: r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight,
        size: Math.round(r.width) + 'x' + Math.round(r.height) };
}"""


def _mark_is_readable(win):
    scored = [o.get("text") for o in conftest.contrast_offenders(win, min_ratio=100)]
    assert "?" in scored, f"the ? was not scored: {scored[:12]}"
    low = [o for o in conftest.contrast_offenders(win) if (o.get("text") or "").strip() == "?"]
    assert not low, low


def _serve(page: Page):
    def best(answers, path):
        key = max((k for k in answers if path.startswith(k)), key=len, default=None)
        return None if key is None else answers[key]

    def handle(route, request):
        path = urlparse(request.url).path
        read = request.method.upper() in ("GET", "HEAD")
        said = best(ANSWERS if read else {**ANSWERS, **POSTED}, path)
        if said is not None:
            route.fulfill(status=200, content_type="application/json", body=json.dumps(said))
        elif read or path in READ_POSTS:
            route.fallback()
        else:
            route.fulfill(status=200, content_type="application/json", body="{}")

    page.route("**/api/**", handle)


@pytest.mark.parametrize("window", WINDOWS, ids=IDS)
def test_a_windows_help_on_the_real_page(page: Page, base_url: str, window):
    _name, key, _opener, sel, _then, _first = window
    _serve(page)
    page.goto(base_url)
    page.wait_for_function("() => typeof state === 'object' && typeof bootstrap !== 'undefined'"
                           " && typeof window.openHelp === 'function' && document.readyState === 'complete'", timeout=15_000)
    page.evaluate("() => { window.FCC_BULK_MOVE_ENABLED = true; }")
    open_window(page, window)
    page.wait_for_timeout(500)          # Bootstrap's fade, the panel's slide
    for width, height in ((1600, 1300), (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(150)
        at = page.evaluate(PLACE_JS, sel)
        assert at["on"] and at["in"] and not at["under"], f"at {width}: {at}"
    page.set_viewport_size({"width": 1600, "height": 1300})
    page.wait_for_timeout(150)
    mark = page.locator(f"{sel} [data-fcc-help='{key}']").first
    _mark_is_readable(page.locator(sel).first)
    mark.hover()
    page.wait_for_timeout(200)
    _mark_is_readable(page.locator(sel).first)
    mark.click()
    expect(page.locator(LIST)).to_be_visible()
    expect(page.locator("#fcc-shortcuts-title")).to_have_text("❓ " + page.evaluate("(k) => window.fccHelpFor(k).title", key))
    box = page.locator("#fcc-help-view").bounding_box()
    assert page.evaluate("([x, y]) => !!document.elementFromPoint(x, y).closest('#fcc-shortcuts-overlay')",
                         [box["x"] + box["width"] / 2, box["y"] + 20]), "the help is over the window"
    page.keyboard.press("Escape")
    expect(page.locator(LIST)).to_be_hidden()
    page.wait_for_timeout(350)
    expect(page.locator(sel)).to_be_visible()
