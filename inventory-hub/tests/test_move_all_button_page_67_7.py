"""Group 67.7: the Location Manager title's "Move all →", its page half, hermetic.
Bulk Move's routes are pinned offline (tests/test_bulk_move_session.py); nothing
drove the button.

The REAL overlay_mount.js, inv_core.js and inv_loc_mgr.js in `isolated_page` (no
network, so it runs under --offline, and dev's shared bulk-move session never sees
the press), with a fetch stub. The bulk-move panel itself is inv_cmd.js's, pinned by
its own tests: here `applyBulkMoveSession` and `openBulkMovePanel` are stand-ins that
record what the button hands them.

Pinned: with Bulk Moves on, a place's title draws "Move all →" naming it (never on a
head or a Printer row; not with Bulk Moves off, unless a session is armed, when it
reads "Show bulk move" and reopens the panel); a press posts {action: start, source}
once and hands the session to the panel, opened as the person's own request, with a
toast saying to scan the destination; a refusal, or no answer, is a 7 s error; a place
id holding an apostrophe goes out whole (it rides in a data- attribute, never in the
onclick's JS); and with Bulk Moves turned off meanwhile, a press sends nothing.
"""
from __future__ import annotations

from pathlib import Path

import pytest

HUB = Path(__file__).resolve().parent.parent
MODULES = HUB / "static" / "js" / "modules"

PRELUDE = r"""
window.__pendingShortcuts = [];
window.registerShortcut = function (s) { window.__pendingShortcuts.push(s); };
window.__posts = [];
window.__answers = {};
window.__errors = [];
window.addEventListener('error', (e) => window.__errors.push(String(e.message)));
window.addEventListener('unhandledrejection', (e) => window.__errors.push(String(e.reason)));
window.fetch = function (url, opts) {
    url = String(url);
    const method = ((opts && opts.method) || 'GET').toUpperCase();
    let body = null;
    if (opts && opts.body) { try { body = JSON.parse(opts.body); } catch (_) { body = opts.body; } }
    if (method !== 'GET') window.__posts.push({ url, method, body });
    const a = window.__answers[url];
    if (a === '__reject__' || a === undefined) return Promise.reject(new TypeError('Failed to fetch'));
    return Promise.resolve({ ok: (a.status || 200) < 300, status: a.status || 200,
                             json: () => Promise.resolve(JSON.parse(JSON.stringify(a.body))) });
};
window.__panel = [];
window.applyBulkMoveSession = (sess) => window.__panel.push(['apply', sess]);
window.openBulkMovePanel = (opts) => window.__panel.push(['open', opts]);
// Every toast, however its caller reached showToast: inv_core.js's showToast is a
// top-level const, so a bare showToast(...) never goes through window.showToast. It
// appends the toast, then calls setTimeout(dismiss, duration): read the toast there.
window.__toasts = [];
const __setTimeout = window.setTimeout;
window.setTimeout = function (fn, ms, ...rest) {
    if (typeof fn === 'function' && fn.name === 'dismiss') {
        const box = document.getElementById('toast-container');
        const el = box && box.lastElementChild;
        if (el) {
            const type = (el.className.match(/toast-(\w+)/g) || []).pop() || '';
            window.__toasts.push({ msg: el.innerText, type: type.slice(6), ms });
        }
    }
    return __setTimeout.call(window, fn, ms, ...rest);
};
"""

PAGE = ("<!doctype html><html><head><meta charset='utf-8'></head><body>"
        "<div id='toast-container'></div><div id='manageTitle'></div></body></html>")
SESSION = {"source": "SHELF-1", "destination": None, "plan": None}


