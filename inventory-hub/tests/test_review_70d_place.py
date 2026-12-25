"""The review of Group 70d (2026-12-24): a place's window, and its Print now.

Each test is one confirmed finding, driven in the real page over FCC's real routes with a pretend
label helper (label_board; hermetic, so it runs under --offline).

- A queued place's window shows FCC's counts as it opens, follows them while it is up, and sends a −
  or a + as one fewer or one more of what FCC holds. What a print job does with the change is said,
  and so is a change FCC refused after the window closed.
- A room lists each spool once, under its own location.
- 🖨️ Print N labels now is followed to the end of every label it printed, in however many print
  jobs, and says at once when the printer's helper isn't running.
- Pictures of spool labels come in one request, and one that failed is said and asked for again.
"""
from __future__ import annotations

import pytest

import label_jobs
import label_sets
import print_queue_store
import spoolman_api
from label_board import (PLACE, board, client, clock, file_spool, hello, make, place_closed, place_foot,  # noqa: F401
                         place_n, place_notice, place_open, place_press, place_step, posted, put, queue, queued,
                         read, records, report, take, toasts, word)
from print_queue_page_harness import no_errors

S1, S2, S3 = "location:SHELF-1-S1", "location:SHELF-1-S2", "location:SHELF-1-S3"
P = "the Computer room printer"


def _counts(lid="SHELF-1"):
    """{label: count} of a queued place, as FCC works it out now."""
    tree, sett = label_sets.read()
    entry = print_queue_store.location(f"location:{lid}")
    return label_sets.counts(entry, tree, label_sets.members(tree, lid), sett)


def _elsewhere(board, counts, lid="SHELF-1"):
    """Another browser sets counts of a queued place."""
    r = board.client.post("/api/state/queue/counts", json={"key": f"location:{lid}", "counts": counts})
    assert r.status_code == 200, r.get_json()


def _said(page, text, ms=6000):
    """Wait until a toast holds `text`."""
    page.wait_for_function("(t) => window.__toasts.some((x) => String(x.msg).includes(t))", arg=text, timeout=ms)


def _notice_has(page, text, ms=6000):
    page.wait_for_function("([s, t]) => { const n = document.querySelector(s + ' [data-pl-notice]');"
                           " return !!n && !n.hidden && n.textContent.includes(t); }", arg=[PLACE, text], timeout=ms)


def _spools(board, place, ids, **extra):
    for i in ids:
        file_spool(board, i, place, **extra)


def _spool_tiles(page):
    """[[its number, drawn, the words in its picture's place]] of the spool labels shown."""
    return page.evaluate("""(s) => Array.from(document.querySelectorAll(s + ' .fcc-pl-spools .fcc-pl-pic')).map((p) => {
        const i = p.querySelector('img');
        return [p.dataset.plAlt, !!(i && i.complete && i.naturalWidth > 1), i ? '' : p.textContent.trim()]; })""", PLACE)


# --- P1: FCC's counts ------------------------------------------------------------------------------

def test_a_queued_places_window_opens_on_fccs_counts_and_steps_them(board):
    """The page read SHELF-1's labels long ago; a phone raised one to ×3 since. The window showed
    ×1, and its + sent ×2, so FCC's three became two."""
    page = board.page
    put("location:SHELF-1", mode="set")
    read(page)
    _elsewhere(board, {S2: 3})
    place_open(page)
    assert place_n(page, S2) == "×3" and place_foot(page).startswith("Prints 6 labels")
    place_step(page, S2)
    page.wait_for_function("() => window.labelSets['SHELF-1'].prints === 7")
    assert _counts()[S2] == 4 and place_n(page, S2) == "×4"
    assert posted(page, "/api/state/queue/copies") == [{"key": "location:SHELF-1", "member": S2, "add": 1}]
    no_errors(page)


