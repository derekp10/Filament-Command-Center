"""Group 71.6b: a click on a toast clears it and goes no further, hermetic.

Runs the REAL overlay_mount.js, inv_core.js (its showToast, never a stand-in) and, where a
test needs them, draggable_pill.js, shortcuts_registry.js and the scan accumulator, with the
real static/css/global.css, in `isolated_page` (a chromium with no route to any network), so
it RUNS under --offline. The presses are a REAL mouse's (page.mouse), or a real tap: a click
from code goes to the element it is called on, whatever the pointer would have hit, which is
how the old test of this passed while every real click went through.

The defect (Derek, 2026-12-26, his pick (a)): a toast says "Click to dismiss" and took no
pointer at all, so a click on it pressed what lay under it. On a red toast over a box's slots
it put a spool in one, and the toast stayed.

Pinned: the click clears that toast, and nobody else hears the press but the page's
capture-phase listeners of its pointerdown (window.fccShieldNextPress's recorder among them);
the keyboard stays in the box it was in; the second press of a double click reaches nothing
and clears no other toast that slid under the pointer, while the first one fades, once it has
gone, and with two or three up; Escape's ladder as it was, and neither it nor a click from code
shields the next press; a tap; a toast on its way out catches nothing; the ⌨️ list stays open
under a toast's click; a right press, a drag and a pill's drag; and "Scan to confirm" and a
person's Enter still answer a dialog a toast lies over.

Some presses on a toast don't clear it: those of a quick run that began on something else (a
double click that raised the toast, or closed what lay over it). They reach nothing.

And the stack stands in the middle of the page, so each toast that joins or leaves it moves the
others from under a click on its way (Group 71's review: the next click down the stack put a
spool in the slot under it). A press goes by how the stack stood before the first change of the
last 0.4 s: where a toast was, it is that toast's, wherever it is now (once that one has gone, the
page's, unless another lies there now: then nobody's); anywhere else it is the page's, whatever has
come up there. One a person clears leaves its room to the others until 1 s after the last of them,
or until another comes or ends, so they stay put while they are cleared one by one; and one that
ends by itself keeps the presses of its first 0.2 s from what it covered.

The page's clock is the test's (Date.now, and how long a changed stack lets presses through), so
the presses are as far apart as each test says, however busy the PC; what fades or has gone is
asked of the page.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import BASELINE_VIEWPORT
from test_audit_no_label_58_js import SHORTCUTS, real_shortcut_list, show_shortcut_list
from test_low_stock_glance_57_js import BOOTSTRAP_HIDDEN, GLOBAL_CSS, MODULES

HUB = Path(__file__).resolve().parent.parent
EVENTS = ["pointerdown", "mousedown", "pointerup", "mouseup", "click", "dblclick"]
MIDDLE = (BASELINE_VIEWPORT["width"] / 2, BASELINE_VIEWPORT["height"] / 2)     # where a toast comes up

# "Slot 3" fills the page, so whatever goes through a toast presses it; the weight box lies
# where the toasts come up.
PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head><body>
<button id="under" type="button" style="position:fixed;inset:0;width:100%;height:100%;border:0;background:#222;color:#fff">Slot 3</button>
<input id="weigh" type="text" style="position:fixed;left:50%;top:50%;width:16rem;margin:-1rem 0 0 -8rem">
</body></html>"""

PRELUDE = r"""
window.__errors = [];
window.addEventListener('error', (e) => window.__errors.push(String(e.message)));
window.registerShortcut = function () {};
window.fetch = () => new Promise(() => {});
// The page's clock is the test's, and so is an animation a script starts: what lets presses
// through the toasts after a change (inv_core.js, _changeToasts).
window.__T = 0;
{ const base = Date.now(); Date.now = () => base + window.__T; }
let __started = [];
{ const real = Element.prototype.animate;
  Element.prototype.animate = function (...a) { const it = real.apply(this, a); it.pause(); __started.push(it); return it; }; }
window.__later = (ms) => {
    window.__T += ms;
    __started = __started.filter((it) => {
        const at = Number(it.currentTime || 0) + ms;
        if (at >= it.effect.getTiming().duration) { it.finish(); return false; }
        it.currentTime = at;
        return true;
    });
};
// Presses whose end the page never hears, named in __unheard: before FCC's own listeners, which
// are on the window too (window.fccHearFirst).
window.__unheard = [];
['pointerup', 'mouseup', 'click'].forEach((type) => window.addEventListener(type, (e) => {
    const at = window.__unheard.indexOf(type);
    if (at < 0) return;
    window.__unheard.splice(at, 1);
    e.stopImmediatePropagation();
}, true));
window.__popIns = () => Array.from(document.querySelectorAll('.toast-msg')).flatMap((t) => t.getAnimations())
    .filter((it) => it instanceof CSSAnimation);
"""

# After the modules, as the page's later ones are: a press on Slot 3, one the page's delegated
# handlers hear (bubbling), and one its capture-phase listeners hear.
RECORDERS = r"""
window.__heard = [];
for (const type of %s) {
    document.getElementById('under').addEventListener(type, () => window.__heard.push('Slot 3 ' + type));
    document.addEventListener(type, () => window.__heard.push('page ' + type));
    document.addEventListener(type, () => window.__heard.push('capture ' + type), true);
}
window.__escapes = 0;
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') window.__escapes += 1; });
""" % EVENTS

TOLD = ["capture pointerdown"]       # all anybody hears of a press on a toast


def build(page, modules=("overlay_mount.js", "inv_core.js")):
    page.set_content(PAGE.format(css=GLOBAL_CSS.read_text(encoding="utf-8") + BOOTSTRAP_HIDDEN))
    page.add_script_tag(content=PRELUDE)
    for name in modules:
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.add_script_tag(content=RECORDERS)
    assert page.evaluate("window.__errors") == []
    return page


@pytest.fixture
def board(isolated_page):
    return build(isolated_page)


def toast(page, msg, kind="error", settled=True):
    """A toast raised by the page's own showToast, there for as long as the test needs it.
    `settled`: popped in, and up for a second already."""
    page.evaluate("([msg, kind]) => window.showToast(msg, kind, 600000)", [msg, kind])
    if settled:
        settle(page)


def settle(page):
    page.evaluate("""() => {
        window.__popIns().forEach((it) => it.finish());
        window.__later(1000); }""")


def hold_pop_in(page):
    """Every toast stays in its pop-in until the test lets it go (settle)."""
    page.evaluate("() => window.__popIns().forEach((it) => { it.pause(); it.currentTime = 150; })")


def later(page, ms):
    page.evaluate("(ms) => window.__later(ms)", ms)


def up(page):
    """The toasts up and not on their way out, oldest first."""
    return page.evaluate("""() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))
        .filter((t) => t.style.opacity !== '0').map((t) => t.innerText)""")


