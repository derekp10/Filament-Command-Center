"""⚙️ Settings' 🎨 Location badge colors, the page and the server together (Group 71.5).

A row for each kind of location the person has, drawn as its badge reads in the Locations list,
with Change color… (the browser's own color box) and, once a color was picked, Back to the
default. The badge follows the color as it is chosen; closing the color box saves it, for every
browser, and the lists draw it from their rows.

Hermetic: the REAL page modules and the real card in `isolated_page`, whose fetch reaches FCC's
REAL routes through Flask's test client (print_queue_page_harness.py), over the made-up places
and config of test_type_badge_colors_71.py. So it runs under --offline, and a field the page
reads that the server doesn't send fails here. The browser's color box is no part of a page: what
it does is played on the hidden input as Chromium does it, an `input` event at each color
chosen and one `change` as it closes, which a press elsewhere on the page brings before its own
release. Escape puts the color it opened on back (an `input`) and closes it with no `change`; the
keys typed in it never reach the page, but the release of the Enter that closes it does (seen in
Chromium 145's own box, 2026-12-26).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import locations_db
from conftest import contrast_offenders
from print_queue_page_harness import (BOOTSTRAP_STAND_IN, CONFIG_TEMPLATE, GLOBAL_CSS, MODULES, SERVER_FETCH, _div_block,
                                      flask_server)
from test_type_badge_colors_71 import fcc  # noqa: F401  (the fixture)

CARD = "#config-type-colors"
INPUT = CARD + " [data-tc-input]"
FORWARD = r"/^\/api\/(state\/queue|label_sets\/|labels\/preview|label_jobs(\?|$)|log_event)/"


def _of(kind, what=""):
    return f'{CARD} [data-tc-kind="{kind}"] {what}'.rstrip()


PICK, RESET, SAID, BADGE = "[data-tc-pick]", "[data-tc-reset]", "[data-tc-said]", "[data-tc-badges] .badge"
# Whether a location's badge in the Locations list has this color: [LocationID, rgb].
LIST_HAS = """([id, rgb]) => { const tr = [...document.querySelectorAll('#location-table tr[data-locid]')].find((t) => t.dataset.locid === id);
    return !!tr && getComputedStyle(tr.querySelector('.col-type .badge')).backgroundColor === rgb; }"""


def _card(page, fcc_, before=None):
    """Settings' card over FCC's real routes, opened; `before` runs right before it opens."""
    page.set_default_timeout(15_000)
    page.expose_function("__fccServer", flask_server(fcc_.client))
    page.set_content(
        "<!doctype html><html><head><meta charset='utf-8'><style>" + BOOTSTRAP_STAND_IN
        + "[hidden]{display:none!important}</style></head><body style='background:#000'><div id='toast-container'></div>"
        + "<div id='configModal' class='modal show'><div class='modal-body' style='background:#000;color:#fff'>"
        + _div_block(CONFIG_TEMPLATE.read_text(encoding="utf-8"), 'id="config-type-colors"') + "</div></div>"
        + "<table><tbody id='location-table'></tbody></table></body></html>")
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    assert SERVER_FETCH.count(FORWARD) == 1
    page.evaluate(SERVER_FETCH.replace(FORWARD, r"/^\/api\/(type_badges|locations)$/"))
    for name in ("overlay_mount.js", "inv_core.js", "inv_type_colors.js", "shortcuts_registry.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("""() => {
        window.showToast = (msg, type, ms) => window.__toasts.push({ msg, type, ms });
        window.__opened = [];       // the color box, each time it is asked for: the color it starts on
        HTMLInputElement.prototype.click = function () { window.__opened.push(this.value); };
    }""")
    if before:
        page.evaluate(before)
    page.evaluate("() => window.renderTypeColors()")
    return SimpleNamespace(page=page, fcc=fcc_)


@pytest.fixture
def card(isolated_page, fcc):  # noqa: F811
    it = _card(isolated_page, fcc)
    it.page.wait_for_selector(_of("Printer"))
    return it


def _choose(page, *colors, close=True):
    """The person moves through these colors in the open color box, and closes it."""
    for color in colors:
        page.evaluate("([s, v]) => { const i = document.querySelector(s); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); }",
                      [INPUT, color])
    if close:
        _close(page)


def _close(page):
    page.evaluate("(s) => document.querySelector(s).dispatchEvent(new Event('change', { bubbles: true }))", INPUT)


def _said(page, kind, words):
    page.wait_for_function("([s, w]) => { const e = document.querySelector(s); return !!e && e.textContent === w; }",
                           arg=[_of(kind, SAID), words])


def _fills(page, kind):
    return page.locator(_of(kind, BADGE)).evaluate_all("(els) => els.map((e) => getComputedStyle(e).backgroundColor)")


def _posts(page):
    return [r["body"] for r in page.evaluate("window.__req") if r["method"] == "POST"]


# A request the page sends, held on its way out until _let_go; with `answer`, sent at once and
# only its answer held.
HOLD = r"""([method, url, answer]) => {
    const real = window.fetch;
    let go = null;
    const gate = new Promise((r) => { go = r; });
    window.__heldCount = 0;
    window.__letGo = () => { window.fetch = real; go(); };
    window.fetch = (u, o) => {
        if (((o && o.method) || 'GET') !== method || (url && String(u) !== url)) return real(u, o);
        window.__heldCount += 1;
        const sent = answer ? real(u, o) : null;
        return gate.then(() => sent || real(u, o));
    };
}"""


def _hold(page, method, url="", answer=False):
    page.evaluate(HOLD, [method, url, answer])


def _held(page):
    return page.evaluate("window.__heldCount")


def _let_go(page):
    page.evaluate("() => window.__letGo()")


def _stop_the_clock(page):
    """So the second press of a double one comes in time, however slow this PC is."""
    page.evaluate("() => { const now = Date.now(); Date.now = () => now; }")


def _keyboard_on(page):
    return page.evaluate("""() => { const a = document.activeElement, r = a.closest('[data-tc-kind]');
        return [r && r.dataset.tcKind, a.hasAttribute('data-tc-pick') ? 'pick' : (a.hasAttribute('data-tc-reset') ? 'reset' : a.tagName)]; }""")


def _no_errors(page):
    assert page.evaluate("window.__errors") == []


def test_settings_opens_with_the_card(card):
    text = (MODULES / "inv_config.js").read_text(encoding="utf-8")
    assert "if (window.renderTypeColors) window.renderTypeColors();" in text[text.index("window.openConfigModal = "):]


def test_each_kind_is_a_row_with_its_badges_as_the_list_draws_them(card):
    page = card.page
    rows = page.locator(CARD + " [data-tc-kind]").evaluate_all("""(els) => els.map((r) => [
        [...r.querySelectorAll('.badge')].map((b) => b.textContent), r.querySelector('.fcc-tc-count').textContent,
        getComputedStyle(r.querySelector('[data-tc-reset]')).visibility !== 'hidden', r.querySelector('[data-tc-pick]').textContent.trim(),
        r.querySelector('[data-tc-pick]').getAttribute('aria-label')])""")
    assert rows == [
        [["Printer"], "1 location", False, "Change color…", "Change color of Printer badges"],
        [["Tool Head", "MMU Slot", "No MMU Direct Load"], "3 locations", False, "Change color…",
         "Change color of toolhead badges"],
        [["Dryer Box"], "2 locations", False, "Change color…", "Change color of Dryer Box badges"],
        [["Room", "Virtual Room"], "2 locations", False, "Change color…", "Change color of Room badges"],
        [["Attic"], "1 location", False, "Change color…", "Change color of Attic badges"],
        [["Parts <b>Bin</b>", "parts <B>bin</B>"], "2 locations", False, "Change color…",
         "Change color of Parts <b>Bin</b> badges"]]
    assert _fills(page, "Tool Head") == ["rgb(61, 44, 102)"] * 3
    assert page.locator(CARD).inner_text().rstrip().endswith("Unassigned, Unknown and locations only Spoolman has keep their own look.")
    _no_errors(page)


def test_a_color_is_shown_as_it_is_chosen_and_saved_as_its_box_closes(card):
    page, fcc_ = card.page, card.fcc
    page.locator(_of("Dryer Box", PICK)).click()
    assert page.evaluate("window.__opened") == ["#ffc107"]          # it starts on the color the badge has
    _choose(page, "#775500", "#6b4f12", close=False)
    assert _fills(page, "Dryer Box") == ["rgb(107, 79, 18)"]
    assert page.locator(_of("Dryer Box", "[data-tc-swatch]")).evaluate("(e) => getComputedStyle(e).backgroundColor") == "rgb(107, 79, 18)"
    assert _fills(page, "Printer") == ["rgb(111, 66, 193)"]
    assert _posts(page) == [] and fcc_.written == []                # nothing is sent while the person is choosing
    _close(page)
    _said(page, "Dryer Box", "Saved.")
    assert _posts(page) == [{"kind": "Dryer Box", "color": "#6b4f12"}]
    assert fcc_.cfg["type_badge_colors"] == {"Dryer Box": "#6b4f12"}
    assert _fills(page, "Dryer Box") == ["rgb(107, 79, 18)"] and page.locator(_of("Dryer Box", RESET)).is_visible()
    # The Locations list has it with no reload of the page.
    page.wait_for_function(LIST_HAS, arg=["BOX-1", "rgb(107, 79, 18)"])
    assert page.evaluate("window.__toasts") == []
    _no_errors(page)


def test_the_toolheads_are_one_pick(card):
    page = card.page
    page.locator(_of("Tool Head", PICK)).click()
    _choose(page, "#224466")
    _said(page, "Tool Head", "Saved.")
    assert _fills(page, "Tool Head") == ["rgb(34, 68, 102)"] * 3 and _fills(page, "Printer") == ["rgb(111, 66, 193)"]
    assert card.fcc.cfg["type_badge_colors"] == {"Tool Head": "#224466"}


def test_the_color_it_has_already_is_no_pick(card):
    page = card.page
    page.locator(_of("Printer", PICK)).click()
    _choose(page, "#123456", "#6f42c1")             # there and back
    page.wait_for_timeout(150)
    assert _posts(page) == [] and page.locator(_of("Printer", SAID)).text_content() == ""
    # Its badge is as it was, words included.
    assert page.locator(_of("Printer", BADGE)).evaluate("(e) => [getComputedStyle(e).backgroundColor, getComputedStyle(e).color]") == [
        "rgb(111, 66, 193)", "rgb(255, 255, 255)"]


def test_a_color_box_closed_with_nothing_chosen_sends_nothing(card):
    page = card.page
    page.locator(_of("Printer", PICK)).click()
    _close(page)
    page.wait_for_timeout(100)
    assert _posts(page) == [] and _fills(page, "Printer") == ["rgb(111, 66, 193)"]


def test_another_rows_box_opened_first_never_takes_the_color_chosen_before(card):
    """The browser says a color box closed after the click that opened the next one."""
    page = card.page
    page.locator(_of("Printer", PICK)).click()
    _choose(page, "#224466", close=False)
    page.locator(_of("Room", PICK)).click()
    _close(page)                                    # the first box's, late
    _said(page, "Printer", "Saved.")
    _choose(page, "#c3cad3")                        # the second box is still the Room's
    _said(page, "Room", "Saved.")
    assert card.fcc.cfg["type_badge_colors"] == {"Printer": "#224466", "Room": "#c3cad3"}
    assert [p["kind"] for p in _posts(page)] == ["Printer", "Room"]


def test_back_to_the_default_and_a_double_enter_on_it(card):
    page = card.page
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#c3cad3")
    _said(page, "Room", "Saved.")
    opened = len(page.evaluate("window.__opened"))
    page.locator(_of("Room", RESET)).focus()
    _stop_the_clock(page)
    page.keyboard.press("Enter")
    page.wait_for_selector(_of("Room", RESET), state="hidden")
    _said(page, "Room", "Saved.")
    assert _posts(page)[-1] == {"kind": "Room", "color": None} and card.fcc.cfg["type_badge_colors"] == {}
    assert _fills(page, "Room") == ["rgb(248, 249, 250)"] * 2 and page.locator(_of("Room", RESET)).is_hidden()
    # The button is gone: the keyboard is on the row's other one, where the second Enter presses nothing.
    assert _keyboard_on(page) == ["Room", "pick"]
    page.keyboard.press("Enter")
    page.wait_for_timeout(100)
    assert len(page.evaluate("window.__opened")) == opened


def test_the_keyboard_stays_on_its_button_through_a_save(card):
    page = card.page
    page.locator(_of("Attic", PICK)).focus()
    page.keyboard.press("Enter")
    assert page.evaluate("window.__opened") == ["#6c757d"]
    _choose(page, "#335544")
    _said(page, "Attic", "Saved.")
    assert _keyboard_on(page) == ["Attic", "pick"]


def test_a_later_color_goes_once_the_one_before_it_has_landed(card):
    page = card.page
    _hold(page, "POST")
    for color in ("#111111", "#222222", "#333333"):
        page.locator(_of("Printer", PICK)).click()
        _choose(page, color)
        assert _held(page) == 1                                     # one on its way, the later ones wait
    assert page.evaluate("window.__opened") == ["#6f42c1", "#111111", "#222222"]
    assert _fills(page, "Printer") == ["rgb(51, 51, 51)"]           # the last one chosen, all along
    # Between the two saves too: the first one's color never comes back.
    page.evaluate("""(s) => { window.__drawn = new Set(); const look = () => window.__drawn.add(getComputedStyle(document.querySelector(s)).backgroundColor);
        const o = new MutationObserver(look); o.observe(document.querySelector('#config-type-colors'), { childList: true, subtree: true }); }""", _of("Printer", BADGE))
    _let_go(page)
    page.wait_for_function("() => window.__req.filter((r) => r.method === 'POST').length === 2")
    _said(page, "Printer", "Saved.")
    assert _fills(page, "Printer") == ["rgb(51, 51, 51)"] and page.evaluate("[...window.__drawn]") == ["rgb(51, 51, 51)"]
    page.wait_for_timeout(200)
    assert [p["color"] for p in _posts(page)] == ["#111111", "#333333"]
    assert card.fcc.cfg["type_badge_colors"] == {"Printer": "#333333"}


def test_back_to_the_default_shows_at_once(card):
    page = card.page
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#c3cad3")
    _said(page, "Room", "Saved.")
    _hold(page, "POST")
    page.locator(_of("Room", RESET)).click()
    assert _held(page) == 1 and _fills(page, "Room") == ["rgb(248, 249, 250)"] * 2 and page.locator(_of("Room", SAID)).text_content() == ""
    _let_go(page)
    page.wait_for_selector(_of("Room", RESET), state="hidden")
    _said(page, "Room", "Saved.")


def test_back_to_the_color_fcc_has_meanwhile_sends_nothing_more(card):
    page = card.page
    _hold(page, "POST")
    for color in ("#111111", "#222222", "#111111"):
        page.locator(_of("Printer", PICK)).click()
        _choose(page, color)
    _let_go(page)
    _said(page, "Printer", "Saved.")
    page.wait_for_timeout(200)
    assert [p["color"] for p in _posts(page)] == ["#111111"] and _fills(page, "Printer") == ["rgb(17, 17, 17)"]


def test_a_list_drawn_again_under_an_open_color_box_keeps_the_box_the_color_and_the_keyboard(card):
    """Settings opened again: the rows FCC said last, then the read's, which has a kind more."""
    page = card.page
    card.fcc.rows.append({"LocationID": "CART-1", "Name": "", "Type": "Cart", "parent_id": None})
    _hold(page, "GET")
    page.evaluate("() => window.renderTypeColors()")
    page.locator(_of("Printer", PICK)).focus()
    page.keyboard.press("Enter")
    _choose(page, "#224466", close=False)
    page.evaluate("([i, r]) => { window.__box = document.querySelector(i); document.querySelector(r).dataset.old = '1'; }",
                  [INPUT, _of("Printer")])
    _let_go(page)
    page.wait_for_selector(_of("Cart"))
    assert page.locator(_of("Printer")).get_attribute("data-old") is None and _keyboard_on(page) == ["Printer", "pick"]
    assert page.evaluate("(s) => document.querySelector(s) === window.__box && window.__box.value === '#224466'", INPUT)
    assert _fills(page, "Printer") == ["rgb(34, 68, 102)"]
    _close(page)
    _said(page, "Printer", "Saved.")
    assert card.fcc.cfg["type_badge_colors"]["Printer"] == "#224466"


