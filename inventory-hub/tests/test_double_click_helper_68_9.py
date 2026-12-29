"""Group 68.9 (3): the double-click sweep's helper on a plain page, hermetic.

`Board.double_click_over` (test_audit_double_click_58_e2e.py) stages a double
click whose first press brings something under the pointer for the second.
A page too slow to bring it in a double click's time can't stage one, and the
helper used to fail the case (the full run of 2026-12-08: "the second press
came too late to be one", the page taking 2.6 s). Now such a case skips,
saying what it waited for and how long that took; only a page that never
brings it fails. Runs under --offline: `isolated_page` has no network.

Group 68's full run (also 2026-12-08): a second press that reached the page late
landed on the question its first press had opened, and the case failed on what a
person's next press does there. Both helpers, `double_click` too, now read how far
apart the page handled the two presses, on its own clock: 650 ms or more is no
double click to the page (it reads one only under 700 ms), and the case skips,
saying how far apart they came.

The check of Group 68's review (L5): a page that held a press up itself (a handler
that keeps the page busy, or work it queues) reads a person's real double click as
two presses, and its second press goes through. Such a case was skipped as a slow
run; it fails now, saying how long the page held the presses up.

The end check of Group 68 (C4 to C6): each event's handling is taken as it was, never
added up (Chromium can run the pointerdown's task after the pointerup and its click, and
the sum counted the click twice); a case fails only where the first press's own handling
would hold a person's second press past the page's 700 ms window (a page that held it
less was failed while its shield still ate a person's second press); and work between
the presses that isn't the first press's own (a timer, an answer, work it queued for
later) lets the case go on with a note, its own checks judging what the second press
did, where it failed the case, blamed on the first press. `judge_presses` and
`press_handling` are pure, and their cases here run on made-up press records.

The check of the end check's fixes (P1): a second press the page handled inside its
700 ms window is judged by the case's own checks, however late the test made it: the
staged press reaches the page no sooner than a person's, so a shield that eats a person's
eats it, and one that gets through gets through a person's double click too. It skipped
from 650 ms, and a page with no shield whose first click took 505 to 600 ms went unseen.
Past the window the judge still models a person (a 25 ms band of such a page still skips,
and a shield armed in its click handler can read red near 600 ms: P2). Staging the second
press at a person's pace, without waiting for the page, would close both: a buglist item.
"""
from __future__ import annotations

import re
import time

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from test_audit_double_click_58_e2e import DOUBLE_PRESS_MS, Board, judge_presses, press_handling

# A button whose click brings a second one over it, after window.__bringAfter
# ms (never, when it is below 0). Each click is logged with its detail.
PAGE = """<!doctype html><html><body style="margin:0">
<button id="first" style="position:absolute;left:0;top:0;width:200px;height:100px">first</button>
<script>
  window.__clicks = [];
  window.__bringAfter = 0;
  document.getElementById('first').addEventListener('click', (e) => {
    window.__clicks.push('first:' + e.detail);
    if (window.__bringAfter < 0) return;
    setTimeout(() => {
      const b = document.createElement('button');
      b.id = 'brought';
      b.style.cssText = 'position:absolute;left:0;top:0;width:200px;height:100px';
      b.addEventListener('click', (ev) => window.__clicks.push('brought:' + ev.detail));
      document.body.appendChild(b);
    }, window.__bringAfter);
  });
</script></body></html>"""


@pytest.fixture(autouse=True)
def put_away(monkeypatch):
    """A case that skips puts away what its late press opened on FCC's page. The pages here are made up and
    have nothing of FCC's, so that step only says it was taken. RED in Group 73's run: it failed the case."""
    took = []
    monkeypatch.setattr(Board, "_put_away", lambda self: took.append(True))
    return took


def _board(page, bring_after_ms):
    page.set_content(PAGE)
    page.evaluate("(ms) => { window.__bringAfter = ms; }", bring_after_ms)
    return Board(page, None, (800, 600))


def test_its_second_press_lands_on_what_the_first_brought(isolated_page):
    board = _board(isolated_page, 50)
    board.double_click_over([100, 50], "#brought", "the second button")
    isolated_page.wait_for_function("() => window.__clicks.length === 2")
    assert isolated_page.evaluate("window.__clicks") == ["first:1", "brought:2"]


def test_a_page_too_slow_for_a_double_click_skips_the_case_saying_what_it_waited_for(isolated_page):
    """RED before 68.9: the helper gave up after 600 ms, and the case failed."""
    board = _board(isolated_page, 1500)
    with pytest.raises(pytest.skip.Exception) as caught:
        board.double_click_over([100, 50], "#brought", "the second button")
    words = str(caught.value)
    assert "to bring the second button under the pointer, longer than a double click" in words, words
    took = int(re.search(r"took (\d+) ms", words).group(1))
    assert 1400 <= took < 5000, words
    assert isolated_page.evaluate("window.__clicks") == ["first:1"]     # no second press was made


