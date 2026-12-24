"""Group 70d.2, the page half: a place's window, 📍 <ID>'s labels (Derek, 2026-12-20,
answers 5 to 8 of the print queue's redesign; inv_place_labels.js).

- Every label the place can print, drawn as it prints, with − ×N + under it: its own, its
  slots', and those of the places attached to it, a parent's labels side by side under its line.
- It opens on what prints: a line says how many of its labels print and keeps the rest behind
  Show the other N / Show all N (Hide the rest folds them again, Show every label opens them
  all); a place's own label left out folds into its line with ＋ Add it.
- Only its own label, Leave these out and Back to the defaults (N) are its quick changes; What
  <ID> is part of lists the places above it; <ID>'s spools, folded at the end, offers each
  spool's own label at ×0 until added (🏷️ Print the N that need a new label).
- From the location window (a place the queue doesn't hold) it is a plan: nothing is queued until
  🖨️ Add N labels to the queue, or 🖨️ Print N labels now with a label printer, the main one
  following This Browser's Label print buttons; spool labels go after the place, in its order. A
  place queued meanwhile from another window is refused in words, and the window stays.
- From the queue (a place it holds) each change goes to FCC at once, and Done closes it.
- A scan closes it and goes on.

Hermetic, the page and the server together, as test_location_label_sets_page_70c.py: the REAL
page modules in `isolated_page`, whose fetch reaches FCC's REAL routes (the queue, the label
sets, a place's contents) through Flask's test client, on the made-up places of
test_location_label_sets_70c.py. The label printers' list and a print job's answer are answered
in the page, as test_label_print_page_70b.py does; a label's picture is a made-up PNG. So it
runs under --offline.
"""
from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest

import config_loader
import print_queue_store
import routes_locations
from conftest import contrast_offenders
from print_queue_page_harness import (GLOBAL_CSS, MODULES, PRINTERS, QUEUE_MODULES, SERVER_FETCH, _job,
                                      counts_of as _counts, flask_server, server_page_html)
from test_location_label_sets_70c import client, places, queue  # noqa: F401  (fixtures)

W = "#fcc-place-labels"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

# The harness's fetch to FCC's real routes, a place's contents forwarded too,
# and the label printers' list and a print job answered in the page.
FETCH = SERVER_FETCH.replace(r"label_jobs(\?|$)|log_event)/", r"log_event|get_contents)/").replace(
    "        if (!FORWARD.test(u))",
    "        if (/^\\/api\\/label_jobs(\\?|$)/.test(u)) return Promise.resolve(window.__labelJobs(u, method, body));\n"
    "        if (!FORWARD.test(u))")
assert FETCH != SERVER_FETCH and "get_contents" in FETCH and "__labelJobs" in FETCH

LABEL_JOBS = r"""(made) => {
    window.__printers = [];
    window.__jobPosts = [];
    window.__labelJobs = (u, method, body) => {
        let ans;
        if (method === 'POST' && u === '/api/label_jobs') {
            window.__jobPosts.push(body ? JSON.parse(body) : null);
            ans = { success: true, jobs: [made] };
        } else {
            ans = { success: true, jobs: [], printers: window.__printers, server_now: 1000 };
        }
        return { ok: true, status: 200, headers: { get: () => null }, json: () => Promise.resolve(ans) };
    };
}"""

# Spools filed in SHELF-1's places, as /api/get_contents?ids=… answers them: a ghost (deployed
# from BOX-1) and an archived spool are never offered.
SPOOLS = {
    "SHELF-1-S1": [{"id": 57, "display": "#57 Example PLA (Blue)", "is_ghost": False, "archived": False,
                    "details": {"needs_label_print": True}},
                   {"id": 58, "display": "#58 Example PETG (Red)", "is_ghost": False, "archived": False,
                    "details": {"needs_label_print": False}}],
    "SHELF-1-S2": [{"id": 60, "display": "#60 Example PLA (Green)", "is_ghost": False, "archived": False,
                    "details": {}},
                   {"id": 62, "display": "#62 Example PLA (Grey)", "is_ghost": False, "archived": True,
                    "details": {"needs_label_print": True}}],
    "BOX-1": [{"id": 61, "display": "#61 Example ABS (Black)", "is_ghost": True, "archived": False,
               "details": {"needs_label_print": True}}],
}