def test_two_kinds_saved_one_after_the_other_both_reach_the_list(card):
    """The second one's read of the rows is asked for while the first one's, read before it, is
    still on its way back."""
    page = card.page
    _hold(page, "GET", "/api/locations", answer=True)
    for kind, color in (("Printer", "#224466"), ("Room", "#c3cad3")):
        page.locator(_of(kind, PICK)).click()
        _choose(page, color)
        _said(page, kind, "Saved.")
    assert _held(page) == 1
    _let_go(page)
    page.wait_for_function(LIST_HAS, arg=["PRINTER-1", "rgb(34, 68, 102)"])
    page.wait_for_function(LIST_HAS, arg=["ROOM-1", "rgb(195, 202, 211)"])
    page.wait_for_timeout(200)
    assert len([r for r in page.evaluate("window.__req") if r["u"] == "/api/locations"]) == 2     # one more, not one after another


def test_a_read_from_before_a_save_never_draws_over_it(card):
    """Settings opened, a color picked at once: the list's read left before the save."""
    page = card.page
    _hold(page, "GET", "/api/type_badges", answer=True)
    page.evaluate("() => window.renderTypeColors()")
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#c3cad3")
    _said(page, "Room", "Saved.")
    _let_go(page)
    page.wait_for_function("() => window.__req.filter((r) => r.u === '/api/type_badges' && r.method === 'GET').length === 2")
    page.wait_for_timeout(200)
    assert _fills(page, "Room") == ["rgb(195, 202, 211)"] * 2 and page.locator(_of("Room", RESET)).is_visible()