def gone(page, msg):
    page.wait_for_function("(m) => !Array.from(document.querySelectorAll('.toast-msg')).some((t) => t.innerText === m)",
                           arg=msg)


def moved(page):
    """The others have closed up on the room of the ones clicked away."""
    page.wait_for_function("() => !document.querySelector('.toast-room')")


def heard(page):
    return page.evaluate("() => window.__heard.splice(0)")


def middle_of(page, msg, up_from_bottom=None):
    """The middle of a toast, or a spot so many px above its lower edge."""
    r = page.evaluate("""(m) => { const t = Array.from(document.querySelectorAll('.toast-msg')).find((x) => x.innerText === m);
        const b = t.getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; }""", msg)
    return r[0] + r[2] / 2, (r[1] + r[3] - up_from_bottom if up_from_bottom else r[1] + r[3] / 2)


def press(page, at, count=1, button="left"):
    page.mouse.move(*at)
    page.mouse.down(button=button, click_count=count)
    page.mouse.up(button=button, click_count=count)


def at_point(page, at):
    """What a press there would hit: a toast by its words, anything else by its id."""
    return page.evaluate("""([x, y]) => { const e = document.elementFromPoint(x, y); const t = e.closest('.toast-msg');
        return t ? t.innerText : e.id; }""", list(at))


def lies_at(page, at):
    """The toast drawn at a spot, whether or not it takes the pointer just now."""
    return page.evaluate("""([x, y]) => { const t = Array.from(document.querySelectorAll('.toast-msg')).find((t) => {
        const b = t.getBoundingClientRect();
        return t.style.opacity !== '0' && x >= b.left && x <= b.right && y >= b.top && y <= b.bottom; });
        return t ? t.innerText : null; }""", list(at))


# --- the click ------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["error", "warning", "success", "info"])
def test_a_click_on_a_toast_clears_it_and_nobody_else_hears_it(board, kind):
    """RED on 3863629a: the click pressed Slot 3 and the toast stayed."""
    toast(board, "Couldn't move #57", kind)
    press(board, middle_of(board, "Couldn't move #57"))
    assert (up(board), heard(board)) == ([], TOLD)
    gone(board, "Couldn't move #57")


def test_a_toast_shows_the_hand_and_says_what_a_click_does(board):
    """The words were in its title all along, on a toast the pointer never found."""
    toast(board, "Couldn't move #57")
    said = board.evaluate("""() => { const t = document.querySelector('.toast-msg'); const s = getComputedStyle(t);
        return [t.title, s.cursor, s.pointerEvents, getComputedStyle(t.parentNode).pointerEvents]; }""")
    assert said == ["Click to dismiss", "pointer", "auto", "none"]


def test_the_space_between_two_toasts_lets_a_click_through(board):
    """A pin: the layer itself takes nothing, only the toasts do."""
    toast(board, "One")
    toast(board, "Two")
    x, y = middle_of(board, "One", up_from_bottom=-10)             # 10 px under it, of the 20 between them
    at = (x - 200, y)                                              # beside the weight box
    assert at_point(board, at) == "under"
    press(board, at)
    assert "Slot 3 click" in heard(board) and up(board) == ["One", "Two"]


def test_a_click_on_a_toast_over_a_weight_box_leaves_the_keyboard_in_it(board):
    """A reading typed after the click goes on into the box. RED on 3863629a: the click went
    to Slot 3 and took the keyboard with it."""
    board.focus("#weigh")
    board.keyboard.type("64")
    toast(board, "Couldn't move #57")
    press(board, middle_of(board, "Couldn't move #57", up_from_bottom=10))
    board.keyboard.type("5.5")
    assert board.evaluate("[document.activeElement.id, document.getElementById('weigh').value]") == ["weigh", "645.5"]
    assert (up(board), heard(board)) == ([], TOLD)


# --- the second press of a double click -------------------------------------------------------

@pytest.mark.parametrize("gap, fading", [(60, True), (290, True), (350, False), (690, False)])
def test_the_second_press_of_a_double_click_reaches_nothing(board, gap, fading):
    """While the toast fades (it takes no pointer then) and once it has gone. RED on 3863629a."""
    toast(board, "Couldn't move #57")
    at = middle_of(board, "Couldn't move #57")
    if fading:
        board.evaluate("() => { document.querySelector('.toast-msg').remove = () => {}; }")      # it stays in its fade
    press(board, at)
    if not fading:
        gone(board, "Couldn't move #57")
    later(board, gap)
    assert at_point(board, at) in ("under", "weigh"), "the toast still takes the pointer, so this tests nothing"
    press(board, at, count=2)
    assert heard(board) == TOLD
    # A person's next click there, once a double click can't be meant, goes where it points.
    later(board, 700)
    press(board, at)
    assert "page click" in heard(board)


def test_three_quick_clicks_on_one_toast_reach_nothing(board):
    """RED on 6e55881c: the third pressed Slot 3 (the shield let go with the second)."""
    toast(board, "Couldn't move #57")
    at = middle_of(board, "Couldn't move #57")
    for n in (1, 2, 3):
        press(board, at, count=n)
        later(board, 200)
    assert (up(board), heard(board)) == ([], TOLD)
    later(board, 200)                                             # 800 ms after the first
    press(board, at)
    assert "page click" in heard(board)


@pytest.mark.parametrize("words", [["One", "Two"], ["One", "Two", "Three"]])
@pytest.mark.parametrize("fading", [True, False], ids=["fading", "gone"])
def test_a_double_click_clears_one_toast_of_several(board, words, fading):
    """The next toast slides under the pointer once they close up (within the double click, on a
    slow PC), or the first one is still fading there. RED on 3863629a (neither press cleared
    anything)."""
    for w in words:
        toast(board, w)
    at = middle_of(board, "One", up_from_bottom=10)
    press(board, at)
    if not fading:
        gone(board, "One")
        moved(board)
        assert lies_at(board, at) in words[1:], "no other toast came under the pointer, so this tests nothing"
    later(board, 200)
    press(board, at, count=2)
    assert (up(board), heard(board)) == (words[1:], TOLD)
    # The next click, later, clears the one that is there.
    gone(board, "One")
    moved(board)
    later(board, 700)
    under = at_point(board, at)
    press(board, at)
    assert up(board) == [w for w in words[1:] if w != under] and heard(board) == TOLD


def test_a_press_somewhere_else_goes_on_at_once(board):
    """Only the double click's own second press is stopped. A pin of the shield's rule."""
    toast(board, "Couldn't move #57")
    press(board, middle_of(board, "Couldn't move #57"))
    heard(board)
    later(board, 100)
    press(board, (60, 60))
    assert "Slot 3 click" in heard(board)


# --- presses that aren't about the toast ------------------------------------------------------

