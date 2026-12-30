"""Group 70c, the page half: a queued location is a label set (Derek, 2026-12-19), as the one
print queue window shows it since Group 70d.1.

- 🛒 Queue (inv_print_queue.js): a queued place is one row under Places, its summary line in
  FCC's own words, dimmed only when it prints nothing, with ✏️ Choose labels… (the place's own
  window, live: inv_place_labels.js, whose own tests are test_place_labels_page_70d.py), one
  tick for all its labels, and each label in the preview. A location reads as its ID with its
  name under it on a desktop (T) and "ID — name" on a phone (W); ❌ asks first, on a place and
  on a single label, opening on Cancel (answer 4).
- A place's 🖨️ queues and prints nothing by itself: it opens the place's window (70d.3).
- ⚙️ Settings' 📍 Location label defaults: the kinds as a small tree (a2), a pick applying at
  once, a scan's letters picking nothing.
- Edit Location's 📍 Label default (L1): the location's own default, saying what its kind
  does, and its slots' only while it has slots; "📍 Every kind's default…" opens the list
  over it.

Hermetic, and the page and the server together: the REAL page modules in `isolated_page`
(print_queue_page_harness.py), whose fetch reaches FCC's REAL routes through Flask's test
client (Playwright's expose_function: no network), on the made-up places, config and print
queue store of test_location_label_sets_70c.py. So it runs under --offline, and a field the
page reads that the server doesn't send fails here.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import config_loader
import label_sets
import print_queue_store
from conftest import contrast_offenders
from print_queue_page_harness import (GLOBAL_CSS, GO, INLINE, LIST, MODAL_STAND_IN, MODULES, PLACE_WINDOW, PREVIEW,
                                      QUEUE_MODULES, REMOVE_CONFIRM, SERVER_FETCH, WINDOW, choose, counts_of as _counts,
                                      drawn, flask_server, groups_drawn, open_queue, pick, row, server_page_html, tick)
from test_location_label_sets_70c import client, places, queue  # noqa: F401  (fixtures)

SHELF = row("location:SHELF-1")
BOX = row("location:BOX-1")
KINDS = "#config-label-sets"
OVERLAY = "#fcc-label-set-kinds"


@pytest.fixture
def board(isolated_page, client, places, queue, monkeypatch):  # noqa: F811
    rows, cfg = places
    written = []

    def write(change):
        changes = change(dict(cfg))
        written.append(dict(changes))
        cfg.update(changes)
        return True, None

    monkeypatch.setattr(config_loader, "_write_merged_config", write)

    page = isolated_page
    page.expose_function("__fccServer", flask_server(client))
    page.set_content(server_page_html())
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    page.evaluate(SERVER_FETCH)
    for name in QUEUE_MODULES:
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("() => { window.showToast = (msg, type, ms) => window.__toasts.push({ msg, type, ms }); }")
    page.evaluate(MODAL_STAND_IN)
    return SimpleNamespace(page=page, rows=rows, cfg=cfg, written=written, client=client)


def _queue_place(board, lid, mode="set"):
    """`lid` queued with `mode`, as an older page's press or a plan's Add does, and in the page's
    own list of FCC's queue."""
    r = board.client.post("/api/state/queue/add", json={"items": [
        {"id": lid, "type": "location", "display": "Location: " + lid, "mode": mode}]})
    assert r.status_code == 200, r.get_json()
    _read_queue(board.page, "location:" + lid)


def _read_queue(page, key):
    """The page reads FCC's queue, as its 2 s poll does, and holds `key`."""
    page.evaluate("() => loadQueue()")
    page.wait_for_function("(k) => window.labelQueue.some((i) => `${i.type || 'spool'}:${i.id}` === k)", arg=key)


def _line(page, lid):
    """A queued place's line under its name, once FCC's view of it is in."""
    sel = row("location:" + lid) + " .fcc-pq-sum"
    page.wait_for_selector(sel)
    return page.locator(sel).inner_text()


def _line_is(page, lid, words):
    page.wait_for_function("([s, w]) => { const e = document.querySelector(s); return !!e && e.textContent === w; }",
                           arg=[row("location:" + lid) + " .fcc-pq-sum", words])


def _reqs(page, method, url):
    return [r["body"] for r in page.evaluate("window.__req") if r["method"] == method and r["u"] == url]


def _posts(page):
    return [r["u"] for r in page.evaluate("window.__req") if r["method"] == "POST"]


