"""Group 66.10, the review's fixes checked again (2026-12-06, workflow wf_78b88088-7b2): the
dashboard's matched Prusament window and the helpers it shares.

The check found:

  - [10] (E3's fix, a regression): window.fccShieldNextPress restarted its 700 ms at the
    call, so an Update answered 650 ms after its press shielded a person's next click at
    that spot up to 1.35 s after the press (Group 58's rule: a press 700 ms or more after
    the last is a person's next one). The shield now ends 700 ms after the press, and the
    window's Done, Queue label and Updates shield only for a pointer's press: a key's
    click has no second press, and shielded, a click on the window's words just before
    an Enter on Done went nowhere.
  - E9 / [15]: an answer that comes after its window is gone (a second Prusament QR opened
    its window in this one's place) was said on the new window's weight notice: a window
    with no weight section said nothing, #58's answer replaced #57's, #58's own Update
    cleared it, a success was only a toast under the window, and an error the server
    logged nothing of reached no log. Each spool had a line of its own on the window up
    now (#pm-late-notices), and the page logs what the server didn't (its answers say
    `logged`). Derek at 66.10's picture walk (2026-12-06, walk 9): "I read it as that
    current spool on first glance"; he picked "Wait for each answer", then "Hold on a
    refusal": an Update holds the next scan until its answer is in, so each answer is
    said on its own window (a success frees the scans at once; a refusal, or no answer,
    keeps the window up, saying the next scan waits until Done). Those cases are below,
    and fail on dbe9ce81 but for the guards.
  - [13]: a scan typed on a keep radio (data-fcc-scan-radio) went to processScan straight,
    so it went out while the scan before it was still answered, and a slot label could be
    answered before the spool scanned just before it (Group 57 review, round 11). It goes
    out in its turn now (window.sendScanAsRead, the accumulator's own send), and so does
    one typed on a Low stock reason (the older twin, inv_stock.js).
  - B2's dashboard half: Update sends the weighing its keep was chosen against
    (`expected.weighed_at`), as Edit Spool's list does.

The check's round 3 (fixcheck3, 2026-12-06) found the Low stock twin's other hole, older than
66.10: a scanner set to end with CR LF sends a second Enter, and on a reason radio it found
the keys gone, read as a person's and saved the dialog, because the reason reader never
marked its scan's Enter (state.lastScanEnterAt) as the keep radios' reader and the
accumulator do. It does now.

Hermetic: the matched window on Group 66.2's harness (the real inv_cmd.js and inv_core.js
in `isolated_page`), the scan accumulator lifted from scripts.html, and the Low stock list
on test_slow_scan_slash_js's page; everything runs under --offline. Base proof: on d6fee8ba
every case fails but the guards, which pass there too. Round 3's case fails on 4d868f6d and on
923015db, and its guard passes on both.
"""
from __future__ import annotations

import copy

import pytest

import conftest
from test_enter_presses_buttons_50_6 import _accumulator
from test_matched_window_review_66_10 import BEHIND, BOOTSTRAP_TONES, GLOBAL_CSS, _logs
from test_prusament_keep_dashboard_66_10 import APPLY, SW, _open, _radio, _res, _update
from test_slow_scan_slash_js import URL, _later, _place, _seen, _type, scan_page  # noqa: F401  (the fixture)
from test_wizard_prusament_guard_66_2 import wiz  # noqa: F401  (the fixture)

SUCCESS = {"status": "success", "updates": {"initial_weight": 1065.0}, "keep": "used",
           "used": 300.0, "left": 765.0, "logged": True}
UNREAD_57 = "Couldn't read Spool #57 from Spoolman, so its weights weren't changed. Try again in a moment."


def _center(page, sel):
    box = page.locator(sel).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


# --- [10]: the shield ends 700 ms after the press ---------------------------------------