def test_a_click_on_its_way_as_a_toast_pops_up_goes_where_it_was_aimed(board):
    """A click at a button just as a toast comes up over it, before anyone could have seen the
    toast: it presses the button, as it always did, and the message stays to be read. Once
    popped in, the toast takes the next one."""
    toast(board, "FCC didn't answer", settled=False)
    hold_pop_in(board)
    at = middle_of(board, "FCC didn't answer", up_from_bottom=10)
    later(board, 100)
    press(board, at)
    assert "Slot 3 click" in heard(board) and up(board) == ["FCC didn't answer"]
    settle(board)
    press(board, at)
    assert (up(board), heard(board)) == ([], TOLD)


def test_a_click_a_toast_comes_up_in_the_middle_of_is_not_lost(board):
    """The button is down as the toast comes up, and is let go over it: the click is the
    button's. (Caught by the toast, it would be nobody's, with no sign why nothing happened.)"""
    at = (MIDDLE[0], MIDDLE[1] + 30)
    board.mouse.move(*at)
    board.mouse.down()
    toast(board, "FCC didn't answer", settled=False)
    hold_pop_in(board)
    board.mouse.up()
    assert "Slot 3 click" in heard(board) and up(board) == ["FCC didn't answer"]


@pytest.mark.parametrize("held", [0, 400])
def test_a_click_another_toast_joins_in_the_middle_of_is_not_lost(board, held):
    """The same with one up already, and with a press held on. RED on 6e55881c: the new one
    took the release, and the button wasn't pressed."""
    toast(board, "One")
    at = (MIDDLE[0], middle_of(board, "One", up_from_bottom=-20)[1])      # under it: where the next one comes up
    board.mouse.move(*at)
    board.mouse.down()
    toast(board, "Two", settled=False)
    later(board, held)
    settle_now(board)
    board.mouse.up()
    assert "Slot 3 click" in heard(board) and up(board) == ["One", "Two"]
    later(board, 800)
    assert at_point(board, at) == "Two", "the new one didn't come up there, so this tests nothing"
    press(board, at)                                              # and the next click is the toast's
    assert (up(board), heard(board)) == (["One"], TOLD)


@pytest.mark.parametrize("by", ["code", "Enter"])
def test_a_button_held_down_keeps_its_press_whatever_else_is_clicked_meanwhile(board, by):
    """Held as a toast comes up under the pointer; meanwhile code clicks something, or a person's
    Enter does. RED on 9df44c8d: that click ended the held press, and Slot 3 never heard its own."""
    board.evaluate("""() => { const b = document.createElement('button'); b.id = 'other';
        b.style.cssText = 'position:fixed;left:0;top:0'; document.body.appendChild(b); }""")
    at = (MIDDLE[0], MIDDLE[1] + 30)
    board.mouse.move(*at)
    board.mouse.down()
    toast(board, "FCC didn't answer", settled=False)
    settle_now(board)
    later(board, 500)
    assert lies_at(board, at) == "FCC didn't answer"
    if by == "code":
        board.evaluate("document.getElementById('other').click()")
    else:
        board.focus("#other")
        board.keyboard.press("Enter")
    heard(board)
    board.mouse.up()
    assert "Slot 3 click" in heard(board) and up(board) == ["FCC didn't answer"]


def test_a_click_on_its_way_as_a_toast_joins_others_goes_where_it_was_aimed(board):
    """The same with one up already, where that one never stood. RED on 4e6b4e9d: the new one
    took the click, and Slot 3 wasn't pressed."""
    toast(board, "One")
    toast(board, "Two", settled=False)
    hold_pop_in(board)
    later(board, 100)
    at = middle_of(board, "Two", up_from_bottom=10)
    press(board, at)
    assert "Slot 3 click" in heard(board) and up(board) == ["One", "Two"]
    settle(board)
    press(board, at)
    assert (up(board), heard(board)) == (["One"], TOLD)


def test_a_click_on_its_way_as_a_toast_takes_a_fading_ones_place_goes_where_it_was_aimed(board):
    """The last one went from sight 0.25 s before it, and is still there, fading. RED on 4e6b4e9d:
    the new one wasn't "alone", and took the click."""
    toast(board, "One")
    board.evaluate("""() => { const real = window.setTimeout, held = {};
        window.setTimeout = (fn, ms, ...a) => (ms === 200 || ms === 300 ? ((held[ms] = fn), 0) : real(fn, ms, ...a));
        _clearToast(document.querySelector('.toast-msg'), 'ended');
        held[200]();                                          // its own presses are over
        window.showToast('Two', 'error', 600000);
        held[300](); }""")
    gone(board, "One")
    later(board, 300)
    at = middle_of(board, "Two", up_from_bottom=10)
    press(board, at)
    assert "Slot 3 click" in heard(board) and up(board) == ["Two"]


def test_the_double_click_that_raised_a_toast_never_clears_it_unread(board):
    """The first click of a double click raises it, right under the pointer. The second one
    reaches nothing and leaves the message up; a click after that clears it. RED on 3863629a:
    the second press pressed Slot 3 again."""
    board.evaluate("() => { document.getElementById('under').onclick = () => window.showToast('Added', 'success', 600000); }")
    at = (MIDDLE[0], MIDDLE[1] + 30)
    press(board, at)
    assert up(board) == ["Added"]
    heard(board)
    settle_now(board)
    later(board, 400)
    assert at_point(board, at) == "Added"
    press(board, at, count=2)
    assert (up(board), heard(board)) == (["Added"], TOLD)
    later(board, 700)
    press(board, at)
    assert (up(board), heard(board)) == ([], TOLD)


def test_a_quick_run_of_presses_a_toast_comes_up_over_never_clears_it_unread(board):
    """A + pressed again and again: its presses are the page's while nobody has seen the toast,
    then nobody's, until the person stops for a moment. RED on 9df44c8d: the second of nobody's
    cleared the toast."""
    at = (MIDDLE[0], MIDDLE[1] + 30)
    for _ in range(2):
        press(board, at)
        later(board, 250)
    toast(board, "FCC didn't answer", settled=False)
    settle_now(board)
    heard(board)
    pressed = []
    for _ in range(6):
        later(board, 250)
        press(board, at)
        pressed.append("Slot 3 click" in heard(board))
    assert (pressed, up(board)) == ([True] + [False] * 5, ["FCC didn't answer"])
    later(board, 710)
    press(board, at)
    assert (up(board), heard(board)) == ([], TOLD)


def test_the_double_click_that_closed_a_question_over_a_toast_never_clears_it_unread(board):
    """The toast lay under it, out of sight. RED on 81aeaf0a: the second press cleared it. Since
    Group 73 the window that closed under the press keeps the second one from everything."""
    toast(board, "Couldn't move #57")
    board.evaluate("""() => { const q = window.mountOverlay({ id: 'q', content: '<button id="yes" style="width:70vw;height:70vh">Yes</button>' });
        document.getElementById('yes').onclick = () => q.cleanup(); }""")
    press(board, MIDDLE)
    assert at_point(board, MIDDLE) == "Couldn't move #57", "the question is still up, so this tests nothing"
    heard(board)
    later(board, 300)
    press(board, MIDDLE, count=2)
    assert (up(board), heard(board)) == (["Couldn't move #57"], [])
    later(board, 700)
    press(board, MIDDLE)
    assert (up(board), heard(board)) == ([], TOLD)


