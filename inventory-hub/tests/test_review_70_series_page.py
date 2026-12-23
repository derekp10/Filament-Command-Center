"""The review of the 70 series (2026-12-22): the page's fixes, each red on the code before
them, held on the one print queue window since Group 70d.1 (the server's are in
test_review_70_series.py; the keyboard fixes, a − at ×0 that keeps it and a double press on the
row's ✏️ button, are in test_location_label_sets_page_70c.py's tests of those buttons).

Hermetic: 70c's page (print_queue_page_harness.py), the real modules and FCC's own routes in
this process."""
from __future__ import annotations

import label_jobs
import label_sets
import print_queue_store
from print_queue_page_harness import GO, NOTICE, PRINTER, REMOVE_CONFIRM, PREVIEW, drawn, open_queue, row, tick

from test_location_label_sets_70c import client, places, queue  # noqa: F401  (fixtures)
from test_location_label_sets_page_70c import (  # noqa: F401  (fixtures and helpers)
    BOX, KINDS, PLACE_WINDOW, SHELF, _choose, _line, _line_is, _no_errors, _queue_place, _read_queue, _reqs, _view, board)


def test_a_places_own_label_another_queued_place_counts_says_so(board):
    """On the row of the place it was the row's own note; it is under that label in the place's
    window now."""
    page = board.page
    _queue_place(board, "SHELF-1")                  # counts BOX-1's own label ×1
    _queue_place(board, "BOX-1", "label")           # BOX-1's own entry: its own label ×1
    open_queue(page, 2)
    _line(page, "BOX-1")
    _choose(page, "BOX-1")
    notes = page.evaluate("""() => Array.from(document.querySelectorAll('#fcc-place-labels figure')).map((f) => {
        const a = f.querySelector('.fcc-pl-also');
        return [f.querySelector('[data-pl-step="1"]').dataset.plKey, a ? a.textContent : '']; })""")
    assert notes == [["location:BOX-1", "also ×1 with SHELF-1's labels"]]
    assert page.locator(PLACE_WINDOW + " .fcc-pl-also").get_attribute("title") == (
        "SHELF-1 is in the print queue too, and prints this label as well.")
    _no_errors(page)


def test_a_refusal_without_sets_leaves_every_places_view_as_it_was(board):
    page = board.page
    _queue_place(board, "SHELF-1")
    open_queue(page, 1)
    line = _line(page, "SHELF-1")
    before = page.evaluate("() => JSON.stringify(window.labelSets)")
    data = page.evaluate("() => window.queueSend('/api/state/queue/copies', { key: 'spool:999', add: 1 }, 'x')")
    assert data["error"] == "not_queued" and "sets" not in data, data
    assert page.evaluate("() => JSON.stringify(window.labelSets)") == before
    assert page.locator(SHELF + " .fcc-pq-sum").inner_text() == line == _view("SHELF-1")["summary"]
    _no_errors(page)


def test_a_place_that_left_the_locations_file_is_dimmed_and_its_line_and_its_x_say_so(board):
    page = board.page
    _queue_place(board, "BOX-1", "label")
    open_queue(page, 1)
    _line(page, "BOX-1")
    assert page.locator(BOX).get_attribute("data-pq-nothing") is None
    board.rows[:] = [r for r in board.rows if r["LocationID"] != "BOX-1"]
    page.evaluate("() => window.readLabelSets()")
    page.wait_for_function("() => window.labelSets['BOX-1'] && window.labelSets['BOX-1'].gone === true")
    page.wait_for_function("(s) => document.querySelector(s).getAttribute('data-pq-nothing') === '1'", arg=BOX)
    words = "BOX-1 isn't in your locations file any more, so it prints nothing."
    assert page.locator(BOX + " .fcc-pq-warn").inner_text() == words
    page.locator(BOX + " [data-queue-remove]").click()
    page.wait_for_selector(REMOVE_CONFIRM + " [data-dc='yes']")
    text = page.locator(REMOVE_CONFIRM).inner_text()
    assert words in text, text
    assert "adds it again" not in text
    _no_errors(page)


def test_x_on_a_label_a_print_job_holds_says_what_still_prints(board):
    page = board.page
    print_queue_store.add([{"id": 57, "type": "spool", "display": "#57 Prusament PLA"}])
    _read_queue(page, "spool:57")
    open_queue(page, 1)
    spool = row("spool:57")
    page.evaluate("""() => { window.labelJobFor = (k) => (k === 'spool:57'
        ? { state: 'taken', way: 'driver', follows: false, finishing: 0, mark: null } : null); }""")
    page.locator(spool + " [data-queue-remove]").click()
    page.wait_for_selector(REMOVE_CONFIRM + " [data-dc='yes']")
    text = page.locator(REMOVE_CONFIRM).inner_text()
    assert ("A print job is printing it through Windows, which has its labels already, so they print anyway: "
            "Cancel that job, at the top of the print queue, to stop it.") in text, text
    assert "won't print" not in text
    page.keyboard.press("Escape")
    page.wait_for_selector(REMOVE_CONFIRM, state="detached")
    page.wait_for_timeout(750)                      # past the last press's shield
    page.evaluate("""() => { window.labelJobFor = (k) => (k === 'spool:57'
        ? { state: 'taken', way: 'commands', follows: true, finishing: 2, mark: null } : null); }""")
    page.locator(spool + " [data-queue-remove]").click()
    page.wait_for_selector(REMOVE_CONFIRM + " [data-dc='yes']")
    text = page.locator(REMOVE_CONFIRM).inner_text()
    assert "A print job is printing it now: the 2 labels its printer has already still print, and the rest won't." \
        in text, text
    _no_errors(page)