@pytest.fixture
def board(isolated_page, client, places, queue, monkeypatch):  # noqa: F811
    rows, cfg = places
    contents = {}

    def batch(ids, spools=None):
        return {"read_ok": True, "read_error": None,
                "contents": {i: [dict(s) for s in contents.get(i, [])] for i in ids}}

    monkeypatch.setattr(routes_locations, "contents_batch", batch)
    monkeypatch.setattr(config_loader, "_write_merged_config", lambda changes: (True, None))

    page = isolated_page
    page.expose_function("__fccServer", flask_server(client))
    page.route("**/api/labels/preview.png*", lambda route: route.fulfill(
        status=200, content_type="image/png", body=PNG))
    page.set_content(server_page_html())
    page.evaluate("() => { const b = document.createElement('base'); b.href = 'http://fcc.test/'; document.head.prepend(b); }")
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    page.evaluate(FETCH)
    page.evaluate(LABEL_JOBS, _job("j1", "waiting", labels=[
        {"id": f"SHELF-1|{m}", "type": "part", "display": m} for m in (
            "location:SHELF-1-S1", "location:BOX-1", "slot:BOX-1:1", "slot:BOX-1:2", "location:SHELF-1-S2")]))
    for name in QUEUE_MODULES:
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("() => { window.showToast = (msg, type, ms) => window.__toasts.push({ msg, type, ms }); }")
    return SimpleNamespace(page=page, rows=rows, cfg=cfg, contents=contents)


def _open(page, lid="SHELF-1"):
    assert page.evaluate("(l) => window.openPlaceLabels({ id: l })", lid) is True
    page.wait_for_function("() => !!document.querySelector('#fcc-place-labels [data-pl-main]')")


def _closed(page):
    page.wait_for_function("() => !document.querySelector('#fcc-place-labels')")


def _n(page, key):
    """The count under a label's picture, or None while its picture isn't drawn."""
    return page.evaluate("""(k) => {
        const b = Array.from(document.querySelectorAll('#fcc-place-labels [data-pl-step="1"]'))
            .find((x) => x.getAttribute('data-pl-key') === k);
        const f = b && b.closest('figure');
        return f ? f.querySelector('.fcc-pl-n').textContent : null; }""", key)


def _press(page, sel):
    page.click(f"{W} {sel}")


def _step(page, key, step=1):
    _press(page, f'[data-pl-step="{step}"][data-pl-key="{key}"]')


def _foot(page):
    return page.inner_text(f"{W} .fcc-pl-total")


def _gown(page, key):
    return page.inner_text(f'{W} [data-pl-group="{key}"] > .fcc-pl-ghead .fcc-pl-gown')


def _posts(page, url):
    return [r["body"] for r in page.evaluate("window.__req") if r["method"] == "POST" and r["u"] == url]


def _all_posts(page):
    return [r["u"] for r in page.evaluate("window.__req") if r["method"] == "POST"]


def _queued(page_or_none=None):
    return [(i.get("type"), i.get("id")) for i in print_queue_store.snapshot()[0]]


def _no_errors(page):
    assert page.evaluate("window.__errors") == []


def _queue_shelf(client):  # noqa: F811
    r = client.post("/api/state/queue/add", json={"items": [{"id": "SHELF-1", "type": "location",
                                                             "display": "Shelf", "mode": "set"}]})
    assert r.status_code == 200, r.get_json()


def _read_queue(page):
    """The page reads FCC's queue (its poll's read), then the queued places' labels."""
    page.evaluate("() => loadQueue()")
    page.wait_for_function("() => window.labelQueue.length === 1")
    page.evaluate("() => window.readLabelSets()")
    page.wait_for_function("() => window.labelSets && window.labelSets['SHELF-1']")


# --- a plan ---------------------------------------------------------------------------------


def test_a_place_opens_as_a_plan_on_what_prints_by_default(board):
    """SHELF-1 (a Wall Shelf, which the kinds leave out) with its Sections, a Dryer Box of two
    slots in one of them and the Room above it: its five default labels show, each a picture with
    − ×N +; its own label isn't drawn (it doesn't print), and nothing is queued."""
    page = board.page
    _open(page)
    assert page.inner_text(f"{W} #fcc-pl-title") == "📍 SHELF-1's labels"
    intro = page.inner_text(f"{W} .fcc-pl-intro")
    assert "SHELF-1 (Shelf) with its 2 Sections, 1 Dryer Box and 2 Slots." in intro
    assert "Showing what prints: 5 labels." in intro
    # SHELF-1's line: its own label and the one Section with nothing attached to it.
    assert _gown(page, "location:SHELF-1") == "· 1 of 2 print"
    assert _n(page, "location:SHELF-1-S2") == "×1" and _n(page, "location:SHELF-1") is None
    assert page.inner_text(f'{W} [data-pl-open="location:SHELF-1"]') == "Show the other 1"
    # SHELF-1-S1 holds BOX-1, which has a line of its own: S1's line is its own label.
    assert _gown(page, "location:SHELF-1-S1") == "· its own label" and _n(page, "location:SHELF-1-S1") == "×1"
    assert page.inner_text(f'{W} [data-pl-group="location:SHELF-1-S1"] .fcc-pl-sub') == "Top"
    assert _gown(page, "location:BOX-1") == "· all 3 print"
    assert [_n(page, k) for k in ("location:BOX-1", "slot:BOX-1:1", "slot:BOX-1:2")] == ["×1"] * 3
    assert page.locator(f'{W} [data-pl-group="location:BOX-1"] [data-pl-open]').count() == 0
    assert page.inner_text(f'{W} [data-pl-group="location:BOX-1"] .fcc-pl-tcap') == "its own label"
    # A slot's picture is its place's label n (label_sources' order: its own, then its slots).
    src = page.get_attribute(f'{W} [data-pl-pic="location:BOX-1|1"] img', "src")
    assert src.startswith("/api/labels/preview.png?scale=2&key=") and src.endswith("key=location%3ABOX-1&n=1")
    assert page.inner_text(f"{W} [data-pl-ups] summary") == "What SHELF-1 is part of (1)"
    assert page.evaluate("document.querySelector('#fcc-place-labels [data-pl-ups]').open") is False
    assert _foot(page) == "Prints 5 labels: 2 Sections, 1 Dryer Box and 2 Slots"
    assert page.inner_text(f"{W} [data-pl-main]") == "🖨️ Add 5 labels to the queue"
    assert page.locator(f"{W} [data-pl-now]").count() == 0          # no label printer
    assert page.locator(f"{W} [data-pl-cancel]").count() == 1
    assert page.locator(f'{W} [data-fcc-help="place-labels"]').count() == 1
    assert page.locator(f"{W} .fcc-pl-spools").count() == 0         # nothing filed there
    assert _queued() == [] and _all_posts(page) == []
    _no_errors(page)