def test_settings_opened_again_shows_what_another_browser_picked_since(card):
    """A color saved here stands over a read from before its save, never over a later one."""
    page = card.page
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#c3cad3")
    _said(page, "Room", "Saved.")
    for theirs, shows in (({"Room": "#333333"}, "rgb(51, 51, 51)"), ({}, "rgb(248, 249, 250)")):
        card.fcc.cfg["type_badge_colors"] = theirs
        page.evaluate("() => window.renderTypeColors()")
        page.wait_for_function("([s, rgb]) => getComputedStyle(document.querySelector(s)).backgroundColor === rgb",
                               arg=[_of("Room", BADGE), shows])
        assert page.locator(_of("Room", RESET)).is_visible() == bool(theirs)


LOSE_THE_ANSWERS = """() => { const real = window.fetch; window.fetch = (u, o) => (o && o.method === 'POST'
    ? real(u, o).then(() => Promise.reject(new TypeError('the answer was lost'))) : real(u, o)); }"""


def test_a_color_saved_though_its_answer_was_lost_is_saved(card):
    """FCC is asked what it has, so nobody has to be told of the lost answer."""
    page = card.page
    page.evaluate(LOSE_THE_ANSWERS)
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#c3cad3")
    _said(page, "Room", "Saved.")
    assert _fills(page, "Room") == ["rgb(195, 202, 211)"] * 2 and page.locator(_of("Room", RESET)).is_visible()
    assert page.evaluate("window.__toasts") == []
    # The Locations list has it too.
    page.wait_for_function(LIST_HAS, arg=["ROOM-1", "rgb(195, 202, 211)"])


