"""Group 69.6a's page half: a scan's `label_cleared` is toasted, and the Activity Log
line's 🏷️ Flag #57 again flags the label again (its words name what it flags since
Group 69's review, C4).

Hermetic, so it runs under --offline: test_scanner_safe_dialogs_61_js's `page61` (the
real overlay_mount.js, inv_core.js, inv_cmd.js and the scan accumulator), with the real
inv_backlog.js, whose one delegated click (window.fccReflagClick) presses the button. The
line is the server's own (routes_scan._label_cleared_words, through the real route on
the fake Spoolman in test_label_scan_says_69_6a.py); here it is drawn into #live-logs as
the log draws it, and the button is pressed by a real mouse.

RED on e3b293a7 unless a test says it pins what was already right.
"""
from __future__ import annotations

import pytest

from test_scanner_safe_dialogs_61_js import MODULES, page61  # noqa: F401  (page61: the fixture)

CLEARED = ("Confirmed Spool #57's label, so its “needs a new label” flag is cleared. A new label reads "
           "“Some Brand · Red · PLA”. If the one you scanned doesn't, press 🏷️ Flag #57 again on its "
           "Activity Log line.")
LINE = ("🏷️ Confirmed Spool #57's label, so its “needs a new label” flag is cleared. A new label reads "
        "“Some Brand · Red · PLA”. If the one you scanned doesn't, press Flag #57 again. "
        '<button type="button" class="btn btn-sm btn-outline-warning ms-2 py-0 px-1 fcc-reflag-btn" '
        'data-reflag-type="spool" data-reflag-id="57">🏷️ Flag #57 again</button>')
AGAIN = "Spool #57 needs a new label again, so it is back in the 🏷️ Label Backlog."
BUTTON = "#live-logs .fcc-reflag-btn"

# Each toast's words, kind and how long it stays (showToast's own `dismiss` timer).
TOASTS = r"""() => {
    window.__toastMs = [];
    const plain = window.setTimeout;
    window.setTimeout = (fn, ms, ...rest) => {
        if (fn && fn.name === 'dismiss') window.__toastMs.push(ms);
        return plain(fn, ms, ...rest);
    };
}"""
SAID = """() => Array.from(document.querySelectorAll('.toast-msg'))
    .map((t) => [t.innerText, t.className.replace('toast-msg ', '')])"""

# /api/print_queue/set_flag, answered by the test: `__flagAnswer` (null: no answer).
FLAG_ROUTE = r"""(answer) => {
    window.__flags = [];
    window.__flagAnswer = answer;
    window.__flagHeld = false;
    const before = window.fetch;
    window.fetch = (url, opts) => {
        if (String(url).indexOf('/api/print_queue/set_flag') === -1) return before(url, opts);
        window.__flags.push(JSON.parse(opts.body));
        if (window.__flagAnswer === null) return Promise.reject(new TypeError('Failed to fetch'));
        const answered = Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(window.__flagAnswer) });
        if (!window.__flagHeld) return answered;
        return new Promise((resolve) => { window.__flagRelease = () => resolve(answered); });
    };
}"""


@pytest.fixture
def board(page61):
    """page61, with each toast's words, kind and time noted. (Not `page`: the offline
    guard skips every test that asks for a fixture of that name, the live dashboard's.)"""
    page61.evaluate(TOASTS)
    return page61


def scanned(page, answer, text="ID:57"):
    page.evaluate("([t, a]) => { window.__answers[t] = a; window.processScan(t, 'barcode'); }", [text, answer])
    page.wait_for_function("() => !state.processing")


def with_the_line(page, answer=None, where="live-logs", line=LINE):
    """The backlog module, and the server's line drawn as the log draws it."""
    page.add_script_tag(content=(MODULES / "inv_backlog.js").read_text(encoding="utf-8"))
    page.evaluate("([line, where]) => { document.body.insertAdjacentHTML('beforeend',"
                  " '<div id=\"' + where + '\"><div class=\"log-entry\">' + line + '</div></div>'); }", [line, where])
    page.evaluate(FLAG_ROUTE, {"success": True, "msg": AGAIN} if answer is None else answer)


# --- the scan's answer ------------------------------------------------------------------------