def test_its_quick_changes_change_only_the_plan_and_back_to_the_defaults_undoes_them(board):
    page = board.page
    _open(page)
    _step(page, "location:SHELF-1-S2")
    assert _n(page, "location:SHELF-1-S2") == "×2"
    # The keyboard stays on the + it pressed, through the redraw.
    assert page.evaluate("[document.activeElement.dataset.plStep, document.activeElement.dataset.plKey]") == [
        "1", "location:SHELF-1-S2"]
    assert _foot(page) == "Prints 6 labels: 3 Sections, 1 Dryer Box and 2 Slots"
    assert page.inner_text(f"{W} [data-pl-defaults]") == "Back to the defaults (5)"
    _press(page, '[data-pl-leave="location:BOX-1"]')
    assert _gown(page, "location:BOX-1") == "· none print"
    assert page.inner_text(f'{W} [data-pl-open="location:BOX-1"]') == "Show all 3"
    assert _n(page, "location:BOX-1") is None
    assert _foot(page) == "Prints 3 labels: 3 Sections"
    _press(page, "[data-pl-defaults]")
    assert _foot(page) == "Prints 5 labels: 2 Sections, 1 Dryer Box and 2 Slots"
    assert page.locator(f"{W} [data-pl-defaults]").count() == 0
    _press(page, "[data-pl-only]")
    assert _foot(page) == "Prints 1 label: its own label"
    assert _n(page, "location:SHELF-1") == "×1"
    assert page.inner_text(f'{W} [data-pl-group="location:SHELF-1"] .fcc-pl-tcap') == "its own label"
    assert _gown(page, "location:SHELF-1-S1") == "· its own label isn't printed"
    assert page.inner_text(f"{W} [data-pl-main]") == "🖨️ Add 1 label to the queue"
    # Every label at ×0: nothing to add.
    _step(page, "location:SHELF-1", -1)
    assert _foot(page) == "Nothing to print yet: every label is at ×0"
    assert page.locator(f"{W} [data-pl-main]").is_disabled()
    assert _all_posts(page) == [] and _queued() == []
    _no_errors(page)


def test_show_the_other_one_unfolds_a_places_own_label_and_add_it_prints_it(board):
    page = board.page
    _open(page)
    _press(page, '[data-pl-open="location:SHELF-1"]')
    assert "Its own label isn't printed" in page.inner_text(f'{W} [data-pl-group="location:SHELF-1"] .fcc-pl-gsub')
    assert page.inner_text(f'{W} [data-pl-open="location:SHELF-1"]') == "Hide the rest"
    _press(page, '[data-pl-group="location:SHELF-1"] .fcc-pl-gsub [data-pl-set="1"]')
    assert _n(page, "location:SHELF-1") == "×1"
    assert _gown(page, "location:SHELF-1") == "· all 2 print"
    assert page.locator(f'{W} [data-pl-open="location:SHELF-1"]').count() == 0
    # Show every label opens every line: a label at ×0 drawn dimmed, a place's own label at ×0
    # still folded into its line (answer 5).
    _press(page, '[data-pl-leave="location:BOX-1"]')
    assert page.inner_text(f"{W} [data-pl-every]") == "Show every label (6)"
    _press(page, "[data-pl-every]")
    assert _n(page, "slot:BOX-1:1") == "×0" and _n(page, "location:BOX-1") is None
    assert "fcc-pl-off" in page.evaluate(
        "document.querySelector('#fcc-place-labels [data-pl-pic=\"location:BOX-1|1\"]').closest('figure').className")
    assert "Its own label isn't printed" in page.inner_text(f'{W} [data-pl-group="location:BOX-1"] .fcc-pl-gsub')
    assert page.inner_text(f"{W} [data-pl-every]") == "Show only what prints"
    assert "Showing every label (6): 3 labels print." in page.inner_text(f"{W} .fcc-pl-intro")
    # What SHELF-1 is part of: the Room above it, its label added there.
    page.click(f"{W} [data-pl-ups] summary")
    _press(page, '[data-pl-group="location:ROOM-1"] [data-pl-set="1"]')
    assert _n(page, "location:ROOM-1") == "×1"
    assert page.evaluate("document.querySelector('#fcc-place-labels [data-pl-ups]').open") is True
    assert _foot(page).startswith("Prints 4 labels: its own label, ")
    _no_errors(page)