def _view(lid):
    return label_sets.views(print_queue_store.snapshot()[0])[lid]


def _no_errors(page):
    assert page.evaluate("window.__errors") == []


# The place's window, as its row's ✏️ Choose labels… opens it.

def _choose(page, lid):
    page.locator(choose("location:" + lid)).click()
    page.wait_for_selector(PLACE_WINDOW + " [data-pl-main]")


def _step(lid_key, add):
    return f'{PLACE_WINDOW} [data-pl-step="{add}"][data-pl-key="{lid_key}"]'


def _n(page, key):
    """A label's count in the place's window, None while its picture isn't drawn."""
    return page.evaluate("""(k) => { const b = Array.from(document.querySelectorAll('#fcc-place-labels [data-pl-step="1"]'))
        .find((x) => x.dataset.plKey === k); return b ? b.closest('figure').querySelector('.fcc-pl-n').textContent : null; }""",
                         key)


def _done(page):
    page.locator(PLACE_WINDOW + " [data-pl-done]").click()
    page.wait_for_selector(PLACE_WINDOW, state="detached")


def _keyboard_on(page):
    """The row and the button of it that have the keyboard: [key, its data- name]."""
    return page.evaluate("""() => { const a = document.activeElement; const r = a && a.closest('[data-queue-key]');
        const d = a && ['data-pq-choose', 'data-queue-remove', 'data-pq-pick', 'data-pq-tick'].find((n) => a.hasAttribute(n));
        return [r && r.dataset.queueKey, d || (a && a.outerHTML.slice(0, 80))]; }""")


# --- 🛒 Queue: a place --------------------------------------------------------------------

def test_a_queued_place_is_one_row_saying_what_prints(board):
    """70c drew a set as a row that unfolded to its labels: its labels are in its own window now
    (its lines, the places it is part of and each label's − ×N +:
    test_place_labels_page_70d.py::test_a_place_opens_as_a_plan_on_what_prints_by_default)."""
    page = board.page
    _queue_place(board, "SHELF-1")
    open_queue(page, 1)
    view = _view("SHELF-1")
    assert view["prints"] == 5
    assert groups_drawn(page) == [["Places (1)", ["location:SHELF-1"]]]
    assert _line(page, "SHELF-1") == view["summary"]
    # No − ×N + on its row (Derek's (b) at 70c's picture walk: its own label's ×0 there read as
    # the whole set's count), and it isn't dimmed: it prints, though its own label is at ×0.
    assert _counts("SHELF-1")["location:SHELF-1"] == 0
    assert page.locator(SHELF + " .fcc-queue-copy-n").count() == 0
    assert page.locator(SHELF + " [data-queue-copies]").count() == 0
    assert page.locator(choose("location:SHELF-1")).inner_text() == "✏️ Choose labels…"
    assert page.locator(SHELF).get_attribute("data-pq-nothing") is None
    assert page.locator(GO).inner_text() == "🖨️ Print 5 labels"
    assert _posts(page) == []
    _no_errors(page)


def test_a_places_view_read_while_the_window_fades_in_is_drawn_once_it_is_shown(board):
    """Bootstrap puts `show` on the window only once its backdrop has faded in: a set's view
    read meanwhile was kept and never drawn, and its later reads, unchanged, drew nothing (the
    picture walk on dev: "Reading what its label set prints…" for good)."""
    page = board.page
    _queue_place(board, "SHELF-1")
    # The window starts opening; the place's view lands before Bootstrap shows it.
    page.evaluate("""() => document.getElementById('queueModal')
        .dispatchEvent(new Event('show.bs.modal', { bubbles: true }))""")
    assert page.evaluate("() => !(window.labelSets && window.labelSets['SHELF-1'])")
    page.evaluate("() => window.readLabelSets()")
    page.wait_for_function("() => window.labelSets && window.labelSets['SHELF-1']")
    # Its later reads change nothing: only what the page holds can draw it.
    page.evaluate("""() => { const m = document.getElementById('queueModal'); m.classList.add('show');
        m.dispatchEvent(new Event('shown.bs.modal', { bubbles: true })); }""")
    assert page.locator(SHELF + " .fcc-pq-sum").inner_text() == _view("SHELF-1")["summary"]
    assert page.locator(SHELF + " .fcc-pq-wait").count() == 0
    _no_errors(page)