def settle_now(page):
    """Popped in, with no time gone by on the page's clock."""
    page.evaluate("() => window.__popIns().forEach((it) => it.finish())")


@pytest.mark.parametrize("button", ["right", "middle"])
def test_a_right_or_middle_press_clears_nothing_and_goes_no_further(board, button):
    """RED on 3863629a: it reached Slot 3, and took the keyboard there."""
    board.focus("#weigh")
    toast(board, "Couldn't move #57")
    at = middle_of(board, "Couldn't move #57")
    press(board, at, button=button)
    assert (up(board), heard(board)) == (["Couldn't move #57"], TOLD)
    assert board.evaluate("document.activeElement.id") == "weigh"
    press(board, at)
    assert (up(board), heard(board)) == ([], TOLD)


def test_a_drag_that_starts_on_a_toast_is_nobodys(board):
    """Let go over the page: nothing under it hears the release, no words are selected and the
    toast stays. RED on 3863629a: Slot 3 was pressed, down and up."""
    toast(board, "Couldn't move #57")
    x, y = middle_of(board, "Couldn't move #57")
    board.mouse.move(x, y)
    board.mouse.down()
    board.mouse.move(x - 100, y - 20, steps=3)
    board.mouse.move(60, 60, steps=3)
    board.mouse.up()
    assert (up(board), heard(board)) == (["Couldn't move #57"], TOLD)
    assert board.evaluate("String(getSelection())") == ""
    press(board, (60, 60))
    assert "Slot 3 click" in heard(board)


def test_a_press_let_go_over_a_toast_is_heard_as_let_go(board):
    """A − or + held down, a drag: what began on the page ends for the page, wherever it ends.
    A pin (it was so while a toast took no pointer)."""
    toast(board, "Couldn't move #57")
    board.mouse.move(60, 60)
    board.mouse.down()
    board.mouse.move(*middle_of(board, "Couldn't move #57", up_from_bottom=10), steps=3)
    board.mouse.up()
    said = heard(board)
    assert {"Slot 3 pointerdown", "Slot 3 pointerup", "Slot 3 click"} <= set(said), said
    assert up(board) == ["Couldn't move #57"]


@pytest.mark.parametrize("after", ["nothing", "a right press on the page", "a drag on the page"])
def test_a_press_let_go_elsewhere_on_the_same_toast_clears_it(board, after):
    """As a click on a wide button does. RED on 9df44c8d after a right press or a drag, which no
    click ends: the page kept the pointer, so the press's click came to the page."""
    toast(board, "Couldn't move #57")
    if after == "a right press on the page":
        press(board, (60, 60), button="right")
    elif after == "a drag on the page":
        board.evaluate("""() => document.addEventListener('mouseup', () => document.getElementById('under').remove(), { once: true })""")
        board.mouse.move(60, 60)
        board.mouse.down()
        board.mouse.move(90, 90, steps=2)
        board.mouse.up()
        assert "page click" not in heard(board), "that press had a click, so this tests nothing"
    heard(board)
    x, y = middle_of(board, "Couldn't move #57")
    board.mouse.move(x - 150, y)
    board.mouse.down()
    board.mouse.move(x + 150, y + 10, steps=4)
    board.mouse.up()
    assert (up(board), heard(board)) == ([], TOLD)


@pytest.mark.parametrize("when", ["while the mouse is down on it", "after its click"])
def test_a_key_still_presses_the_button_it_is_on(board, when):
    """A person's Enter, or a scan's own press of a button, is no part of the toast's click."""
    toast(board, "Couldn't move #57")
    board.focus("#under")
    board.mouse.move(*middle_of(board, "Couldn't move #57"))
    board.mouse.down()
    if when.startswith("while"):
        board.keyboard.press("Enter")
        assert "Slot 3 click" in heard(board)
    board.mouse.up()
    assert up(board) == []
    if when.startswith("after"):
        heard(board)
        board.keyboard.press("Enter")
        assert "Slot 3 click" in heard(board)


def test_a_press_whose_end_the_page_never_hears_lets_the_next_one_clear_a_toast(board):
    """A dropdown's own list can take the end of the press that opened it, and so can another
    window: the page hears of it only as the mouse moves on with no button down. RED on
    cd09bf02: the toasts went on letting presses through, and the next click, on the toast its
    pick had raised, pressed Slot 3."""
    board.evaluate("() => { window.__unheard = ['pointerup', 'mouseup', 'click']; }")
    press(board, (60, 60))
    assert board.evaluate("window.__unheard") == [], "the press ended some other way, so this tests nothing"
    toast(board, "Saved")
    heard(board)
    press(board, middle_of(board, "Saved"))
    assert (up(board), heard(board)) == ([], TOLD)


def test_words_selected_past_a_toast_dont_take_in_its_own(board):
    """A drag over the page's words that ends on a toast, and a Ctrl+A with one up: its own words
    would join the selection, and a Copy with them."""
    board.evaluate("""() => { document.getElementById('under').remove();
        document.body.insertAdjacentHTML('afterbegin', '<p id="words" style="margin:300px 20px 0">the words of a page</p>'); }""")
    toast(board, "Couldn't move #57")
    box = board.locator("#words").bounding_box()
    board.mouse.move(box["x"] + 1, box["y"] + 5)
    board.mouse.down()
    board.mouse.move(box["x"] + 60, box["y"] + 5, steps=3)
    board.mouse.move(*middle_of(board, "Couldn't move #57"), steps=4)
    said = board.evaluate("String(getSelection())")
    board.mouse.up()
    assert said.strip().endswith("words of a page"), said
    board.keyboard.press("Control+a")
    said = board.evaluate("String(getSelection())")
    assert "the words of a page" in said and "#57" not in said, said


def test_a_pill_dragged_across_a_toast_lands_where_it_is_let_go(isolated_page):
    """The floating 🔍 and its like (draggable_pill.js). A pin: a pill holds the pointer from
    its press on, so what it passes over never matters."""
    page = build(isolated_page, ("overlay_mount.js", "inv_core.js", "draggable_pill.js"))
    page.evaluate("""() => { document.body.insertAdjacentHTML('beforeend',
            '<div id="pill" style="position:fixed;width:48px;height:48px;z-index:1080;touch-action:none"></div>');
        window.__taps = 0;
        window.makeDraggablePill(document.getElementById('pill'), { key: 'x', size: 48,
            defaultPos: () => ({ left: 40, bottom: 40 }), onTap: () => { window.__taps += 1; } }); }""")
    toast(page, "Couldn't move #57")
    b = page.locator("#pill").bounding_box()
    page.mouse.move(b["x"] + 24, b["y"] + 24)
    page.mouse.down()
    at = middle_of(page, "Couldn't move #57")
    page.mouse.move(*at, steps=6)
    page.mouse.up()
    b = page.locator("#pill").bounding_box()
    assert (round(b["x"] + 24), round(b["y"] + 24)) == (round(at[0]), round(at[1]))
    assert page.evaluate("window.__taps") == 0 and up(page) == ["Couldn't move #57"]