def test_add_queues_the_plan_whole_with_its_counts_and_closes(board):
    page = board.page
    _open(page)
    _step(page, "location:SHELF-1-S2")
    _press(page, '[data-pl-leave="location:BOX-1"]')
    _press(page, "[data-pl-main]")
    _closed(page)
    sent = {"location:ROOM-1": 0, "location:SHELF-1": 0, "location:SHELF-1-S1": 1, "location:BOX-1": 0,
            "slot:BOX-1:1": 0, "slot:BOX-1:2": 0, "location:SHELF-1-S2": 2}
    assert _posts(page, "/api/state/queue/add") == [{"items": [{"id": "SHELF-1", "type": "location", "display": "Shelf",
                                                                "mode": "set", "counts": sent}]}]
    assert _counts("SHELF-1") == sent                       # FCC holds what the window showed
    assert page.evaluate("window.labelSets['SHELF-1'].prints") == 3
    assert page.evaluate("window.labelQueue.map((i) => i.id)") == ["SHELF-1"]
    assert {"msg": "Added SHELF-1's 3 labels to the print queue.", "type": "success", "ms": 4000} in \
        page.evaluate("window.__toasts")
    _no_errors(page)


def test_cancel_queues_nothing(board):
    page = board.page
    _open(page)
    _step(page, "location:SHELF-1-S2")
    _press(page, "[data-pl-cancel]")
    _closed(page)
    assert _all_posts(page) == [] and _queued() == []


def test_spools_filed_there_are_offered_folded_and_follow_the_place_into_the_queue(board):
    page = board.page
    board.contents.update(SPOOLS)
    _open(page)
    page.wait_for_selector(f"{W} .fcc-pl-spools")
    head = page.inner_text(f"{W} .fcc-pl-spools > .fcc-pl-ghead")
    assert "SHELF-1's spools (3)" in head and "none print · 1 needs a new label" in head
    assert [_n(page, f"spool:{i}") for i in (57, 58, 60, 61, 62)] == [None] * 5     # folded
    _press(page, "[data-pl-flagged]")
    assert _n(page, "spool:57") == "×1" and _n(page, "spool:58") is None
    assert "🏷️ needs a new label" in page.inner_text(f'{W} .fcc-pl-spools figure:has([data-pl-key="spool:57"])')
    assert page.locator(f"{W} [data-pl-flagged]").count() == 0
    assert _foot(page) == "Prints 6 labels: 2 Sections, 1 Dryer Box, 2 Slots and 1 spool label"
    _press(page, "[data-pl-spools]")
    lines = page.locator(f"{W} .fcc-pl-spgroup > .fcc-pl-ghead").all_inner_texts()
    assert len(lines) == 2 and "1 of 2 print" in lines[0] and "· 1 spool" in lines[1]
    _press(page, '[data-pl-spadd="SHELF-1-S2"]')
    assert _n(page, "spool:60") == "×1"
    _press(page, "[data-pl-main]")
    _closed(page)
    items = _posts(page, "/api/state/queue/add")[0]["items"]
    assert [(i["type"], i["id"]) for i in items] == [("location", "SHELF-1"), ("spool", 57), ("spool", 60)]
    assert items[1] == {"id": 57, "type": "spool", "display": "#57 Example PLA (Blue)"}
    assert _queued() == [("location", "SHELF-1"), ("spool", 57), ("spool", 60)]
    # Its spool labels are flagged for the 🏷️ Label Backlog, as every door that queues one does.
    assert _posts(page, "/api/print_queue/set_flags") == [{"items": [{"id": 57, "type": "spool"},
                                                                     {"id": 60, "type": "spool"}]}]
    assert any(t["msg"] == "Added SHELF-1's 7 labels to the print queue." for t in page.evaluate("window.__toasts"))