def test_a_color_picked_while_fcc_is_asked_what_it_has_never_goes_before_an_older_one(card):
    """An answer lost, the list read again: a pick made meanwhile waits, and only the last one goes."""
    page = card.page
    page.evaluate(LOSE_THE_ANSWERS)
    _hold(page, "GET", "/api/type_badges")
    for color in ("#111111", "#222222", "#333333"):
        page.locator(_of("Room", PICK)).click()
        _choose(page, color)
        page.wait_for_function("() => window.__heldCount === 1")
        page.wait_for_timeout(100)
        assert [p["color"] for p in _posts(page)] == ["#111111"]
        assert _fills(page, "Room")[0] == "rgb({0}, {0}, {0})".format(int(color[1:3], 16))
    _let_go(page)
    page.wait_for_function("() => window.__req.filter((r) => r.method === 'POST').length === 2")
    _said(page, "Room", "Saved.")
    page.wait_for_function("() => window.__req.filter((r) => r.u === '/api/type_badges' && r.method === 'GET').length === 3")
    assert [p["color"] for p in _posts(page)] == ["#111111", "#333333"]
    assert card.fcc.cfg["type_badge_colors"] == {"Room": "#333333"} and _fills(page, "Room")[0] == "rgb(51, 51, 51)"


def test_with_no_answer_at_all_the_list_never_says_it_shows_what_fcc_has(card):
    page = card.page
    page.evaluate("() => { window.fetch = () => Promise.reject(new TypeError('gone')); }")
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#c3cad3")
    _said(page, "Room", "No answer.")
    assert page.evaluate("window.__toasts") == [
        {"msg": "FCC didn't answer, so the page can't tell whether the Room badge color was saved.", "type": "warning", "ms": 7000}]
    assert page.locator(CARD + " [data-tc-why]").inner_text() == "⚠️ FCC didn't answer. The list shows what FCC said last."
    assert _fills(page, "Room") == ["rgb(248, 249, 250)"] * 2


