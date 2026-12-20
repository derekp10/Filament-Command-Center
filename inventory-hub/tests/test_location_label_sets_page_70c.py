"""Group 70c, the page half: a queued location is a label set (Derek, 2026-12-19).

- 🛒 Queue (inv_queue.js): a location's set is one row, folded, its summary line under its
  name opening it (his round 4 (b)); open, its labels nested under it, each level's └ under
  its parent's 📍, then what it sits in (↑), each with − ×N + from ×0 to 10 (answer 12). Every
  row's buttons are on a line of their own; a location reads as its ID with its name under it
  on a desktop (T) and "ID — name" on a phone (W); ❌ asks first, on a set and on a single
  label, opening on Cancel (answer 4).
- The location window (inv_label_sets.js): 🖨️ Print its label set (N), shown only when
  something sits inside the location, N from FCC's one rule (GET /api/label_sets/preview);
  🖨️ Print Location Label queues its own label alone (answer 11).
- ⚙️ Settings' 📍 Location Label Sets: the kinds as a small tree (a2), a pick applying at
  once, a scan's letters picking nothing.
- Edit Location's 📍 In a label set (L1): the location's own choice, saying what its kind
  does, and its slots' only while it has slots; "📍 Every kind's setting…" opens the list
  over it.
- 🖨️ Print labels draws a set's labels under one tick.

Hermetic, and the page and the server together: the REAL overlay_mount.js, inv_core.js,
inv_config.js, inv_queue.js, inv_label_print.js, inv_label_sets.js and the help registry in
`isolated_page`, whose fetch reaches FCC's REAL routes through Flask's test client
(Playwright's expose_function: no network), on the made-up places, config and print queue
store of test_location_label_sets_70c.py. So it runs under --offline, and a field the page
reads that the server doesn't send fails here.
"""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest

import config_loader
import label_sets
import locations_db
import print_queue_store
from conftest import contrast_offenders
from test_label_print_page_70b import BOOTSTRAP_STAND_IN, GLOBAL_CSS, MODULES, QUEUE_TEMPLATE
from test_location_label_sets_70c import client, places, queue  # noqa: F401  (fixtures)

LOC_TEMPLATE = QUEUE_TEMPLATE.parent / "modals_loc_mgr.html"
CONFIG_TEMPLATE = QUEUE_TEMPLATE.parent / "modals_config.html"
LIST = "#queue-list-items"
SET = LIST + ' [data-queue-key="location:SHELF-1"]'
CONFIRM = "#fcc-queue-remove-confirm"
KINDS = "#config-label-sets"
OVERLAY = "#fcc-label-set-kinds"
MODULE_NAMES = ("overlay_mount.js", "inv_core.js", "inv_config.js", "inv_queue.js", "inv_label_print.js",
                "inv_label_sets.js", "shortcuts_registry.js", "help_texts.js")


def _div_block(html, marker):
    """The whole <div> whose opening tag holds `marker`, from a template."""
    i = html.index(marker)
    start = html.rindex("<div", 0, i)
    depth = 0
    for m in re.finditer(r"<div\b|</div>", html[start:]):
        depth += 1 if m.group(0) == "<div" else -1
        if depth == 0:
            return html[start:start + m.end()]
    raise AssertionError(marker)


def _page_html():
    loc = LOC_TEMPLATE.read_text(encoding="utf-8")
    section = _div_block(loc, 'id="edit-label-set"')
    button = re.search(r'<button[^>]*id="manage-print-set".*?</button>', loc, re.S).group(0)
    card = _div_block(CONFIG_TEMPLATE.read_text(encoding="utf-8"), 'id="config-label-sets"')
    return ("<!doctype html><html><head><meta charset='utf-8'><style>" + BOOTSTRAP_STAND_IN
            + "[hidden]{display:none!important}</style></head><body>"
            + '<div id="toast-container"></div>'
            + QUEUE_TEMPLATE.read_text(encoding="utf-8")
            + '<div id="configModal" class="modal show"><div class="modal-body" style="background:#000;color:#fff">'
            + card + "</div></div>"
            + '<div id="manageModal" class="modal show"><div class="modal-header" style="background:#212529">'
            + '<input type="hidden" id="manage-loc-id">' + button + "</div></div>"
            + '<div id="locModal" class="modal show"><div class="modal-content modal-body" '
            + 'style="background:#212529;color:#fff">'
            + '<select id="edit-type"><option>Dryer Box</option><option>Wall Shelf</option><option>Section</option></select>'
            + '<input type="text" id="edit-type-custom"><input type="number" id="edit-max" value="1">'
            + section + "</div></div></body></html>")