def test_a_queued_places_window_follows_changes_made_elsewhere(board):
    page = board.page
    put("location:SHELF-1", mode="set")
    read(page)
    place_open(page)
    assert place_n(page, S2) == "×1"
    _elsewhere(board, {S2: 3, S3: 0})
    page.evaluate("() => loadQueue()")                     # the page's own poll, 2 s apart
    page.wait_for_function("([s, k]) => { const b = document.querySelector(`${s} [data-pl-step=\"1\"][data-pl-key=\"${k}\"]`);"
                           " return !!b && b.closest('figure').querySelector('.fcc-pl-n').textContent === '×3'; }", arg=[PLACE, S2])
    assert place_foot(page).startswith("Prints 5 labels")
    # A press made on the count shown a moment ago is one more of what FCC holds by then.
    _elsewhere(board, {S1: 5})
    place_step(page, S1)
    page.wait_for_function("() => window.labelSets['SHELF-1'].prints === 10")
    assert _counts()[S1] == 6
    no_errors(page)


def test_a_queued_place_edited_since_shows_the_labels_it_has_now(board):
    """A dryer box queued with 2 slots gets 4: its window drew 2 slots and "Prints 3 labels" while
    FCC prints 5. One more while the window is up shows too, what was unfolded staying so."""
    page = board.page
    box = {"LocationID": "BOX-1", "Name": "Box", "Type": "Dryer Box", "Max Spools": "2", "parent_id": "SHELF-1-S1"}
    board.records.rows.append(box)
    put("location:BOX-1", mode="set")
    read(page)
    box["Max Spools"] = "4"
    place_open(page, "BOX-1")
    assert place_n(page, "slot:BOX-1:4") == "×1" and place_foot(page).startswith("Prints 5 labels")
    place_press(page, "[data-pl-every]")
    place_step(page, "slot:BOX-1:2", -1)
    page.wait_for_function("() => window.labelSets['BOX-1'].prints === 4")
    box["Max Spools"] = "5"
    page.evaluate("() => loadQueue()")
    page.wait_for_function("(s) => !!document.querySelector(`${s} [data-pl-key=\"slot:BOX-1:5\"]`)", arg=PLACE)
    assert place_n(page, "slot:BOX-1:2") == "×0" and place_n(page, "slot:BOX-1:5") == "×1"
    assert page.inner_text(f"{PLACE} [data-pl-every]") == "Show only what prints"
    no_errors(page)


def test_a_window_opened_during_a_read_waits_for_it(board):
    """🛒 Queue opened just before, its read of the places a second slow: the window said FCC
    couldn't read them, and stayed so though the answer came."""
    page = board.page
    put("location:SHELF-1", mode="set")
    page.evaluate("() => loadQueue()")
    page.wait_for_function("() => window.labelQueue.length === 1")
    page.evaluate("""() => { const real = window.fetch; window.fetch = (u, o) => (/queue\\/sets/.test(String(u))
        ? real(u, o).then((r) => new Promise((ok) => setTimeout(() => ok(r), 700))) : real(u, o)); }""")
    page.evaluate("() => { window.readLabelSets(); }")
    page.evaluate("() => { window.openPlaceLabels({ id: 'SHELF-1' }); }")
    page.wait_for_selector(f"{PLACE} [data-pl-done]")
    assert place_foot(page).startswith("Prints 4 labels") and place_notice(page) == ""
    no_errors(page)


def test_counts_fcc_couldnt_give_are_the_pages_own_and_said_until_it_can(board):
    page = board.page
    put("location:SHELF-1", mode="set")
    read(page)
    page.evaluate("""() => { const real = window.fetch; window.__down = true; window.fetch = (u, o) => (
        window.__down && /queue\\/sets/.test(String(u)) ? Promise.reject(new TypeError('down')) : real(u, o)); }""")
    place_open(page)
    assert place_notice(page) == "FCC didn't answer just now, so SHELF-1's counts may be a little old."
    assert place_n(page, S2) == "×1"
    _elsewhere(board, {S2: 2})
    page.evaluate("() => { window.__down = false; }")
    page.wait_for_function("(s) => document.querySelector(s + ' [data-pl-notice]').hidden", arg=PLACE)     # by itself
    assert place_n(page, S2) == "×2"
    no_errors(page)


# --- P9: the window's words -------------------------------------------------------------------------