@pytest.mark.parametrize("how, words", [
    ("no answer", "FCC didn't answer, and the Room badge color isn't saved. Try again in a moment."),
    ("not JSON", "FCC's answer couldn't be read, and the Room badge color isn't saved. Try again in a moment."),
    ("refused", "Couldn't save the color for Room: FCC's settings file couldn't be read or written. "
                "Try again in a moment; if it fails again, the Activity Log says why.")])
def test_a_color_that_isnt_saved_is_said_and_the_row_shows_what_fcc_has(card, how, words):
    page, fcc_ = card.page, card.fcc
    if how == "refused":
        fcc_.ends["with"] = (False, "disk full")
    else:
        page.evaluate("""(how) => { const real = window.fetch; window.fetch = (u, o) => {
            if (!o || o.method !== 'POST') return real(u, o);
            window.__req.push({ u, method: 'POST', body: JSON.parse(o.body) });
            return how === 'no answer' ? Promise.reject(new TypeError('gone'))
                : Promise.resolve({ ok: false, status: 502, json: () => Promise.reject(new SyntaxError('no')) }); }; }""", how)
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#c3cad3")
    _said(page, "Room", "Not saved.")
    assert page.locator(_of("Room", SAID)).evaluate("(e) => getComputedStyle(e).color") == "rgb(255, 218, 106)"
    assert page.evaluate("window.__toasts") == [{"msg": words, "type": "warning", "ms": 7000}]
    assert _fills(page, "Room") == ["rgb(248, 249, 250)"] * 2 and page.locator(_of("Room", RESET)).is_hidden()
    assert contrast_offenders(page.locator(CARD)) == []
    # And the same color can be picked again; the words about the last one go as its box opens.
    page.locator(_of("Room", PICK)).click()
    assert page.locator(_of("Room", SAID)).text_content() == ""
    _choose(page, "#c3cad3")
    page.wait_for_function("() => window.__req.filter((r) => r.method === 'POST').length === 2")


def test_a_color_box_left_with_escape_leaves_no_color_behind(card):
    """The save before it was refused meanwhile, so the color the box goes back to is no longer
    the kind's: the row went on showing it, and the next row's button saved it."""
    page = card.page
    card.fcc.ends["with"] = (False, "disk full")
    _hold(page, "POST")
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#afb0b1")
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#112233", close=False)
    _let_go(page)
    page.wait_for_function("() => window.__toasts.length === 1")
    assert _fills(page, "Room") == ["rgb(17, 34, 51)"] * 2 and page.locator(_of("Room", SAID)).text_content() == ""
    _choose(page, "#afb0b1", close=False)               # Escape: the color it opened on, and no `change`
    assert _fills(page, "Room") == ["rgb(248, 249, 250)"] * 2
    page.locator(_of("Printer", PICK)).click()
    page.wait_for_timeout(100)
    assert [p["kind"] for p in _posts(page)] == ["Room"]


@pytest.mark.parametrize("opened_by", ["mouse", "key"])
def test_the_enter_that_closes_the_color_box_presses_nothing_more(card, opened_by):
    """A second one right after it, a person's or a scanner's that ends with CR LF, opened the box
    again, and it took the next scan's keys as well."""
    page = card.page
    if opened_by == "mouse":
        page.locator(_of("Room", PICK)).click()
    else:
        page.locator(_of("Room", PICK)).focus()
        # Its release goes to the box.
        page.evaluate("() => window.addEventListener('keyup', (e) => e.stopImmediatePropagation(), { capture: true, once: true })")
        page.keyboard.press("Enter")
    assert page.evaluate("window.__opened.length") == 1
    _choose(page, "#c3cad3")
    page.evaluate("""() => { const at = Date.now(); window.__late = 0; Date.now = () => at + window.__late;
        document.activeElement.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', bubbles: true })); }""")
    for late, opened in ((40, 1), (690, 1), (710, 2)):
        page.evaluate("(ms) => { window.__late = ms; }", late)
        page.keyboard.press("Enter")
        assert page.evaluate("window.__opened.length") == opened, late


