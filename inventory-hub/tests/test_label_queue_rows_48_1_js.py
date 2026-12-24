"""Group 48.1 — the label queue draws every row like the backlog: the REAL print queue window
in `isolated_page` (print_queue_page_harness.py), with canned answers.

Derek, 2026-10-08: "Just listing a spool id doesn't tell me what color it is."
Each spool / filament row is a swatch, its #id, its brand and material, and its colour on the
line under them, read live when the queue window opens (ONE /api/spools/refresh for the
spools, one /api/filament_details per filament); a location row is its ID and its name; a
failed read keeps the stored text with its leading "#id" stripped; every piece of text is
escaped, in the row and in the preview's caption; a redraw (a removal, the 2 s server poll)
reads only labels it doesn't know yet.

Under node's `vm` until Group 70d.1: inv_print_queue.js draws the rows now, by position in a
real DOM, so they are page tests.

Base proof (52741e6): every test fails there (rows were "#57 - Spool #57").
"""
from __future__ import annotations

from pathlib import Path

from print_queue_page_harness import (LIST, PREVIEW, _job, _lab, close_queue, no_errors, open_queue, pick, queue_page,
                                      reqs, row)

JS = Path(__file__).resolve().parent.parent / "static" / "js" / "modules"

QUEUE = [
    {"id": 57, "type": "spool", "display": "Spool #57"},
    {"id": 12, "type": "filament", "display": "Filament #12"},
    {"id": "CR-CT-2-R1", "type": "location", "display": "Location: CR-CT-2-R1"},
    {"id": 58, "type": "spool", "display": "#58 Prusament PLA (Galaxy Black)"},
]
LIVE = {
    "spool:57": {"color": "ff0000", "color_direction": "longitudinal",
                 "details": {"brand": "Prusament", "material": "Matte PLA", "color_name": "Lipstick Red"}},
    "filament:12": {"id": 12, "name": "Jet Black", "material": "PETG", "vendor": {"name": "Prusament"},
                    "color_hex": "111111"},
}
SPOOL_READS = "/api/spools/refresh"
FILAMENT_READS = "/api/filament_details"

# The rows' live reads: held until window.__landLive(), or, with `fail`, refused by FCC (502).
LIVE_READS = r"""(fail) => {
    const before = window.fetch;
    const held = [];
    window.__landLive = () => held.splice(0).forEach((f) => f());
    window.fetch = function (url, opts) {
        const u = String(url);
        if (u !== '/api/spools/refresh' && !u.startsWith('/api/filament_details')) return before.apply(this, arguments);
        const sent = before.apply(this, arguments);
        const answer = fail ? { ok: false, status: 502, headers: { get: () => null }, json: () => Promise.resolve({}) } : null;
        return new Promise((r) => held.push(() => r(answer || sent)));
    };
}"""


def _page(isolated_page, queue=None, live=None, fail=False, name="Cart row 1", **kw):
    """The window, opened, its rows' live reads still out."""
    queue = QUEUE if queue is None else queue
    page = queue_page(isolated_page, queue, live=LIVE if live is None else live, open_=False, **kw)
    page.evaluate("(n) => { state.allLocations = [{ LocationID: 'CR-CT-2-R1', Name: n }]; }", name)
    page.evaluate(LIVE_READS, fail)
    open_queue(page, len(queue))
    return page


def _land(page):
    """The live reads answer, and the rows are drawn from them."""
    page.evaluate("async () => { window.__landLive(); await new Promise((r) => setTimeout(r, 0)); }")


def _words(page, key):
    """A row's words, as its button reads: each line's on its own."""
    return page.locator(pick(key)).inner_text().split("\n")