def test_each_label_of_a_queued_place_steps_its_own_count_through_fcc_and_its_row_follows(board):
    """The counts are in the place's window (its own keyboard and count rules:
    test_place_labels_page_70d.py); held here: each change goes to FCC as that label's own, the
    queue's row under the window follows FCC's answer, and Done gives the keyboard back to the
    row's button, drawn again meanwhile."""
    page = board.page
    _queue_place(board, "SHELF-1")
    open_queue(page, 1)
    _line(page, "SHELF-1")
    _choose(page, "SHELF-1")
    # The Room it is part of, from ×0 to ×1.
    page.locator(PLACE_WINDOW + " [data-pl-ups] summary").click()
    page.locator(f'{PLACE_WINDOW} [data-pl-group="location:ROOM-1"] [data-pl-set="1"]').click()
    page.wait_for_function("() => window.labelSets['SHELF-1'].prints === 6")
    assert _n(page, "location:ROOM-1") == "×1" and _counts("SHELF-1")["location:ROOM-1"] == 1
    # A Section down to ×0 by the keyboard: dimmed, its − off, the keyboard still on it, so a
    # second Enter does nothing (the review of the 70 series: the keyboard went to its +, and
    # the next Enter raised it back to ×1).
    minus = _step("location:SHELF-1-S1", -1)
    page.locator(minus).focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.labelSets['SHELF-1'].prints === 5")
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    assert _n(page, "location:SHELF-1-S1") == "×0" and _counts("SHELF-1")["location:SHELF-1-S1"] == 0
    assert page.locator(minus).get_attribute("aria-disabled") == "true"
    assert "fcc-pl-off" in page.evaluate("(s) => document.querySelector(s).closest('figure').className", minus)
    assert page.evaluate("[document.activeElement.dataset.plStep, document.activeElement.dataset.plKey]") == [
        "-1", "location:SHELF-1-S1"]
    assert _reqs(page, "POST", "/api/state/queue/counts") == [
        {"key": "location:SHELF-1", "counts": {"location:ROOM-1": 1}}]
    assert _reqs(page, "POST", "/api/state/queue/copies") == [
        {"key": "location:SHELF-1", "member": "location:SHELF-1-S1", "add": -1}]
    # The row under the window says what prints now, in FCC's words, and so does Print.
    _line_is(page, "SHELF-1", _view("SHELF-1")["summary"])
    _done(page)
    assert _keyboard_on(page) == ["location:SHELF-1", "data-pq-choose"]
    drawn(page)
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 5 labels'", arg=GO)
    _no_errors(page)


def test_a_place_is_dimmed_only_when_it_prints_nothing(board):
    """Derek at 70c's picture walk, (b): its own label at ×0 dims nothing while others print."""
    page = board.page
    _queue_place(board, "BOX-1", "label")          # its own label ×1, its two slots ×0
    _queue_place(board, "SHELF-1")                 # its own label ×0, five others ×1
    open_queue(page, 2)
    _line(page, "BOX-1")
    ink = "(s) => getComputedStyle(document.querySelector(s + ' .fcc-q-id')).color"
    lit = page.evaluate(ink, BOX)
    assert page.locator(BOX).get_attribute("data-pq-nothing") is None
    assert page.locator(SHELF).get_attribute("data-pq-nothing") is None and page.evaluate(ink, SHELF) == lit
    _choose(page, "BOX-1")
    page.locator(_step("location:BOX-1", -1)).click()
    page.wait_for_function("(s) => document.querySelector(s).hasAttribute('data-pq-nothing')", arg=BOX)
    assert _view("BOX-1")["prints"] == 0
    assert page.evaluate(ink, BOX) != lit and page.evaluate(ink, SHELF) == lit
    assert _line(page, "BOX-1") == _view("BOX-1")["summary"]
    # One of its labels back at ×1: lit again.
    page.locator(_step("location:BOX-1", 1)).click()
    page.wait_for_function("(s) => !document.querySelector(s).hasAttribute('data-pq-nothing')", arg=BOX)
    assert page.evaluate(ink, BOX) == lit
    _no_errors(page)


