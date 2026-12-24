"""The review of Group 70d: what the print queue window and a place's window didn't say.

- A queued label that prints a letter as ?, or whose words only just fit, is said on its row, and
  under its picture in a place's window: it was said under the preview of that very label alone.
- A plan (a place opened from its location window) knows a spool's label the print queue holds
  already: it said nothing, so Print now printed three where it said one, and Add said it added
  labels it hadn't.
- The window of a place that is queued already says so, and that changes there immediately affect
  the print queue; its 🛒 Open the queue opens the print queue window (Derek, 2026-12-24: a real
  button, never a link in a line of text).

The real page over FCC's real routes (label_board.py), so every test runs under --offline.
"""
from __future__ import annotations

import pytest

import spoolman_api
from label_board import (PLACE, board, client, clock, file_spool, hello, make, place_closed, place_foot,  # noqa: F401
                         place_n, place_notice, place_open, place_press, place_step, put, queue, queued, read, records,
                         take, toasts, word)
from print_queue_page_harness import WINDOW, choose, close_queue, no_errors, open_queue

LONG = "SHELF-1-UPSTAIRS-CLOSET-LEFT-HAND-SIDE-SECOND-FROM-THE-TOP"


def _colour(board, sid, name):
    """Spool #sid's filament gets this colour name (one no other spool has)."""
    spool = next(s for s in board.records.spools if s["id"] == sid)
    spool["filament"] = dict(spool["filament"], id=1000 + sid, name=name)


def _row_note(page, key):
    """What a queued row says of its labels ('' for nothing)."""
    return page.evaluate("""(k) => { const r = Array.from(document.querySelectorAll('#queue-list-items [data-queue-key]'))
        .find((x) => x.dataset.queueKey === k); const n = r && r.querySelector('[data-pq-note]');
        return n ? n.textContent.replace(/\\u2011/g, '-').replace(/\\u00a0/g, ' ') : ''; }""", key)


def _spool_tile(page, sid):
    """[its count, the words under its picture] of a spool's tile, or None."""
    return page.evaluate("""([s, k]) => { const b = Array.from(document.querySelectorAll(s + ' [data-pl-step="1"]'))
        .find((x) => x.getAttribute('data-pl-key') === k); const f = b && b.closest('figure');
        return f ? [f.querySelector('.fcc-pl-n').textContent, Array.from(f.querySelectorAll('.fcc-pl-tcap, .fcc-pl-also, .fcc-pl-note'))
            .filter((x) => !x.hidden).map((x) => x.textContent)] : null; }""", [PLACE, f"spool:{sid}"])


def _spools_line(page):
    return page.inner_text(f"{PLACE} .fcc-pl-spools > .fcc-pl-ghead .fcc-pl-gown")


def _spools_open(board, *sids, **extra):
    for sid in sids:
        file_spool(board, sid, "SHELF-1-S1", **extra)
    place_open(board.page)
    board.page.wait_for_selector(f"{PLACE} [data-pl-spools]")
    place_press(board.page, "[data-pl-spools]")
    place_press(board.page, '[data-pl-spopen="SHELF-1-S1"]')


# --- a label FCC has something to say about -------------------------------------------------------

def test_a_row_says_its_label_prints_a_question_mark_or_only_just_fits(board):
    page = board.page
    _colour(board, 58, "Aurora ✨ Purple")
    _colour(board, 59, "Extraordinarilylongcolournamewithnospaces")
    for key in ("spool:57", "spool:58", "spool:59"):
        put(key)
    read(page)
    open_queue(page, 3)
    page.wait_for_function("() => document.querySelectorAll('[data-pq-note]').length === 2")
    assert _row_note(page, "spool:58") == "⚠️ Prints “✨” as ?."
    assert _row_note(page, "spool:59") == "⚠️ Its words only just fit."
    assert _row_note(page, "spool:57") == ""
    no_errors(page)