def test_a_changes_lost_words_go_once_a_later_one_lands(board):
    page = board.page
    put("location:SHELF-1", mode="set")
    read(page)
    place_open(page)
    page.evaluate("""() => { const real = window.fetch; let once = true; window.fetch = (u, o) => (
        once && /queue\\/copies/.test(String(u)) ? (once = false, Promise.reject(new TypeError('down'))) : real(u, o)); }""")
    place_step(page, S2)
    _notice_has(page, "FCC didn't answer, so SHELF-1's labels may not have changed.")
    place_step(page, S2)
    page.wait_for_function("(s) => document.querySelector(s + ' [data-pl-notice]').hidden", arg=PLACE)
    assert _counts()[S2] == 2 and place_n(page, S2) == "×2"
    no_errors(page)


def test_a_place_that_left_the_locations_file_is_never_called_unqueued(board):
    """And the window works again once the place is back."""
    page = board.page
    put("location:SHELF-1", mode="set")
    read(page)
    place_open(page)
    rows = list(board.records.rows)
    board.records.rows[:] = [r for r in rows if not r["LocationID"].startswith("SHELF-1")]
    page.evaluate("() => loadQueue()")
    _notice_has(page, "SHELF-1 isn't in the locations file any more, so none of its labels print. This window changes nothing.")
    assert page.locator(f'{PLACE} [data-pl-step="1"][data-pl-key="{S2}"]').get_attribute("aria-disabled") == "true"
    # The route says the same, not "isn't in the print queue any more".
    for path, body in (("counts", {"key": "location:SHELF-1", "counts": {S2: 1}}),
                       ("copies", {"key": "location:SHELF-1", "member": S2, "add": 1})):
        r = board.client.post(f"/api/state/queue/{path}", json=body)
        assert (r.status_code, r.get_json()["error"]) == (404, "gone"), r.get_json()
        assert r.get_json()["msg"] == "SHELF-1 isn't in the locations file any more, so none of its labels print."
    board.records.rows[:] = rows
    page.evaluate("() => loadQueue()")
    page.wait_for_function("(s) => document.querySelector(s + ' [data-pl-notice]').hidden", arg=PLACE)
    place_step(page, S2)
    page.wait_for_function("() => window.labelSets['SHELF-1'].prints === 5")
    # Taken off the queue is its own words.
    board.client.post("/api/state/queue/remove", json={"keys": ["location:SHELF-1"]})
    page.evaluate("() => loadQueue()")
    _notice_has(page, "SHELF-1 isn't in the print queue any more, so this window changes nothing.")
    no_errors(page)


def test_while_the_locations_file_cant_be_read_the_window_says_so(board, monkeypatch):
    page = board.page
    put("location:SHELF-1", mode="set")
    read(page)
    place_open(page)
    real = label_sets.read

    def unread():
        raise label_sets.Unread(label_sets.UNREAD_WORDS)

    monkeypatch.setattr(label_sets, "read", unread)
    page.evaluate("() => loadQueue()")
    _notice_has(page, "FCC couldn't read the locations file just now, so SHELF-1's counts may be a little old.")
    monkeypatch.setattr(label_sets, "read", real)
    page.evaluate("() => loadQueue()")
    page.wait_for_function("(s) => document.querySelector(s + ' [data-pl-notice]').hidden", arg=PLACE)
    no_errors(page)


# --- P7: a count changed while the labels print ------------------------------------------------------

def test_a_label_left_out_while_windows_prints_it_says_it_prints(board):
    page = board.page
    put("location:SHELF-1", mode="set")
    make(board, "location:SHELF-1")
    take(board, commands=False)
    read(page)
    place_open(page)
    place_step(page, S2, -1)
    _notice_has(page, "SHELF-1-S2's print job prints its 1 copy all the same: Windows has the whole job.")
    # Several at once are said in one sentence.
    place_press(page, '[data-pl-leave="location:SHELF-1"]')
    _notice_has(page, "3 labels taken off here print all the same: Windows has the whole print job.")
    # One more of a label the job has waits for the next print.
    place_press(page, '[data-pl-open="location:SHELF-1"]')
    place_step(page, S3)
    page.wait_for_function("(s) => document.querySelector(s + ' [data-pl-notice]').hidden"
                           " || !document.querySelector(s + ' [data-pl-notice]').textContent.includes('taken off')", arg=PLACE)
    place_step(page, S3)
    _notice_has(page, "SHELF-1-S3: 1 more copy waits in the print queue for the next print; its print job prints the 1 it has.")
    no_errors(page)