def test_spools_that_couldnt_be_read_say_so_and_offer_another_try(board, monkeypatch):
    page = board.page
    monkeypatch.setattr(routes_locations, "contents_batch",
                        lambda ids, spools=None: {"read_ok": False, "read_error": "timeout", "contents": {}})
    _open(page)
    page.wait_for_selector(f"{W} [data-pl-spools-again]")
    assert "FCC couldn't read the spools filed here" in page.inner_text(f"{W} .fcc-pl-spools")
    board_contents = {"SHELF-1-S2": SPOOLS["SHELF-1-S2"]}
    monkeypatch.setattr(routes_locations, "contents_batch", lambda ids, spools=None: {
        "read_ok": True, "read_error": None, "contents": {i: board_contents.get(i, []) for i in ids}})
    _press(page, "[data-pl-spools-again]")
    page.wait_for_function("() => (document.querySelector('#fcc-place-labels .fcc-pl-spools') || {}).innerText"
                           " && document.querySelector('#fcc-place-labels .fcc-pl-spools').innerText.includes('(1)')")
    _no_errors(page)


def test_print_now_shows_only_with_a_label_printer_and_follows_the_label_print_setting(board):
    page = board.page
    page.evaluate("(p) => { window.__printers = p; }", PRINTERS[:1])
    _open(page)
    # Queue first (the setting's default): Add is the main button, Print now beside it.
    assert page.inner_text(f"{W} [data-pl-main]") == "🖨️ Add 5 labels to the queue"
    assert page.inner_text(f"{W} [data-pl-now]") == "🖨️ Print 5 labels now"
    assert "btn-outline-warning" in page.get_attribute(f"{W} [data-pl-now]", "class")
    _press(page, "[data-pl-cancel]")
    _closed(page)
    page.evaluate("() => localStorage.setItem('fcc.labels.printButton', 'Print the label at once')")
    _open(page)
    assert page.inner_text(f"{W} [data-pl-main]") == "🖨️ Print 5 labels now"
    assert page.inner_text(f"{W} [data-pl-add]") == "Add to the queue"
    _press(page, "[data-pl-main]")
    _closed(page)
    page.wait_for_function("() => window.__jobPosts.length === 1")
    assert page.evaluate("window.__jobPosts") == [{"printer": "p1", "keys": ["location:SHELF-1"]}]
    assert _queued() == [("location", "SHELF-1")]
    page.wait_for_function("() => window.__toasts.some((t) => t.msg === "
                           "\"Printing SHELF-1's 5 labels on “Computer room”.\")")
    _no_errors(page)


def test_a_place_queued_meanwhile_is_refused_in_words_and_the_window_stays(board, client):  # noqa: F811
    page = board.page
    _open(page)
    _step(page, "location:SHELF-1-S2")
    _queue_shelf(client)                           # another window queues SHELF-1 meanwhile
    _press(page, "[data-pl-main]")
    page.wait_for_function("() => !document.querySelector('#fcc-place-labels [data-pl-notice]').hidden")
    words = ("SHELF-1 is in the print queue already (added from another window), so nothing was added. "
             "Open it from 🛒 Queue to change its labels.")
    assert page.inner_text(f"{W} [data-pl-notice]") == words
    assert page.locator(W).count() == 1 and _n(page, "location:SHELF-1-S2") == "×2"
    assert {"msg": words, "type": "warning", "ms": 7000} in page.evaluate("window.__toasts")
    assert _queued() == [("location", "SHELF-1")]
    assert not print_queue_store.location("location:SHELF-1").get("counts")     # the other window's, at its defaults
    _no_errors(page)


# --- a place the queue holds -------------------------------------------------------------------


def test_a_queued_place_opens_live_each_change_goes_to_fcc_at_once_and_done_closes_it(board, client):  # noqa: F811
    page = board.page
    _queue_shelf(client)
    _read_queue(page)
    _open(page)
    assert page.inner_text(f"{W} [data-pl-main]") == "Done"
    assert page.locator(f"{W} [data-pl-add]").count() == 0 and page.locator(f"{W} [data-pl-cancel]").count() == 0
    _step(page, "location:SHELF-1-S2")
    page.wait_for_function("() => window.labelSets['SHELF-1'].prints === 6")
    # One more of what FCC holds, never the count this page drew (the review of 70d.1).
    assert _posts(page, "/api/state/queue/copies") == [{"key": "location:SHELF-1", "member": "location:SHELF-1-S2", "add": 1}]
    assert _posts(page, "/api/state/queue/counts") == []
    assert _counts("SHELF-1")["location:SHELF-1-S2"] == 2
    assert _n(page, "location:SHELF-1-S2") == "×2"
    _press(page, "[data-pl-defaults]")
    page.wait_for_function("() => window.labelSets['SHELF-1'].prints === 5")
    assert not print_queue_store.location("location:SHELF-1").get("counts")
    _press(page, "[data-pl-main]")
    _closed(page)
    assert _posts(page, "/api/state/queue/add") == []
    _no_errors(page)