def test_a_scan_that_cleared_a_flag_says_so_for_seven_seconds(board):
    scanned(board, {"type": "spool", "id": 57, "display": "#57 Red", "color": "72071C", "remaining_weight": 500,
                   "label_cleared": CLEARED})
    board.wait_for_selector(".toast-msg.toast-warning")
    assert [CLEARED, "toast-warning"] in board.evaluate(SAID)
    assert 7000 in board.evaluate("window.__toastMs")
    # It still joins the scan buffer, as any spool scan does.
    assert board.evaluate("state.heldSpools.map((s) => s.id)") == [57]


def test_it_is_said_in_drop_mode_too(board):
    """The server has written it whatever the scan does next."""
    board.evaluate("() => { state.dropMode = true; }")
    scanned(board, {"type": "spool", "id": 57, "display": "#57 Red", "color": "72071C", "remaining_weight": 500,
                   "label_cleared": CLEARED})
    board.wait_for_selector(".toast-msg.toast-warning")
    assert [CLEARED, "toast-warning"] in board.evaluate(SAID)


def test_a_fil_scan_that_cleared_a_flag_says_so_too(board):
    words = CLEARED.replace("Spool #57's label", "Filament #12's label and sample")
    scanned(board, {"type": "filament", "id": 12, "display": "Red", "label_cleared": words}, text="FIL:12")
    board.wait_for_selector(".toast-msg.toast-warning")
    assert [words, "toast-warning"] in board.evaluate(SAID)


def test_a_scan_with_nothing_cleared_toasts_nothing(board):
    """A pin."""
    scanned(board, {"type": "spool", "id": 57, "display": "#57 Red", "color": "72071C", "remaining_weight": 500})
    board.wait_for_timeout(100)
    assert not [t for t in board.evaluate(SAID) if "again" in t[0]]


# --- 🏷️ Flag #57 again ------------------------------------------------------------------------

def test_flag_it_again_posts_the_flag_and_says_so(board):
    with_the_line(board)
    board.click(BUTTON)
    board.wait_for_function("() => document.querySelector('.toast-msg.toast-success')")
    assert board.evaluate("window.__flags") == [{"id": 57, "type": "spool", "say": True}]
    assert [AGAIN, "toast-success"] in board.evaluate(SAID)


def test_a_double_click_asks_once(board):
    with_the_line(board)
    board.dblclick(BUTTON)
    board.wait_for_function("() => document.querySelector('.toast-msg.toast-success')")
    board.wait_for_timeout(100)
    assert board.evaluate("window.__flags") == [{"id": 57, "type": "spool", "say": True}]


@pytest.mark.parametrize("key", ["Enter", "Space"])
def test_a_double_press_of_a_key_asks_once(board, key):
    """The answer comes back at once, and a key's click carries no `detail`, so the second
    press of a double Enter or Space flagged the label a second time: two log lines and two
    toasts (Claude's check of the group, 2026-12-10, the review checklist's lens 2)."""
    with_the_line(board)
    board.focus(BUTTON)
    board.keyboard.press(key)
    board.wait_for_function("() => document.querySelector('.toast-msg.toast-success')")
    board.keyboard.press(key)
    board.wait_for_timeout(150)
    assert len(board.evaluate("window.__flags")) == 1
    board.wait_for_timeout(750)          # a moment later it is a person's next press
    board.keyboard.press(key)
    board.wait_for_function("() => window.__flags.length === 2")


def test_a_press_while_one_is_out_asks_nothing(board):
    with_the_line(board)
    board.evaluate("() => { window.__flagHeld = true; }")
    board.click(BUTTON)
    board.wait_for_timeout(750)          # past a double click: a person's second press
    board.click(BUTTON)
    board.evaluate("() => window.__flagRelease()")
    board.wait_for_function("() => document.querySelector('.toast-msg.toast-success')")
    assert len(board.evaluate("window.__flags")) == 1


def test_a_refusal_is_said_for_seven_seconds(board):
    with_the_line(board, {"success": False, "msg": "Spoolman refused it: database is locked"})
    board.click(BUTTON)
    board.wait_for_function("() => document.querySelector('.toast-msg.toast-warning')")
    assert ["Couldn't flag Spool #57 for a new label again: Spoolman refused it: database is locked",
            "toast-warning"] in board.evaluate(SAID)
    assert 7000 in board.evaluate("window.__toastMs")