# --- Escape, and a click from code ------------------------------------------------------------

def test_escape_clears_the_newest_first_and_nothing_else_hears_it(board):
    """The ladder as it was (test_toast_escape_dismiss_e2e.py has it on dev's page). RED on
    3863629a only for what the page heard: the ladder clicked the toast from code, a click
    every delegated and outside-click handler of the page heard."""
    toast(board, "One")
    toast(board, "Two")
    board.keyboard.press("Escape")
    assert up(board) == ["One"]
    board.keyboard.press("Escape")
    assert up(board) == []
    board.evaluate("() => { document.querySelectorAll('.toast-msg').forEach((t) => { t.remove = () => {}; }); }")
    assert (heard(board), board.evaluate("window.__escapes")) == ([], 0)


def test_escape_waits_out_a_toasts_fade_then_goes_on(board):
    """A pin: while a toast fades, an Escape is still the toasts'; once it has gone, the page's."""
    toast(board, "One")
    board.evaluate("() => { const t = document.querySelector('.toast-msg'); t.__go = t.remove; t.remove = () => {}; }")
    board.keyboard.press("Escape")
    board.keyboard.press("Escape")
    assert (up(board), board.evaluate("window.__escapes")) == ([], 0)
    board.evaluate("() => { const t = document.querySelector('.toast-msg'); t.__go(); }")
    board.keyboard.press("Escape")
    assert board.evaluate("window.__escapes") == 1


def test_an_overlay_keeps_its_escape(board):
    """A pin: the window on top closes, the toast under it stays."""
    toast(board, "One")
    board.evaluate("() => { window.mountOverlay({ id: 'q', content: '<div>?</div>' }); }")
    board.keyboard.press("Escape")
    assert board.evaluate("document.getElementById('q')") is None
    assert up(board) == ["One"]


@pytest.mark.parametrize("by", ["Escape", "code"])
def test_a_toast_cleared_by_a_key_or_by_code_stops_no_press(board, by):
    """A person clicks a button, clears a toast with Escape and clicks the button again: that
    is no double click, and a shield would have eaten it. RED on 3863629a only for what the
    page heard of the click from code."""
    toast(board, "One")
    press(board, (60, 60))
    assert "Slot 3 click" in heard(board)
    later(board, 200)
    if by == "Escape":
        board.keyboard.press("Escape")
    else:
        board.evaluate("() => document.querySelector('.toast-msg').click()")
    assert (up(board), heard(board)) == ([], [] if by == "Escape" else ["capture click"])
    later(board, 200)
    press(board, (60, 60))
    assert "Slot 3 click" in heard(board)


# --- a tap, a fade, the ⌨️ list ----------------------------------------------------------------

def test_a_tap_clears_it(_isolated_chromium):
    """A finger's tap, the keyboard staying where it was, and the second tap of a double one.
    RED on 3863629a: the tap pressed Slot 3."""
    context = _isolated_chromium.new_context(viewport={"width": 390, "height": 780}, has_touch=True, is_mobile=True)
    context.route("**/*", lambda route: route.abort())
    try:
        page = build(context.new_page())
        page.focus("#weigh")
        toast(page, "Couldn't move #57")
        at = middle_of(page, "Couldn't move #57", up_from_bottom=10)
        page.touchscreen.tap(*at)
        assert (up(page), heard(page)) == ([], TOLD)
        assert page.evaluate("document.activeElement.id") == "weigh"
        later(page, 200)
        page.touchscreen.tap(at[0] + 15, at[1] - 10)            # a finger never lands on the same spot
        assert heard(page) == []
        later(page, 700)
        page.touchscreen.tap(60, 60)
        assert "Slot 3 click" in heard(page)
    finally:
        context.close()


def test_a_tap_on_a_toast_right_after_one_on_the_page_clears_it(_isolated_chromium):
    """A finger's click comes after its press is let go, and the toasts let it through till then.
    RED on 4f59cadd: they let every press through for 0.4 s, so this one pressed Slot 3."""
    context = _isolated_chromium.new_context(viewport={"width": 390, "height": 780}, has_touch=True, is_mobile=True)
    context.route("**/*", lambda route: route.abort())
    try:
        page = build(context.new_page())
        toast(page, "Couldn't move #57")
        page.touchscreen.tap(60, 60)
        assert "Slot 3 click" in heard(page)
        page.touchscreen.tap(*middle_of(page, "Couldn't move #57", up_from_bottom=10))
        assert (up(page), heard(page)) == ([], TOLD)
    finally:
        context.close()


def test_a_tap_on_a_toast_right_after_a_slide_on_the_page_clears_it(_isolated_chromium):
    """A slide where the page takes no scroll (a floating pill) has no click to end it. RED on
    81aeaf0a: the toasts let presses through for 0.4 s more, and the tap pressed Slot 3."""
    context = _isolated_chromium.new_context(viewport={"width": 390, "height": 780}, has_touch=True, is_mobile=True)
    context.route("**/*", lambda route: route.abort())
    try:
        page = build(context.new_page())
        page.evaluate("() => { document.documentElement.style.touchAction = document.body.style.touchAction = 'none'; document.getElementById('under').style.touchAction = 'none'; }")
        finger = context.new_cdp_session(page)
        toast(page, "Couldn't move #57")
        at = middle_of(page, "Couldn't move #57", up_from_bottom=10)
        for type_, x in [("touchStart", 60), ("touchMove", 90), ("touchMove", 120), ("touchMove", 120)]:
            finger.send("Input.dispatchTouchEvent", {"type": type_, "touchPoints": [{"x": x, "y": 60}]})
        page.wait_for_timeout(120)                                  # it rests before it is lifted: no fling
        finger.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": 121, "y": 60}]})
        finger.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        assert "Slot 3 click" not in heard(page) and up(page) == ["Couldn't move #57"]
        page.touchscreen.tap(*at)
        assert (up(page), heard(page)) == ([], TOLD)
    finally:
        context.close()


def test_a_tap_another_toast_joins_in_the_middle_of_is_not_lost(_isolated_chromium):
    """The finger is down as the toast comes up under it. A pin."""
    context = _isolated_chromium.new_context(viewport={"width": 390, "height": 780}, has_touch=True, is_mobile=True)
    context.route("**/*", lambda route: route.abort())
    try:
        page = build(context.new_page())
        finger = context.new_cdp_session(page)
        toast(page, "One")
        at = (195, middle_of(page, "One", up_from_bottom=-20)[1])
        finger.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": at[0], "y": at[1]}]})
        toast(page, "Two", settled=False)
        settle_now(page)
        finger.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        page.wait_for_function("() => window.__heard.includes('capture click')")
        assert "Slot 3 click" in heard(page) and up(page) == ["One", "Two"]
        assert lies_at(page, at) == "Two", "the new one didn't come up there, so this tests nothing"
    finally:
        context.close()


