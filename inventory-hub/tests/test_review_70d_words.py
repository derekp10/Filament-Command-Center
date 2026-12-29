"""The review of Group 70d (2026-12-24): words that name buttons which are gone, help lines that
aren't true, and the Stop question on a small screen.

Hermetic (the real page over FCC's real routes, label_board), so it runs under --offline.
"""
from __future__ import annotations

import re

import pytest

import config_schema
import print_queue_store
from label_board import (board, client, clock, hello, make, place_open, put, queue, read, records, report,  # noqa: F401
                         take, word)
from print_queue_page_harness import MODULES, no_errors, open_queue

TEMPLATES = MODULES.parents[2] / "templates"
STOP = "#fcc-label-stop-question"


def _help(key):
    """A dialog's help lines, joined (help_texts.js)."""
    text = (MODULES / "help_texts.js").read_text(encoding="utf-8")
    at = text.index(f"key: '{key}'")
    return text[at:text.index("scopes:", at)]


def test_settings_help_names_only_buttons_that_are_there():
    """The location window's one button is 🖨️ Print labels… since 70d.3, and the print queue's
    📄 Send reads 📄 Export CSV."""
    pages = "".join(p.read_text(encoding="utf-8") for p in sorted(TEMPLATES.rglob("*.html")))
    helps = " ".join(str(f.help) for f in config_schema.CONFIG_SCHEMA)
    for name in ("Print labels…", "📄 Export CSV"):
        assert name in helps and name in pages, name
    for name in ("Print Location Label", "Send to P-Touch"):
        assert name not in helps, name


def test_send_the_job_again_after_its_printer_was_removed_names_a_way_that_is_there(board):
    put("spool:57")
    make(board, "spool:57")
    job = report(board, take(board)["job"], False, words="The printer is off.")
    assert board.client.delete(f"/api/label_printers/{board.printer['id']}").status_code == 200
    r = board.client.post(f"/api/label_jobs/{job['id']}/again")
    assert r.get_json()["msg"].endswith("its labels are still in the print queue: pick another printer at the top of "
                                        "🛒 Queue and print them from there."), r.get_json()


def test_a_places_help_says_where_its_spools_are_and_when_it_is_live(board):
    page = board.page
    board.records.spools[56].update(location="SHELF-1-S1", archived=False)
    place_open(page)
    page.wait_for_selector("#fcc-place-labels .fcc-pl-spools")
    order = page.evaluate("""() => Array.from(document.querySelector('#fcc-place-labels [data-pl-body]').children)
        .map((x) => (x.matches('.fcc-pl-spools') ? 'spools' : (x.matches('[data-pl-ups]') ? 'part of' : ''))).filter(Boolean)""")
    assert order == ["spools", "part of"]
    words = _help("place-labels")
    assert words.index("Its spools") < words.index("What it is part of lists the places above it")
    assert "A place in the print queue" in words and "Opened from" not in words
    no_errors(page)


def test_the_queues_help_says_what_the_backlog_holds():
    assert "A spool or filament queued here is also in the 🏷️ Label Backlog" in _help("print-queue")
    assert "slots" not in _help("label-stop")


@pytest.mark.parametrize("size", [(360, 640), (667, 375)])
def test_the_stop_question_can_be_read_and_answered_on_a_small_screen(board, size):
    """At Extra Large with long place ids its last answers were drawn off the screen, and nothing
    scrolled: the ones left to press were the two that stop the print."""
    page = board.page
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.evaluate("() => document.documentElement.setAttribute('data-fcc-text-size', 'xlarge')")
    place = "WORKSHOP-BACK-WALL-SHELF-1"
    board.records.rows.append({"LocationID": place, "Name": "Shelf", "Type": "Shelf", "parent_id": "ROOM-1"})
    board.records.rows.extend({"LocationID": f"{place}-S{n}", "Name": f"Section {n}", "Type": "Section", "parent_id": place}
                              for n in range(1, 6))
    put(f"location:{place}", mode="set")
    make(board, f"location:{place}")
    job = take(board)["job"]
    word(board, job, pages=[], printing=0, of=6)
    read(page)
    open_queue(page, 1)
    page.wait_for_selector("#queue-label-jobs [data-lj-ask]")
    page.click("#queue-label-jobs [data-lj-ask]")
    page.wait_for_selector(STOP)
    page.wait_for_timeout(150)                       # its fit is measured over three frames
    got = page.evaluate("""(s) => { const p = document.querySelector(s + ' .fcc-ls-panel'); const b = p.getBoundingClientRect();
        const cut = [];
        p.querySelectorAll('button, [data-ls-foot]').forEach((x) => { x.scrollIntoView({ block: 'nearest' });
            const r = x.getBoundingClientRect();
            if (r.top < b.top - 1 || r.bottom > b.bottom + 1 || r.bottom > innerHeight + 1) cut.push(x.textContent.trim()); });
        return { top: b.top >= -1, bottom: b.bottom <= innerHeight + 1, cut }; }""", STOP)
    assert got == {"top": True, "bottom": True, "cut": []}, got
    page.click(STOP + ' [data-ls="no"]')
    page.wait_for_selector(STOP, state="detached")
    assert print_queue_store.location(f"location:{place}")
    no_errors(page)


def test_no_window_styles_the_stop_question():
    """Two windows with one class name: the kinds list's style cut the Stop question (its rules
    are its own window's now)."""
    text = (MODULES / "inv_label_sets.js").read_text(encoding="utf-8")
    assert not re.findall(r"^\s*\.fcc-ls-[a-z-]+", text, re.M)
