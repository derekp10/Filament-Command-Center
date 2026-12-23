"""The review of the 70 series (2026-12-22): the page's fixes, each red on the code before
them (the server's are in test_review_70_series.py; the two keyboard fixes in 🛒 Queue, a −
at ×0 that keeps the keyboard and a key's double press on ✏️ Change counts, are in
test_location_label_sets_page_70c.py's own tests of those buttons).

Hermetic: 70c's page harness, the real modules and FCC's own routes in this process."""
from __future__ import annotations

import label_jobs
import label_sets
import print_queue_store

from test_location_label_sets_70c import client, places, queue  # noqa: F401  (fixtures)
from test_location_label_sets_page_70c import (  # noqa: F401  (fixtures and helpers)
    CONFIRM, KINDS, LIST, SERVER_FETCH, SET, _drawn_toasts, _no_errors, _open_queue, _press, _reqs, board)

# The harness's fetch, which also hands the page FCC's label printers (the print window's).
FETCH_PRINTERS = SERVER_FETCH.replace("|log_event)", "|log_event|label_printers)")
BOX = LIST + ' [data-queue-key="location:BOX-1"]'
PRINT = "#fcc-label-print"


def test_a_sets_own_label_another_entry_counts_says_so_on_its_row(board):
    page = board.page
    _open_queue(page)
    _press(page, "SHELF-1", "set")                  # counts BOX-1's own label ×1
    _press(page, "BOX-1", "label")                  # BOX-1's own entry: its own label ×1
    page.wait_for_selector(BOX + " > .fcc-q-also")
    assert page.locator(BOX + " > .fcc-q-also").inner_text() == "its own label: also ×1 in SHELF-1's entry"
    _no_errors(page)


def test_a_refusal_without_sets_leaves_every_sets_view_as_it_was(board):
    page = board.page
    _open_queue(page)
    _press(page, "SHELF-1", "set")
    page.wait_for_selector(SET + " [data-set-toggle]")
    before = page.evaluate("() => JSON.stringify(window.labelSets)")
    data = page.evaluate("() => window.queueSend('/api/state/queue/copies', { key: 'spool:999', add: 1 }, 'x')")
    assert data["error"] == "not_queued" and "sets" not in data, data
    assert page.evaluate("() => JSON.stringify(window.labelSets)") == before
    assert page.locator(SET + " [data-set-toggle]").count() == 1
    _no_errors(page)


def test_a_set_whose_place_left_the_locations_file_is_dimmed_and_its_x_says_so(board):
    page = board.page
    _open_queue(page)
    _press(page, "BOX-1", "label")
    page.wait_for_selector(BOX + " [data-set-toggle]")
    board.rows[:] = [r for r in board.rows if r["LocationID"] != "BOX-1"]
    page.evaluate("() => window.readLabelSets()")
    page.wait_for_function("() => window.labelSets['BOX-1'] && window.labelSets['BOX-1'].gone === true")
    page.wait_for_function("(s) => document.querySelector(s).classList.contains('fcc-queue-off')", arg=BOX)
    page.locator(BOX + " [data-queue-remove]").click()
    page.wait_for_selector(CONFIRM + " [data-dc='yes']")
    text = page.locator(CONFIRM).inner_text()
    assert "BOX-1 isn't in your locations file any more, so its label set prints nothing." in text, text
    assert "adds it again" not in text
    _no_errors(page)