# The page's fetch, answered by FCC's real routes (the queue, the sets, the print jobs and
# preview, the log): anything else is refused, as the network is.
SERVER_FETCH = r"""() => {
    const store = {};
    Object.defineProperty(window, 'localStorage', { configurable: true, value: {
        getItem: (k) => (Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null),
        setItem: (k, v) => { store[k] = String(v); },
        removeItem: (k) => { delete store[k]; },
        clear: () => { Object.keys(store).forEach((k) => { delete store[k]; }); },
    } });
    window.__errors = [];
    window.addEventListener('error', (e) => window.__errors.push(String(e.message)));
    window.__req = [];
    window.__toasts = [];
    window.showToast = (msg, type, ms) => window.__toasts.push({ msg, type, ms });
    window.processScan = () => {};
    const FORWARD = /^\/api\/(state\/queue|label_sets\/|labels\/preview|label_jobs(\?|$)|log_event)/;
    window.fetch = function (url, opts) {
        const u = String(url);
        const method = (opts && opts.method) || 'GET';
        const body = opts && typeof opts.body === 'string' ? opts.body : null;
        window.__req.push({ u, method, body: body ? JSON.parse(body) : null });
        if (!FORWARD.test(u)) return Promise.reject(new TypeError('not forwarded: ' + method + ' ' + u));
        return window.__fccServer(u, method, body).then((r) => ({
            ok: r.status < 400, status: r.status,
            headers: { get: (h) => { const v = r.headers[String(h).toLowerCase()]; return v == null ? null : v; } },
            json: () => (r.body === null ? Promise.reject(new SyntaxError('not JSON')) : Promise.resolve(r.body)),
        }));
    };
}"""


@pytest.fixture
def board(isolated_page, client, places, queue, monkeypatch):  # noqa: F811
    rows, cfg = places
    written = []

    def write(changes):
        written.append(dict(changes))
        cfg.update(changes)
        return True, None

    monkeypatch.setattr(config_loader, "_write_merged_config", write)

    def server(u, method, body):
        kw = {"method": method}
        if body is not None:
            kw.update(data=body, content_type="application/json")
        r = client.open(u, **kw)
        try:
            data = json.loads(r.get_data(as_text=True))
        except ValueError:
            data = None
        return {"status": r.status_code, "body": data, "headers": {k.lower(): v for k, v in r.headers.items()}}

    page = isolated_page
    page.expose_function("__fccServer", server)
    page.set_content(_page_html())
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    page.evaluate(SERVER_FETCH)
    for name in MODULE_NAMES:
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("() => { window.showToast = (msg, type, ms) => window.__toasts.push({ msg, type, ms }); }")
    return SimpleNamespace(page=page, rows=rows, cfg=cfg, written=written)


def _open_queue(page):
    page.evaluate("""() => { const m = document.getElementById('queueModal'); m.classList.add('show');
        m.dispatchEvent(new Event('show.bs.modal', { bubbles: true })); }""")


def _press(page, lid, mode):
    page.evaluate("(a) => window.labelPrintPress({ id: a[0], type: 'location', display: 'Location: ' + a[0], "
                  "mode: a[1] })", [lid, mode])


def _drawn_toasts(page, n):
    page.wait_for_function(f"() => document.querySelectorAll('#toast-container .toast-msg').length >= {n}")
    return page.evaluate("""() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))
        .map((t) => t.innerText)""")


def _reqs(page, method, url):
    return [r["body"] for r in page.evaluate("window.__req") if r["method"] == method and r["u"] == url]


def _counts(lid):
    entry = print_queue_store.location("location:" + lid)
    tree, sett = label_sets.read()
    return label_sets.counts(entry, tree, label_sets.members(tree, lid), sett)


def _view(lid):
    return label_sets.views(print_queue_store.snapshot()[0])[lid]