@pytest.mark.parametrize("answer_ms,second_ms", [(400, 950), (650, 1300)])
def test_an_update_answered_late_leaves_a_persons_next_click_alone(wiz, answer_ms, second_ms):  # noqa: F811
    """One click on Update; its answer closes the window `answer_ms` later; a person's click
    at that spot `second_ms` after the first press reaches the dashboard. RED on d6fee8ba:
    the shield ran 700 ms from the answer, and the click went nowhere."""
    wiz.evaluate(BEHIND)
    wiz.evaluate("(u) => { window.__answers[u] = '__hold__'; }", APPLY)
    _open(wiz, _res())
    x, y = _center(wiz, "#pm-update-weights")
    t0 = wiz.evaluate("Date.now()")
    wiz.mouse.click(x, y)
    wiz.wait_for_function("(u) => window.__held && window.__held[u]", arg=APPLY)
    wiz.wait_for_function("(t) => Date.now() - t >= %d" % answer_ms, arg=t0, polling=5)
    wiz.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY, SUCCESS])
    wiz.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    wiz.wait_for_function("(t) => Date.now() - t >= %d" % second_ms, arg=t0, polling=5)
    wiz.mouse.click(x, y)
    wiz.wait_for_timeout(100)
    assert wiz.evaluate("window.__behind") == 1


@pytest.mark.parametrize("button", ["#pm-done", "#pm-queue-label"])
def test_done_or_queue_label_pressed_by_a_key_shields_nothing(wiz, button):  # noqa: F811
    """A click on the window's words, an Enter on Done (or Queue label), then a click at the
    words' spot, now the dashboard: it reaches it. RED on d6fee8ba: the Enter shielded the
    words' click as if it were the first press of a double click."""
    wiz.evaluate(BEHIND)
    wiz.evaluate("() => { window.addToQueueWithToast = () => {}; }")
    _open(wiz, _res())
    x, y = _center(wiz, "#fcc-prusament-matched-overlay h6")
    wiz.mouse.click(x, y)
    wiz.locator(button).focus()
    wiz.keyboard.press("Enter")
    wiz.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    wiz.mouse.click(x, y)
    wiz.wait_for_timeout(100)
    assert wiz.evaluate("window.__behind") == 1


def test_an_update_pressed_by_a_key_shields_nothing(wiz):  # noqa: F811
    """As above, for an Update whose answer closes the window. RED on d6fee8ba."""
    wiz.evaluate(BEHIND)
    wiz.evaluate("(a) => { window.__answers[a[0]] = a[1]; }", [APPLY, SUCCESS])
    _open(wiz, _res())
    x, y = _center(wiz, "#fcc-prusament-matched-overlay h6")
    wiz.mouse.click(x, y)
    wiz.locator("#pm-update-weights").focus()
    wiz.keyboard.press("Enter")
    wiz.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    wiz.mouse.click(x, y)
    wiz.wait_for_timeout(100)
    assert wiz.evaluate("window.__behind") == 1


def test_a_double_click_on_a_late_update_still_reaches_nothing(wiz):  # noqa: F811
    """Guard: a double click on Update whose answer comes between its two presses, 150 ms
    after the first: the second press, under 700 ms after the first, reaches nothing."""
    wiz.evaluate(BEHIND)
    wiz.evaluate("(u) => { window.__answers[u] = '__hold__'; }", APPLY)
    _open(wiz, _res())
    x, y = _center(wiz, "#pm-update-weights")
    t0 = wiz.evaluate("Date.now()")
    wiz.mouse.click(x, y)
    wiz.wait_for_function("(u) => window.__held && window.__held[u]", arg=APPLY)
    wiz.wait_for_function("(t) => Date.now() - t >= 150", arg=t0, polling=5)
    wiz.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY, SUCCESS])
    wiz.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    t1 = wiz.evaluate("Date.now()")
    wiz.mouse.click(x, y)                       # the double click's second press
    wiz.wait_for_timeout(100)
    assert t1 - t0 < 550, f"the second press came {t1 - t0} ms after the first: too late to judge"
    assert wiz.evaluate("window.__behind") == 0