def test_choose_labels_opens_the_places_window_once_and_gives_the_keyboard_back(board):
    """70c's ✏️ Change counts opened the set in its row; ✏️ Choose labels… opens the place's own
    window. A double click opens it once, its second press reaching nothing in it."""
    page = board.page
    _queue_place(board, "SHELF-1")
    open_queue(page, 1)
    _line(page, "SHELF-1")
    page.locator(choose("location:SHELF-1")).focus()
    page.keyboard.press("Enter")
    page.wait_for_selector(PLACE_WINDOW + " [data-pl-main]")
    assert page.locator(PLACE_WINDOW + " #fcc-pl-title").inner_text() == "📍 SHELF-1's labels"
    page.keyboard.press("Escape")
    page.wait_for_selector(PLACE_WINDOW, state="detached")
    assert page.locator(WINDOW).is_visible()       # only the window on top closed
    assert _keyboard_on(page) == ["location:SHELF-1", "data-pq-choose"]
    page.locator(choose("location:SHELF-1")).dblclick()
    page.wait_for_selector(PLACE_WINDOW + " [data-pl-main]")
    page.wait_for_timeout(300)
    assert page.locator(PLACE_WINDOW).count() == 1
    assert _posts(page) == [] and not print_queue_store.location("location:SHELF-1").get("counts")
    _no_errors(page)


def test_a_double_enter_on_choose_labels_opens_its_window_and_leaves_it_open(board):
    """The review of the 70 series, for the button this one took the place of (✏️ Change counts): a
    double Enter's second press did what the control it was handed to does. Here it would be Done."""
    page = board.page
    _queue_place(board, "SHELF-1")
    open_queue(page, 1)
    _line(page, "SHELF-1")
    page.locator(choose("location:SHELF-1")).focus()
    page.keyboard.press("Enter")
    page.wait_for_selector(PLACE_WINDOW + " [data-pl-main]")
    page.keyboard.press("Enter")
    page.wait_for_timeout(150)
    assert page.locator(PLACE_WINDOW).count() == 1, "the second press of a double Enter closed the window"
    page.wait_for_timeout(750)                     # a press after it is a person's next one
    page.locator(PLACE_WINDOW + " [data-pl-done]").focus()
    page.keyboard.press("Enter")
    page.wait_for_selector(PLACE_WINDOW, state="detached")
    _no_errors(page)


def test_a_double_enter_on_print_labels_queues_nothing(board):
    """The same for the location window's 🖨️ Print labels…, whose window opens as a plan: the
    second press lands on 🖨️ Add 5 labels to the queue (or 🖨️ Print 5 labels now)."""
    page = board.page
    page.evaluate("() => { document.getElementById('manage-loc-id').value = 'SHELF-1'; }")
    page.locator("#manage-print-labels").focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => !!document.activeElement && document.activeElement.hasAttribute('data-pl-main')")
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    assert _posts(page) == [], "the second press of a double Enter queued the place's labels"
    assert print_queue_store.snapshot()[0] == [] and page.locator(PLACE_WINDOW).count() == 1
    _no_errors(page)


def test_a_double_click_on_print_labels_queues_nothing(board):
    """Its window opens under the pointer: the second press of a double click reaches nothing in
    it, as from the print queue's ✏️ Choose labels… (Group 62.3's rule). The button is laid where
    the window's Add button opens."""
    page = board.page
    page.evaluate("() => { document.getElementById('manage-loc-id').value = 'SHELF-1'; }")
    page.locator("#manage-print-labels").click()
    page.wait_for_selector(PLACE_WINDOW + " .fcc-pl-spools")     # its spools' line is in: drawn whole
    at = page.locator(PLACE_WINDOW + " [data-pl-main]").bounding_box()
    page.keyboard.press("Escape")
    page.wait_for_selector(PLACE_WINDOW, state="detached")
    x, y = at["x"] + at["width"] / 2, at["y"] + at["height"] / 2
    page.evaluate("""([x, y]) => { const b = document.getElementById('manage-print-labels');
        b.style.cssText = `position:fixed;left:${x - 60}px;top:${y - 15}px;z-index:1`; }""", [x, y])
    page.wait_for_timeout(750)                     # past every shield of the presses above
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.up()
    page.wait_for_function("([x, y]) => { const e = document.elementFromPoint(x, y); return !!e && !!e.closest('[data-pl-main]'); }",
                           arg=[x, y])
    page.mouse.down(click_count=2)
    page.mouse.up(click_count=2)
    page.wait_for_timeout(300)
    assert _posts(page) == [], "the second press of a double click queued the place's labels"
    assert print_queue_store.snapshot()[0] == [] and page.locator(PLACE_WINDOW).count() == 1
    _no_errors(page)