def test_a_label_left_out_of_a_job_fcc_is_unsure_of_says_so(board):
    page = board.page
    put("location:SHELF-1", mode="set")
    make(board, "location:SHELF-1")
    job = take(board, commands=False)["job"]
    report(board, job, None, words="The printer took it and never said it printed.")
    read(page)
    place_open(page)
    place_step(page, S2, -1)
    _notice_has(page, "Its print job may have printed: answer it at the top of the print queue.")
    place_press(page, '[data-pl-leave="location:SHELF-1"]')
    _notice_has(page, "SHELF-1's print job may have printed these labels already: answer it at the top of 🛒 Queue.")
    no_errors(page)


def test_a_label_printed_one_at_a_time_is_left_out_in_silence_unless_the_printer_has_it(board):
    page = board.page
    put("location:SHELF-1", mode="set")
    make(board, "location:SHELF-1")
    job = take(board)["job"]
    word(board, job, pages=[], printing=0, of=4)            # its own label prints, SHELF-1-S1's is next
    read(page)
    place_open(page)
    place_step(page, S3, -1)                                 # not sent yet: FCC leaves it out
    page.wait_for_function("() => window.labelSets['SHELF-1'].prints === 3")
    page.wait_for_timeout(250)
    assert place_notice(page) == ""
    place_step(page, S1, -1)                                 # the printer has it already
    _notice_has(page, "SHELF-1-S1: 1 copy left to print")
    no_errors(page)


# --- P8: the window closed before FCC answered ----------------------------------------------------------

def _slow(page, path, ms):
    page.evaluate("""([p, ms]) => { const real = window.fetch; window.fetch = (u, o) => (String(u).endsWith(p)
        ? new Promise((ok) => setTimeout(ok, ms)).then(() => real(u, o)) : real(u, o)); }""", [path, ms])


@pytest.mark.parametrize("how", ["a scan", "Escape", "✕"])
def test_print_now_prints_though_the_window_closed_before_fcc_answered(board, how):
    page = board.page
    hello(board)
    place_open(page)
    _slow(page, "/api/state/queue/add", 900)
    place_press(page, "[data-pl-now]")
    if how == "a scan":
        page.evaluate("() => window.closePlaceLabelsForScan()")
    elif how == "Escape":
        page.keyboard.press("Escape")
    else:
        page.wait_for_timeout(720)                           # the press's own shield
        place_press(page, "[data-pl-close]")
    place_closed(page)
    _said(page, f"Printing SHELF-1's 4 labels on {P}.")
    assert [j["state"] for j in label_jobs.jobs()] == ["waiting"] and queued() == {"location:SHELF-1": 1}
    no_errors(page)


def test_a_change_fcc_refused_after_the_window_closed_is_said(board, monkeypatch):
    page = board.page
    put("location:SHELF-1", mode="set")
    read(page)
    place_open(page)
    _slow(page, "/api/state/queue/copies", 500)

    def unread():
        raise label_sets.Unread(label_sets.UNREAD_WORDS)

    monkeypatch.setattr(label_sets, "read", unread)
    place_step(page, S2, -1)
    place_press(page, "[data-pl-done]")
    place_closed(page)
    _said(page, label_sets.UNREAD_WORDS)
    assert (label_sets.UNREAD_WORDS, "warning") in toasts(page)
    logged = [r["body"] for r in page.evaluate("window.__req") if r["u"] == "/api/log_event"]
    assert any("read the locations file, so it" in str(b) for b in logged), logged
    no_errors(page)


# --- P3 / P10 / P11 / P12: its spools ---------------------------------------------------------------------