# --- E9 / [15]: an answer that comes after its window is gone ----------------------------

def _hold_update(page, sid, keep_as=None):
    """Spool `sid`'s window, its Update pressed and its answer held; `keep_as` names the
    held answer's resolver on window, before another post replaces it."""
    page.evaluate("(u) => { window.__answers[u] = '__hold__'; }", APPLY)
    _open(page, _res(sid=sid))
    page.locator("#pm-update-weights").click()
    page.wait_for_function("(u) => window.__held && window.__held[u]", arg=APPLY)
    if keep_as:
        page.evaluate("(a) => { window[a[1]] = window.__held[a[0]]; window.__held[a[0]] = null; }", [APPLY, keep_as])


# Picture walk (Derek, 2026-12-06, walk 9): each Update's answer on its own window. RED on
# dbe9ce81 but for the guards: the scans went out at once, and the window said nothing.

HOLD_NOTE = "The next scan waits until you press Done."


def _scanning(page):
    """The page's scan accumulator, and scans that go out recorded (never answered)."""
    page.add_script_tag(content=_accumulator())
    page.evaluate(HOLD_SCANS)


def _scan_typed(page, text):
    page.evaluate("() => { if (document.activeElement && document.activeElement !== document.body)"
                  " document.activeElement.blur(); }")
    _keys(page, list(text) + ["Enter"])


def _queued(page):
    return page.evaluate("() => state.scanQueue.map((q) => q.text)")


def _sent(page):
    return page.evaluate("window.__scanPosts")


def _hold_note(page):
    return page.evaluate("""() => { const n = document.querySelector('#fcc-prusament-matched-overlay #pm-hold-note');
        return n && n.style.display !== 'none' ? n.textContent : null; }""")


def test_a_scan_read_while_update_is_out_waits_for_its_answer(wiz):  # noqa: F811
    """A success frees it at once, the window closing."""
    _scanning(wiz)
    _hold_update(wiz, 57)
    _scan_typed(wiz, "ID:58")
    wiz.wait_for_timeout(400)
    assert _sent(wiz) == [] and _queued(wiz) == ["ID:58"], (_sent(wiz), _queued(wiz))
    wiz.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY, SUCCESS])
    wiz.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    wiz.wait_for_function("() => window.__scanPosts.length === 1", timeout=3000)
    assert _sent(wiz) == ["ID:58"]
    assert wiz.evaluate("() => state.scanWaits.size") == 0
    assert wiz.evaluate("window.__errors") == []


@pytest.mark.parametrize("answer,words", [
    ({"status": "error", "msg": UNREAD_57}, UNREAD_57),
    ({"status": "changed", "logged": True, "msg": "Spool #57's total is 1050 g now, not the 1000 g shown when "
      "you chose, so nothing was changed. Look at it again and choose."}, "Spool #57's total is 1050 g now"),
], ids=["error", "changed"])
def test_after_a_refusal_the_scan_waits_until_done(wiz, answer, words):  # noqa: F811
    """The refusal stays on its own window, which says the scan waits; Enter on Done, with
    the scan waiting, lets it go (a person's Enter is refused while a scan waits, but not
    one that frees it)."""
    _scanning(wiz)
    _hold_update(wiz, 57)
    _scan_typed(wiz, "ID:58")
    wiz.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY, answer])
    wiz.wait_for_function("(m) => document.getElementById('pm-weight-notice').textContent.includes(m)", arg=words)
    assert _hold_note(wiz) == HOLD_NOTE
    wiz.wait_for_timeout(500)
    assert _sent(wiz) == [] and _queued(wiz) == ["ID:58"], (_sent(wiz), _queued(wiz))
    wiz.locator("#pm-done").focus()
    wiz.keyboard.press("Enter")
    wiz.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    wiz.wait_for_function("() => window.__scanPosts.length === 1", timeout=3000)
    assert _sent(wiz) == ["ID:58"]
    assert wiz.evaluate("window.__errors") == []