def _member(key):
    return f'{LIST} [data-set-member="{key}"][data-set-of]'


def _no_errors(page):
    assert page.evaluate("window.__errors") == []


# --- 🛒 Queue: a set ---------------------------------------------------------------------

def test_a_queued_set_is_one_row_whose_summary_line_opens_it(board):
    page = board.page
    _open_queue(page)
    _press(page, "SHELF-1", "set")
    page.wait_for_selector(SET + " [data-set-toggle]")
    view = _view("SHELF-1")
    toggle = page.locator(SET + " [data-set-toggle]")
    assert toggle.inner_text() == "▸ " + view["summary"]
    assert toggle.get_attribute("aria-expanded") == "false"
    assert page.locator(f"{LIST} [data-set-of]").count() == 0
    assert _drawn_toasts(page, 1) == [f"Added SHELF-1's label set to the print queue: it prints {view['prints']} labels now."]
    # Folded, its row has no − ×N + (Derek's (b) at the picture walk: its own label's ×0 there
    # read as the whole set's count) but ✏️ Change counts (his (c)), and it isn't dimmed: it prints.
    assert page.locator(SET + " .fcc-queue-copy-n").count() == 0
    assert page.locator(SET + " [data-set-change]").inner_text() == "✏️ Change counts"
    assert "fcc-queue-off" not in page.locator(SET).get_attribute("class")
    toggle.click()
    page.wait_for_selector(_member("location:ROOM-1"))
    # Open, its own label's − ×N + is back, captioned; at ×0 (a Wall Shelf is left out here)
    # its row is dimmed.
    assert page.locator(SET + " .fcc-q-own").inner_text() == "Its own label"
    assert page.locator(SET + " .fcc-queue-copy-n").inner_text() == "×0"
    assert "fcc-queue-off" in page.locator(SET).get_attribute("class")
    assert page.locator(SET + " [data-set-change]").count() == 0
    drawn = page.evaluate("""() => Array.from(document.querySelectorAll('#queue-list-items [data-set-of]')).map((r) => [
        r.getAttribute('data-set-member') || 'caption', r.style.getPropertyValue('--fcc-q-level'),
        r.querySelector('.fcc-q-guide') ? r.querySelector('.fcc-q-guide').textContent : '',
        r.querySelector('.fcc-queue-copy-n') ? r.querySelector('.fcc-queue-copy-n').textContent : ''])""")
    assert drawn == [
        ["location:SHELF-1-S1", "1", "└", "×1"], ["location:BOX-1", "2", "└", "×1"],
        ["slot:BOX-1:1", "3", "└", "×1"], ["slot:BOX-1:2", "3", "└", "×1"],
        ["location:SHELF-1-S2", "1", "└", "×1"],
        ["caption", "", "", ""], ["location:ROOM-1", "1", "↑", "×0"],
    ], drawn
    assert page.locator(f"{LIST} .fcc-q-caption").inner_text() == "What SHELF-1 sits in"
    assert page.locator(_member("slot:BOX-1:1") + " .fcc-q-pin").inner_text() == "🔲"
    assert page.locator(SET + " [data-set-toggle]").get_attribute("aria-expanded") == "true"
    page.locator(SET + " [data-set-toggle]").click()
    page.wait_for_function("() => !document.querySelector('#queue-list-items [data-set-of]')")
    _no_errors(page)


def test_a_sets_view_read_while_the_window_fades_in_is_drawn_once_it_is_shown(board):
    """Bootstrap puts `show` on the window only once its backdrop has faded in: a set's view
    read meanwhile was kept and never drawn, and its later reads, unchanged, drew nothing (the
    picture walk on dev: "Reading what its label set prints…" for good)."""
    page = board.page
    # The window starts opening; the set's view lands before Bootstrap shows it.
    page.evaluate("""() => document.getElementById('queueModal')
        .dispatchEvent(new Event('show.bs.modal', { bubbles: true }))""")
    _press(page, "SHELF-1", "set")
    page.wait_for_function("() => window.labelQueue.length === 1 && window.labelSets && window.labelSets['SHELF-1']")
    assert page.locator(SET + " [data-set-toggle]").count() == 0
    page.evaluate("""() => { const m = document.getElementById('queueModal'); m.classList.add('show');
        m.dispatchEvent(new Event('shown.bs.modal', { bubbles: true })); }""")
    page.wait_for_selector(SET + " [data-set-toggle]")
    _no_errors(page)


