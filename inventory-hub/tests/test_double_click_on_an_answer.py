"""A double click on a question's answer: the second press reaches nothing behind it.

Group 62.3 took care of a double click on the button that ASKS. Answered, a question closes
under the pointer too, and the second press of a double click on its Cancel or its Yes went
to whatever lay behind it: a slot's tile, a button of the window under it, the dashboard. The
questions a move asks never told the page so (window.fccShieldNextPress, as FCC's other windows
do), and nor did the slot picker, whose tile, Cancel, Back and Retry each close it or draw
something else under the pointer.

The real modules in `isolated_page` (test_question_arming_62_3_js's), real mouse presses, no
network. Behind each question lies a control as big as the page: what it hears is what the
second press reached. RED on 1cddaa0d for every double click here.
"""
from __future__ import annotations

import pytest

from test_question_arming_62_3_js import RECORD, THREE_WAY, YES_NO, _later, apage  # noqa: F401  (apage: the fixture)
from test_slot_picker_double_enter_62_10_js import BOX_MODEL, OCCUPIED_MODEL

BEHIND = """() => { const b = document.createElement('button'); b.id = 'behind'; b.textContent = 'behind';
    b.style.cssText = 'position:fixed; inset:0; width:100vw; height:100vh; z-index:1;'; window.__behind = [];
    ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click', 'dblclick'].forEach((t) =>
        b.addEventListener(t, () => window.__behind.push(t)));
    document.body.appendChild(b); }"""
SWAP = """() => { window.checkPrinterForHead = () => Promise.resolve({ active: false, known: true, state: 'IDLE', printer_name: 'XL' });
    const b = document.createElement('button');
    Object.assign(b.dataset, { toolhead: 'XL-1', box: 'LR-MDB-1', slot: '1', spoolId: '57' });
    window.quickSwapTap(b); }"""
PICK = """([m, spool]) => { window.__models = { 'CR-MDB-1': m }; window.__picked = undefined;
    window.openSlotPicker({ location: 'CR-MDB-1', spool }).then((r) => { window.__picked = r; }); }"""
Q, SW, RS, SP = "#fcc-active-print-confirm-overlay", "#fcc-quickswap-confirm-overlay", "#fcc-record-source", "#fcc-slot-picker"

QUESTIONS = {      # what asks, the question, its answers
    "printing": (YES_NO, None, Q, [".fcc-apc-yes", ".fcc-apc-no"]),
    "three-way": (THREE_WAY, None, Q, [".fcc-apc-yes", ".fcc-apc-store", ".fcc-apc-no"]),
    "quick-swap": (SWAP, None, SW, ["#fcc-quickswap-yes", "#fcc-quickswap-no"]),
    "came-from": (RECORD, None, RS, [".fcc-rs-opt[data-rs-i='0']", ".fcc-rs-none", ".fcc-rs-cancel"]),
    "picker": (PICK, [BOX_MODEL, 6], SP, [".fcc-sp-tile[data-sp-idx='0']", ".btn[data-sp-act='cancel']",
                                          ".btn-close[data-sp-act='cancel']", "[data-sp-act='feeds']"]),
}
CASES = [pytest.param(q, a, id=f"{q}{a}") for q, (_, _, _, answers) in QUESTIONS.items() for a in answers]


def _ask(page, name, answer):
    """The question up and read; the middle of `answer`."""
    js, arg, root, _ = QUESTIONS[name]
    page.evaluate(js, arg)
    page.wait_for_selector(f"{root} {answer}")
    _later(page, 750)                                      # a person has read it
    b = page.locator(f"{root} {answer}").bounding_box()
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def _press(page, at, count=1):
    page.mouse.move(*at)
    page.mouse.down(click_count=count)
    page.mouse.up(click_count=count)


def _heard(page):
    return page.evaluate("() => window.__behind.splice(0)")


@pytest.mark.parametrize("name, answer", CASES)
def test_the_second_press_on_an_answer_reaches_nothing_behind_the_question(apage, name, answer):  # noqa: F811
    page = apage
    page.evaluate(BEHIND)
    at = _ask(page, name, answer)
    _press(page, at)
    page.wait_for_function("(sel) => !document.querySelector(sel)", arg=QUESTIONS[name][2])
    assert _heard(page) == [], "the answer itself went through to the page"
    _later(page, 120)
    _press(page, at, count=2)
    assert _heard(page) == [], "the second press of the double click pressed what lay behind"
    _later(page, 700)
    _press(page, at)
    assert "click" in _heard(page), "a press of its own, later, is a person's"


@pytest.mark.parametrize("name, answer", [c for c in CASES if c.id.endswith(("no", "store", "yes", "cancel"))])
def test_a_key_on_an_answer_holds_no_press_of_the_mouse(apage, name, answer):  # noqa: F811
    """A Space is no first press of a double click: the mouse's next press is a person's own."""
    page = apage
    page.evaluate(BEHIND)
    at = _ask(page, name, answer)
    page.locator(f"{QUESTIONS[name][2]} {answer}").focus()
    page.keyboard.press("Space")
    page.wait_for_function("(sel) => !document.querySelector(sel)", arg=QUESTIONS[name][2])
    _press(page, at)
    assert "click" in _heard(page)


COVER = "{ position: fixed !important; inset: 0 !important; width: auto !important; height: auto !important; z-index: 30000 !important; }"


@pytest.mark.parametrize("name, first, then, left", [
    ("a full slot's tile", ".fcc-sp-tile[data-sp-idx='1']", "[data-sp-choice='back']", "choice"),
    ("Back", "[data-sp-choice='back']", ".fcc-sp-tile[data-sp-idx='0']", "ready"),
    ("Retry", "[data-sp-act='retry']", ".fcc-sp-tile[data-sp-idx='0']", "ready"),
])
def test_the_pickers_next_view_takes_no_second_press(apage, name, first, then, left):  # noqa: F811
    """What a press draws in the picker lies under the pointer too: `then` covers the page here,
    the worst place it can come up."""
    page = apage
    model = {"read_ok": False, "read_error": "made up"} if name == "Retry" else OCCUPIED_MODEL
    page.evaluate(PICK, [model, 6])
    if name == "Back":
        page.wait_for_selector(f"{SP} .fcc-sp-tile[data-sp-idx='1']")
        page.locator(f"{SP} .fcc-sp-tile[data-sp-idx='1']").click()
    page.wait_for_selector(f"{SP} {first}")
    page.evaluate("(m) => { window.__models = { 'CR-MDB-1': m }; }", OCCUPIED_MODEL)
    _later(page, 750)
    b = page.locator(f"{SP} {first}").bounding_box()
    at = (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    page.add_style_tag(content=f"{SP} {then} {COVER}")
    _press(page, at)
    page.wait_for_selector(f"{SP} {then}")
    _later(page, 120)
    _press(page, at, count=2)
    page.wait_for_timeout(50)
    seen = "() => ({ view: (document.querySelector('#fcc-slot-picker .fcc-sp-panel') || { dataset: {} }).dataset.spState, picked: window.__picked === undefined })"
    assert page.evaluate(seen) == {"view": left, "picked": True}, f"the second press of a double click on {name} answered for the person"
    _later(page, 700)
    _press(page, at)
    page.wait_for_function("(was) => (document.querySelector('#fcc-slot-picker .fcc-sp-panel') || { dataset: {} }).dataset.spState !== was", arg=left)