def test_a_list_that_cant_be_read_says_so_and_tries_again(card, monkeypatch):
    page = card.page
    with monkeypatch.context() as m:
        m.setattr(locations_db, "last_read_failed", lambda: True)
        page.evaluate("() => window.renderTypeColors()")
        page.wait_for_selector(CARD + " [data-tc-retry]")
        text = page.locator(CARD).inner_text()
        assert "FCC couldn't read the locations file, so it can't list your kinds of location. Try again in a moment." in text
        assert "The list shows what FCC said last." in text and page.locator(CARD + " [data-tc-kind]").count() == 6
        assert contrast_offenders(page.locator(CARD)) == []
    _hold(page, "GET")
    _stop_the_clock(page)
    page.locator(CARD + " [data-tc-retry]").focus()
    page.keyboard.press("Enter")
    # It says it is trying, and a second press meanwhile asks nothing more.
    assert page.locator(CARD + " [data-tc-retry]").inner_text() == "↻ Trying…"
    page.keyboard.press("Enter")
    assert _held(page) == 1
    _let_go(page)
    page.wait_for_selector(CARD + " [data-tc-retry]", state="hidden")
    # The keyboard goes to the first color, and the second Enter of a double press opens nothing there.
    assert _keyboard_on(page) == ["Printer", "pick"]
    page.keyboard.press("Enter")
    page.wait_for_timeout(100)
    assert page.evaluate("window.__opened") == []


@pytest.mark.parametrize("width", [390, 1600])
def test_a_double_click_on_try_again_presses_nothing_more(card, width):
    """The notice goes with its button, and on a phone a row's Change color… can lie there then."""
    page = card.page
    page.set_viewport_size({"width": width, "height": 900})
    page.evaluate("() => { window.__real = window.fetch; window.fetch = () => Promise.reject(new TypeError('gone')); window.renderTypeColors(); }")
    page.wait_for_function("(s) => document.querySelector(s).textContent === '↻ Try again'", arg=CARD + " [data-tc-retry]")
    page.evaluate("() => { window.fetch = window.__real; }")
    page.locator(CARD + " [data-tc-retry]").scroll_into_view_if_needed()
    at = page.locator(CARD + " [data-tc-retry]").bounding_box()
    spot = (at["x"] + at["width"] / 2, at["y"] + at["height"] / 2)
    _stop_the_clock(page)
    page.mouse.click(*spot)
    page.wait_for_selector(CARD + " [data-tc-retry]", state="hidden")
    # Whatever lies there now: a row's button, put there.
    page.evaluate("""([s, x, y]) => { const b = document.querySelector(s); Object.assign(b.style, { position: 'fixed', left: `${x - 30}px`, top: `${y - 10}px` }); }""",
                  [_of("Printer", PICK), *spot])
    assert page.evaluate("([x, y]) => !!document.elementFromPoint(x, y).closest('[data-tc-pick]')", list(spot))
    page.mouse.click(*spot, click_count=2)
    page.wait_for_timeout(100)
    assert page.evaluate("window.__opened") == []


@pytest.mark.parametrize("answers", [False, True])
def test_a_first_read_that_fails_says_why_and_try_again_draws_the_list(isolated_page, fcc, monkeypatch, answers):  # noqa: F811
    with monkeypatch.context() as m:
        if answers:
            m.setattr(locations_db, "last_read_failed", lambda: True)
        page = _card(isolated_page, fcc, None if answers else
                     "() => { window.__real = window.fetch; window.fetch = () => Promise.reject(new TypeError('gone')); }").page
        why = page.locator(CARD + " [data-tc-why]")
        page.wait_for_selector(CARD + " [data-tc-retry]")
        page.wait_for_function("(s) => document.querySelector(s).textContent === '↻ Try again'", arg=CARD + " [data-tc-retry]")
        assert why.inner_text() == ("⚠️ FCC couldn't read the locations file, so it can't list your kinds of location. Try again in a moment."
                                    if answers else "⚠️ FCC didn't answer, so the colors can't be shown.")
        assert page.locator(CARD + " [data-tc-kind]").count() == 0 and "Loading…" not in page.locator(CARD).inner_text()
    if not answers:
        page.evaluate("() => { window.fetch = window.__real; }")
    page.locator(CARD + " [data-tc-retry]").click()
    page.wait_for_selector(_of("Printer"))
    assert why.is_hidden()