@pytest.mark.parametrize("setting", ["Print the label at once", "Add the label to the print queue"])
def test_a_places_print_button_queues_and_prints_nothing_by_itself(board, setting):
    """Derek at 70c's picture walk: a place's labels are often many and are checked before they
    print, whatever This Browser's Label print buttons says. Since 70d.3 its 🖨️ opens its window
    (which of Add and Print now leads there follows the setting:
    test_place_labels_page_70d.py::test_print_now_shows_only_with_a_label_printer_and_follows_the_label_print_setting)."""
    page = board.page
    page.evaluate("(v) => localStorage.setItem('fcc.labels.printButton', v)", setting)
    assert page.evaluate("() => window.labelPrintsAtOnce()") is (setting == "Print the label at once")
    page.evaluate("() => window.labelPrintPress({ id: 'SHELF-1', type: 'location', display: 'Shelf' })")
    page.wait_for_selector(PLACE_WINDOW + " [data-pl-main]")
    assert page.locator(PLACE_WINDOW + " #fcc-pl-title").inner_text() == "📍 SHELF-1's labels"
    assert _posts(page) == [] and print_queue_store.snapshot()[0] == []
    _no_errors(page)


# Retired, 70c's test_a_label_another_entry_counts_says_so ("also ×1 in BOX-1's entry" on a set's
# nested row): the note is in the place's window now, pinned by
# test_place_labels_page_70d.py::test_a_label_another_queued_place_prints_too_says_so.


def test_x_asks_first_opening_on_cancel_on_a_place_and_on_a_single_label(board):
    page = board.page
    print_queue_store.add([{"id": 57, "type": "spool", "display": "#57 Prusament PLA"}])
    _queue_place(board, "SHELF-1")
    open_queue(page, 2)
    _line(page, "SHELF-1")
    spool = row("spool:57")
    # A single label: its words, and Cancel keeps it and gives the keyboard back to its ❌.
    page.locator(spool + " [data-queue-remove]").click()
    page.wait_for_selector(REMOVE_CONFIRM + " [data-dc='yes']")
    text = page.locator(REMOVE_CONFIRM).inner_text()
    assert "Take #57's label off the print queue?" in text and "Its label won't print." in text
    on_cancel = "() => !!document.activeElement && document.activeElement.dataset.dc === 'no'"
    page.wait_for_function(on_cancel)              # the overlay gives it the keyboard a task later
    page.keyboard.press("Escape")
    page.wait_for_selector(REMOVE_CONFIRM, state="detached")
    assert _keyboard_on(page) == ["spool:57", "data-queue-remove"]
    assert _reqs(page, "POST", "/api/state/queue/remove") == []
    # A place: its words name what it prints; the yes takes all of its labels off.
    page.wait_for_timeout(750)                     # past the last press's shield
    page.locator(SHELF + " [data-queue-remove]").click()
    page.wait_for_selector(REMOVE_CONFIRM + " [data-dc='yes']")
    page.wait_for_function(on_cancel)
    text = page.locator(REMOVE_CONFIRM).inner_text()
    assert "Take SHELF-1's labels off the print queue?" in text
    assert f"None of its labels will print ({_view('SHELF-1')['summary']})." in text
    page.locator(REMOVE_CONFIRM + " [data-dc='yes']").click()
    page.wait_for_selector(SHELF, state="detached")
    assert _reqs(page, "POST", "/api/state/queue/remove") == [{"keys": ["location:SHELF-1"]}]
    assert [f"{i['type']}:{i['id']}" for i in print_queue_store.snapshot()[0]] == ["spool:57"]
    assert groups_drawn(page) == [["Spools (1)", ["spool:57"]]]     # gone, never kept as ✓ printed
    _no_errors(page)


def test_a_location_reads_as_its_id_and_name_on_a_desktop_and_id_dash_name_on_a_phone(board):
    page = board.page
    page.evaluate("(rows) => { state.allLocations = rows; }", [dict(r) for r in board.rows])
    _queue_place(board, "SHELF-1")
    open_queue(page, 1)
    _line(page, "SHELF-1")
    shown = "(sel) => getComputedStyle(document.querySelector(sel)).display"
    assert page.evaluate(shown, SHELF + " .fcc-q-w") == "none"
    assert page.locator(SHELF + " .fcc-q-t .fcc-q-id").inner_text() == "SHELF-1"
    assert page.locator(SHELF + " .fcc-q-t .fcc-q-sub").inner_text() == "Shelf"
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_function(f"() => getComputedStyle(document.querySelector('{SHELF} .fcc-q-t')).display === 'none'")
    # The window draws itself again for a phone a moment after the resize (its preview goes).
    page.wait_for_function("(s) => document.querySelector(s).hidden === true", arg=PREVIEW)
    assert page.locator(SHELF + " .fcc-q-w").inner_text() == "SHELF-1 — Shelf"
    # Its buttons are a line of their own under its words, ❌ at the right.
    words = page.locator(pick("location:SHELF-1")).bounding_box()
    btns = page.locator(SHELF + " .fcc-q-btnrow").bounding_box()
    line = page.locator(SHELF + " .fcc-pq-row-main").bounding_box()
    x = page.locator(SHELF + " [data-queue-remove]").bounding_box()
    assert btns["y"] >= words["y"] + words["height"] - 1
    assert x["x"] + x["width"] >= line["x"] + line["width"] - 1
    assert x["x"] + x["width"] <= 390
    _no_errors(page)