def test_rows_read_like_the_backlog_once_the_live_data_lands(isolated_page):
    page = _page(isolated_page)
    # Drawn at once from what was stored, before any answer.
    assert _words(page, "spool:57")[-1].endswith("#57 Spool #57"), _words(page, "spool:57")
    assert "CR-CT-2-R1" in page.locator(pick("location:CR-CT-2-R1")).text_content()
    assert page.locator(LIST + " .fcc-queue-swatch").count() == 0
    _land(page)
    page.wait_for_selector(row("spool:57") + " .fcc-queue-swatch")
    page.wait_for_selector(row("filament:12") + " .fcc-queue-swatch")
    assert _words(page, "spool:57") == ["#57 Prusament Matte PLA", "Lipstick Red"]
    assert _words(page, "filament:12") == ["#12 Prusament PETG", "Jet Black"]
    red = page.evaluate("() => window.getFilamentStyle('ff0000', 'longitudinal').frame")
    swatch = page.locator(row("spool:57") + " .fcc-queue-swatch").inner_html()
    assert red and red in swatch, (red, swatch)
    # Group 70c: a location reads as its ID with its name under it on a desktop, and as
    # "ID — name" on a phone; both are drawn (the window's width shows one), the ID kept whole.
    place = page.locator(row("location:CR-CT-2-R1"))
    assert place.locator(".fcc-q-id").inner_text() == "CR-CT-2-R1"
    assert place.locator(".fcc-q-sub").inner_text() == "Cart row 1"
    assert not place.locator(".fcc-q-w").is_visible()
    assert place.locator(".fcc-q-w").text_content() == "CR-CT-2-R1 — Cart row 1"
    page.set_viewport_size({"width": 390, "height": 844})
    assert place.locator(".fcc-q-w").inner_text() == "CR-CT-2-R1 — Cart row 1"
    assert not place.locator(".fcc-q-t").is_visible()
    # #58 was not in the live answer: its stored text, the leading "#58" stripped; under it, what
    # FCC says of its label (the review of Group 70d).
    assert _words(page, "spool:58")[-2].endswith("#58 Prusament PLA (Galaxy Black)"), _words(page, "spool:58")
    assert _words(page, "spool:58")[-1] == "⚠️ Prints “é” as ?."
    assert page.locator(row("spool:58") + " .fcc-queue-swatch").count() == 0
    assert [r["body"] for r in reqs(page, "POST", SPOOL_READS)] == [{"spools": [57, 58]}]
    assert [r["u"] for r in reqs(page, "GET", FILAMENT_READS)] == ["/api/filament_details?id=12"]
    no_errors(page)


def test_a_failed_read_keeps_the_stored_text(isolated_page):
    page = _page(isolated_page, fail=True)
    _land(page)
    page.wait_for_function("() => (window.queueLiveOf('spool:57') || {}).failed && (window.queueLiveOf('filament:12') || {}).failed")
    page.evaluate("() => window.fccPrintQueue.redraw()")
    assert _words(page, "spool:57")[-1].endswith("#57 Spool #57")
    assert _words(page, "filament:12")[-1].endswith("#12 Filament #12")
    assert _words(page, "spool:58")[-2].endswith("#58 Prusament PLA (Galaxy Black)")
    assert page.locator(LIST + " .fcc-queue-swatch").count() == 0
    no_errors(page)