def test_a_queued_place_taken_off_the_queue_elsewhere_says_so_and_changes_nothing(board, client):  # noqa: F811
    page = board.page
    _queue_shelf(client)
    _read_queue(page)
    _open(page)
    assert client.post("/api/state/queue/remove", json={"keys": ["location:SHELF-1"]}).status_code == 200
    page.evaluate("() => loadQueue()")
    page.wait_for_function("() => !document.querySelector('#fcc-place-labels [data-pl-notice]').hidden")
    assert page.inner_text(f"{W} [data-pl-notice]") == \
        "SHELF-1 isn't in the print queue any more, so this window changes nothing."
    assert page.locator(f'{W} [data-pl-step="1"][data-pl-key="location:SHELF-1-S2"]').is_disabled()
    _no_errors(page)


# --- a label taken to ×0, and a button its own press takes away -----------------------------------

def _focus(page):
    """What has the keyboard: a − or + with its label, a line of the window, the main button."""
    return page.evaluate("""() => { const a = document.activeElement;
        if (!a || a === document.body) return 'the page';
        if (a.dataset.plStep) return [a.dataset.plStep, a.dataset.plKey];
        if (a.hasAttribute('data-pl-main')) return 'the main button';
        if (a.dataset.plGroup) return ['line', a.dataset.plGroup];
        return a.outerHTML.slice(0, 120); }""")


def _minus(key):
    return f'{W} [data-pl-step="-1"][data-pl-key="{key}"]'


def test_a_label_taken_to_0_stays_in_its_place_with_the_keyboard_on_its_minus(board):
    """A line shows what prints: a label stepped down to ×0 vanished from it, and the keyboard
    went to the main button, so one press too many on − added the labels to the queue (or, with
    a label printer, printed them)."""
    page = board.page
    _open(page)
    page.locator(_minus("location:SHELF-1-S2")).focus()
    page.keyboard.press("Enter")
    assert _n(page, "location:SHELF-1-S2") == "×0"
    assert _focus(page) == ["-1", "location:SHELF-1-S2"]
    page.keyboard.press("Enter")
    page.keyboard.press("Space")
    assert _n(page, "location:SHELF-1-S2") == "×0" and _focus(page) == ["-1", "location:SHELF-1-S2"]
    assert _foot(page) == "Prints 4 labels: 1 Section, 1 Dryer Box and 2 Slots"
    assert _all_posts(page) == [] and _queued() == []
    # + beside it puts it straight back; the line folds it again only when asked to.
    _step(page, "location:SHELF-1-S2")
    assert _n(page, "location:SHELF-1-S2") == "×1"
    _no_errors(page)


def test_a_double_click_on_minus_lowers_only_its_own_label(board):
    page = board.page
    _open(page)
    page.locator(_minus("location:BOX-1")).dblclick()
    assert [_n(page, k) for k in ("location:BOX-1", "slot:BOX-1:1", "slot:BOX-1:2")] == ["×0", "×1", "×1"]
    _no_errors(page)


def test_plus_at_10_keeps_the_keyboard_and_changes_nothing_more(board):
    page = board.page
    _open(page)
    page.locator(f'{W} [data-pl-step="1"][data-pl-key="slot:BOX-1:1"]').focus()
    for _ in range(12):
        page.keyboard.press("Enter")
    assert _n(page, "slot:BOX-1:1") == "×10" and _focus(page) == ["1", "slot:BOX-1:1"]
    assert _all_posts(page) == []
    _no_errors(page)


def _at(page):
    """The label the keyboard is on and which of its buttons: ("location:SHELF-1-S1", "+")."""
    return tuple(page.evaluate("""() => { const a = document.activeElement;
        return a && a.dataset && a.dataset.plStep ? [a.dataset.plKey, a.dataset.plStep === '1' ? '+' : '−'] : [a && a.id || a && a.className || '', '']; }"""))