def test_a_toast_that_ends_by_itself_keeps_a_click_that_was_on_its_way_to_it(board):
    """Gone from sight at once, it takes the pointer for 0.2 s more, sooner than anyone sees it
    go and presses what it covered; from then on it catches nothing. RED on 6e55881c: a click
    10 to 280 ms after its time was over pressed what lay under it."""
    board.evaluate("""() => { window.__late = []; const real = window.setTimeout;
        window.setTimeout = (fn, ms, ...a) => (ms === 200 ? window.__late.push(fn) : real(fn, ms, ...a));
        window.showToast('Added', 'success', 1);
        document.querySelector('.toast-msg').remove = () => {}; }""")
    board.wait_for_function("() => document.querySelector('.toast-msg').style.opacity === '0'")
    settle(board)
    at = middle_of(board, "Added", up_from_bottom=10)
    press(board, at)
    assert heard(board) == TOLD
    board.evaluate("() => window.__late.forEach((fn) => fn())")
    later(board, 700)
    assert at_point(board, at) == "under"
    press(board, at)
    assert "Slot 3 click" in heard(board)


# --- a press meant for a toast that has just moved (Group 71's review) ------------------------

def test_the_others_stay_put_while_they_are_cleared_one_by_one(board):
    """RED on 6e55881c: 0.3 s after the first click the rest jumped, and the next click, on its
    way to the second one, pressed Slot 3 (in a box's window it put the spool in the slot)."""
    words = ["One", "Two", "Three", "Four"]
    for w in words:
        toast(board, w)
    places = {w: middle_of(board, w) for w in words}
    for n, w in enumerate(words[:3], 1):
        press(board, places[w])
        assert (up(board), heard(board)) == (words[n:], TOLD)
        gone(board, w)
        assert {x: middle_of(board, x) for x in words[n:]} == {x: places[x] for x in words[n:]}
        later(board, 700)
    # Where one was, a click goes to what lies there now; then they close up, in the middle.
    press(board, places["One"])
    assert "page click" in heard(board) and up(board) == ["Four"]
    moved(board)
    assert lies_at(board, MIDDLE) == "Four"


@pytest.mark.parametrize("by", ["Escape", "a new toast"])
def test_the_room_a_cleared_toast_leaves_is_nobodys(board, by):
    """An Escape after it is the page's again once the toasts are gone, and a new toast comes
    up in the middle."""
    toast(board, "One")
    toast(board, "Two")
    press(board, middle_of(board, "One"))
    gone(board, "One")
    press(board, middle_of(board, "Two"))
    assert (up(board), heard(board)) == ([], TOLD + TOLD)
    gone(board, "Two")
    assert board.evaluate("document.querySelectorAll('.toast-room').length") == 0
    if by == "Escape":
        board.keyboard.press("Escape")
        assert board.evaluate("window.__escapes") == 1
        return
    toast(board, "Three")
    assert at_point(board, MIDDLE) == "Three"


@pytest.mark.parametrize("wait, clears", [(0, True), (390, True), (410, False)])
def test_a_click_where_a_toast_stood_until_a_moment_ago_clears_it(board, wait, clears):
    """They have just closed up, as it is clicked. RED on 6e55881c: the click pressed Slot 3,
    the toast still up. Seen to have moved, it is where it looks to be."""
    toast(board, "One")
    toast(board, "Two")
    at = middle_of(board, "Two")
    press(board, middle_of(board, "One"))
    assert (up(board), heard(board)) == (["Two"], TOLD)
    gone(board, "One")
    moved(board)
    assert lies_at(board, at) is None, "Two didn't move away, so this tests nothing"
    later(board, wait)
    press(board, at)
    if clears:
        assert (up(board), heard(board)) == ([], TOLD)
    else:
        assert up(board) == ["Two"] and "page click" in heard(board)


def test_a_click_on_what_a_cleared_toast_covered_goes_there_as_the_others_close_up(board):
    """One clicked away to press what it covered: 1 s later the other one closes up over that very
    spot, just as the click lands. RED on 4e6b4e9d: it cleared the other one, unread, and Slot 3
    wasn't pressed."""
    toast(board, "One")
    toast(board, "Two")
    at = middle_of(board, "One", up_from_bottom=10)
    press(board, at)
    assert (up(board), heard(board)) == (["Two"], TOLD)
    gone(board, "One")
    later(board, 1000)
    moved(board)
    assert lies_at(board, at) == "Two", "Two didn't close up over it, so this tests nothing"
    press(board, at)
    assert "page click" in heard(board) and up(board) == ["Two"]
    later(board, 710)                                             # seen to be there now, it is Two's
    press(board, at)
    assert (up(board), heard(board)) == ([], TOLD)


def test_a_click_the_others_close_up_in_the_middle_of_clears_its_toast(board):
    """Pressed on Two, which moves from under the pointer before it is let go. RED on 4e6b4e9d:
    the click was taken, and did nothing."""
    toast(board, "One")
    toast(board, "Two")
    press(board, middle_of(board, "One"))
    gone(board, "One")
    heard(board)
    at = middle_of(board, "Two", up_from_bottom=10)
    board.mouse.move(*at)
    board.mouse.down()
    moved(board)
    assert lies_at(board, at) is None, "Two didn't move away, so this tests nothing"
    board.mouse.up()
    assert (up(board), heard(board)) == ([], TOLD)


def test_a_click_where_a_toast_stood_that_has_gone_since_reaches_the_page(board):
    """Two that end by themselves, one a moment after the other: the first one's going moved the
    second, whose old place is nobody's once it has gone too. RED on 4e6b4e9d: with nothing on
    the screen, a click there did nothing."""
    toast(board, "One")
    toast(board, "Two")
    at = middle_of(board, "Two", up_from_bottom=10)
    board.evaluate("() => _clearToast(document.querySelectorAll('.toast-msg')[0], 'ended')")
    gone(board, "One")
    assert lies_at(board, at) is None, "Two didn't move away, so this tests nothing"
    board.evaluate("() => _clearToast(document.querySelector('.toast-msg'), 'ended')")
    board.wait_for_function("() => { const t = document.querySelector('.toast-msg'); return !t || t.style.pointerEvents === 'none'; }")
    press(board, at)
    assert "page click" in heard(board)