def test_each_label_of_a_set_steps_its_own_count_through_fcc_and_keeps_the_keyboard(board):
    page = board.page
    _open_queue(page)
    _press(page, "SHELF-1", "set")
    page.locator(SET + " [data-set-toggle]").click()
    room = _member("location:ROOM-1")
    page.wait_for_selector(room)
    assert page.locator(room + ' [data-set-step="-1"]').is_disabled()
    page.locator(room + ' [data-set-step="1"]').click()
    page.wait_for_function("() => document.querySelector('#queue-list-items [data-set-member=\"location:ROOM-1\"]"
                           "[data-set-of] .fcc-queue-copy-n').textContent === '×1'")
    assert _reqs(page, "POST", "/api/state/queue/copies") == [
        {"key": "location:SHELF-1", "member": "location:ROOM-1", "add": 1}]
    page.wait_for_function("() => window.labelSets && window.labelSets['SHELF-1'] && window.labelSets['SHELF-1'].prints === 6")
    assert _counts("SHELF-1")["location:ROOM-1"] == 1
    assert page.evaluate("""() => { const a = document.activeElement; const r = a && a.closest('[data-set-member]');
        return [a.dataset.setStep, r && r.getAttribute('data-set-member')]; }""") == ["1", "location:ROOM-1"]
    # A section down to ×0: dimmed, its − off, the keyboard on its +.
    s1 = _member("location:SHELF-1-S1")
    page.locator(s1 + ' [data-set-step="-1"]').click()
    page.wait_for_function("() => document.querySelector('#queue-list-items [data-set-member=\"location:SHELF-1-S1\"]"
                           "[data-set-of] .fcc-queue-copy-n').textContent === '×0'")
    assert "fcc-queue-off" in page.locator(s1).get_attribute("class")
    assert page.locator(s1 + ' [data-set-step="-1"]').is_disabled()
    page.wait_for_function("() => document.activeElement && document.activeElement.dataset.setStep === '1'")
    page.wait_for_function("() => window.labelSets['SHELF-1'].prints === 5")
    assert _counts("SHELF-1")["location:SHELF-1-S1"] == 0
    # The folded line says what prints now, in FCC's words.
    page.locator(SET + " [data-set-toggle]").click()
    page.wait_for_function("(s) => document.querySelector('#queue-list-items [data-queue-key=\"location:SHELF-1\"] "
                           "[data-set-toggle]').textContent.trim() === '▸ ' + s", arg=_view("SHELF-1")["summary"])
    _no_errors(page)


def test_a_folded_set_is_dimmed_only_when_it_prints_nothing(board):
    """Its own label at ×0 dims the row only while the set is open, where the row stands for
    that label; folded, only a set that prints nothing is dimmed."""
    page = board.page
    _open_queue(page)
    _press(page, "BOX-1", "label")                 # its own label ×1, its two slots ×0
    box = LIST + ' [data-queue-key="location:BOX-1"]'
    page.wait_for_selector(box + " [data-set-toggle]")
    assert "fcc-queue-off" not in page.locator(box).get_attribute("class")
    page.locator(box + " [data-set-toggle]").click()
    page.wait_for_selector(box + ' > .fcc-q-btnrow [data-set-step="-1"]')
    page.locator(box + ' > .fcc-q-btnrow [data-set-step="-1"]').click()
    page.wait_for_function("() => window.labelSets['BOX-1'] && window.labelSets['BOX-1'].prints === 0")
    page.wait_for_function("(s) => document.querySelector(s).classList.contains('fcc-queue-off')", arg=box)
    page.locator(box + " [data-set-toggle]").click()
    page.wait_for_selector(box + " [data-set-change]")
    assert "fcc-queue-off" in page.locator(box).get_attribute("class")
    _no_errors(page)