def test_x_on_a_label_a_print_job_holds_says_what_still_prints(board):
    page = board.page
    print_queue_store.add([{"id": 57, "type": "spool", "display": "#57 Prusament PLA"}])
    _open_queue(page)
    page.evaluate("() => loadQueue()")
    spool = LIST + ' [data-queue-key="spool:57"]'
    page.wait_for_selector(spool)
    page.evaluate("""() => { window.labelJobFor = (k) => (k === 'spool:57'
        ? { state: 'taken', way: 'driver', follows: false, finishing: 0, mark: null } : null); }""")
    page.locator(spool + " [data-queue-remove]").click()
    page.wait_for_selector(CONFIRM + " [data-dc='yes']")
    text = page.locator(CONFIRM).inner_text()
    assert ("A print job is printing it through Windows, which has its labels already, so they print anyway: "
            "Cancel that job, at the top of the print queue, to stop it.") in text, text
    assert "won't print" not in text
    page.keyboard.press("Escape")
    page.wait_for_selector(CONFIRM, state="detached")
    page.wait_for_timeout(750)                      # past the last press's shield
    page.evaluate("""() => { window.labelJobFor = (k) => (k === 'spool:57'
        ? { state: 'taken', way: 'commands', follows: true, finishing: 2, mark: null } : null); }""")
    page.locator(spool + " [data-queue-remove]").click()
    page.wait_for_selector(CONFIRM + " [data-dc='yes']")
    text = page.locator(CONFIRM).inner_text()
    assert "A print job is printing it now: the 2 labels its printer has already still print, and the rest won't." \
        in text, text
    _no_errors(page)


def test_print_location_label_on_a_set_whose_own_label_is_at_0_says_it_added_its_own_label(board):
    page = board.page
    _press(page, "SHELF-1", "set")                  # its own label at ×0: a Wall Shelf is left out
    _drawn_toasts(page, 1)
    page.wait_for_timeout(750)                      # past the double-press wait
    _press(page, "SHELF-1", "label")
    assert _drawn_toasts(page, 2)[1] == "Added SHELF-1's own label to its label set in the print queue: it prints 1 now."
    _no_errors(page)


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


def test_print_sends_what_its_window_showed_and_draws_again_when_the_queue_moved(board, client):  # noqa: F811
    page = board.page
    page.evaluate(FETCH_PRINTERS)
    assert client.post("/api/label_printers", json={"name": "Computer room"}).status_code == 200
    _open_queue(page)
    _press(page, "BOX-1", "label")                  # its own label ×1, its slots ×0
    page.wait_for_selector(BOX + " [data-set-toggle]")
    page.evaluate("() => window.openLabelPrint({})")
    page.wait_for_selector(PRINT + " [data-lp-go]:not([disabled])")
    assert page.locator(PRINT + " .fcc-lp-label").count() == 1
    # Another window raises slot 1 while this one is up.
    r = client.post("/api/state/queue/copies", json={"key": "location:BOX-1", "member": "slot:BOX-1:1", "add": 1})
    assert r.status_code == 200, r.get_json()
    page.locator(PRINT + " [data-lp-go]").click()
    page.wait_for_function(f"""() => {{ const n = document.querySelector('{PRINT} [data-lp-notice]');
        return !!n && !n.hidden && n.textContent.includes('changed while this window was up'); }}""")
    assert _reqs(page, "POST", "/api/label_jobs")[0]["shown"] == {"location:BOX-1": {"location:BOX-1": 1}}
    assert label_jobs.printing_info("location:BOX-1")["printing"] == 0
    assert page.locator(PRINT + " .fcc-lp-label").count() == 2
    _no_errors(page)


def test_the_print_window_says_a_set_it_draws_as_nothing(board):
    page = board.page
    _open_queue(page)
    _press(page, "BOX-1", "label")
    page.wait_for_selector(BOX + " [data-set-toggle]")
    r = page.evaluate("() => window.queueSend('/api/state/queue/copies', "
                      "{ key: 'location:BOX-1', member: 'location:BOX-1', add: -1 }, 'x')")
    assert r["count"] == 0, r
    page.evaluate("() => window.openLabelPrint({})")
    page.wait_for_selector(PRINT + " [data-lp-silent]")
    assert page.locator(PRINT + " [data-lp-silent]").inner_text() == (
        "⚠️ BOX-1's label set prints nothing (every label of it is at ×0), so it stays in the print queue.")
    _no_errors(page)