def test_after_no_answer_the_scan_waits_until_escape(wiz):  # noqa: F811
    _scanning(wiz)
    wiz.evaluate("(u) => { window.__answers[u] = '__reject__'; }", APPLY)
    _open(wiz, _res(sid=57))
    wiz.locator("#pm-update-weights").click()
    wiz.wait_for_function("() => document.getElementById('pm-weight-notice').textContent.includes(\"FCC didn't answer\")")
    assert _hold_note(wiz) == HOLD_NOTE
    assert not wiz.locator("#pm-update-weights").is_disabled()    # a second press is checked first
    _scan_typed(wiz, "ID:58")
    wiz.wait_for_timeout(400)
    assert _sent(wiz) == [] and _queued(wiz) == ["ID:58"], (_sent(wiz), _queued(wiz))
    wiz.keyboard.press("Escape")
    wiz.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    wiz.wait_for_function("() => window.__scanPosts.length === 1", timeout=3000)
    assert _sent(wiz) == ["ID:58"]


def test_a_window_closed_while_its_update_is_out_holds_the_scan_until_the_answer(wiz):  # noqa: F811
    """Done while the answer is on its way: the scan still waits for it, and the answer is a
    toast and a log line (no window of its own any more)."""
    _scanning(wiz)
    _hold_update(wiz, 57)
    wiz.locator("#pm-done").click()
    wiz.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    _scan_typed(wiz, "ID:58")
    wiz.wait_for_timeout(400)
    assert _sent(wiz) == [] and _queued(wiz) == ["ID:58"], (_sent(wiz), _queued(wiz))
    wiz.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY, {"status": "error", "msg": UNREAD_57}])
    wiz.wait_for_function("() => window.__scanPosts.length === 1", timeout=3000)
    assert _sent(wiz) == ["ID:58"]
    toasts = wiz.evaluate("() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))"
                          ".map((t) => t.textContent)")
    assert any(UNREAD_57 in t for t in toasts), toasts
    assert {"msg": f"❌ {UNREAD_57}", "level": "ERROR"} in _logs(wiz), _logs(wiz)


def test_an_answer_the_server_logged_is_not_logged_again(wiz):  # noqa: F811
    """Guard: `changed` and a refused write have the server's own line, and a success too."""
    for answer in ({"status": "changed", "logged": True, "msg": "Spool #57's total is 1050 g now, not the 1000 g "
                    "shown when you chose, so nothing was changed. Look at it again and choose."},
                   {"status": "error", "logged": True,
                    "msg": "Spool #57's weights weren't changed: Spoolman refused it: database is locked."},
                   SUCCESS):
        wiz.evaluate("(u) => { if (window.__held) window.__held[u] = null; }", APPLY)
        _hold_update(wiz, 57)
        wiz.locator("#pm-done").click()
        wiz.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
        wiz.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY, answer])
        wiz.wait_for_function("() => !state.scanWaits || state.scanWaits.size === 0", timeout=3000)
        wiz.wait_for_timeout(200)
    assert not [b for b in _logs(wiz) if "#57" in b["msg"]], _logs(wiz)