@pytest.mark.parametrize("ends", ["Saved.", "Not saved.", "No answer."])
@pytest.mark.parametrize("width", [1600, 1100, 800, 560, 390])
def test_a_press_on_another_rows_button_that_closes_the_color_box_opens_its_own(card, width, ends):
    """The press itself closes the open box, so that row's save, and its answer, come before the
    release: nothing may move, or be drawn again, under the pointer, however the save went."""
    page = card.page
    page.set_viewport_size({"width": width, "height": 1000})
    if ends == "Not saved.":
        card.fcc.ends["with"] = (False, "disk full")
    if ends == "No answer.":
        page.evaluate("() => { window.fetch = () => Promise.reject(new TypeError('gone')); }")
    tops = "(s) => [...document.querySelectorAll(s)].map((r) => r.getBoundingClientRect().top)"
    before = page.evaluate(tops, CARD + " [data-tc-kind]")
    page.locator(_of("Tool Head", PICK)).click()
    _choose(page, "#224466", close=False)
    at = page.locator(_of("Room", PICK)).bounding_box()
    page.mouse.move(at["x"] + at["width"] / 2, at["y"] + 3)
    page.mouse.down()
    _close(page)
    _said(page, "Tool Head", ends)
    assert page.evaluate(tops, CARD + " [data-tc-kind]") == before
    page.mouse.up()
    assert page.evaluate("window.__opened") == ["#3d2c66", "#f8f9fa"]
    if ends != "Saved.":
        return
    _choose(page, "#c3cad3")
    _said(page, "Room", "Saved.")
    assert card.fcc.cfg["type_badge_colors"] == {"Tool Head": "#224466", "Room": "#c3cad3"}


def test_a_row_keeps_room_for_its_words(card):
    """Whatever a person's own Type leaves of the line on a phone, the words that come after a
    save make no row taller."""
    page = card.page
    page.set_viewport_size({"width": 390, "height": 900})
    kinds = ["Cabinet " + "x" * n for n in range(4, 26, 3)]
    card.fcc.rows += [{"LocationID": f"C-{i}", "Name": "", "Type": t, "parent_id": None} for i, t in enumerate(kinds)]
    page.evaluate("() => window.renderTypeColors()")
    page.wait_for_selector(_of(kinds[-1]))
    tall = "(s) => [...document.querySelectorAll(s)].map((r) => r.getBoundingClientRect().height)"
    before = page.evaluate(tall, CARD + " [data-tc-kind]")
    card.fcc.ends["with"] = (False, "disk full")
    for kind in kinds:
        page.locator(_of(kind, PICK)).click()
        _choose(page, "#224466")
        _said(page, kind, "Not saved.")
    assert page.evaluate(tall, CARD + " [data-tc-kind]") == before


def test_back_to_the_default_never_comes_where_change_color_was(card):
    """On a phone too narrow for both on one line, a second tap there undid the color just saved."""
    page = card.page
    page.set_viewport_size({"width": 300, "height": 900})
    at = """([row, what]) => { const r = document.querySelector(row), b = r.querySelector(what).getBoundingClientRect();
        return [Math.round(b.top - r.getBoundingClientRect().top), Math.round(b.height)]; }"""
    page.evaluate("() => document.documentElement.setAttribute('data-fcc-text-size', 'xlarge')")
    was = page.evaluate(at, [_of("Attic"), PICK])
    page.locator(_of("Attic", PICK)).click()
    _choose(page, "#224466")
    _said(page, "Attic", "Saved.")
    reset = page.evaluate(at, [_of("Attic"), RESET])
    assert page.evaluate(at, [_of("Attic"), PICK]) == was and reset[0] >= was[0] + was[1], (was, reset)


def test_the_hidden_color_input_never_makes_settings_scroll_sideways(card):
    """It lies under the last button pressed, and stayed out there in a window made narrower since."""
    page = card.page
    page.set_viewport_size({"width": 1600, "height": 900})
    page.locator(_of("Room", PICK)).click()
    left = page.locator(INPUT).bounding_box()["x"]
    assert left == pytest.approx(page.locator(_of("Room", PICK)).bounding_box()["x"], abs=1) and left > 800
    _close(page)
    page.set_viewport_size({"width": 700, "height": 900})
    assert page.evaluate("""() => { const over = [document.documentElement, ...document.querySelectorAll('#configModal, #configModal *')]
        .filter((e) => e.scrollWidth > e.clientWidth && getComputedStyle(e).overflowX !== 'hidden' && e.clientWidth);
        return over.map((e) => e.className || e.tagName); }""") == []


def test_two_saves_answered_the_other_way_round_are_both_shown(card):
    """The first one's answer comes last, and was worked out before the second."""
    page = card.page
    page.evaluate("""() => { const real = window.fetch; let go; const gate = new Promise((r) => { go = r; }); let first = true;
        window.__letGo = go;
        window.fetch = (u, o) => { const sent = real(u, o); if (!o || o.method !== 'POST' || !first) return sent;
            first = false; return gate.then(() => sent); }; }""")
    for kind, color in (("Printer", "#224466"), ("Room", "#c3cad3")):
        page.locator(_of(kind, PICK)).click()
        _choose(page, color)
    _said(page, "Room", "Saved.")
    _let_go(page)
    _said(page, "Printer", "Saved.")
    assert _fills(page, "Printer") == ["rgb(34, 68, 102)"] and _fills(page, "Room") == ["rgb(195, 202, 211)"] * 2
    assert page.locator(_of("Printer", RESET)).is_visible() and page.locator(_of("Room", RESET)).is_visible()