def test_change_counts_opens_the_set_and_hands_the_keyboard_to_its_blue_line(board):
    """Derek's (c) at the picture walk: a folded set's ✏️ Change counts opens it, as its blue
    line does. The button gives way to the set's own − ×N +, so the keyboard goes to the blue
    line, and a double click opens the set once, its second press reaching nothing."""
    page = board.page
    _open_queue(page)
    _press(page, "SHELF-1", "set")
    change = SET + " [data-set-change]"
    page.wait_for_selector(change)
    page.locator(change).focus()
    page.keyboard.press("Enter")
    page.wait_for_selector(_member("location:ROOM-1"))
    assert page.evaluate("() => { const a = document.activeElement; return !!a && a.hasAttribute('data-set-toggle')"
                         " && a.getAttribute('aria-expanded'); }") == "true"
    page.keyboard.press("Enter")                    # the blue line folds it again
    page.wait_for_selector(change)
    page.locator(change).dblclick()
    page.wait_for_selector(_member("location:ROOM-1"))
    page.wait_for_timeout(300)
    assert page.locator(SET + " [data-set-toggle]").get_attribute("aria-expanded") == "true"
    assert _reqs(page, "POST", "/api/state/queue/copies") == []
    _no_errors(page)


def test_with_print_the_label_at_once_a_places_label_still_waits_in_the_queue(board):
    """Derek at the picture walk: a place's labels are often many and are checked before they
    print, so its 🖨️ goes to the print queue whatever This Browser's Label print buttons says,
    and its toast says so. (It printed at once while the place wasn't queued.)"""
    page = board.page
    page.evaluate("() => localStorage.setItem('fcc.labels.printButton', 'Print the label at once')")
    assert page.evaluate("() => window.labelPrintsAtOnce()") is True
    _press(page, "SHELF-1", "label")
    assert _drawn_toasts(page, 1) == ["Added SHELF-1's label to the print queue. A place's labels always wait in the "
                                      "print queue, so you can check them first."]
    assert print_queue_store.location("location:SHELF-1")["mode"] == "label"
    assert _reqs(page, "POST", "/api/label_jobs") == []
    _no_errors(page)


def test_a_label_another_entry_counts_says_so(board):
    page = board.page
    _open_queue(page)
    _press(page, "SHELF-1", "set")
    _press(page, "BOX-1", "set")
    page.wait_for_selector(LIST + ' [data-queue-key="location:BOX-1"] [data-set-toggle]')
    page.locator(SET + " [data-set-toggle]").click()
    page.wait_for_selector(_member("location:BOX-1"))
    assert page.locator(_member("location:BOX-1") + " .fcc-q-also").inner_text() == "also ×1 in BOX-1's entry"
    _no_errors(page)


def test_x_asks_first_opening_on_cancel_on_a_set_and_on_a_single_label(board):
    page = board.page
    print_queue_store.add([{"id": 57, "type": "spool", "display": "#57 Prusament PLA"}])
    _open_queue(page)
    _press(page, "SHELF-1", "set")
    page.wait_for_selector(SET + " [data-set-toggle]")
    page.evaluate("() => loadQueue()")
    spool = LIST + ' [data-queue-key="spool:57"]'
    page.wait_for_selector(spool)
    # A single label: its words, and Cancel keeps it and gives the keyboard back to its ❌.
    page.locator(spool + " [data-queue-remove]").click()
    page.wait_for_selector(CONFIRM + " [data-dc='yes']")
    text = page.locator(CONFIRM).inner_text()
    assert "Take #57's label off the print queue?" in text and "Its label won't print." in text
    assert page.evaluate("document.activeElement.dataset.dc") == "no"
    page.keyboard.press("Escape")
    page.wait_for_selector(CONFIRM, state="detached")
    assert page.evaluate("document.activeElement.dataset.queueRemove") == "1"
    assert _reqs(page, "POST", "/api/state/queue/remove") == []
    # A set: its words name what it prints; the yes takes the whole set off.
    page.wait_for_timeout(750)                     # past the last press's shield
    page.locator(SET + " [data-queue-remove]").click()
    page.wait_for_selector(CONFIRM + " [data-dc='yes']")
    text = page.locator(CONFIRM).inner_text()
    assert "Take SHELF-1's label set off the print queue?" in text
    assert f"None of its labels will print ({_view('SHELF-1')['summary']})." in text
    page.locator(CONFIRM + " [data-dc='yes']").click()
    page.wait_for_function("() => !document.querySelector('#queue-list-items [data-queue-key=\"location:SHELF-1\"]')")
    assert _reqs(page, "POST", "/api/state/queue/remove") == [{"keys": ["location:SHELF-1"]}]
    assert [f"{i['type']}:{i['id']}" for i in print_queue_store.snapshot()[0]] == ["spool:57"]
    _no_errors(page)