def test_the_arrows_go_from_label_to_label_on_the_same_button(board):
    """The standing order for new windows: arrows move, Enter presses. A place with a dozen
    labels was two dozen Tabs."""
    page = board.page
    page.set_viewport_size({"width": 1300, "height": 900})
    _open(page)
    _press(page, "[data-pl-every]")
    # Every + drawn, in order, with where it is.
    plus = page.evaluate("""() => Array.from(document.querySelectorAll('#fcc-place-labels [data-pl-step="1"]'))
        .filter((b) => b.getClientRects().length)
        .map((b) => { const r = b.getBoundingClientRect(); return [b.dataset.plKey, r.left, r.top]; })""")
    keys = [k for k, _, _ in plus]
    assert len(keys) >= 4, keys
    # From the window itself, ↓ goes to the first label's +.
    page.evaluate("() => document.querySelector('#fcc-place-labels .fcc-pl-panel').focus()")
    page.keyboard.press("ArrowDown")
    assert _at(page) == (keys[0], "+")
    for k in keys[1:]:
        page.keyboard.press("ArrowRight")
        assert _at(page) == (k, "+")
    # At the last one → stays put, and ← goes back.
    page.keyboard.press("ArrowRight")
    assert _at(page) == (keys[-1], "+")
    page.keyboard.press("ArrowLeft")
    assert _at(page) == (keys[-2], "+")
    # ↑ and ↓: the row above or below, the label nearest under or over it.
    rows = sorted({round(t) for _, _, t in plus})
    assert len(rows) >= 2, plus
    first = [p for p in plus if round(p[2]) == rows[0]]
    second = [p for p in plus if round(p[2]) == rows[1]]
    page.evaluate("(k) => document.querySelector(`#fcc-place-labels [data-pl-step=\"1\"][data-pl-key=\"${k}\"]`).focus()", first[0][0])
    page.keyboard.press("ArrowUp")
    assert _at(page) == (first[0][0], "+"), "the top row: ↑ stays put"
    page.keyboard.press("ArrowDown")
    assert _at(page) == (min(second, key=lambda p: abs(p[1] - first[0][1]))[0], "+")
    # Tab's − keeps to the −, and Enter there takes one off that label alone.
    page.evaluate("(k) => document.querySelector(`#fcc-place-labels [data-pl-step=\"-1\"][data-pl-key=\"${k}\"]`).focus()", keys[0])
    page.keyboard.press("ArrowRight")
    assert _at(page) == (keys[1], "−")
    # An arrow changes no count, and Enter presses the button the keyboard is on.
    before = {k: _n(page, k) for k in keys}
    page.evaluate("(k) => document.querySelector(`#fcc-place-labels [data-pl-step=\"1\"][data-pl-key=\"${k}\"]`).focus()", keys[0])
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    assert {k: _n(page, k) for k in keys} == dict(before, **{keys[1]: f"×{int(before[keys[1]][1:]) + 1}"})
    _no_errors(page)


def test_a_button_its_press_takes_away_leaves_the_keyboard_on_its_line(board):
    """Leave these out and Back to the defaults go once pressed: the keyboard went to the main
    button, where a double press's second Enter added the labels to the queue."""
    page = board.page
    _open(page)
    page.locator(f'{W} [data-pl-leave="location:BOX-1"]').focus()
    page.keyboard.press("Enter")
    assert _gown(page, "location:BOX-1") == "· none print" and _n(page, "location:BOX-1") is None
    assert _focus(page) == ["line", "location:BOX-1"]
    page.keyboard.press("Enter")
    page.keyboard.press("Space")
    assert page.locator(W).count() == 1 and _all_posts(page) == []
    page.keyboard.press("Tab")                      # Tab goes on from there
    assert page.evaluate("document.activeElement.getAttribute('data-pl-open')") == "location:BOX-1"
    page.locator(f"{W} [data-pl-defaults]").focus()
    page.keyboard.press("Enter")
    assert _foot(page) == "Prints 5 labels: 2 Sections, 1 Dryer Box and 2 Slots"
    assert _focus(page) == ["line", "top"]
    page.keyboard.press("Enter")
    assert page.locator(W).count() == 1 and _all_posts(page) == [] and _queued() == []
    # ＋ Add it turns into the label's own − ×1 +: the keyboard stays with it.
    page.locator(f'{W} [data-pl-open="location:SHELF-1"]').click()
    page.locator(f'{W} [data-pl-group="location:SHELF-1"] .fcc-pl-gsub [data-pl-set="1"]').focus()
    page.keyboard.press("Enter")
    assert _n(page, "location:SHELF-1") == "×1" and _focus(page) == ["line", "location:SHELF-1"]
    _no_errors(page)


def test_a_label_another_queued_place_prints_too_says_so(board, client):  # noqa: F811
    """70c's queue rows said it, and 70d.1 took them away: a label two queued places count prints
    with each of them. Said live, and in a plan for a place not queued yet."""
    page = board.page
    r = client.post("/api/state/queue/add", json={"items": [{"id": "BOX-1", "type": "location", "display": "Box",
                                                             "mode": "set"}]})
    assert r.status_code == 200, r.get_json()

    def also():
        return page.evaluate("""() => Array.from(document.querySelectorAll('#fcc-place-labels figure')).map((f) => {
            const a = f.querySelector('.fcc-pl-also');
            return [f.querySelector('[data-pl-step="1"]').dataset.plKey, a ? a.textContent : '']; })""")

    page.evaluate("() => loadQueue()")
    page.wait_for_function("() => window.labelQueue.length === 1")
    _open(page)                                      # a plan: SHELF-1 isn't queued
    want = "also ×1 with BOX-1's labels"
    assert also() == [["location:SHELF-1-S2", ""], ["location:SHELF-1-S1", ""], ["location:BOX-1", want],
                      ["slot:BOX-1:1", want], ["slot:BOX-1:2", want]]
    _press(page, "[data-pl-cancel]")
    _closed(page)
    _queue_shelf(client)
    page.evaluate("() => loadQueue()")
    page.wait_for_function("() => window.labelQueue.length === 2")
    page.evaluate("() => window.readLabelSets()")
    page.wait_for_function("() => window.labelSets && window.labelSets['SHELF-1'] && window.labelSets['BOX-1']")
    _open(page)                                      # live
    assert also() == [["location:SHELF-1-S2", ""], ["location:SHELF-1-S1", ""], ["location:BOX-1", want],
                      ["slot:BOX-1:1", want], ["slot:BOX-1:2", want]]
    # BOX-1's own count changed meanwhile: the note follows it.
    r = client.post("/api/state/queue/counts", json={"key": "location:BOX-1", "counts": {"location:BOX-1": 3}})
    assert r.status_code == 200, r.get_json()
    page.evaluate("() => loadQueue()")
    page.evaluate("() => window.readLabelSets()")
    page.wait_for_function("() => document.querySelector('#fcc-place-labels').textContent.includes('also ×3 with')")
    _no_errors(page)