def test_a_room_lists_each_spool_once_under_its_own_place(board):
    """FCC's list of a room holds the spools of the places in it too: the window listed each twice,
    and every count of them was double."""
    page = board.page
    board.records.rows.extend([
        {"LocationID": "HALL", "Name": "Hall", "Type": "Room", "parent_id": None},
        {"LocationID": "HALL-CT-1", "Name": "Cart", "Type": "Cart", "parent_id": "HALL"},
        {"LocationID": "HALL-DB-1", "Name": "Dryer", "Type": "Dryer Box", "Max Spools": "2", "parent_id": "HALL"}])
    _spools(board, "HALL-DB-1", [57, 58], needs_label_print=True)
    _spools(board, "hall-ct-1 ", [60])                      # as a person may have typed it
    _spools(board, "HALL", [61])
    place_open(page, "HALL")
    page.wait_for_selector(f"{PLACE} [data-pl-spools]")
    head = page.inner_text(f"{PLACE} .fcc-pl-spools > .fcc-pl-ghead")
    assert "HALL's spools (4)" in head and "2 need a new label" in head
    place_press(page, "[data-pl-spools]")
    groups = page.evaluate("(s) => Array.from(document.querySelectorAll(s + ' .fcc-pl-spgroup')).map((g) => [g.dataset.plGroup, "
                           "g.querySelector('.fcc-pl-gown').textContent])", PLACE)
    assert groups == [["spools:HALL", "· 1 spool"], ["spools:HALL-CT-1", "· 1 spool"], ["spools:HALL-DB-1", "· 2 spools"]]
    place_press(page, "[data-pl-flagged]")
    assert "2 spool labels" in place_foot(page)
    no_errors(page)


def test_many_spools_of_a_queued_place_are_one_add_one_flag_and_one_removal(board):
    page = board.page
    put("location:SHELF-1", mode="set")
    read(page)
    _spools(board, "SHELF-1-S1", range(101, 113))
    place_open(page)
    page.evaluate("""() => { const real = window.fetch; window.__flags = []; window.fetch = (u, o) => (/set_flags/.test(String(u))
        ? (window.__flags.push(JSON.parse(o.body).items.length), Promise.resolve({ ok: true, status: 200, headers: { get: () => null },
            json: () => Promise.resolve({ success: true, flagged: 12, already: 0, failed: [] }) })) : real(u, o)); }""")
    page.wait_for_selector(f"{PLACE} [data-pl-spools]")
    place_press(page, "[data-pl-spools]")
    place_press(page, '[data-pl-spadd="SHELF-1-S1"]')
    page.wait_for_function("() => window.labelQueue.length === 13")
    adds = posted(page, "/api/state/queue/add")
    assert [len(b["items"]) for b in adds] == [12] and page.evaluate("window.__flags") == [12]
    # One of them printed twice is a request of its own; leaving them all out is one again.
    place_step(page, "spool:101")
    page.wait_for_function("() => window.labelQueue.find((i) => i.id === 101).copies === 2")
    assert posted(page, "/api/state/queue/copies") == [{"key": "spool:101", "add": 1}]
    place_press(page, '[data-pl-spleave="SHELF-1-S1"]')
    page.wait_for_function("() => window.labelQueue.length === 1")
    assert [len(b["keys"]) for b in posted(page, "/api/state/queue/remove")] == [12]
    no_errors(page)


def test_a_sections_spool_labels_are_drawn_in_one_request(board, monkeypatch):
    """24 of them read Spoolman's whole spool list 24 times, six at once."""
    page = board.page
    reads = {"n": 0}
    real = spoolman_api.read_spool_list

    def counted(allow_archived=False):
        reads["n"] += 1
        return real(allow_archived=allow_archived)

    monkeypatch.setattr(spoolman_api, "read_spool_list", counted)
    _spools(board, "SHELF-1-S1", range(101, 125))
    place_open(page)
    page.wait_for_selector(f"{PLACE} [data-pl-spools]")
    before = reads["n"]
    place_press(page, "[data-pl-spools]")
    place_press(page, '[data-pl-spadd="SHELF-1-S1"]')
    page.wait_for_function("(s) => { const a = document.querySelectorAll(s + ' .fcc-pl-spools img');"
                           " return a.length === 24 && Array.from(a).every((i) => i.complete && i.naturalWidth > 1); }", arg=PLACE)
    assert reads["n"] - before == 1
    # A press draws the window again: nothing is asked for twice.
    place_step(page, "spool:101")
    page.wait_for_timeout(200)
    assert reads["n"] - before == 1 and [t[1] for t in _spool_tiles(page)] == [True] * 24
    no_errors(page)