def test_a_click_where_a_toast_stood_ticks_no_box_that_lies_there_now(board):
    """What a browser does with a click by itself (a box ticked, a link followed) isn't heard, so
    stopping the click didn't stop it. RED on cd09bf02: the toast was cleared and the box ticked."""
    toast(board, "One")
    toast(board, "Two")
    at = middle_of(board, "Two")
    board.evaluate("""([x, y]) => { const b = document.createElement('input'); b.type = 'checkbox'; b.id = 'tick';
        b.style.cssText = `position:fixed;left:${x - 40}px;top:${y - 40}px;width:80px;height:80px;margin:0`;
        document.body.appendChild(b); }""", list(at))
    press(board, middle_of(board, "One"))
    gone(board, "One")
    moved(board)
    assert at_point(board, at) == "tick"
    press(board, at)
    assert (up(board), board.evaluate("document.getElementById('tick').checked")) == ([], False)


def test_two_toasts_tapped_one_after_the_other_are_both_cleared(_isolated_chromium):
    context = _isolated_chromium.new_context(viewport={"width": 390, "height": 780}, has_touch=True, is_mobile=True)
    context.route("**/*", lambda route: route.abort())
    try:
        page = build(context.new_page())
        toast(page, "One")
        toast(page, "Two")
        at = middle_of(page, "Two")
        page.touchscreen.tap(*middle_of(page, "One"))
        assert (up(page), heard(page)) == (["Two"], TOLD)
        gone(page, "One")
        moved(page)
        later(page, 300)
        page.touchscreen.tap(*at)
        assert (up(page), heard(page)) == ([], TOLD)
    finally:
        context.close()


def test_a_toast_whose_neighbour_ends_by_itself_is_cleared_where_it_stood(board):
    """A 4 s "Added" over an error of 7 s: it goes, and the error under the pointer jumps."""
    board.evaluate("() => { window.showToast('Added', 'success', 400); }")
    toast(board, "Couldn't move #57")
    at = middle_of(board, "Couldn't move #57", up_from_bottom=10)
    gone(board, "Added")
    assert lies_at(board, at) is None, "the error didn't move away, so this tests nothing"
    later(board, 200)
    press(board, at)
    assert (up(board), heard(board)) == ([], TOLD)


def test_a_toast_another_one_joins_is_cleared_where_it_stood(board):
    """A one-line toast's middle is the space between the two once another joins it: the click
    went through. Where the new one came up over it instead, that click never clears a message
    nobody has read."""
    toast(board, "One")
    at = middle_of(board, "One")
    toast(board, "Two", settled=False)
    later(board, 200)
    assert lies_at(board, at) is None, "the space didn't open there, so this tests nothing"
    press(board, at)
    assert (up(board), heard(board)) == (["Two"], TOLD)


@pytest.mark.parametrize("then", ["another joins", "one cleared before it is a second gone"])
def test_a_toasts_edge_is_its_own_while_it_still_grows_in(board, then):
    """It is drawn smaller for its first 0.3 s. RED on 9df44c8d: its place was noted as it was
    drawn, and 0.45 s after it came up a click near its edge went through it to Slot 3."""
    board.evaluate("""() => { const real = window.setTimeout;
        window.setTimeout = (fn, ms, ...a) => (ms === 1000 ? ((window.__second = fn), 0) : real(fn, ms, ...a)); }""")
    if then != "another joins":
        toast(board, "One")
        press(board, middle_of(board, "One"))
        gone(board, "One")
    toast(board, "Couldn't move #57", settled=False)
    hold_pop_in(board)
    edge = (MIDDLE[0] - 300 + 8, MIDDLE[1])
    assert lies_at(board, edge) is None, "drawn in full already, so this tests nothing"
    later(board, 100)
    if then == "another joins":
        toast(board, "Two", settled=False)
    else:
        board.evaluate("() => window.__second()")
    settle_now(board)
    later(board, 350)
    heard(board)
    press(board, edge)
    assert (up(board), heard(board)) == (["Two"] if then == "another joins" else [], TOLD)


@pytest.mark.parametrize("where", ["above it", "beside it"])
def test_two_that_join_in_one_turn_take_no_click_from_the_page(board, where):
    """A door that says two things at once: One moves up twice, and stands on the way where nobody
    ever saw it. RED on 81aeaf0a, above it: the click was taken for One's place between the two,
    and cleared it."""
    toast(board, "One")
    x, y = middle_of(board, "One")
    at = (x, y - 80) if where == "above it" else (MIDDLE[0] - 400, y)
    assert lies_at(board, at) is None
    board.evaluate("() => { window.showToast('Two', 'success', 600000); window.showToast('Three', 'warning', 600000); }")
    settle_now(board)
    later(board, 200)
    assert lies_at(board, at) == ("One" if where == "above it" else None)
    press(board, at)
    assert "Slot 3 click" in heard(board) and up(board) == ["One", "Two", "Three"]
    assert board.evaluate("document.getElementById('toast-container').children.length") == 3


def test_the_next_toast_clicked_as_another_joins_presses_nothing_under_it(board):
    """One is clicked away just after Three came, then Two, where One had stood. RED on 81aeaf0a:
    One gone, the place was the page's, and Two still let presses through: Slot 3 was pressed,
    which nobody had seen since One came up."""
    toast(board, "One")
    toast(board, "Two")
    toast(board, "Three", settled=False)
    settle_now(board)
    later(board, 100)
    x, y = middle_of(board, "One")
    press(board, (x, y + 20))                                      # on One as it stood, and as it lies now
    assert (up(board), heard(board)) == (["Two", "Three"], TOLD)
    later(board, 250)
    on_two = (x, middle_of(board, "Two")[1] - 40)
    assert lies_at(board, on_two) == "Two"
    press(board, on_two)
    assert (up(board), heard(board)) == (["Two", "Three"], TOLD)
    later(board, 450)                                              # pressed again: Two has been seen there by now
    press(board, on_two, count=2)
    assert (up(board), heard(board)) == (["Three"], TOLD)


@pytest.mark.parametrize("press_at", ["in its first 0.2 s", "after them"])
def test_a_toast_that_ends_as_another_joins_keeps_the_click_on_its_way_to_it(board, press_at):
    """RED on 81aeaf0a: the one that joined moved it, and its place was the page's: Slot 3 was
    pressed. Its 0.2 s over, the new one lies there, and Slot 3 hasn't been seen in between."""
    toast(board, "One")
    at = middle_of(board, "One", up_from_bottom=10)
    board.evaluate("""() => { const real = window.setTimeout, held = window.__held = {};
        window.setTimeout = (fn, ms, ...a) => (ms === 200 || ms === 300 ? ((held[ms] = fn), 0) : real(fn, ms, ...a));
        _clearToast(document.querySelector('.toast-msg'), 'ended');
        window.showToast('Two', 'error', 600000); }""")
    settle_now(board)
    if press_at == "after them":
        board.evaluate("() => { window.__held[200](); window.__held[300](); }")
        assert lies_at(board, at) == "Two"
    later(board, 150)
    press(board, at)
    assert (up(board), heard(board)) == (["Two"], TOLD)