def test_a_queued_places_name_is_the_one_fcc_answers_with_it(board):
    """FCC's view of a queued place carries its name (label_sets.view), as 70c's rows read it:
    a page whose list of locations isn't read yet, or is older, names it all the same."""
    page = board.page
    _queue_place(board, "SHELF-1")
    open_queue(page, 1)
    _line(page, "SHELF-1")
    assert [m["name"] for m in _view("SHELF-1")["members"] if m["key"] == "location:SHELF-1"] == ["Shelf"]
    assert page.locator(SHELF + " .fcc-q-id").inner_text() == "SHELF-1"
    assert page.locator(SHELF + " .fcc-q-sub").all_inner_texts() == ["Shelf"]
    _no_errors(page)


# Retired, 70c's test_print_location_label_queues_its_own_label_and_pressed_again_adds_one: Print
# Location Label and Print its label set are gone (70d.3, one 🖨️ Print labels…). Only its own
# label, Add, and a place queued already opening live:
# test_place_labels_page_70d.py::test_its_quick_changes_change_only_the_plan_and_back_to_the_defaults_undoes_them,
# ::test_add_queues_the_plan_whole_with_its_counts_and_closes and
# ::test_a_queued_place_opens_live_each_change_goes_to_fcc_at_once_and_done_closes_it.


# --- ⚙️ Settings: the kinds ---------------------------------------------------------------

def _kind_rows(page, root=KINDS):
    return page.evaluate("""(root) => Array.from(document.querySelectorAll(root + ' [data-ls-kind]')).map((r) => [
        r.querySelector('.fcc-ls-name').textContent.trim(), (r.querySelector('.fcc-ls-words').style.paddingLeft || ''),
        r.querySelector('.fcc-ls-where').textContent.trim(), r.querySelector('.fcc-ls-ids').textContent.trim(),
        r.querySelector('[data-ls-select]').value])""", root)


def test_settings_lists_the_kinds_as_a_small_tree_and_a_pick_applies_at_once(board):
    page = board.page
    page.evaluate("() => window.renderLabelSetKinds()")
    page.wait_for_selector(KINDS + " [data-ls-kind]")
    assert _kind_rows(page) == [
        ["Room", "", "1 of yours", "ROOM-1", "print"],
        ["Cart", "calc(1 * var(--fcc-ls-step))", "2 of yours, 1 inside a Room and 1 inside another Cart",
         "CART-1, CART-1-R1", "print"],
        ["Wall Shelf", "calc(1 * var(--fcc-ls-step))", "1 of yours, inside a Room", "SHELF-1", "leave"],
        ["Section", "calc(2 * var(--fcc-ls-step))", "2 of yours, inside a Wall Shelf", "SHELF-1-S1, SHELF-1-S2", "print"],
        ["Dryer Box", "calc(3 * var(--fcc-ls-step))", "1 of yours, inside a Section", "BOX-1", "print"],
        ["Slots (part of Dryer Boxes)", "calc(4 * var(--fcc-ls-step))", "2 of yours, on 1 Dryer Box", "BOX-1 (2)", "print"],
    ]
    sel = KINDS + ' [data-ls-kind="Wall Shelf"] [data-ls-select]'
    page.locator(sel).focus()                      # a person's pick has the keyboard there
    page.locator(sel).select_option("print")
    page.wait_for_function(f"() => !document.querySelector('{KINDS} [data-ls-kind=\"Wall Shelf\"] [data-ls-said]').hidden")
    assert board.written == [{label_sets.LEAVE_SETTING: []}]
    said = page.locator(KINDS + ' [data-ls-kind="Wall Shelf"] [data-ls-said]').inner_text()
    assert said == "Wall Shelves now print by default (×1)."
    assert page.evaluate("document.activeElement.closest('[data-ls-kind]').dataset.lsKind") == "Wall Shelf"
    # Slots, on a line of their own.
    page.locator(KINDS + ' [data-ls-slots="1"] [data-ls-select]').select_option("leave")
    page.wait_for_function(f"() => !document.querySelector('{KINDS} [data-ls-slots=\"1\"] [data-ls-said]').hidden")
    assert board.written[-1] == {label_sets.LEAVE_SLOTS_SETTING: True}
    assert page.locator(KINDS + ' [data-ls-slots="1"] [data-ls-said]').inner_text() == (
        "Slots are now left out by default (×0).")
    _no_errors(page)