def test_a_printed_row_keeps_its_note_so_no_row_moves_under_the_pointer(board):
    page = board.page
    hello(board)
    _colour(board, 57, "Aurora ✨ Purple")
    for key in ("spool:57", "spool:58", "spool:59"):
        put(key)
    read(page)
    open_queue(page, 3)
    page.wait_for_selector("[data-pq-note]")
    make(board, "spool:57", "spool:58")
    job = take(board)["job"]
    page.evaluate("() => window.readLabelJobs()")
    page.wait_for_function("() => /printing/.test(document.querySelector('#queue-list-items').innerText)")
    # Where each row stands in the list (the job's own line above it grows and shrinks).
    tops = """() => { const list = document.getElementById('queue-list-items'), at = list.getBoundingClientRect().top;
        return Array.from(list.querySelectorAll('[data-queue-key]')).map((r) => [
            r.dataset.queueKey, Math.round(r.getBoundingClientRect().top - at)]); }"""
    before = page.evaluate(tops)
    word(board, job, [0], 1, 2)
    read(page)
    page.wait_for_selector('#queue-list-items [data-queue-key="spool:57"][data-queue-done]')
    assert _row_note(page, "spool:57") == "⚠️ Prints “✨” as ?."
    assert page.evaluate(tops) == before
    no_errors(page)


@pytest.mark.parametrize("which, words", [
    (("SHELF-1-S2",), "⚠️ SHELF-1-S2: prints “✨” as ?."),
    (("SHELF-1-S1", "SHELF-1-S2", "SHELF-1-S3"), "⚠️ 3 of its labels need a look: SHELF-1-S1, SHELF-1-S2 and SHELF-1-S3."),
    (("SHELF-1", "SHELF-1-S1", "SHELF-1-S2", "SHELF-1-S3"), "⚠️ 4 of its labels need a look: SHELF-1, SHELF-1-S1 and 2 more."),
])
def test_a_places_row_names_the_labels_that_need_a_look(board, which, words):
    page = board.page
    for r in board.records.rows:
        if r["LocationID"] in which:
            r["Name"] += " ✨"
    put("location:SHELF-1", mode="set")
    read(page)
    open_queue(page, 1)
    page.wait_for_selector("[data-pq-note]")
    assert _row_note(page, "location:SHELF-1") == words
    no_errors(page)


def test_a_places_window_says_it_under_the_picture(board):
    page = board.page
    next(r for r in board.records.rows if r["LocationID"] == "SHELF-1-S2")["Name"] = "Middle ✨"
    board.records.rows.append({"LocationID": LONG, "Name": LONG, "Type": "Section", "parent_id": "SHELF-1"})
    place_open(page)
    page.wait_for_function("(s) => document.querySelectorAll(s + ' [data-pl-note]:not([hidden])').length === 2", arg=PLACE)
    notes = page.evaluate("""(s) => Object.fromEntries(Array.from(document.querySelectorAll(s + ' figure')).map((f) => [
        f.querySelector('[data-pl-key]').getAttribute('data-pl-key'), f.querySelector('[data-pl-note]').textContent]))""", PLACE)
    assert notes["location:SHELF-1-S2"] == "⚠️ prints “✨” as ?"
    assert notes[f"location:{LONG}"] in ("⚠️ its words only just fit", "⚠️ its words don't fit")
    assert notes["location:SHELF-1-S1"] == ""
    no_errors(page)


@pytest.mark.parametrize("cramped, short", [
    ("its words don't fit their space on this label, even at the smallest size", "its words don't fit"),
    ("its words are drawn under the smallest size (3.4 pt)", "its words only just fit"),
    ("a word was broken to fit its line", "its words only just fit"),
    ("its words don't fit the new look, so it is drawn in today's look", "its words only just fit"),
])
def test_what_fcc_says_of_a_label_in_a_few_words(board, cramped, short):
    say = "(l) => window.fccLabelNote(l)"
    assert board.page.evaluate(say, {"cramped": cramped, "missing": []}) == short
    assert board.page.evaluate(say, {"cramped": cramped, "missing": ["✨", "星"]}) == f"prints “✨” “星” as ?, and {short}"
    assert board.page.evaluate(say, {"cramped": "", "missing": list("abcd")}) == "prints 4 letters as ?"
    assert board.page.evaluate(say, {"cramped": "", "missing": []}) == ""


# --- a place's pictures come in one request, with what FCC says of each ------------------------------

def test_a_places_pictures_come_a_few_at_a_time_and_need_no_spoolman(board, monkeypatch):
    page = board.page
    board.records.rows.extend({"LocationID": f"SHELF-1-X{n}", "Name": f"Extra {n}", "Type": "Section", "parent_id": "SHELF-1"}
                              for n in range(1, 31))
    file_spool(board, 101, "SHELF-1-S1")
    monkeypatch.setattr(spoolman_api, "read_spool_list", lambda allow_archived=False: (None, "Read timed out"))
    place_open(page)
    page.wait_for_function("(s) => { const p = Array.from(document.querySelectorAll(s + ' [data-pl-pic]')); "
                           "return p.length === 34 && p.every((x) => x.querySelector('img')); }", arg=PLACE)
    asked = [r["u"].count("key=") for r in page.evaluate("window.__req") if r["u"].startswith("/api/labels/preview?")]
    assert asked == [24, 10]
    assert not [r for r in page.evaluate("window.__req") if "preview.png" in r["u"]]
    no_errors(page)