def test_the_others_wait_for_the_last_one_cleared_to_be_a_second_gone(board):
    """Each one starts the second again, and a cleared one's own end, come meanwhile, moves nobody.
    RED on 81aeaf0a, where one cleared by code or by an Escape left no room: the others closed up
    at once."""
    waited = board.evaluate("""() => new Promise((done) => {
        window.showToast('One', 'error', 500);
        ['Two', 'Three'].forEach((w) => window.showToast(w, 'error', 600000));
        const [one, two, three] = document.querySelectorAll('.toast-msg');
        const at = three.offsetTop;
        let last = 0;
        one.click();
        setTimeout(() => { two.click(); last = performance.now(); }, 600);
        const look = setInterval(() => { if (three.offsetTop === at) return;
            clearInterval(look); done(last ? performance.now() - last : -1); }, 5);
    })""")
    assert waited >= 990, waited


def test_a_click_meant_for_the_toast_that_stood_there_leaves_the_new_one_up(board):
    toast(board, "One")
    at = middle_of(board, "One", up_from_bottom=10)
    toast(board, "Two, which says a good deal more than One did, on two lines of its own as it is drawn here", settled=False)
    settle_now(board)
    later(board, 350)
    assert lies_at(board, at).startswith("Two"), "the new one didn't come up there, so this tests nothing"
    press(board, at)
    assert [t[:3] for t in up(board)] == ["Two"] and heard(board) == TOLD


@pytest.mark.parametrize("how", ["right", "drag"])
def test_a_right_press_or_a_drag_from_there_clears_nothing_and_reaches_nothing(board, how):
    toast(board, "One")
    toast(board, "Two")
    at = middle_of(board, "Two")
    press(board, middle_of(board, "One"))
    heard(board)
    gone(board, "One")
    moved(board)
    if how == "right":
        press(board, at, button="right")
    else:
        board.mouse.move(*at)
        board.mouse.down()
        board.mouse.move(60, 60, steps=3)
        board.mouse.up()
    assert (up(board), heard(board)) == (["Two"], TOLD)
    press(board, (60, 60))
    assert "Slot 3 click" in heard(board)


def test_a_question_over_the_toasts_keeps_its_clicks(board):
    """An overlay lies over the toasts: one that moves behind it takes nothing from its
    buttons."""
    toast(board, "One")
    toast(board, "Two")
    at = middle_of(board, "Two")
    board.evaluate("""() => { window.__yes = 0; window.mountOverlay({ id: 'q',
        content: '<button id="yes" style="width:70vw;height:70vh">Yes</button>' });
        document.getElementById('yes').onclick = () => { window.__yes += 1; };
        _clearToast(document.querySelector('.toast-msg'), 'ended'); }""")
    gone(board, "One")
    press(board, at)
    assert (board.evaluate("window.__yes"), up(board)) == (1, ["Two"])


@pytest.mark.parametrize("times", [1, 2])
def test_a_click_on_a_toast_over_the_shortcut_list_leaves_the_list_open(isolated_page, times):
    """While the ⌨️ list is up its toasts are drawn over it, and a click on its backdrop closes
    it. RED on 3863629a for a toast over the backdrop: the click closed the list."""
    page = build(isolated_page)
    real_shortcut_list(page)
    show_shortcut_list(page)
    toast(page, "Couldn't read that scan")
    keeps = page.evaluate("document.activeElement.id || document.activeElement.className")
    # Over the backdrop, not the list: the list is a wide box in the middle, so shrink it.
    page.evaluate("(s) => { const l = document.querySelector(s); l.style.minWidth = '0'; l.style.width = '80px'; }", SHORTCUTS)
    x, y = middle_of(page, "Couldn't read that scan")
    at = (x - 150, y)
    assert page.evaluate("""([x, y]) => document.elementsFromPoint(x, y).some((e) => e.id === 'fcc-shortcuts-overlay-backdrop')""",
                         list(at)), "the toast isn't over the list's backdrop, so this tests nothing"
    press(page, at)
    if times == 2:
        later(page, 200)
        press(page, at, count=2)
    assert page.evaluate("(s) => document.querySelector(s).style.display", SHORTCUTS) == "block"
    assert up(page) == [] and heard(page) == TOLD
    assert page.evaluate("document.activeElement.id || document.activeElement.className") == keeps


# --- a dialog under a toast --------------------------------------------------------------------

DIALOG = """() => {
    document.body.insertAdjacentHTML('beforeend', `<div id="confirmModal" class="modal show"
        style="display:block;position:fixed;inset:0;z-index:1100"><div class="modal-content"
        style="position:absolute;left:30%;top:30%;width:40%;height:40%;background:#333"><button id="yes">YES</button></div></div>`);
    document.getElementById('confirmModal').dispatchEvent(new Event('shown.bs.modal', { bubbles: true }));
}"""
ON_SCREEN = "() => window.isGatingModalOnScreen('confirmModal')"


def test_a_dialog_under_a_toast_is_still_on_screen(board):
    """"Scan to confirm" and a person's Enter answer #confirmModal only while it is on screen,
    which is asked of the pixel in its middle: exactly where toasts come up. A toast takes the
    pointer now, so it would have been the answer there, and for 7 s after an error neither
    did anything. Red with the toast's own change alone, green before it."""
    board.evaluate(DIALOG)
    assert board.evaluate(ON_SCREEN) is True
    toast(board, "Couldn't move #57")
    assert at_point(board, MIDDLE) == "Couldn't move #57", "the toast isn't over the dialog, so this tests nothing"
    assert board.evaluate(ON_SCREEN) is True
    # What did cover it still does, a toast there or not.
    board.evaluate("""() => { window.__ov = window.mountOverlay({ id: 'panel',
        content: '<div style="width:70vw;height:70vh;background:#111">A panel</div>' }); }""")
    assert board.evaluate(ON_SCREEN) is False
    board.evaluate("() => window.__ov.cleanup()")
    assert board.evaluate(ON_SCREEN) is True


def test_a_toast_takes_the_pointer_from_when_a_press_on_it_counts(board):
    """Once it has popped in (global.css) and stood for inv_core.js's TOAST_CHANGED_MS. Were the
    two times apart, a toast would swallow presses it doesn't answer, or answer ones it lets
    through."""
    toast(board, "One", settled=False)
    lets, pops = board.evaluate("""() => [TOAST_CHANGED_MS, window.__popIns().map((it) => it.effect.getTiming().duration)]""")
    assert lets == 400 and pops == [300]
    at = middle_of(board, "One", up_from_bottom=10)
    later(board, lets - 1)
    press(board, at)
    assert "Slot 3 click" in heard(board) and up(board) == ["One"]
    later(board, 701)                                             # no double click's second press
    press(board, at)
    assert (up(board), heard(board)) == ([], TOLD)