def test_a_location_reads_as_its_id_and_name_on_a_desktop_and_id_dash_name_on_a_phone(board):
    page = board.page
    _open_queue(page)
    _press(page, "SHELF-1", "set")
    page.wait_for_selector(SET + " [data-set-toggle]")
    shown = "(sel) => getComputedStyle(document.querySelector(sel)).display"
    assert page.evaluate(shown, SET + " .fcc-q-w") == "none"
    assert page.locator(SET + " .fcc-q-t .fcc-q-id").inner_text() == "SHELF-1"
    assert page.locator(SET + " .fcc-q-t .fcc-q-sub").inner_text() == "Shelf"
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_function(f"() => getComputedStyle(document.querySelector('{SET} .fcc-q-t')).display === 'none'")
    assert page.locator(SET + " .fcc-q-w").inner_text() == "SHELF-1 — Shelf"
    # Its buttons are a line of their own under its words, ❌ at the right.
    words = page.locator(SET + " .fcc-q-words").bounding_box()
    btns = page.locator(SET + " .fcc-q-btnrow").bounding_box()
    x = page.locator(SET + " [data-queue-remove]").bounding_box()
    assert btns["y"] >= words["y"] + words["height"] - 1
    assert x["x"] + x["width"] >= btns["x"] + btns["width"] - 1
    _no_errors(page)


# --- the location window's two print buttons ----------------------------------------------

def _set_button(page, lid):
    page.evaluate("(id) => { document.getElementById('manage-loc-id').value = id; "
                  "return window.refreshLocationSetButton(id); }", lid)
    btn = page.locator("#manage-print-set")
    return (None if btn.get_attribute("hidden") is not None else btn.inner_text()), btn.get_attribute("title")


def test_print_its_label_set_shows_what_its_set_prints_and_only_when_something_is_inside(board, monkeypatch):
    page = board.page
    text, title = _set_button(page, "BOX-1")
    assert text == f"🖨️ Print its label set ({label_sets.preview('BOX-1')['prints']})" == "🖨️ Print its label set (3)"
    assert label_sets.preview("BOX-1")["summary"] in title
    text, _title = _set_button(page, "SHELF-1")
    assert text == "🖨️ Print its label set (5)"
    assert _set_button(page, "CART-1-R1")[0] is None           # nothing sits inside it
    # FCC can't read the locations file: the button stays, with no count, saying why.
    monkeypatch.setattr(locations_db, "last_read_failed", lambda: True)
    text, title = _set_button(page, "SHELF-1")
    assert text == "🖨️ Print its label set" and title.startswith(label_sets.UNREAD_WORDS)
    assert print_queue_store.snapshot()[0] == []
    _no_errors(page)