def test_fcc_draws_one_label_of_a_place_by_its_key(client):
    got = client.get("/api/labels/preview?scale=1&key=part:SHELF-1%7Clocation:SHELF-1-S1").get_json()
    assert [(l["key"], l["qr_text"]) for l in got["labels"]] == [("part:SHELF-1|location:SHELF-1-S1", "LOC:SHELF-1-S1")]
    for bad in ("part:SHELF-1", "part:SHELF-1%7Cshelf:1", "part:%7Clocation:SHELF-1"):
        r = client.get(f"/api/labels/preview?scale=1&key={bad}")
        assert (r.status_code, r.get_json()["error"]) == (400, "bad_key"), bad


# --- a plan knows what the print queue holds -------------------------------------------------------------

def test_a_plan_says_a_spools_label_is_in_the_print_queue_already(board):
    page = board.page
    put("spool:101", 3)
    read(page)
    file_spool(board, 102, "SHELF-1-S1", needs_label_print=True)
    file_spool(board, 103, "SHELF-1-S1")
    _spools_open(board, 101, needs_label_print=True)
    assert _spools_line(page) == "· none print · 1 needs a new label · 1 in the print queue already"
    assert _spool_tile(page, 101) == ["×0", ["in the print queue already, ×3"]]
    assert _spool_tile(page, 102) == ["×0", ["🏷️ needs a new label"]]
    assert _spool_tile(page, 103) == ["×0", []]
    # Print the 1 that needs a new label leaves #101 alone.
    assert "Print the 1 that needs a new label" in page.inner_text(f"{PLACE} [data-pl-flagged]")
    place_press(page, "[data-pl-flagged]")
    assert [_spool_tile(page, n)[0] for n in (101, 102, 103)] == ["×0", "×1", "×0"]
    # Picked, #101 starts at what the queue holds; one fewer than that leaves it as it is there.
    place_step(page, "spool:101")
    assert _spool_tile(page, 101)[0] == "×3"
    assert place_foot(page) == ("Prints 8 labels: its own label, 3 Sections and 4 spool labels. "
                                "3 of them are in the print queue already")
    place_step(page, "spool:101")
    assert _spool_tile(page, 101)[0] == "×4"
    place_step(page, "spool:101", -1)
    place_step(page, "spool:101", -1)
    assert _spool_tile(page, 101)[0] == "×0"
    no_errors(page)


def test_add_counts_only_what_is_new_and_raises_a_queued_labels_copies(board):
    page = board.page
    put("spool:101", 3)
    put("spool:102")
    read(page)
    file_spool(board, 102, "SHELF-1-S1")
    _spools_open(board, 101)
    place_press(page, '[data-pl-spadd="SHELF-1-S1"]')
    assert [_spool_tile(page, n)[0] for n in (101, 102)] == ["×3", "×1"]
    assert page.inner_text(f"{PLACE} [data-pl-add] .fcc-pl-wide") == "4 labels"
    place_step(page, "spool:101")
    assert page.inner_text(f"{PLACE} [data-pl-add] .fcc-pl-wide") == "5 labels"
    place_press(page, "[data-pl-add]")
    place_closed(page)
    page.wait_for_function("() => window.__toasts.length > 0")
    assert queued() == {"spool:101": 4, "spool:102": 1, "location:SHELF-1": 1}
    assert toasts(page)[-1] == ("Added SHELF-1's 5 labels to the print queue. #102's was in it already.", "success")
    no_errors(page)


def test_print_now_prints_as_many_as_its_button_says(board):
    page = board.page
    hello(board)
    put("spool:101", 3)
    read(page)
    _spools_open(board, 101)
    place_step(page, "spool:101")
    assert page.inner_text(f"{PLACE} [data-pl-now] .fcc-pl-wide").strip() == "7 labels"
    place_press(page, "[data-pl-now]")
    place_closed(page)
    page.wait_for_function("() => window.__toasts.length > 0")
    job = take(board)["job"]
    assert sum(l.get("copies", 1) for l in job["labels"]) == 7
    no_errors(page)