def test_no_other_window_says_an_earlier_spools_answer(wiz):  # noqa: F811
    """Walk 9's whole point: the next QR's window opens only after #57's answer, which was
    said on #57's own window first, and it says nothing of #57 (the late lines are gone).
    RED on dbe9ce81: #58's window opened at once, and #57's answer came on it."""
    wiz.add_script_tag(content=_accumulator())
    wiz.evaluate("(r) => { window.__answers['/api/identify_scan'] = r; }", _res(sid=58))
    _hold_update(wiz, 57)
    _scan_typed(wiz, "ID:58")
    wiz.wait_for_timeout(400)
    assert "Spool #57" in wiz.locator("#fcc-prusament-matched-overlay").inner_text()
    wiz.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY, {"status": "error", "msg": UNREAD_57}])
    wiz.wait_for_function("(m) => document.getElementById('pm-weight-notice').textContent === m", arg=UNREAD_57)
    assert "Spool #57" in wiz.locator("#fcc-prusament-matched-overlay").inner_text()
    wiz.locator("#pm-done").click()
    wiz.wait_for_function("() => { const o = document.getElementById('fcc-prusament-matched-overlay');"
                          " return !!o && o.innerText.includes('Spool #58'); }", timeout=5000)
    text = wiz.locator("#fcc-prusament-matched-overlay").inner_text()
    assert "#57" not in text, text
    assert wiz.locator("#pm-late-notices").count() == 0
    assert wiz.evaluate("window.__errors") == []


def test_a_scan_waiting_for_another_answer_still_holds_a_press(wiz):  # noqa: F811
    """Guard: only scans the window holds let its own press go. A scan being answered (the
    processing dim) holds a person's Enter on Done as it always did."""
    _scanning(wiz)
    _open(wiz, _res(sid=57))
    _scan_typed(wiz, "ID:58")                     # goes out, never answered: FCC is busy
    wiz.wait_for_function("() => window.__scanPosts.length === 1")
    _scan_typed(wiz, "ID:59")
    wiz.wait_for_timeout(300)
    assert _queued(wiz) == ["ID:59"], _queued(wiz)
    wiz.locator("#pm-done").focus()
    wiz.keyboard.press("Enter")
    wiz.wait_for_timeout(300)
    assert wiz.locator("#fcc-prusament-matched-overlay").count() == 1


def test_the_hold_note_is_readable(wiz):  # noqa: F811
    """On the window's #1e1e1e, in Bootstrap's info tone (the window's own title's)."""
    wiz.add_style_tag(content=BOOTSTRAP_TONES + ":root { --bs-info-rgb: 13,202,240; }"
                      ".text-info { --bs-text-opacity: 1; color: rgba(var(--bs-info-rgb), var(--bs-text-opacity)) !important; }")
    wiz.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    _hold_update(wiz, 57)
    wiz.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY, {"status": "error", "msg": UNREAD_57}])
    wiz.wait_for_function("() => document.getElementById('pm-hold-note').style.display !== 'none'")
    win = wiz.locator("#fcc-prusament-matched-overlay")
    note = [o for o in conftest.contrast_offenders(win) if o.get("id") == "pm-hold-note"]
    scored = [o for o in conftest.contrast_offenders(win, min_ratio=100) if o.get("id") == "pm-hold-note"]
    assert scored, "the hold note wasn't scored"
    assert note == [], note


# --- B2's dashboard half: the weighing the keep was chosen against ----------------------

def test_update_sends_the_weighing_its_keep_was_chosen_against(wiz):  # noqa: F811
    """RED on d6fee8ba: no `weighed_at`."""
    sw = copy.deepcopy(SW)
    sw["keep"]["default"] = "left"
    sw["keep"]["weighed"] = {"at": 1764900000.5, "how": "the Quick-Weigh", "scale": True, "left": 700.0}
    wiz.evaluate("(a) => { window.__answers[a[0]] = a[1]; }", [APPLY, SUCCESS])
    _open(wiz, _res(sw))
    body = _update(wiz)
    assert body["expected"] == {"initial_weight": 1000.0, "used_weight": 300.0, "weighed_at": 1764900000.5}, body


def test_an_answer_with_no_keep_sends_no_weighing(wiz):  # noqa: F811
    """Guard: an older FCC's answer (no keep) is no check."""
    sw = copy.deepcopy(SW)
    sw.pop("keep")
    wiz.evaluate("(a) => { window.__answers[a[0]] = a[1]; }", [APPLY, SUCCESS])
    _open(wiz, _res(sw))
    body = _update(wiz)
    assert "weighed_at" not in body["expected"], body