@pytest.mark.parametrize("again_ms", [60_000, 300])
def test_a_picture_that_couldnt_be_drawn_says_so_and_comes_by_itself(board, monkeypatch, again_ms):
    page = board.page
    page.evaluate("(ms) => { window.fccLabelDrawAgainMs = ms; }", again_ms)
    real = spoolman_api.read_spool_list
    down = {"on": True}
    monkeypatch.setattr(spoolman_api, "read_spool_list",
                        lambda allow_archived=False: (None, "Read timed out.") if down["on"] and allow_archived is not False
                        else real(allow_archived=allow_archived))
    _spools(board, "SHELF-1-S1", [101, 102])
    monkeypatch.setattr("label_sources.draw", _draw_unless(down))
    place_open(page)
    page.wait_for_selector(f"{PLACE} [data-pl-spools]")
    place_press(page, "[data-pl-spools]")
    place_press(page, '[data-pl-spopen="SHELF-1-S1"]')
    page.wait_for_function("(s) => document.querySelectorAll(s + ' .fcc-pl-spools .fcc-pl-nopic').length === 2", arg=PLACE)
    assert [t[2] for t in _spool_tiles(page)] == ["FCC couldn't read spools from Spoolman. It tries again by itself."] * 2
    down["on"] = False
    if again_ms > 1000:
        return
    page.wait_for_function("(s) => document.querySelectorAll(s + ' .fcc-pl-spools img').length === 2", arg=PLACE)
    assert [t[1] for t in _spool_tiles(page)] == [True, True]
    no_errors(page)


def _draw_unless(down, kind="spool"):
    import label_sources
    real = label_sources.draw

    def draw(items, look):
        if down["on"] and any(i.get("type") == kind for i in items):
            raise label_sources.Unread("FCC couldn't read spools from Spoolman. Try again in a moment.")
        return real(items, look)

    return draw


def test_a_places_own_picture_that_failed_comes_by_itself_too(board, monkeypatch):
    page = board.page
    page.evaluate("() => { window.fccLabelDrawAgainMs = 300; }")
    down = {"on": True}
    monkeypatch.setattr("label_sources.draw", _draw_unless(down, kind="part"))
    place_open(page)
    page.wait_for_function("(s) => document.querySelectorAll(s + ' .fcc-pl-nopic').length === 4", arg=PLACE)
    box = f'{PLACE} [data-pl-pic="part:SHELF-1|location:SHELF-1-S2"]'
    assert page.inner_text(box) == "FCC couldn't read spools from Spoolman. It tries again by itself."
    down["on"] = False
    page.wait_for_function("(s) => { const i = document.querySelector(s + ' img'); return !!i && i.complete && i.naturalWidth > 1; }", arg=box)
    assert page.locator(f"{PLACE} .fcc-pl-nopic").count() == 0
    no_errors(page)


def test_only_its_own_label_and_the_defaults_put_a_plans_spool_labels_back_to_0(board):
    page = board.page
    _spools(board, "SHELF-1-S1", [101, 102, 103])
    place_open(page)
    page.wait_for_selector(f"{PLACE} [data-pl-spools]")
    place_press(page, "[data-pl-spools]")
    place_press(page, '[data-pl-spadd="SHELF-1-S1"]')
    assert "Showing what prints: 4 labels and 3 spool labels." in page.inner_text(f"{PLACE} .fcc-pl-intro")
    assert page.locator(f"{PLACE} [data-pl-defaults]").count() == 1          # added spools are a change
    place_press(page, "[data-pl-only]")
    assert place_foot(page) == "Prints 1 label: its own label"
    assert page.inner_text(f"{PLACE} [data-pl-main]") == "🖨️ Add 1 label to the queue"
    page.wait_for_timeout(720)
    place_press(page, '[data-pl-spadd="SHELF-1-S1"]')
    place_press(page, "[data-pl-defaults]")
    assert place_foot(page).startswith("Prints 4 labels") and "spool" not in place_foot(page)
    assert page.locator(f"{PLACE} [data-pl-defaults]").count() == 0
    no_errors(page)


def test_a_queued_places_window_leaves_the_queues_spool_labels_alone(board):
    page = board.page
    put("location:SHELF-1", mode="set")
    put("spool:101", 2)
    _spools(board, "SHELF-1-S1", [101])
    read(page)
    place_open(page)
    page.wait_for_selector(f"{PLACE} [data-pl-spools]")
    place_press(page, "[data-pl-only]")
    page.wait_for_function("() => window.labelSets['SHELF-1'].prints === 1")
    assert queued()["spool:101"] == 2 and "2 spool labels" in place_foot(page)
    no_errors(page)