def test_with_only_queued_labels_picked_there_is_nothing_new_to_add(board):
    page = board.page
    put("spool:101")
    read(page)
    _spools_open(board, 101)
    place_step(page, "location:SHELF-1", -1)
    for n in (1, 2, 3):
        place_step(page, f"location:SHELF-1-S{n}", -1)
    place_step(page, "spool:101")
    assert place_foot(page) == "Prints 1 label: 1 spool label. It is in the print queue already"
    add = page.locator(f"{PLACE} [data-pl-add]")
    assert add.get_attribute("aria-disabled") == "true"
    assert page.locator(f"{PLACE} [data-pl-now]").get_attribute("aria-disabled") is None
    no_errors(page)


def test_a_plan_follows_the_queue_while_it_is_up(board):
    page = board.page
    _spools_open(board, 101)
    assert _spool_tile(page, 101) == ["×0", []]
    put("spool:101", 2)
    read(page)
    page.wait_for_function("(s) => !!document.querySelector(s + ' [data-pl-in]')", arg=PLACE)
    assert _spool_tile(page, 101) == ["×0", ["in the print queue already, ×2"]]
    no_errors(page)


# --- a queued place's window says it is live -------------------------------------------------------------

LIVE = f"{PLACE} [data-pl-live]"
TO_QUEUE = f"{PLACE} [data-pl-foot] button[data-pl-queue]"
SAYS = "Already in the print queue: changes here immediately affect it."


def _live(board):
    """SHELF-1, queued, in its window over the location window."""
    put("location:SHELF-1", mode="set")
    read(board.page)
    place_open(board.page)


def test_a_queued_places_window_says_changes_immediately_affect_the_print_queue(board):
    page = board.page
    _live(board)
    assert page.locator(LIVE).inner_text() == SAYS
    assert page.locator(f"{LIVE} button, {LIVE} a").count() == 0
    assert page.locator(f"{PLACE} [data-pl-foot] button").all_inner_texts() == ["🛒 Open the queue", "Done"]
    place_press(page, ".btn-close")
    place_closed(page)
    page.wait_for_timeout(720)
    place_open(page, "SHELF-1-S1")          # not queued: a plan, which says nothing of the sort
    assert page.locator(LIVE).count() == 0 and page.locator(f"{PLACE} [data-pl-add]").count() == 1
    assert page.locator(TO_QUEUE).count() == 0
    no_errors(page)


def test_open_the_queue_opens_the_print_queue_over_the_location_window(board):
    """The title bar's button is under this window. The keyboard comes back to Print labels…."""
    page = board.page
    _live(board)
    page.click(TO_QUEUE)
    page.wait_for_selector(WINDOW + ".show[data-shown]")
    assert page.locator(PLACE).count() == 0 and page.locator("#manageModal.show").count() == 1
    assert queued() == {"location:SHELF-1": 1}
    close_queue(page)
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'manage-print-labels'")
    no_errors(page)


def test_a_double_enter_on_open_the_queue_prints_nothing(board):
    """The print queue window opens with the keyboard on 🖨️ Print: the second Enter isn't for it."""
    page = board.page
    _live(board)
    page.focus(TO_QUEUE)
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.wait_for_selector(WINDOW + ".show[data-shown]")
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'btn-queue-print'")
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    assert board.client.get("/api/label_jobs").get_json()["jobs"] == []
    assert page.locator(PLACE).count() == 0, "the location window's button opened it again"
    no_errors(page)


def test_opened_from_the_print_queue_window_done_goes_back_to_it(board):
    page = board.page
    put("location:SHELF-1", mode="set")
    read(page)
    open_queue(page, 1)
    page.click(choose("location:SHELF-1"))
    page.wait_for_selector(LIVE)
    assert page.locator(LIVE).inner_text() == SAYS and page.locator(TO_QUEUE).count() == 0
    place_press(page, "[data-pl-done]")
    place_closed(page)
    assert page.locator(WINDOW + ".show").count() == 1
    no_errors(page)


def test_a_place_taken_off_the_queue_says_only_that(board):
    """Its window changes nothing then, so the first line goes."""
    page = board.page
    _live(board)
    assert page.locator(LIVE).count() == 1
    assert board.client.post("/api/state/queue/remove", json={"keys": ["location:SHELF-1"]}).status_code == 200
    read(page)
    page.wait_for_function("(s) => !document.querySelector(s)", arg=LIVE)
    assert place_notice(page) == "SHELF-1 isn't in the print queue any more, so this window changes nothing."
    no_errors(page)