def test_a_page_that_never_brings_it_fails(isolated_page):
    board = _board(isolated_page, -1)
    with pytest.raises(PlaywrightTimeoutError):
        board.double_click_over([100, 50], "#brought", "the second button")


@pytest.mark.parametrize("how", ["double_click", "double_click_over"])
def test_a_second_press_the_page_saw_late_skips_the_case_saying_how_late(isolated_page, monkeypatch, put_away, how):
    """The run slows down between the two presses, and the page sees the second 900 ms
    after the first: a person's next press to it, so no double click was tested. RED on
    1db45021: the case went on, and failed on what that next press did (Group 68's full
    run: the keyboard on the page instead of on Back)."""
    board = _board(isolated_page, 50)
    mouse = type(isolated_page.mouse)
    down = mouse.down

    def late_second(self, *args, **kwargs):
        if kwargs.get("click_count") == 2:
            time.sleep(0.9)
        return down(self, *args, **kwargs)

    monkeypatch.setattr(mouse, "down", late_second)
    with pytest.raises(pytest.skip.Exception) as caught:
        if how == "double_click":
            board.double_click([100, 50])
        else:
            board.double_click_over([100, 50], "#brought", "the second button")
    words = str(caught.value)
    assert "longer than a double click: no real double click could be staged" in words, words
    assert put_away == [True]
    apart = int(re.search(r"the page saw the second press (\d+) ms after the first", words).group(1))
    assert 850 <= apart < 5000, words
    own = int(re.search(r"the page's own handling of the first press, (\d+) ms", words).group(1))
    assert own < 500, words                     # the run's slow moment, not the page's (L5)


# A button whose first click holds the page up for 800 ms (inside its handler, or in a
# task it queues for 30 ms on, as an answer or a heartbeat's redraw comes), then brings a
# second button over it when window.__bring is set.
SLOW_PAGE = """<!doctype html><html><body style="margin:0">
<button id="first" style="position:absolute;left:0;top:0;width:200px;height:100px">first</button>
<script>
  window.__clicks = [];
  const hold = (ms) => { const end = performance.now() + ms; while (performance.now() < end) {} };
  const bring = () => {
    if (!window.__bring) return;
    const b = document.createElement('button');
    b.id = 'brought';
    b.style.cssText = 'position:absolute;left:0;top:0;width:200px;height:100px';
    b.addEventListener('click', (ev) => window.__clicks.push('brought:' + ev.detail));
    document.body.appendChild(b);
  };
  document.getElementById('first').addEventListener('click', (e) => {
    window.__clicks.push('first:' + e.detail);
    if (e.detail !== 1) return;
    if (window.__how === 'in its handler') { hold(800); bring(); }
    else setTimeout(() => { hold(800); bring(); }, 30);
  });
</script></body></html>"""


def _slow_board(page, how, bring=False):
    page.set_content(SLOW_PAGE)
    page.evaluate("([how, bring]) => { window.__how = how; window.__bring = bring; }", [how, bring])
    return Board(page, None, (800, 600))


def _outcome(stage):
    """What a staged double click came to: ("failed", words), ("skipped", words) or
    ("went on", "")."""
    try:
        stage()
    except pytest.fail.Exception as e:
        return "failed", str(e)
    except pytest.skip.Exception as e:
        return "skipped", str(e)
    return "went on", ""


def test_a_page_that_holds_up_its_first_press_fails_the_case_saying_how_long(isolated_page):
    """A person's double click on such a page: the second press is handled 800 ms or so
    after the first, so the page reads it as a new press and lets it through. RED on
    d8f91436: skipped as "a slow run"."""
    board = _slow_board(isolated_page, "in its handler")
    came, words = _outcome(lambda: board.double_click([100, 50]))
    assert came == "failed", f"{came}: {words}"
    assert "a person's second press waits behind that" in words, words
    assert "so it reads as a new press and goes through" in words, words
    own = int(re.search(r"its own handling of the first press took (\d+) ms", words).group(1))
    assert 750 <= own < 5000, words


def test_a_page_busy_between_the_presses_with_other_work_goes_on_saying_so(isolated_page, capsys):
    """The end check of Group 68 (C6): the first press itself does nothing slow; work that
    comes 30 ms later (a timer, an answer, work the press queued for later) holds the page
    up 800 ms, so it handles the second press late. That isn't the first press's own
    handling, and a person's double click at such a moment reaches the page the same way:
    the case goes on, its own checks judging what the second press did, with a note saying
    the page was busy between the presses. RED on e4e4d5c9: it failed, saying "Something
    the first press does holds the page up"."""
    board = _slow_board(isolated_page, "in a task it queues")
    came, words = _outcome(lambda: board.double_click([100, 50]))
    assert came == "went on", f"{came}: {words}"
    note = capsys.readouterr().out
    assert "the page was busy between them with work other than the first press's own handling" in note, note