def test_every_piece_of_text_is_escaped(isolated_page):
    """A colour, a maker, a material, a stored text, a place's name and ID, a label printer's
    name: each is a person's free text. It is shown as typed, and makes no element, in the
    row, its mark, the preview's caption and the printers' dropdown."""
    def evil(n):
        return f"<img src=x onerror=window.__evil={n}>"
    place = 'BIN "2" <b id=evil-b>x</b>'
    queue = [{"id": 57, "type": "spool", "display": evil(1)}, {"id": 59, "type": "spool", "display": evil(2)},
             {"id": 12, "type": "filament", "display": evil(3)},
             {"id": "CR-CT-2-R1", "type": "location", "display": "CR-CT-2-R1"},
             {"id": place, "type": "location", "display": place}]
    printer = {"id": "p1", "name": evil(9), "made_at": 900, "seen_at": 998, "helper_says": evil(10)}
    page = _page(isolated_page, queue, name=evil(4), printers=[printer], live={
        "spool:57": {"color": "ff0000", "details": {"brand": evil(5), "material": evil(6), "color_name": evil(7)}},
        "filament:12": {"id": 12, "name": evil(8), "material": "PETG", "vendor": {"name": "Prusament"},
                        "color_hex": "111111"}},
        labels=[_lab("spool:57", cramped=evil(11), missing=["<"]), _lab("spool:59"), _lab("filament:12"),
                _lab("location:CR-CT-2-R1", kind="location"), _lab("location:" + place, kind="location")],
        jobs=[_job("j1", "waiting", labels=[{"id": 59, "type": "spool", "display": "#59"}], name=evil(9),
                   words=evil(12))])
    _land(page)
    page.wait_for_selector(row("spool:57") + " .fcc-queue-swatch")
    page.wait_for_selector(row("filament:12") + " .fcc-queue-swatch")
    assert _words(page, "spool:57") == [f"#57 {evil(5)} {evil(6)}", evil(7), "⚠️ Prints “<” as ?, and its words only just fit."]
    assert _words(page, "spool:59")[-1].endswith("#59 " + evil(2))
    assert _words(page, "filament:12") == ["#12 Prusament PETG", evil(8)]
    assert page.locator(row("location:CR-CT-2-R1") + " .fcc-q-sub").inner_text() == evil(4)
    assert page.locator(LIST + " .fcc-q-id").all_text_contents() == ["CR-CT-2-R1", place]
    assert page.evaluate("(s) => Array.from(document.querySelectorAll(s)).map((r) => r.dataset.queueKey)",
                         LIST + " [data-queue-key]") == [
        "spool:57", "spool:59", "filament:12", "location:CR-CT-2-R1", "location:" + place], "each key whole"
    assert page.locator(row("spool:59") + " .fcc-queue-mark").inner_text() == f"⏳ waiting for the {evil(9)} printer"
    assert page.locator("#queue-printer option").nth(1).text_content() == evil(9)
    assert page.locator(LIST + " img").count() == 0
    # The preview's caption and notes, row by row; its one picture is the label's.
    picks = page.locator(LIST + " [data-pq-pick]")
    names = []
    for i in range(picks.count()):
        picks.nth(i).click()
        assert page.locator(PREVIEW + " img").count() == 1
        assert page.locator(PREVIEW + " img").get_attribute("src").startswith("data:image/png;base64,")
        names.append(page.locator(PREVIEW + " .fcc-pq-cap-name").all_inner_texts())
        if i == 0:
            assert page.locator(PREVIEW + " .fcc-pq-pv-note").all_inner_texts() == [
                f"⚠️ A tight fit: {evil(11)}.", "⚠️ “<” isn't in the label's font, so it prints as ?."]
    assert names == [[f"{evil(5)} {evil(6)} {evil(7)}"], [evil(2)], [f"Prusament PETG {evil(8)}"], [evil(4)], []]
    page.wait_for_timeout(200)              # an <img src=x> would have failed to load by now
    assert page.evaluate("window.__evil === undefined && !document.getElementById('evil-b')")
    assert page.locator('#queueModal img[src="x"]').count() == 0
    no_errors(page)


def test_a_redraw_reads_only_what_it_does_not_know(isolated_page):
    page = _page(isolated_page)

    def reads():
        return len(reqs(page, "POST", SPOOL_READS)), len(reqs(page, "GET", FILAMENT_READS))
    _land(page)
    page.wait_for_selector(row("spool:57") + " .fcc-queue-swatch")
    assert "Lipstick Red" in page.locator(LIST).inner_text()
    page.evaluate("() => window.removeFromQueue(0)")
    page.wait_for_function("() => window.__serverQueue.length === 3")
    page.wait_for_timeout(400)                  # past the list's own redraw
    assert reads() == (1, 1), "the open's one spool read and one filament read, nothing more"
    assert "Lipstick Red" not in page.locator(LIST).inner_text()        # #57 was removed
    assert page.locator(row("filament:12")).count() == 1
    close_queue(page)
    open_queue(page, 3)
    assert reads() == (2, 2), "opening again reads afresh"
    no_errors(page)


def test_the_location_managers_label_button_queues_once_per_click():
    """The card's 🖨️ LABEL carries its own onclick (ui_builder.js); the Location
    Manager also attached a click listener to it, queuing every click twice
    (hidden only by addToQueue's de-dup). One handler now."""
    loc_mgr = (JS / "inv_loc_mgr.js").read_text(encoding="utf-8")
    assert ".js-btn-label')" not in loc_mgr and '.js-btn-label")' not in loc_mgr
    builder = (JS / "ui_builder.js").read_text(encoding="utf-8")
    assert 'js-btn-label" onclick="${printHoverClick}"' in builder


def test_the_uncalled_quick_queue_helper_is_gone():
    assert "const quickQueue" not in (JS / "inv_details.js").read_text(encoding="utf-8")