# --- P5 / P6 / P13 / P14: Print now ---------------------------------------------------------------------

def _print_now(board, lid="SHELF-1"):
    place_open(board.page, lid)
    place_press(board.page, "[data-pl-now]")
    place_closed(board.page)
    board.page.wait_for_function("() => window.__toasts.length > 0")       # FCC has made its print job


def test_print_now_is_followed_to_the_end_of_every_label_through_windows(board):
    """A helper printing through Windows takes one label size at a time: the page said all of them
    had printed when the place's had, and nothing when the spool's then failed."""
    page = board.page
    hello(board)
    _spools(board, "SHELF-1-S1", [101], needs_label_print=True)
    place_open(page)
    page.wait_for_selector(f"{PLACE} [data-pl-flagged]")
    place_press(page, "[data-pl-flagged]")
    place_press(page, "[data-pl-now]")
    place_closed(page)
    _said(page, f"Printing SHELF-1's 5 labels on {P}.")
    first = take(board, commands=False)["job"]
    assert len(first["labels"]) == 4
    report(board, first, True)
    page.wait_for_timeout(400)
    assert not any("printed on" in m for m, _t in toasts(page)), toasts(page)
    second = take(board, commands=False)["job"]
    report(board, second, False, words="The printer is out of tape.")
    _said(page, "The printer is out of tape.")
    assert toasts(page)[-1] == (f"4 of SHELF-1's 5 labels printed on {P}, and the rest didn't: The printer is out of tape. "
                                "The ones that didn't are still in the print queue.", "error")
    no_errors(page)


def test_print_now_of_more_labels_than_a_job_holds_is_one_print(board):
    page = board.page
    hello(board)
    board.records.rows.append({"LocationID": "BIG", "Name": "Big", "Type": "Shelf", "parent_id": "ROOM-1"})
    board.records.rows.extend({"LocationID": f"BIG-B{n:03d}", "Name": f"Bin {n}", "Type": "Section", "parent_id": "BIG"}
                              for n in range(1, 231))
    _print_now(board, "BIG")
    _said(page, f"Printing BIG's 231 labels on {P}.")
    report(board, take(board, commands=False)["job"], True)
    page.wait_for_timeout(400)
    assert not any("printed" in m for m, _t in toasts(page)), toasts(page)
    report(board, take(board, commands=False)["job"], True)
    _said(page, f"BIG's 231 labels printed on {P}.")
    no_errors(page)


def test_a_long_print_is_followed_while_it_goes_on(board):
    """About 7 seconds a label: 26 of them outlast the 3 minutes the page followed a print, its end,
    a failure too, never said. Each label printed starts the time again."""
    page = board.page
    hello(board)
    page.evaluate("() => { window.fccLabelFollowForMs = 700; }")
    _print_now(board)
    job = take(board)["job"]
    for n in range(3):
        word(board, job, pages=list(range(n)), printing=n, of=4)
        page.wait_for_timeout(450)
    assert not any("yet" in m or "so far" in m for m, _t in toasts(page)), toasts(page)
    report(board, job, False, words="The tape ran out.", pages=[0, 1], printing=2, stopped="error", close="error", sent=[0, 1, 2])
    _said(page, "The tape ran out.")
    msg, kind = toasts(page)[-1]
    assert kind == "error" and msg.startswith(f"SHELF-1's 4 labels stopped part-way on {P}: 2 of its 4 labels came out "), msg
    no_errors(page)


def test_a_print_nothing_is_heard_of_is_said_as_not_printed_yet(board):
    page = board.page
    hello(board)
    page.evaluate("() => { window.fccLabelFollowForMs = 300; }")
    _print_now(board)
    _said(page, "🛒 Queue's job list follows")
    assert toasts(page)[-1] == ("SHELF-1's 4 labels haven't printed yet: 🛒 Queue's job list follows them.", "info")
    no_errors(page)


def test_print_now_with_no_helper_running_says_the_labels_wait(board):
    """As a card's 🖨️ that prints at once does."""
    page = board.page
    _print_now(board)
    _said(page, "SHELF-1's 4 labels wait")
    assert toasts(page)[-1] == (f"SHELF-1's 4 labels wait for {P}. Its helper hasn't asked FCC for work since FCC started: "
                                "start it on the PC this printer is plugged into, or set that PC up in ⚙️ Settings, "
                                "🏷️ Label Printers. The labels wait for it.", "warning")
    no_errors(page)