def test_back_to_the_default_drops_a_color_still_being_chosen(card):
    """In a browser whose color box stays open meanwhile."""
    page = card.page
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#c3cad3")
    _said(page, "Room", "Saved.")
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#112233", close=False)
    page.locator(_of("Room", RESET)).click()
    page.wait_for_selector(_of("Room", RESET), state="hidden")
    _said(page, "Room", "Saved.")
    _close(page)
    page.wait_for_timeout(100)
    assert [p["color"] for p in _posts(page)] == ["#c3cad3", None]
    assert card.fcc.cfg["type_badge_colors"] == {} and _fills(page, "Room") == ["rgb(248, 249, 250)"] * 2


@pytest.mark.parametrize("width, size", [(300, "xlarge"), (390, "standard"), (1600, "standard")])
def test_a_double_click_on_back_to_the_default_presses_nothing_more(card, width, size):
    """Change color… is right beside it, or right above it where each takes a line: a second press
    that slips onto it opened the color box."""
    page = card.page
    page.set_viewport_size({"width": width, "height": 800})
    page.evaluate("(s) => document.documentElement.setAttribute('data-fcc-text-size', s)", size)
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#c3cad3")
    _said(page, "Room", "Saved.")
    page.locator(_of("Room", RESET)).scroll_into_view_if_needed()
    reset, pick = (page.locator(_of("Room", b)).bounding_box() for b in (RESET, PICK))
    beside = reset["y"] == pick["y"]
    assert beside == (width != 300)
    if beside:
        middle = pick["y"] + pick["height"] / 2
        spots = [(reset["x"] + reset["width"] - 2, middle), (pick["x"] + 2, middle)]
    else:
        middle = pick["x"] + pick["width"] / 2
        spots = [(middle, reset["y"] + 2), (middle, pick["y"] + pick["height"] - 2)]
    _stop_the_clock(page)
    page.mouse.click(*spots[0])
    page.wait_for_selector(_of("Room", RESET), state="hidden")
    _said(page, "Room", "Saved.")
    assert page.evaluate("([x, y]) => document.elementFromPoint(x, y).closest('button').hasAttribute('data-tc-pick')", list(spots[1]))
    page.mouse.click(*spots[1], click_count=2)
    page.wait_for_timeout(100)
    assert page.evaluate("window.__opened.length") == 1 and [p["color"] for p in _posts(page)] == ["#c3cad3", None]


def test_the_hidden_color_input_never_has_the_keyboard(card):
    """A scan's keys on an input are lost to the scan accumulator; on a button they aren't."""
    page = card.page
    assert page.locator(CARD + " input").count() == 1
    assert page.locator(INPUT).evaluate("(e) => [e.tabIndex, getComputedStyle(e).opacity, getComputedStyle(e).pointerEvents]") == [
        -1, "0", "none"]
    page.locator(_of("Printer", PICK)).focus()
    page.keyboard.type("LOC:SHELF-1")
    assert _keyboard_on(page) == ["Printer", "pick"] and page.evaluate("window.__opened") == []


def test_the_card_is_readable(card):
    page = card.page
    page.locator(_of("Room", PICK)).click()
    _choose(page, "#c3cad3")
    _said(page, "Room", "Saved.")
    assert contrast_offenders(page.locator(CARD)) == []
    scored = {o["text"] for o in contrast_offenders(page.locator(CARD), min_ratio=100)}
    card.fcc.ends["with"] = (False, "disk full")
    page.locator(_of("Printer", PICK)).click()
    _choose(page, "#224466")
    _said(page, "Printer", "Not saved.")
    assert contrast_offenders(page.locator(CARD)) == []
    scored |= {o["text"] for o in contrast_offenders(page.locator(CARD), min_ratio=100)}
    for words in ("Printer", "3 locations", "Change color…", "Back to the default", "Saved.", "Not saved.",
                  "Unassigned, Unknown and locations only Spoolman has keep their own look."):
        assert any(words in t for t in scored), (words, scored)


@pytest.mark.parametrize("width", [360, 412, 768])
@pytest.mark.parametrize("size", ["standard", "xlarge"])
def test_the_card_fits_a_phone(card, width, size):
    page = card.page
    card.fcc.rows.append({"LocationID": "LONG-1", "Name": "", "Type": "Under-the-workbench-parts-cabinet-with-a-long-name", "parent_id": None})
    card.fcc.pick("Under-the-workbench-parts-cabinet-with-a-long-name", "#335544")
    page.set_viewport_size({"width": width, "height": 800})
    page.evaluate("(s) => { document.documentElement.setAttribute('data-fcc-text-size', s); window.renderTypeColors(); }", size)
    page.wait_for_selector(_of("Under-the-workbench-parts-cabinet-with-a-long-name", RESET))
    out = page.evaluate("""(s) => { const box = document.querySelector(s).getBoundingClientRect();
        return [...document.querySelectorAll(s + ' .badge, ' + s + ' button, ' + s + ' .fcc-tc-count')]
            .filter((e) => { const r = e.getBoundingClientRect(); return r.width && (r.right > box.right + 1 || r.left < box.left - 1); })
            .map((e) => e.textContent.trim()); }""", CARD)
    assert out == [] and page.evaluate("document.documentElement.scrollWidth <= innerWidth")