@pytest.fixture
def mgr(isolated_page):
    page = isolated_page
    page.set_content(PAGE)
    page.add_script_tag(content=PRELUDE)
    for name in ("overlay_mount.js", "inv_core.js", "inv_loc_mgr.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("() => { window.__toasts = []; }")
    return page


def _title(page, loc, enabled=True, armed=False):
    page.evaluate("""([loc, enabled, armed]) => { window.FCC_BULK_MOVE_ENABLED = enabled;
        state.bulkMoveActive = armed; window.updateManageTitle(loc, []); }""", [loc, enabled, armed])
    return page.locator("#manageTitle button")


def _press(page):
    page.locator("#manageTitle button").click()
    page.wait_for_timeout(120)


@pytest.mark.parametrize("loc, enabled, armed, label", [
    ({"LocationID": "SHELF-1", "Type": "Shelf"}, True, False, "🔀 Move all →"),
    ({"LocationID": "LR", "Type": "Room"}, True, False, "🔀 Move all →"),
    ({"LocationID": "XL-1", "Type": "Tool Head"}, True, False, None),
    ({"LocationID": "XL", "Type": "Printer"}, True, False, None),
    ({"LocationID": "SHELF-1", "Type": "Shelf"}, False, False, None),
    ({"LocationID": "SHELF-1", "Type": "Shelf"}, False, True, "🔀 Show bulk move"),
    ({"LocationID": "SHELF-1", "Type": "Shelf"}, True, True, "🔀 Show bulk move"),
], ids=["shelf", "room", "head", "printer", "off", "off-but-armed", "armed"])
def test_which_places_draw_it(mgr, loc, enabled, armed, label):
    btn = _title(mgr, loc, enabled, armed)
    if label is None:
        assert btn.count() == 0
    else:
        assert btn.inner_text().strip() == label
    assert mgr.evaluate("window.__errors") == []


def test_a_press_arms_the_session_and_opens_the_panel(mgr):
    mgr.evaluate("(s) => { window.__answers['/api/bulk_move_session'] = {body: {success: true, session: s}}; }",
                 SESSION)
    btn = _title(mgr, {"LocationID": "SHELF-1", "Type": "Shelf"})
    assert btn.get_attribute("data-bulk-src") == "SHELF-1"
    assert btn.get_attribute("title") == "Move everything from SHELF-1 to another location"
    _press(mgr)
    assert mgr.evaluate("window.__posts") == [{"url": "/api/bulk_move_session", "method": "POST",
                                              "body": {"action": "start", "source": "SHELF-1", "replace": False}}]
    assert mgr.evaluate("window.__panel") == [["apply", SESSION], ["open", {"user": True}]]
    assert {"msg": "Bulk move armed from SHELF-1 — scan the destination location.", "type": "info",
            "ms": 5000} in mgr.evaluate("window.__toasts")
    assert mgr.evaluate("() => state.processing") is False, "the dim is lifted"


def test_the_armed_button_reopens_the_panel(mgr):
    _title(mgr, {"LocationID": "SHELF-1", "Type": "Shelf"}, armed=True)
    _press(mgr)
    assert mgr.evaluate("window.__posts") == [], "nothing is armed again"
    assert mgr.evaluate("window.__panel") == [["open", {"user": True}]]


@pytest.mark.parametrize("answer, said", [
    ({"status": 409, "body": {"success": False, "msg": "An audit is running: finish it first."}},
     "An audit is running: finish it first."),
    ({"status": 500, "body": {"success": False}}, "Couldn't arm the bulk move"),
    ("__reject__", "Couldn't arm the bulk move"),
], ids=["refused", "no-words", "no-answer"])
def test_a_refusal_is_a_seven_second_error(mgr, answer, said):
    mgr.evaluate("(a) => { window.__answers['/api/bulk_move_session'] = a; }", answer)
    _title(mgr, {"LocationID": "SHELF-1", "Type": "Shelf"})
    _press(mgr)
    assert {"msg": said, "type": "error", "ms": 7000} in mgr.evaluate("window.__toasts")
    assert mgr.evaluate("window.__panel") == [], "no panel for a session that wasn't armed"
    assert mgr.evaluate("() => state.processing") is False


def test_a_place_id_with_an_apostrophe_goes_out_whole(mgr):
    mgr.evaluate("(s) => { window.__answers['/api/bulk_move_session'] = {body: {success: true, session: s}}; }",
                 SESSION)
    _title(mgr, {"LocationID": "BOB'S-CART", "Type": "Cart"})
    _press(mgr)
    assert [p["body"]["source"] for p in mgr.evaluate("window.__posts")] == ["BOB'S-CART"]
    assert mgr.evaluate("window.__errors") == []


def test_turned_off_after_the_title_was_drawn_a_press_sends_nothing(mgr):
    _title(mgr, {"LocationID": "SHELF-1", "Type": "Shelf"})
    mgr.evaluate("() => { window.FCC_BULK_MOVE_ENABLED = false; }")
    _press(mgr)
    assert mgr.evaluate("window.__posts") == []
    assert {"msg": "Bulk Moves is turned off. Enable it in ⚙️ Settings → Behavior.", "type": "warning",
            "ms": 7000} in mgr.evaluate("window.__toasts")
