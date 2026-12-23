"""Group 70d.1: the one 🛒 Queue window, which lists the print queue, previews its labels and
prints them (static/js/modules/inv_print_queue.js; Derek's design, 2026-12-20 to 22).

Hermetic: the REAL modules, global.css and the window's real markup, on the page
print_queue_page_harness.py builds (FCC's queue, print jobs and previews answered in the
page), so it runs under --offline.
"""
from __future__ import annotations

from conftest import contrast_offenders
from print_queue_page_harness import (F12, GO, LABELS, LIST, PREVIEW, QUEUE, S57, S58, SHELF, SUB, WINDOW, _lab,
                                      close_queue, groups_drawn, keys_drawn, look_tape, no_errors, open_queue, pick,
                                      queue_page, reqs, row)


def test_the_window_lists_the_queue_by_kind_and_draws_every_label_once(isolated_page):
    page = queue_page(isolated_page, [SHELF, S57, F12, S58],
                      labels=LABELS + [_lab("filament:12", kind="filament", qr="FIL:12")])
    assert [(h.split(" (")[0], keys) for h, keys in groups_drawn(page)] == [
        ("Spools", ["spool:57", "spool:58"]), ("Filaments", ["filament:12"]), ("Places", ["location:SHELF-1"])]
    asked = reqs(page, "GET", "/api/labels/preview")
    assert len(asked) == 1, asked                              # one read draws them all
    assert page.locator(GO).inner_text() == "🖨️ Print 5 labels"   # SHELF-1's label and its slot's
    no_errors(page)


def test_a_desktop_previews_the_first_row_and_a_pick_shows_another(isolated_page):
    page = queue_page(isolated_page, QUEUE)
    assert page.locator(PREVIEW + " .fcc-pq-cap-id").inner_text() == "#57"
    page.locator(pick("spool:58")).click()
    assert page.locator(PREVIEW + " .fcc-pq-cap-id").inner_text() == "#58"
    assert page.locator(row("spool:58")).get_attribute("data-pq-picked") == "1"
    no_errors(page)


def test_the_tape_line_counts_what_prints(isolated_page):
    page = queue_page(isolated_page, [S57, S58])
    assert page.locator(SUB).inner_text() == look_tape(2, 2, 9.7)
    no_errors(page)


def test_closing_and_opening_it_again_reads_the_labels_afresh(isolated_page):
    page = queue_page(isolated_page, [S57])
    close_queue(page)
    assert not page.locator(WINDOW).is_visible()
    open_queue(page, 1)
    assert len(reqs(page, "GET", "/api/labels/preview")) == 2
    assert keys_drawn(page) == ["spool:57"] and page.locator(LIST).is_visible()
    no_errors(page)


def _view(prints, summary, gone=False, members=()):
    """A queued place's view (label_sets.view)."""
    return {"mode": "set", "members": list(members), "prints": prints, "gone": gone, "summary": summary}


def test_a_place_that_prints_nothing_reads_dimmed_and_any_other_doesnt(isolated_page):
    """Derek at 70c's picture walk, (b): a place's row is dimmed only when it prints nothing."""
    page = queue_page(isolated_page, [dict(SHELF, mode="set"), {"id": "BOX-1", "type": "location", "display": "Box", "mode": "set"},
                                      {"id": "BOX-9", "type": "location", "display": "Box", "mode": "set"}], labels=[],
                      sets={"SHELF-1": _view(2, "2 labels: 2 Sections; its own label at ×0"),
                            "BOX-1": _view(0, "no labels: its own label and 2 Slots at ×0"),
                            "BOX-9": _view(0, "", gone=True)})
    page.wait_for_function("(s) => !!document.querySelector(s)", arg=row("BOX-1").replace("BOX-1", "location:BOX-1") + " .fcc-pq-line2")
    silent = {k: page.locator(row(k)).get_attribute("data-pq-nothing") for k in keys_drawn(page)}
    assert silent == {"location:SHELF-1": None, "location:BOX-1": "1", "location:BOX-9": "1"}
    ink = lambda k: page.evaluate("(s) => getComputedStyle(document.querySelector(s)).color", row(k) + " .fcc-q-id")
    assert ink("location:BOX-1") == ink("location:BOX-9") != ink("location:SHELF-1")
    assert contrast_offenders(page.locator(row("location:BOX-1") + " [data-pq-pick]")) == []
    assert contrast_offenders(page.locator(row("location:BOX-9") + " [data-pq-pick]")) == []
    no_errors(page)