# A button whose first click holds the page up window.__hold ms in its handler, under a shield
# that reads Date.now() at each pointerdown, as FCC's do (inv_cmd.js `_isSecondPress`): a press
# under 700 ms after the last is eaten.
SHIELDED_PAGE = """<!doctype html><html><body style="margin:0">
<button id="first" style="position:absolute;left:0;top:0;width:200px;height:100px">first</button>
<script>
  window.__clicks = []; window.__eaten = 0; window.__hold = 0;
  let last = -Infinity, eat = false;
  window.addEventListener('pointerdown', () => { const now = Date.now(); eat = now - last < 700; last = now; }, true);
  window.addEventListener('click', (e) => {
    if (eat) { e.stopImmediatePropagation(); e.preventDefault(); window.__eaten += 1; }
  }, true);
  const hold = (ms) => { const end = performance.now() + ms; while (performance.now() < end) {} };
  document.getElementById('first').addEventListener('click', (e) => {
    window.__clicks.push('first:' + e.detail);
    if (e.detail === 1 && window.__hold > 0) hold(window.__hold);
  });
</script></body></html>"""


def test_a_page_whose_own_hold_keeps_a_persons_second_press_in_its_window_never_fails(isolated_page):
    """The end check of Group 68 (C4): the page's first click holds it up 550 ms. A person's
    second press, made 120 ms or so after the first, reaches it about 650 ms after the first
    (a press held down 100 ms, then the hold), inside its 700 ms window, and its shield eats
    it. The staged one is made only once the browser has the first press's answer, so it can
    come later: the case skips then, and never fails saying the second press goes through.
    RED on e4e4d5c9: it failed so (its hold counted twice besides, C5)."""
    isolated_page.set_content(SHIELDED_PAGE)
    isolated_page.evaluate("() => { window.__hold = 550; }")
    board = Board(isolated_page, None, (800, 600))
    came, words = _outcome(lambda: board.double_click([100, 50]))
    assert came != "failed", f"{came}: {words}"


def test_a_page_that_holds_up_the_press_that_brings_the_target_fails_too(isolated_page):
    """double_click_over: the first press's handler holds the page up 800 ms, then brings
    the second button. RED on d8f91436: skipped as "a slow run"."""
    board = _slow_board(isolated_page, "in its handler", bring=True)
    came, words = _outcome(lambda: board.double_click_over([100, 50], "#brought", "the second button"))
    assert came == "failed", f"{came}: {words}"
    assert "its own handling of the first press took" in words and "reads as a new one" in words, words
    assert isolated_page.evaluate("window.__clicks") == ["first:1"]     # no second press was made


def test_a_double_click_the_page_saw_in_time_goes_on(isolated_page):
    """Both presses inside a double click's time by the page's clock: no skip, the second
    press is the double click's. RED on 1db45021: the page kept no list of its presses."""
    board = _board(isolated_page, -1)           # nothing comes: both presses land on the first button
    board.double_click([100, 50])
    isolated_page.wait_for_function("() => window.__clicks.length === 2")
    assert isolated_page.evaluate("window.__clicks") == ["first:1", "first:2"]
    seen = isolated_page.evaluate("window.__fccPresses.map((r) => r.down)")
    assert len(seen) == 2 and 0 < seen[1] - seen[0] < 650, seen


# A button over a deck button, with no shield: its click takes itself away and holds the
# page window.__hold ms, so the second press of a double click lands on the deck.
NO_SHIELD_PAGE = """<!doctype html><html><body style="margin:0">
<button id="deck" style="position:absolute;left:0;top:0;width:200px;height:100px">deck</button>
<button id="first" style="position:absolute;left:0;top:0;width:200px;height:100px">first</button>
<script>
  window.__clicks = []; window.__hold = 0;
  const hold = (ms) => { const end = performance.now() + ms; while (performance.now() < end) {} };
  document.getElementById('deck').addEventListener('click', (e) => window.__clicks.push('deck:' + e.detail));
  document.getElementById('first').addEventListener('click', (e) => {
    window.__clicks.push('first:' + e.detail);
    e.currentTarget.remove();
    hold(window.__hold);
  });
</script></body></html>"""