def test_no_answer_says_it_may_not_be_flagged(board):
    with_the_line(board, answer=None)
    board.evaluate("() => { window.__flagAnswer = null; }")
    board.click(BUTTON)
    board.wait_for_function("() => document.querySelector('.toast-msg.toast-warning')")
    assert ["FCC didn't answer, so Spool #57 may not be flagged for a new label again. Press 🏷️ Flag #57 again "
            "in a moment.", "toast-warning"] in board.evaluate(SAID)


def test_from_the_log_pills_list_its_words_are_said_on_the_list_too(board):
    """The 📡 pill's list covers the toast layer, as for the audit report's 📝."""
    with_the_line(board, where="fcc-log-pill-overlay")
    board.evaluate("() => { window.__pill = []; window.logPillNotice = (m) => window.__pill.push(m); }")
    board.click("#fcc-log-pill-overlay .fcc-reflag-btn")
    board.wait_for_function("() => window.__pill.length === 2")
    assert board.evaluate("window.__pill") == ["", AGAIN]


def test_a_button_outside_the_log_does_nothing(board):
    """A pin of the delegated click's reach: only the log's own lines."""
    with_the_line(board, where="somewhere-else")
    board.click("#somewhere-else .fcc-reflag-btn")
    board.wait_for_timeout(100)
    assert board.evaluate("window.__flags") == []



def test_an_answer_fcc_couldnt_read_back_is_said_in_its_words(board):
    """Group 69's review, C6: a flag whose answer was lost and that FCC couldn't read back
    said "Couldn't flag Spool #57 …", and it may have landed."""
    unsure = ("FCC couldn't tell whether Spool #57 was flagged for a new label again (Spoolman didn't answer "
              "in time). Press it again: if it was flagged, that changes nothing.")
    with_the_line(board, {"success": False, "unsure": True, "msg": unsure})
    board.click(BUTTON)
    board.wait_for_function("() => document.querySelector('.toast-msg.toast-warning')")
    assert [unsure, "toast-warning"] in board.evaluate(SAID)


LOG_ROW = {"time": "01:12:13", "type": "WARNING", "color": "ffaa00", "msg": LINE}
NEWER = {"time": "01:12:20", "type": "INFO", "color": "00ccff", "msg": "📥 A newer line"}


def test_the_keyboard_on_the_button_stays_on_it_through_a_redraw(board):
    """Group 69's review, C5: every new line redraws the log and replaces its buttons, and
    the keyboard fell to the page, so the person's Enter flagged nothing (the audit
    report's 📝 kept it since Group 58 review 3)."""
    with_the_line(board)
    board.evaluate("(row) => window._renderLogsPayload({ logs: [row] }, true)", LOG_ROW)
    board.focus(BUTTON)
    board.evaluate("([a, b]) => window._renderLogsPayload({ logs: [a, b] }, true)", [NEWER, LOG_ROW])
    assert board.evaluate("() => document.activeElement.matches('#live-logs .fcc-reflag-btn')"
                          " && document.activeElement.getAttribute('data-reflag-id') === '57'")
    board.keyboard.press("Enter")
    board.wait_for_function("() => window.__flags.length === 1")
    assert board.evaluate("window.__flags") == [{"id": 57, "type": "spool", "say": True}]


def test_the_keyboard_goes_back_to_the_same_spools_button(board):
    """Two lines, two spools: it goes back to the button it was on, never the other one."""
    with_the_line(board)
    other = dict(LOG_ROW, msg=LINE.replace("57", "58"))
    board.evaluate("([a, b]) => window._renderLogsPayload({ logs: [a, b] }, true)", [other, LOG_ROW])
    board.focus('#live-logs .fcc-reflag-btn[data-reflag-id="57"]')
    board.evaluate("([n, a, b]) => window._renderLogsPayload({ logs: [n, a, b] }, true)", [NEWER, other, LOG_ROW])
    assert board.evaluate("() => document.activeElement.getAttribute('data-reflag-id')") == "57"