@pytest.mark.parametrize("take_off", [False, True])
def test_a_stopped_print_now_says_where_its_labels_are(board, take_off):
    page = board.page
    hello(board)
    _print_now(board)
    job = take(board)["job"]
    word(board, job, pages=[], printing=0, of=4)
    r = board.client.post(f"/api/label_jobs/{job['id']}/cancel", json={"take_off": take_off})
    assert r.status_code == 200, r.get_json()
    report(board, job, False, pages=[0, 1], printing=None, stopped="cancel", close="ok", sent=[0, 1])
    _said(page, "was cancelled")
    msg, kind = toasts(page)[-1]
    assert msg.startswith(f"The print of SHELF-1's 4 labels on {P} was cancelled after 2 of its 4 labels printed: "), msg
    assert ("off the print queue" in msg) is take_off and ("in the print queue" in msg) is not take_off, msg
    assert kind == "info"
    no_errors(page)


def test_a_label_another_print_job_has_is_said_and_not_counted(board):
    page = board.page
    hello(board)
    put("spool:101")
    _spools(board, "SHELF-1-S1", [101], needs_label_print=True)
    make(board, "spool:101")
    read(page)
    place_open(page)
    page.wait_for_selector(f"{PLACE} [data-pl-spools]")
    place_press(page, "[data-pl-spools]")
    place_press(page, '[data-pl-spadd="SHELF-1-S1"]')
    place_press(page, "[data-pl-now]")
    place_closed(page)
    _said(page, "is in a print job already")
    assert toasts(page)[-1] == (f"4 labels sent to {P}. 1 label is in a print job already.", "warning")
    first = take(board)["job"]                               # #101's own
    report(board, first, True, pages=[0], printing=None, sent=[0], close="")
    report(board, take(board)["job"], True, pages=[0, 1, 2, 3], printing=None, sent=[0, 1, 2, 3], close="")
    _said(page, f"SHELF-1's 4 labels printed on {P}.")
    no_errors(page)


def test_a_full_print_queue_never_reads_as_added(board, monkeypatch):
    page = board.page
    put("spool:200")
    monkeypatch.setattr(print_queue_store, "MAX_ITEMS", 1)
    place_open(page)
    place_press(page, "[data-pl-add]")
    _notice_has(page, "The print queue is full, so SHELF-1's 4 labels weren't added.")
    assert queued() == {"spool:200": 1} and page.locator(PLACE).count() == 1
    monkeypatch.setattr(print_queue_store, "MAX_ITEMS", 2)       # room for the place alone
    _spools(board, "SHELF-1-S1", [101])
    place_press(page, "[data-pl-cancel]")
    place_closed(page)
    page.wait_for_timeout(720)
    place_open(page)
    page.wait_for_selector(f"{PLACE} [data-pl-spools]")
    place_press(page, "[data-pl-spools]")
    place_press(page, '[data-pl-spadd="SHELF-1-S1"]')
    place_press(page, "[data-pl-add]")
    place_closed(page)
    _said(page, "to the print queue.")
    assert toasts(page)[-1] == ("Added SHELF-1's 4 labels to the print queue. The print queue is full, so 1 label of SHELF-1's "
                                "wasn't added.", "warning")
    assert queued() == {"spool:200": 1, "location:SHELF-1": 1}
    no_errors(page)


def test_added_labels_are_counted_as_fccs_queue_took_them(board):
    page = board.page
    put("spool:101", 3)
    _spools(board, "SHELF-1-S1", [101, 102])
    place_open(page)
    page.wait_for_selector(f"{PLACE} [data-pl-spools]")
    place_press(page, "[data-pl-spools]")
    place_press(page, '[data-pl-spadd="SHELF-1-S1"]')
    place_press(page, "[data-pl-add]")
    place_closed(page)
    _said(page, "to the print queue.")
    assert toasts(page)[-1] == ("Added SHELF-1's 5 labels to the print queue. #101's was in it already.", "success")
    assert queued() == {"spool:101": 3, "location:SHELF-1": 1, "spool:102": 1}
    no_errors(page)