def test_a_scans_letters_never_pick_a_kind(board):
    page = board.page
    page.evaluate("() => window.renderLabelSetKinds()")
    sel = page.locator(KINDS + ' [data-ls-kind="Section"] [data-ls-select]')
    sel.wait_for()
    sel.focus()
    page.keyboard.type("LOC:SHELF-1")
    page.wait_for_timeout(200)
    assert sel.input_value() == "print" and board.written == []
    # The arrow keys still pick.
    page.keyboard.press("ArrowDown")
    page.wait_for_function("() => window.__req.some((r) => r.u === '/api/label_sets/kinds' && r.method === 'POST')")
    page.wait_for_function(f"() => !document.querySelector('{KINDS} [data-ls-kind=\"Section\"] [data-ls-said]').hidden")
    assert board.written == [{label_sets.LEAVE_SETTING: ["Section", "Wall Shelf"]}]
    _no_errors(page)


# --- Edit Location's own choice -----------------------------------------------------------

def test_edit_location_says_what_its_kind_does_and_sends_its_slots_only_while_it_has_them(board):
    page = board.page
    page.evaluate("""() => { document.getElementById('edit-type').value = 'Dryer Box';
        document.getElementById('edit-max').value = '2';
        window.fillLabelSetEditor({ LocationID: 'BOX-1', extra: { label_set: 'leave' } }); }""")
    page.wait_for_function("() => document.querySelector('#edit-label-set-own option').textContent !== `Use its kind's default`")
    own = page.locator("#edit-label-set-own")
    assert own.input_value() == "leave"
    assert page.locator("#edit-label-set-own option").first.inner_text() == "Use the Dryer Box default: print (×1)"
    assert page.locator("#edit-label-set-slots-wrap").is_visible()
    assert page.locator("#edit-label-set-slots-label").inner_text() == "Its 2 slots"
    assert page.locator("#edit-label-set-slots option").first.inner_text() == "Use the Slots default: print (×1)"
    assert page.locator("#edit-label-set-kind-line").inner_text() == (
        "A default chosen here is for this location only, and overrides its kind's. To change it for every "
        "Dryer Box, use ⚙️ Settings, under 📍 Location label defaults. 🖨️ Print labels… can still change any "
        "count.")
    assert page.evaluate("window.labelSetEditorValues()") == {"label_set": "leave", "label_set_slots": ""}
    # One spool: no slots, so its slots' choice isn't sent (a stored one stays).
    page.locator("#edit-max").fill("1")
    assert not page.locator("#edit-label-set-slots-wrap").is_visible()
    assert page.evaluate("window.labelSetEditorValues()") == {"label_set": "leave"}
    # Another kind: its words follow (a Wall Shelf is left out by default here).
    page.locator("#edit-type").select_option("Wall Shelf")
    assert page.locator("#edit-label-set-own option").first.inner_text() == (
        "Use the Wall Shelf default: leave out (×0)")
    # A new location uses its kind's default.
    page.evaluate("() => window.fillLabelSetEditor(null)")
    assert own.input_value() == ""
    _no_errors(page)


def test_every_kinds_setting_opens_the_list_over_edit_location_and_escape_gives_the_keyboard_back(board):
    page = board.page
    page.evaluate("() => window.fillLabelSetEditor(null)")
    btn = page.locator("#edit-label-set-kinds")
    btn.click()
    page.wait_for_selector(OVERLAY + " [data-ls-kind]")
    assert page.evaluate("document.activeElement.hasAttribute('data-ls-done')")
    assert page.locator(OVERLAY + " .fcc-help-btn").get_attribute("data-fcc-help") == "label-set-kinds"
    # A pick there reaches the editor's words.
    page.locator(OVERLAY + ' [data-ls-kind="Dryer Box"] [data-ls-select]').select_option("leave")
    page.wait_for_function("() => document.querySelector('#edit-label-set-own option').textContent"
                           " === 'Use the Dryer Box default: leave out (×0)'")
    page.keyboard.press("Escape")
    page.wait_for_selector(OVERLAY, state="detached")
    assert page.evaluate("document.activeElement.id") == "edit-label-set-kinds"
    _no_errors(page)