@pytest.mark.parametrize("hold", [480, 520])
def test_a_page_with_no_shield_whose_first_click_is_slow_is_judged_not_skipped(isolated_page, hold):
    """The check of the end check's fixes (P1): the first click takes its button away and holds
    the page `hold` ms, and nothing eats the second press, which lands on the deck under it, as
    a person's would. The staged second press reaches the page inside the 700 ms window, so
    the case goes on and its own checks see the deck pressed. RED on faeeed3d at 520 ms: it
    skipped, its words saying the page kept a person's second press inside its window."""
    isolated_page.set_content(NO_SHIELD_PAGE)
    isolated_page.evaluate("(ms) => { window.__hold = ms; }", hold)
    board = Board(isolated_page, None, (800, 600))
    came, words = _outcome(lambda: board.double_click([100, 50]))
    seen = isolated_page.evaluate("window.__fccPresses.map((r) => r.down)")
    if seen[1] - seen[0] >= DOUBLE_PRESS_MS - 5:
        pytest.skip(f"the run was slow: the page handled the second press {seen[1] - seen[0]:.0f} ms after the first")
    assert came == "went on", f"{came}: {words}"
    isolated_page.wait_for_function("() => window.__clicks.length === 2")
    assert isolated_page.evaluate("window.__clicks") == ["first:1", "deck:2"]


# --- the verdicts on made-up press records (the end check of Group 68, C4 to C6) -----------

def _press(down, made=None, up=None, down_done=None, up_done=None):
    """A PRESSES record as PRESS_TIMES reads it, in ms by the page's clock."""
    return {"down": down, "made": down - 1 if made is None else made, "up": up,
            "downDone": down_done, "upDone": up_done}


def test_each_events_handling_is_counted_once():
    """C5: Chromium runs input ahead of other tasks, so the first pointerdown's task can run
    only after the pointerup and its click, whose handler held the page 300 ms. That task's
    time and the pointerup's were added up, the click's 300 ms twice (610 ms), and on a slow
    run (the test's own second press late) the case failed, blamed on the page. Taken as
    they were, the page's own handling is 307 ms, and the case skips as the slow run it is."""
    first = _press(100, made=99, up=106, down_done=407, up_done=407)
    on_down, on_up, person = press_handling(first)
    assert (round(on_down), round(on_up), round(person)) == (6, 301, 401)
    came, words = judge_presses([first, _press(926, made=925)])
    assert came == "skipped", f"{came}: {words}"
    assert "the page's own handling of the first press, 307 ms," in words, words


@pytest.mark.parametrize("hold, came", [(530, "in time"), (575, "skipped"), (600, "failed")])
def test_a_case_fails_only_where_a_persons_second_press_would_pass_the_window(hold, came):
    """C4: the page's first click holds it `hold` ms. A person's second press reaches it
    about 100 ms (the first press held down) plus the hold after the first: 630 ms, inside
    its 700 ms window, where its shield eats it, or 700 ms, past it. The staged second press
    is made only once the browser has the first press's answer, later than a person's. One
    the page still handles inside its window (530 ms: 662 ms after the first) is judged by
    the case's own checks, since any shield counting from the first press eats it there, so
    a press that gets through would get through a person's double click too (the check of
    the end check's fixes, P1: it skipped from 650 ms, and a page with no shield went
    unseen). Past the window, a page still inside it for a person skips (575 ms), never
    fails."""
    first = _press(100, made=99, up=102, down_done=102 + hold + 1, up_done=102 + hold + 1)
    verdict, words = judge_presses([first, _press(102 + hold + 130, made=102 + hold + 125)])
    assert verdict == came, f"{verdict}: {words}"
    if came == "failed":
        assert f"past its {DOUBLE_PRESS_MS} ms window, so it reads as a new press" in words, words


def test_work_between_the_presses_is_never_blamed_on_the_first_press():
    """C6: the first press's own events took 2 ms, and a timer held the page 700 ms after
    them, so the page handled the second press, made 120 ms after the first, 706 ms after
    it. The case goes on with a note saying the page was busy between them; the first
    press is never blamed."""
    first = _press(100, made=99, up=103, down_done=101, up_done=104)
    came, note = judge_presses([first, _press(806, made=219)])
    assert came == "went on", f"{came}: {note}"
    assert "the page was busy between them with work other than the first press's own handling" in note, note
    assert "Something the first press does" not in note, note


def test_presses_in_time_or_one_press_alone_judge_nothing():
    first = _press(100, made=99, up=103, down_done=101, up_done=104)
    assert judge_presses([first, _press(400, made=399)]) == ("in time", "")
    # inside the 700 ms window by the page's clock, made late by the test or not (P1)
    assert judge_presses([first, _press(794, made=793)]) == ("in time", "")
    assert judge_presses([first, _press(795, made=794)])[0] == "skipped"
    assert judge_presses([first]) == ("unread", "")
    assert judge_presses([]) == ("unread", "")