# --- the location window's door (70d.3) ---------------------------------------------------------


def test_the_location_windows_print_labels_opens_its_window_as_a_plan_or_as_queued(board, client):  # noqa: F811
    """The location window's one 🖨️ Print labels… (answer 6) opens the window for the place it
    shows: a plan at its defaults, or the queue's own entry, with Done, when the queue holds it;
    closed, the keyboard is back on the button."""
    page = board.page
    page.evaluate("() => { document.getElementById('manage-loc-id').value = 'SHELF-1'; }")
    btn = page.locator("#manage-print-labels")
    assert btn.inner_text() == "🖨️ Print labels…"
    btn.click()
    page.wait_for_function("() => !!document.querySelector('#fcc-place-labels [data-pl-main]')")
    assert page.inner_text(f"{W} [data-pl-main]") == "🖨️ Add 5 labels to the queue"
    page.keyboard.press("Escape")
    _closed(page)
    assert page.evaluate("document.activeElement && document.activeElement.id") == "manage-print-labels"
    _queue_shelf(client)
    _read_queue(page)
    page.wait_for_timeout(750)          # a press sooner is the second of a double click, which the window shields
    btn.click()
    page.wait_for_function("() => !!document.querySelector('#fcc-place-labels [data-pl-main]')")
    assert page.inner_text(f"{W} [data-pl-main]") == "Done"
    assert _all_posts(page) == []
    _no_errors(page)


# --- around it --------------------------------------------------------------------------------


def test_a_scan_closes_it_and_goes_on(board):
    page = board.page
    _open(page)
    page.evaluate("() => window.closePlaceLabelsForScan()")
    _closed(page)
    src = (MODULES / "inv_cmd.js").read_text(encoding="utf-8")
    at = src.index("window.closePlaceLabelsForScan()")
    assert src.index("window.closeLabelPrintForScan()") < at < src.index("const auditRefusal = state.auditActive")


def test_escape_closes_it_and_a_second_window_doesnt_open_over_it(board):
    page = board.page
    _open(page)
    assert page.evaluate("() => window.openPlaceLabels({ id: 'CART-1' })") is False
    page.keyboard.press("Escape")
    _closed(page)
    _open(page, "CART-1")
    assert page.inner_text(f"{W} #fcc-pl-title") == "📍 CART-1's labels"


def test_it_is_readable(board):
    page = board.page
    board.contents.update(SPOOLS)
    _open(page)
    page.wait_for_selector(f"{W} .fcc-pl-spools")
    _press(page, "[data-pl-every]")
    _press(page, "[data-pl-spools]")
    _press(page, '[data-pl-spopen="SHELF-1-S1"]')
    page.click(f"{W} [data-pl-ups] summary")
    assert contrast_offenders(page.locator(f"{W} .fcc-pl-panel")) == []


def test_on_a_phone_two_labels_to_a_line_and_the_main_button_under_the_others(board):
    page = board.page
    page.set_viewport_size({"width": 390, "height": 844})
    _open(page)
    cols = page.evaluate("getComputedStyle(document.querySelector('#fcc-place-labels "
                         "[data-pl-group=\"location:BOX-1\"] .fcc-pl-tiles')).gridTemplateColumns.split(' ').length")
    assert cols == 2
    assert page.inner_text(f"{W} [data-pl-main]") == "🖨️ Add 5 to the queue"
    main = page.locator(f"{W} [data-pl-main]").bounding_box()
    cancel = page.locator(f"{W} [data-pl-cancel]").bounding_box()
    foot = page.locator(f"{W} [data-pl-foot]").bounding_box()
    assert main["y"] > cancel["y"] + cancel["height"] - 1          # under the others
    assert main["width"] > foot["width"] * 0.85                     # the whole line
    panel = page.locator(f"{W} .fcc-pl-panel").bounding_box()
    assert panel["x"] >= 0 and panel["x"] + panel["width"] <= 390
