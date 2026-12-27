"""What the location editor's Save sends (Group 71.2 and 71.4), by the real window.

- A Type typed into its box wins over the dropdown (L271's rule), and a new one is kept for
  next time. One typed that FCC has already ("dryer box", two spaces in it) goes out as that
  one, as the server saves it (locations_db.canonical_type), and is never kept as a Type of
  the person's own. RED on 03e6524b: it was sent as typed, and offered under Custom from then
  on.
- A new LocationID with ', ", < or > in it is refused in words before anything is sent, the
  keyboard back in its box, and no Type kept (tests/test_location_id_chars_71.py holds the
  server to the same words). RED on 03e6524b: it was sent. A place that has such an ID
  already is saved under it, as before (a pin).

Hermetic: the REAL inv_core.js, inv_loc_mgr.js and #locModal markup in `isolated_page`,
`fetch` answering in the page, so it runs under --offline.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

HUB = Path(__file__).resolve().parent.parent
MODULES = HUB / "static" / "js" / "modules"
MARKUP = (HUB / "templates" / "components" / "modals_loc_mgr.html").read_text(encoding="utf-8")
QUOTED = "O'BRIEN'S SHELF"

STUBS = r"""
const __store = {};
Object.defineProperty(window, 'localStorage', { configurable: true, value: {
    getItem: (k) => (k in __store ? __store[k] : null), setItem: (k, v) => { __store[k] = String(v); },
    removeItem: (k) => { delete __store[k]; } } });
window.registerShortcut = function () {};
window.__errors = [];
window.addEventListener('error', (e) => window.__errors.push(String(e.message)));
window.__sent = [];
window.fetch = function (url, opts) {
    const post = opts && opts.method === 'POST';
    if (post && String(url) === '/api/locations') window.__sent.push(JSON.parse(opts.body));
    return Promise.resolve({ ok: true, status: 200, headers: { get: () => null },
                             json: () => Promise.resolve(post ? { success: true } : []) });
};
window.__si = window.setInterval; window.setInterval = () => 0;
"""


def _editor_markup():
    start = MARKUP.index('<div class="modal fade" id="locModal"')
    depth = 0
    for m in re.finditer(r"<div\b|</div>", MARKUP[start:]):
        depth += 1 if m.group(0) != "</div>" else -1
        if depth == 0:
            return MARKUP[start:start + m.end()]
    raise AssertionError("#locModal has no end")


@pytest.fixture
def editor(isolated_page):
    page = isolated_page
    page.set_content('<!doctype html><html><body><div id="toast-container"></div>' + _editor_markup() + "</body></html>")
    page.add_script_tag(content=STUBS)
    for name in ("overlay_mount.js", "inv_core.js", "inv_loc_mgr.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("""(quoted) => {
        const bare = () => ({ show: () => {}, hide: () => {} });
        modals.locModal = bare(); modals.locMgrModal = bare();
        state.allLocations = [{ LocationID: quoted, Name: 'Shelf', Type: 'Shelf', 'Max Spools': '', parent_id: null }];
    }""", QUOTED)
    return page


def save(page, *, edit=None, place_id="BOX-9", typed="", picked=None):
    """The editor opened as a person opens it, its boxes filled, and Save pressed: what
    went to the server, the toasts, and the Types kept in this browser."""
    page.evaluate("(id) => { id ? window.openEdit(id) : window.openAddModal(); }", edit)
    page.fill("#edit-id", place_id)
    page.fill("#edit-type-custom", typed)
    if picked:
        page.select_option("#edit-type", picked)
    page.click("text=Save Changes")
    page.evaluate("() => new Promise((r) => setTimeout(r, 0))")
    assert page.evaluate("window.__errors") == []
    return page.evaluate("""() => ({ sent: window.__sent, focus: document.activeElement.id,
        toasts: [...document.querySelectorAll('#toast-container > *')].map((t) => t.className + ': ' + t.innerText),
        kept: JSON.parse(localStorage.getItem('fcc.locMgr.customTypes') || '[]') })""")


@pytest.mark.parametrize("typed", ["Dryer Box", "dryer box", "  DRYER   box "])
def test_a_type_fcc_has_already_goes_out_as_that_one_and_isnt_kept(editor, typed):
    res = save(editor, typed=typed, picked="Cart")
    assert [s["new_data"]["Type"] for s in res["sent"]] == ["Dryer Box"], res
    assert res["kept"] == [], res


def test_a_new_type_wins_over_the_dropdown_and_is_kept(editor):
    """Its spaces made one, as the server keeps it (red on 03e6524b for that alone)."""
    res = save(editor, typed=" Tool   Cart ", picked="Cart")
    assert [s["new_data"]["Type"] for s in res["sent"]] == ["Tool Cart"] and res["kept"] == ["Tool Cart"], res
    editor.evaluate("() => { window.openAddModal(); }")
    assert editor.eval_on_selector_all("#edit-type optgroup option", "(o) => o.map((e) => e.value)") == ["Tool Cart"]


def test_with_nothing_typed_the_dropdown_is_sent(editor):
    res = save(editor, picked="Wall Shelf")
    assert [s["new_data"]["Type"] for s in res["sent"]] == ["Wall Shelf"] and res["kept"] == [], res


@pytest.mark.parametrize("bad", ["BOX'1", 'BOX"1', "BOX<1", "BOX>1"])
@pytest.mark.parametrize("edit", [None, QUOTED])
def test_a_new_id_with_a_refused_character_sends_nothing_and_says_so(editor, edit, bad):
    res = save(editor, edit=edit, place_id=bad, typed="Tool Cart")
    assert res["sent"] == [] and res["kept"] == [] and res["focus"] == "edit-id", res
    [toast] = res["toasts"]
    assert "toast-error" in toast and "A Location ID can't have ' \" < or > in it." in toast, toast


def test_add_child_suggests_an_id_its_own_save_takes(editor):
    """Under a place whose ID has a quote: the page suggested "O'BRIEN'S SHELF-ST1", then
    refused it (Group 71's review). Its next one counts on from it."""
    editor.evaluate("""(quoted) => { state.allLocations.push({ LocationID: 'OBRIENS SHELF-ST1', Name: '', Type: 'Storage',
        'Max Spools': '', parent_id: quoted }); window.openAddChild(quoted); }""", QUOTED)
    editor.select_option("#edit-type", "Storage")
    suggested = editor.input_value("#edit-id")
    editor.click("text=Save Changes")
    editor.evaluate("() => new Promise((r) => setTimeout(r, 0))")
    sent = editor.evaluate("window.__sent.map((s) => [s.new_data.LocationID, s.new_data.parent_id])")
    assert sent == [[suggested, QUOTED]] and suggested == "OBRIENS SHELF-ST2", (sent, suggested)


def test_a_place_that_has_such_an_id_already_is_saved_under_it(editor):
    res = save(editor, edit=QUOTED, place_id=QUOTED)
    assert [(s["old_id"], s["new_data"]["LocationID"]) for s in res["sent"]] == [(QUOTED, QUOTED)], res
    assert res["toasts"] == [], res