def test_print_location_label_queues_its_own_label_and_pressed_again_adds_one(board):
    page = board.page
    _press(page, "SHELF-1", "label")
    assert _drawn_toasts(page, 1) == ["Added SHELF-1's label to the print queue."]
    entry = print_queue_store.location("location:SHELF-1")
    assert entry["mode"] == "label"
    assert {k: n for k, n in _counts("SHELF-1").items() if n} == {"location:SHELF-1": 1}
    page.wait_for_timeout(750)                     # past the double-press wait
    _press(page, "SHELF-1", "label")
    assert _drawn_toasts(page, 2)[1] == "Added another copy of SHELF-1's label: it prints 2 now."
    # Print its label set then raises its labels at ×0 to what the set starts them at.
    _press(page, "SHELF-1", "set")
    assert _drawn_toasts(page, 3)[2] == "Added 5 labels of SHELF-1's set to the print queue: it prints 7 labels now."
    _no_errors(page)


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
    assert said == "Wall Shelves now print in a label set (×1)."
    assert page.evaluate("document.activeElement.closest('[data-ls-kind]').dataset.lsKind") == "Wall Shelf"
    # Slots, on a line of their own.
    page.locator(KINDS + ' [data-ls-slots="1"] [data-ls-select]').select_option("leave")
    page.wait_for_function(f"() => !document.querySelector('{KINDS} [data-ls-slots=\"1\"] [data-ls-said]').hidden")
    assert board.written[-1] == {label_sets.LEAVE_SLOTS_SETTING: True}
    assert page.locator(KINDS + ' [data-ls-slots="1"] [data-ls-said]').inner_text() == (
        "Slots are now left out of a label set (×0).")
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
    page.wait_for_function("() => document.querySelector('#edit-label-set-own option').textContent !== 'Follow its kind'")
    own = page.locator("#edit-label-set-own")
    assert own.input_value() == "leave"
    assert page.locator("#edit-label-set-own option").first.inner_text() == "Follow its kind: Dryer Boxes print (×1)"
    assert page.locator("#edit-label-set-slots-wrap").is_visible()
    assert page.locator("#edit-label-set-slots-label").inner_text() == "Its 2 slots"
    assert page.locator("#edit-label-set-slots option").first.inner_text() == "Follow its kind: Slots print (×1)"
    assert page.locator("#edit-label-set-kind-line").inner_text().startswith(
        "Dryer Boxes and Slots are set in ⚙️ Settings, under 📍 Location Label Sets")
    assert page.evaluate("window.labelSetEditorValues()") == {"label_set": "leave", "label_set_slots": ""}
    # One spool: no slots, so its slots' choice isn't sent (a stored one stays).
    page.locator("#edit-max").fill("1")
    assert not page.locator("#edit-label-set-slots-wrap").is_visible()
    assert page.evaluate("window.labelSetEditorValues()") == {"label_set": "leave"}
    # Another kind: its words follow (a Wall Shelf is left out here).
    page.locator("#edit-type").select_option("Wall Shelf")
    assert page.locator("#edit-label-set-own option").first.inner_text() == (
        "Follow its kind: Wall Shelves are left out (×0)")
    # A new location follows its kind.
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
                           " === 'Follow its kind: Dryer Boxes are left out (×0)'")
    page.keyboard.press("Escape")
    page.wait_for_selector(OVERLAY, state="detached")
    assert page.evaluate("document.activeElement.id") == "edit-label-set-kinds"
    _no_errors(page)


# --- 🖨️ Print labels ----------------------------------------------------------------------

def test_the_print_window_draws_a_sets_labels_under_one_tick(board):
    page = board.page
    _open_queue(page)
    _press(page, "BOX-1", "set")
    page.wait_for_selector(LIST + ' [data-queue-key="location:BOX-1"] [data-set-toggle]')
    page.evaluate("() => window.openLabelPrint({})")
    page.wait_for_selector("#fcc-label-print .fcc-lp-label")
    assert page.locator('#fcc-label-print [data-lp-tick]').count() == 1
    assert page.locator('#fcc-label-print [data-lp-tick="location:BOX-1"]').is_checked()
    names = [n.strip() for n in page.locator("#fcc-label-print .fcc-lp-part-name").all_inner_texts()]
    assert names == ["BOX-1", "BOX-1 slot 1", "BOX-1 slot 2"]
    assert page.locator("#fcc-label-print .fcc-lp-set-sum").inner_text() == _view("BOX-1")["summary"]
    _no_errors(page)


# --- readable --------------------------------------------------------------------------------

def test_the_new_surfaces_are_readable(board):
    page = board.page
    _open_queue(page)
    _press(page, "SHELF-1", "set")
    page.wait_for_selector(SET + " [data-set-change]")
    assert contrast_offenders(page.locator(LIST)) == []
    page.locator(SET + " [data-set-toggle]").click()
    page.wait_for_selector(_member("location:ROOM-1"))
    assert contrast_offenders(page.locator(LIST)) == []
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
    page.wait_for_selector(OVERLAY, state="detached")
    page.locator(SET + " [data-queue-remove]").click()
    page.wait_for_selector(CONFIRM + " [data-dc='yes']")
    assert contrast_offenders(page.locator(CONFIRM)) == []
    _no_errors(page)