# --- the check of the review's fixes (L1, L3, L7) ---------------------------------------------

LATE = ("FCC didn't answer that scan in time, so it can't tell what the scan did: "
        "check the Activity Log before you scan it again.")


def test_a_scan_waits_for_a_write_and_its_read_back(board):
    """L3: a label confirm's write waits up to 15 s for Spoolman and a read-back of a lost
    answer 3 s more, so the scan's own 15 s gave up first, and its words never came."""
    board.evaluate("""() => {
        const plain = window.fetchT;
        window.__scanMs = [];
        window.fetchT = (url, opts, ms) => {
            if (String(url).indexOf('/api/identify_scan') !== -1) window.__scanMs.push(ms === undefined ? null : ms);
            return plain(url, opts, ms);
        };
    }""")
    scanned(board, {"type": "spool", "id": 57, "display": "#57 Red", "color": "72071C", "remaining_weight": 500})
    waits = board.evaluate("window.__scanMs")
    assert waits and all(isinstance(ms, (int, float)) and ms >= 25000 for ms in waits), waits


def test_a_scan_with_no_answer_in_time_says_it_may_have_done_it(board):
    """L3: "Scan Error" read as a scan that did nothing, and a person scanned it again."""
    board.evaluate("() => { window.fetchT = () => Promise.reject(new DOMException('signal timed out', 'TimeoutError')); }")
    board.evaluate("() => window.processScan('ID:57', 'barcode')")
    board.wait_for_function("() => !state.processing")
    board.wait_for_selector(".toast-msg.toast-error")
    assert [LATE, "toast-error"] in board.evaluate(SAID)
    assert 7000 in board.evaluate("window.__toastMs")


def test_a_scan_that_didnt_go_through_still_says_scan_error(board):
    """A pin: any other failure keeps its words."""
    board.evaluate("() => { window.fetchT = () => Promise.reject(new TypeError('Failed to fetch')); }")
    board.evaluate("() => window.processScan('ID:57', 'barcode')")
    board.wait_for_function("() => !state.processing")
    board.wait_for_selector(".toast-msg.toast-error")
    assert ["Scan Error", "toast-error"] in board.evaluate(SAID)


REGISTERED = "2026-02-11T04:07:37Z"
LINE_REG = LINE.replace('data-reflag-id="57">', f'data-reflag-id="57" data-reflag-registered="{REGISTERED}">')


def test_flag_again_sends_its_records_time(board):
    """L7: it sent only the number, which Spoolman gives to the next record made once the
    highest is deleted."""
    with_the_line(board, line=LINE_REG)
    board.click(BUTTON)
    board.wait_for_function("() => window.__flags.length === 1")
    assert board.evaluate("window.__flags") == [{"id": 57, "type": "spool", "say": True, "registered": REGISTERED}]


def test_a_newer_record_of_that_number_is_said_in_its_own_words(board):
    newer = ("Spool #57 is a newer spool now: the one that line named is no longer in Spoolman, "
             "so nothing was flagged.")
    with_the_line(board, {"success": False, "newer": True, "msg": newer}, line=LINE_REG)
    board.click(BUTTON)
    board.wait_for_selector(".toast-msg.toast-warning")
    assert [newer, "toast-warning"] in board.evaluate(SAID)


def test_a_queue_add_fcc_couldnt_read_back_is_a_warning(board):
    """L1: its words say what to check, and it may have landed: a warning, never an error."""
    board.add_script_tag(content=(MODULES / "inv_queue.js").read_text(encoding="utf-8"))
    board.evaluate("() => { window.updateQueueUI = () => {}; }")    # this test page has no localStorage
    words = ("FCC couldn't tell whether Spool #57 was flagged for a new label (Spoolman didn't answer in time). "
             "Its label is in the print queue: if #57 isn't in the 🏷️ Label Backlog in a moment, take its label "
             "out of the queue and add it again.")
    board.evaluate(FLAG_ROUTE, {"success": False, "unsure": True, "msg": words})
    board.evaluate("() => window.addToQueue({ id: 57, type: 'spool', display: 'Spool #57' })")
    board.wait_for_selector(".toast-msg.toast-warning")
    assert [words, "toast-warning"] in board.evaluate(SAID)