# Retired, test_print_location_label_on_a_set_whose_own_label_is_at_0_says_it_added_its_own_label:
# that button's press on a queued set is gone (70d.3). A place queued already opens live, where its
# own label is added with its + like any other's:
# test_place_labels_page_70d.py::test_a_queued_place_opens_live_each_change_goes_to_fcc_at_once_and_done_closes_it.


def test_a_kind_saved_while_the_locations_file_cant_be_read_shows_the_choice_it_saved(board, monkeypatch):
    page = board.page
    page.evaluate("() => window.renderLabelSetKinds()")
    page.wait_for_selector(KINDS + " [data-ls-kind]")

    def unread():
        raise label_sets.Unread(label_sets.UNREAD_WORDS)

    monkeypatch.setattr(label_sets, "read", unread)
    sel = KINDS + ' [data-ls-kind="Section"] [data-ls-select]'
    said = KINDS + ' [data-ls-kind="Section"] [data-ls-said]'
    page.locator(sel).focus()
    page.locator(sel).select_option("leave")
    page.wait_for_function(f"() => !document.querySelector('{said}').hidden")
    assert board.written[-1] == {label_sets.LEAVE_SETTING: ["Section", "Wall Shelf"]}
    assert page.locator(sel).input_value() == "leave"
    assert page.locator(said).get_attribute("data-tone") == "warn"
    assert label_sets.UNREAD_WORDS in page.locator(said).inner_text()
    _no_errors(page)


# The page's 2 s read of FCC's queue answers nothing, so a change made elsewhere is learned only
# from what Print answers, never by a poll that came just before the press.
NO_POLL = """() => { const before = window.fetch; window.fetch = function (url, opts) {
    return String(url) === '/api/state/queue' ? Promise.reject(new TypeError('no poll here')) : before.apply(this, arguments); }; }"""


def test_print_sends_what_its_window_showed_and_draws_again_when_the_queue_moved(board, client):  # noqa: F811
    page = board.page
    assert client.post("/api/label_printers", json={"name": "Computer room"}).status_code == 200
    _queue_place(board, "BOX-1", "label")           # its own label ×1, its slots ×0
    page.evaluate(NO_POLL)
    open_queue(page, 1)
    _line(page, "BOX-1")
    page.wait_for_selector(GO + ":not([aria-disabled])")
    assert page.locator(PRINTER + " option:checked").inner_text() == "Computer room"
    assert page.locator(GO).inner_text() == "🖨️ Print 1 label"
    assert page.locator(PREVIEW + " .fcc-pq-step-n").count() == 0        # one label drawn
    # Another window raises slot 1 while this one is up.
    r = client.post("/api/state/queue/copies", json={"key": "location:BOX-1", "member": "slot:BOX-1:1", "add": 1})
    assert r.status_code == 200, r.get_json()
    page.locator(GO).click()
    page.wait_for_function("""(s) => { const n = document.querySelector(s);
        return !!n && !n.hidden && n.textContent.includes('changed while this window was up'); }""", arg=NOTICE)
    drawn(page)
    posted = _reqs(page, "POST", "/api/label_jobs")
    assert len(posted) == 1 and posted[0]["shown"] == {"location:BOX-1": {"location:BOX-1": 1}}, posted
    assert label_jobs.printing_info("location:BOX-1")["printing"] == 0
    # The window stays, saying why, its labels and Print as the queue has them now.
    assert page.locator(GO).inner_text() == "🖨️ Print 2 labels"
    assert page.locator(PREVIEW + " .fcc-pq-step-n").inner_text() == "1 of 2"
    _line_is(page, "BOX-1", _view("BOX-1")["summary"])
    # Pressed again, it prints what it shows now (a press under 700 ms after the refused one is
    # the second of a double click, whose labels nobody has read yet).
    page.wait_for_timeout(750)
    page.wait_for_selector(GO + ":not([aria-disabled])")
    page.locator(GO).click()
    page.wait_for_function("(s) => document.querySelector(s).getAttribute('data-pq-held') === '1'", arg=BOX)
    assert _reqs(page, "POST", "/api/label_jobs")[1]["shown"] == {
        "location:BOX-1": {"location:BOX-1": 1, "slot:BOX-1:1": 1}}
    _no_errors(page)


def test_the_window_says_a_place_it_draws_as_nothing_and_print_stays_off(board, client):  # noqa: F811
    page = board.page
    assert client.post("/api/label_printers", json={"name": "Computer room"}).status_code == 200
    _queue_place(board, "BOX-1", "label")
    r = page.evaluate("() => window.queueSend('/api/state/queue/copies', "
                      "{ key: 'location:BOX-1', member: 'location:BOX-1', add: -1 }, 'x')")
    assert r["count"] == 0, r
    open_queue(page, 1)
    page.wait_for_selector(PREVIEW + " [data-pq-silent]")
    assert page.locator(PREVIEW + " [data-pq-silent]").inner_text() == (
        "⚠️ BOX-1 prints nothing now (every label of it is at ×0), so it stays in the print queue.")
    page.wait_for_function("(s) => document.querySelector(s + ' option:checked').textContent === 'Computer room'", arg=PRINTER)
    assert page.locator(tick("location:BOX-1")).is_checked()
    assert page.locator(GO).get_attribute("aria-disabled") == "true"
    assert page.locator(GO).inner_text() == "🖨️ Print"
    _no_errors(page)