# --- what Print prints of a place ------------------------------------------------------------

def test_a_places_labels_are_under_one_tick_and_each_is_in_the_preview(board):
    page = board.page
    _queue_place(board, "BOX-1")
    open_queue(page, 1)
    assert _line(page, "BOX-1") == _view("BOX-1")["summary"]
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 3 labels'", arg=GO)
    assert page.locator(LIST + " [data-pq-tick]").count() == 1
    assert page.locator(tick("location:BOX-1")).is_checked()
    seen = []
    for i in range(3):
        assert page.locator(PREVIEW + " .fcc-pq-step-n").inner_text() == f"{i + 1} of 3"
        seen.append(page.locator(PREVIEW + " .fcc-pq-cap-id").inner_text())
        assert page.locator(PREVIEW + " .fcc-pq-pic img").count() == 1
        if i < 2:
            page.locator(PREVIEW + ' [data-pq-step="1"]').click()
    assert seen == ["BOX-1", "BOX-1 slot 1", "BOX-1 slot 2"]
    assert page.locator(PREVIEW + ' [data-pq-step="1"]').get_attribute("aria-disabled") == "true"
    # Its one tick takes all three out of the print.
    page.locator(tick("location:BOX-1")).click()
    assert page.locator(GO).inner_text() == "🖨️ Print"
    assert page.locator(GO).get_attribute("aria-disabled") == "true"
    _no_errors(page)


# --- readable --------------------------------------------------------------------------------

def test_queued_places_are_readable(board):
    page = board.page
    page.evaluate("(rows) => { state.allLocations = rows; }", [dict(r) for r in board.rows])
    for lid, mode in (("SHELF-1", "set"), ("BOX-1", "label"), ("CART-1", "label")):
        _queue_place(board, lid, mode)
    # BOX-1 at ×0 prints nothing, and CART-1 has left the locations file.
    r = board.client.post("/api/state/queue/counts", json={"key": "location:BOX-1", "counts": {"location:BOX-1": 0}})
    assert r.status_code == 200, r.get_json()
    board.rows[:] = [r for r in board.rows if not r["LocationID"].startswith("CART-1")]
    open_queue(page, 3)
    page.wait_for_function("(s) => document.querySelectorAll(s).length === 2", arg=LIST + " [data-pq-nothing]")
    page.wait_for_selector(row("location:CART-1") + " .fcc-pq-warn")
    drawn(page)
    assert page.locator(SHELF + " .fcc-q-sub").inner_text() == "Shelf"
    for lid in ("SHELF-1", "BOX-1", "CART-1"):     # each row's labels, or why there are none
        page.locator(pick("location:" + lid)).click()
        assert contrast_offenders(page.locator(PREVIEW)) == []
    assert contrast_offenders(page.locator(LIST)) == []
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_selector(INLINE)                 # a phone's preview, under its row
    assert contrast_offenders(page.locator(LIST)) == []
    page.locator(SHELF + " [data-queue-remove]").click()
    page.wait_for_selector(REMOVE_CONFIRM + " [data-dc='yes']")
    assert contrast_offenders(page.locator(REMOVE_CONFIRM)) == []
    _no_errors(page)


def test_the_label_defaults_are_readable(board):
    page = board.page
    page.evaluate("() => window.renderLabelSetKinds()")
    page.wait_for_selector(KINDS + " [data-ls-kind]")
    assert contrast_offenders(page.locator("#configModal")) == []
    page.evaluate("""() => { document.getElementById('edit-max').value = '2';
        window.fillLabelSetEditor({ LocationID: 'BOX-1', extra: {} }); }""")
    assert contrast_offenders(page.locator("#locModal")) == []
    page.locator("#edit-label-set-kinds").click()
    page.wait_for_selector(OVERLAY + " [data-ls-kind]")
    assert contrast_offenders(page.locator(OVERLAY)) == []
    page.keyboard.press("Escape")
    _no_errors(page)