# --- [13]: a scan typed on a scan radio waits its turn -----------------------------------

HOLD_SCANS = """() => {
    const f = window.fetch;
    window.__scanPosts = [];
    window.fetch = (url, opts) => {
        if (String(url).split('?')[0] !== '/api/identify_scan') return f(url, opts);
        const body = JSON.parse(opts.body);
        window.__scanPosts.push(body.text);
        return new Promise(() => {});           // the answer never comes in this test
    };
}"""


def _keys(page, keys):
    for k in keys:
        page.keyboard.press(k)
        page.wait_for_timeout(10)


def test_a_scan_typed_on_a_keep_radio_waits_its_turn(wiz):  # noqa: F811
    """ID:57 scanned on the keep radio goes out; LOC:SHELF-1, scanned there while #57's is
    being answered, waits in the queue. RED on d6fee8ba: both were out at once."""
    _open(wiz, _res())
    wiz.add_script_tag(content=_accumulator())
    wiz.evaluate(HOLD_SCANS)
    _radio(wiz, "left").focus()                    # shown by Change how… (66.10's picture walk)
    _keys(wiz, list("ID:57") + ["Enter"])
    wiz.wait_for_function("() => window.__scanPosts.length === 1")
    _keys(wiz, list("LOC:SHELF-1") + ["Enter"])
    wiz.wait_for_timeout(300)
    assert wiz.evaluate("window.__scanPosts") == ["ID:57"]
    queued = wiz.evaluate("() => state.scanQueue.map((q) => [q.text, typeof q.capturedAt])")
    assert queued == [["LOC:SHELF-1", "number"]], queued


def test_a_scan_typed_on_a_low_stock_reason_waits_its_turn(scan_page):  # noqa: F811
    """The older twin: a scan typed on a reason radio while a scan is being answered waits
    in the queue, and goes out once that answer is in. RED on d6fee8ba: it went out at once."""
    focus = _place(scan_page, "radio")
    focus()
    scan_page.evaluate("() => { state.processing = true; }")      # a scan being answered
    _type(scan_page, URL, 8)
    assert _seen(scan_page)["scans"] == [], _seen(scan_page)
    assert scan_page.evaluate("() => state.scanQueue.map((q) => q.text)") == [URL]
    scan_page.evaluate("() => { state.processing = false; }")
    scan_page.wait_for_function("() => window.__scans.length === 1", timeout=3000)
    assert _seen(scan_page)["scans"] == [URL]


def test_a_crlf_scanners_second_enter_on_a_reason_saves_nothing(scan_page):  # noqa: F811
    """The check's round 3: ID:57 scanned on a reason radio by a scanner that ends with CR
    LF. The first Enter sends the scan; the second, 5 ms later, is the scan's too, so the
    dialog stays up and nothing is excluded. RED on 4d868f6d and 923015db: it saved."""
    focus = _place(scan_page, "radio")
    focus()
    _type(scan_page, "ID:57", 8)                 # the scan and its CR
    _type(scan_page, [], 5)                      # its LF: a second Enter 5 ms later
    scan_page.wait_for_timeout(300)
    s = _seen(scan_page)
    assert s["scans"] == ["ID:57"], s
    assert s["sent"] == [] and s["dialog"], s


def test_a_persons_enter_after_a_scan_on_a_reason_still_saves(scan_page):  # noqa: F811
    """Guard: a person's Enter 300 ms after the scan's own is theirs, and saves. Green on
    both bases too."""
    focus = _place(scan_page, "radio")
    focus()
    _type(scan_page, "ID:57", 8)
    _later(scan_page, 300)
    _type(scan_page, [], 0)
    scan_page.wait_for_timeout(300)
    s = _seen(scan_page)
    assert s["scans"] == ["ID:57"], s
    assert len(s["sent"]) == 1 and s["sent"][0]["url"].endswith("/stock_exclusion"), s
