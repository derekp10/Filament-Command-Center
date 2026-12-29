"""What Group 73 put right in the windows it wrote help for, on the whole page offline
(whole_page_harness.py): the words had to be true, and reading the code for them found these.
Each fails on the code before. The help itself: test_help_windows_73_js.py.
"""
from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

import pytest

import config_schema
from help_windows_73 import ANSWERS, CANDIDATES, POSTED, ROWS, SEARCH_ROWS, WINDOWS, open_window
from whole_page_harness import whole_page

ARM_MS = 700      # QUESTION_ARM_MS, inv_core.js


@pytest.fixture
def pg(isolated_page):
    page = whole_page(isolated_page, {**ANSWERS, **POSTED, "/api/config": {"schema": config_schema.schema_for_ui(), "values": {}}})
    page.set_default_timeout(8_000)
    # The real waiting time of a question's yes (isolated_page sets it to nothing).
    page.evaluate("() => { delete window.fccQuestionArmMs; }")
    return page


def toasts(page):
    return page.evaluate("() => { const n = document.getElementById('toast-container'); return n ? n.innerText : ''; }")


def posts(page, path):
    return [json.loads(body or "{}") for _m, p, body in page.fcc_posts if p.split("?")[0] == path]


def second_press(page):
    """The second press of a double click, where the pointer is: one press, its `detail` 2
    (Playwright's click(click_count=2) is two presses)."""
    page.mouse.down(click_count=2)
    page.mouse.up(click_count=2)


def scanned(page):
    return [p.get("text") for p in posts(page, "/api/identify_scan")]


def scan(page, text, delay=8):
    """A scanner's keys into whatever has the keyboard."""
    page.keyboard.type(text, delay=delay)
    page.keyboard.press("Enter")


def window(page, name):
    return open_window(page, next(w for w in WINDOWS if w[0] == name))


def help_up(page):
    return page.evaluate("() => document.getElementById('fcc-shortcuts-overlay').style.display === 'block'")


# --- The help over a window ----------------------------------------------------------------------

def _over(page, sel, spot):
    """Puts the window's own ✕ where `spot` is, as a small screen does."""
    page.evaluate("""([sel, x, y]) => { const b = document.querySelector(sel);
        b.style.cssText = `position:fixed;left:${x - 12}px;top:${y - 12}px;width:24px;height:24px;z-index:1`; }""", [sel, *spot])
    under = page.evaluate("([x, y]) => document.elementsFromPoint(x, y).map((n) => n.className)", list(spot))
    assert sum("btn-close" in str(c) for c in under), under


def _middle(page, sel):
    b = page.locator(sel).bounding_box()
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def test_a_double_click_on_the_helps_x_leaves_the_window_under_it_open(pg):
    """Edit Filament's own ✕ lies under the help's on a laptop. Bootstrap hears a press on one
    before anything of FCC's on the page does, so the shield came too late: what was typed was
    gone with the window."""
    window(pg, "Edit Filament")
    pg.locator("#editFilamentModal [data-fcc-help]").click()
    assert help_up(pg)
    spot = _middle(pg, "#fcc-shortcuts-overlay .btn-close")
    _over(pg, "#editFilamentModal .modal-header .btn-close", spot)
    pg.mouse.dblclick(*spot, delay=30)
    assert not help_up(pg) and _shown(pg, "editFilamentModal")
    pg.wait_for_timeout(ARM_MS)
    pg.mouse.click(*spot)
    assert not _shown(pg, "editFilamentModal"), "a later press is its own"


@pytest.mark.parametrize("over", ["a toast", "a question's own button"])
def test_no_double_click_closes_the_window_under_it(pg, over):
    """The page's other shields came too late the same way."""
    window(pg, "Edit Filament")
    if over == "a toast":
        pg.evaluate("() => showToast('Saved', 'success', 60000)")
        pg.wait_for_timeout(600)            # a toast that has just come up lets the first presses through
        spot = _middle(pg, "#toast-container .toast-msg")
    else:
        pg.evaluate("() => { window.settingsDangerConfirm({ id: 'fcc-t-danger', title: 'Remove it?', lines: ['Gone.'], yesLabel: 'Remove' }); }")
        spot = _middle(pg, '#fcc-t-danger [data-dc="no"]')
    _over(pg, "#editFilamentModal .modal-header .btn-close", spot)
    pg.mouse.dblclick(*spot, delay=30)
    pg.wait_for_timeout(100)
    assert pg.locator("#fcc-t-danger").count() == 0 and _shown(pg, "editFilamentModal")


def test_a_held_escape_closes_one_window(pg):
    """It closed the help, then the window under it, then the list under that."""
    window(pg, "the parent picker")
    pg.locator("#fcc-parent-tree-picker [data-fcc-help]").click()
    for _ in range(6):
        pg.keyboard.down("Escape")          # a key held down: the first, then its repeats
        pg.wait_for_timeout(30)
    pg.keyboard.up("Escape")
    assert not help_up(pg) and pg.locator("#fcc-parent-tree-picker").is_visible()
    pg.keyboard.press("Escape")
    assert pg.locator("#fcc-parent-tree-picker").count() == 0


# --- Force Location ------------------------------------------------------------------------------

def _force(page):
    page.evaluate("() => { window.promptEditLocation('57', 'SHELF-1', { fromCard: true }); }")
    page.wait_for_selector("#swal-override-search")


def test_force_move_goes_to_the_place_the_arrows_highlight(pg):
    """↓ drew a place as the picked one, and Force Move sent the spool to the one picked before."""
    _force(pg)
    pg.locator("#swal-override-search").fill("room")
    pg.keyboard.press("ArrowDown")
    assert "Room one" in pg.locator(".swal-loc-item.kb-active").inner_text()
    pg.locator(".swal2-confirm").click()
    pg.wait_for_function("() => !window.Swal.isVisible()")
    pg.wait_for_timeout(200)
    assert [p.get("location") for p in posts(pg, "/api/manage_contents")] == ["ROOM-1"]


def test_force_location_says_where_the_spool_goes(pg):
    _force(pg)
    line = pg.locator("#swal-override-where")
    assert "Top shelf" in line.inner_text() and "now" in line.inner_text()
    pg.locator('.swal-loc-item[data-id="ROOM-1"]').click()
    assert line.inner_text().startswith("Force Move puts it in ") and "Room one" in line.inner_text()
    pg.locator('.swal-loc-item[data-id=""]').click()
    assert "Unassigned" in line.inner_text()


def test_force_location_opened_late_closes_the_help_over_it(pg):
    """It opens once its places are read. The spool window's help, opened meanwhile, lay over it, and
    the keyboard was in the filter nobody could see: the next scan was typed there."""
    window(pg, "Force Location")
    pg.locator(".swal2-cancel").click()
    pg.locator("#fcc-escape-confirm-overlay button", has_text="Yes").click()
    pg.wait_for_function("() => !window.Swal.isVisible()")
    pg.evaluate("() => { bootstrap.Modal.getOrCreateInstance(document.getElementById('spoolModal')).show(); window.openHelp('spool-window'); }")
    assert help_up(pg)
    pg.evaluate("() => { window.promptEditLocation('57', 'SHELF-1', { fromCard: true }); }")
    pg.wait_for_selector("#swal-override-search")
    pg.wait_for_timeout(100)
    assert not help_up(pg)


def test_the_help_leaves_force_locations_filter_as_it_was(pg):
    """Closing it hands the keyboard back to the box, which emptied itself whenever it got it."""
    _force(pg)
    box = pg.locator("#swal-override-search")
    left = "() => Array.from(document.querySelectorAll('.swal-loc-item')).filter((n) => n.style.display !== 'none').length"
    box.fill("room")
    few = pg.evaluate(left)
    pg.locator(".fcc-force-location [data-fcc-help]").click()
    pg.keyboard.press("Escape")
    assert not help_up(pg)
    assert box.input_value() == "room" and pg.evaluate(left) == few
    # Going back to it after a pick still brings the whole list back.
    pg.locator('.swal-loc-item[data-id="ROOM-1"]').click()
    box.click()
    assert box.input_value() == "" and pg.evaluate(left) > few


# --- The location editor -------------------------------------------------------------------------

def _shown(page, modal_id):
    return page.evaluate("(id) => document.getElementById(id).classList.contains('show')", modal_id)


@pytest.mark.parametrize("opener, title", [("window.openEdit('SHELF-1')", "Edit Location"),
                                           ("window.openAddModal()", "Add Location")])
def test_the_editor_says_add_or_edit_and_brings_the_list_back(pg, opener, title):
    """It said Edit Location while it added one; and Escape, Bootstrap's own way out, left the
    page with no window at all."""
    pg.evaluate("(rows) => { state.allLocations = rows; }", ROWS)
    pg.evaluate("() => modals.locMgrModal.show()")
    pg.evaluate(f"() => {{ {opener}; }}")
    assert pg.locator("#locModal .modal-title").inner_text() == title
    assert _shown(pg, "locModal") and not _shown(pg, "locMgrModal")
    pg.evaluate("() => bootstrap.Modal.getInstance(document.getElementById('locModal')).hide()")
    pg.wait_for_function("() => document.getElementById('locMgrModal').classList.contains('show')")
    assert not _shown(pg, "locModal")


def test_a_locations_qr_shows_its_id_and_no_code(pg):
    pg.evaluate("() => window.showGlobalQrModal('SHELF-1')")
    assert pg.locator("#loc-qr-view-label").inner_text() == "SHELF-1"
    pg.wait_for_function("() => !!document.querySelector('#loc-qr-view-container[data-qr], #loc-qr-view-container [data-qr]')")
    assert pg.evaluate("() => document.querySelector('#loc-qr-view-container[data-qr], #loc-qr-view-container [data-qr]').dataset.qr") == "LOC:SHELF-1"


# --- Enter on a picker's own ? -------------------------------------------------------------------

def test_enter_on_a_pickers_question_mark_opens_its_help_and_picks_nothing(pg):
    pg.evaluate("""(c) => { window.__picked = [];
        window.showLegacySpoolPicker({ legacy_id: '135', candidates: c },
            { onSelect: (x) => window.__picked.push(x), onAbort: () => window.__picked.push('aborted') }); }""", CANDIDATES)
    pg.evaluate("() => { document.getElementById('fcc-legacy-picker-sel').selectedIndex = 0; }")
    pg.locator("#fcc-legacy-picker-overlay [data-fcc-help]").focus()
    pg.keyboard.press("Enter")
    assert pg.evaluate("() => document.getElementById('fcc-shortcuts-overlay').style.display") == "block"
    assert pg.evaluate("() => window.__picked") == []
    pg.keyboard.press("Escape")
    pg.evaluate("() => { document.querySelector('#fcc-legacy-picker-overlay [data-fcc-help]').focus(); }")
    pg.locator("#fcc-legacy-picker-use").focus()
    pg.keyboard.press("Enter")
    assert len(pg.evaluate("() => window.__picked")) == 1, "Enter anywhere else still uses the pick"


# --- The delete question -------------------------------------------------------------------------

@pytest.mark.parametrize("opener, button, name", [
    ("openSpoolDetails(57)", "btn-spool-delete", "#57 Acme PLA Galaxy Black"),
    ("openFilamentDetails(12)", "btn-fil-delete", "#12 Acme PLA Galaxy Black")])
def test_the_delete_question_names_what_it_deletes(pg, opener, button, name):
    """By its swatch, its number and its name; it named the number alone."""
    pg.evaluate(f"() => {{ {opener}; }}")
    pg.wait_for_function("() => ['detail-color-name', 'fil-detail-title'].some((id) => {"
                         " const n = document.getElementById(id); return n && n.innerText.includes('Galaxy Black'); })"
                         " || document.body.innerText.includes('Galaxy Black')")
    pg.wait_for_timeout(300)
    pg.evaluate("(id) => document.getElementById(id).click()", button)
    pg.wait_for_selector(".fcc-delete-panel")
    for step in ("one", "two"):
        text = " ".join(pg.locator(".fcc-delete-panel").inner_text().split())
        assert name in text, f"step {step}: {text}"
        swatch = pg.locator(".fcc-delete-panel .fcc-spool-ref .fcc-keep-whole > span")
        assert swatch.count() == 1 and swatch.evaluate("""(n) => { const t = document.createElement('i');
            t.innerHTML = window.makeSwatchHtml('111111'); document.body.appendChild(t);
            const own = getComputedStyle(t.firstElementChild).background; t.remove();
            return own === getComputedStyle(n).background; }"""), f"step {step}: not its color"
        if step == "one":
            pg.locator(".fcc-delete-panel [data-fcc-delete-confirm]").click()
            pg.wait_for_selector(".fcc-delete-panel input")


# --- Settings ------------------------------------------------------------------------------------

def _settings(page):
    page.evaluate("() => window.openConfigModal()")
    page.wait_for_selector("#cfgset-save")


@pytest.mark.parametrize("key", ["server_ip", "low_stock_g"])
def test_a_label_scanned_in_a_settings_box_goes_on_as_a_scan(pg, key):
    """It was typed into the box, and the next Save sent it as the setting."""
    _settings(pg)
    box = pg.locator(f'.cfgset-input[data-key="{key}"]')
    was = box.input_value()
    box.focus()
    scan(pg, "ID:57")
    pg.wait_for_timeout(300)
    assert box.input_value() == was
    assert scanned(pg) == ["ID:57"]


@pytest.mark.parametrize("delay, stays", [(120, True), (8, False), (40, False)], ids=["by hand", "a fast scanner", "a slow one"])
def test_a_web_address_typed_by_hand_is_the_boxs(pg, delay, stays):
    """Enter after it sent it out as a scan, and put back what the box had held."""
    _settings(pg)
    box = pg.locator('.cfgset-input[data-key="server_ip"]')
    box.fill("")
    scan(pg, "http://192.0.2.10", delay)
    pg.wait_for_timeout(300)
    assert (box.input_value(), scanned(pg)) == (("http://192.0.2.10", []) if stays else ("", ["http://192.0.2.10"]))


def test_a_label_scanned_in_the_new_tag_box_adds_no_tag(pg):
    pg.evaluate("async () => { window.openConfigModal(); await window.configAttrsScan(); }")
    box = pg.locator("#config-attrs-add-input")
    box.focus()
    scan(pg, "ID:57")
    pg.wait_for_timeout(300)
    assert posts(pg, "/api/filament_attributes/add_choice") == []
    assert scanned(pg) == ["ID:57"] and box.input_value() == ""
    box.type("Silk", delay=130)
    pg.wait_for_timeout(600)
    pg.keyboard.press("Enter")
    pg.wait_for_timeout(300)
    assert [p.get("choice") for p in posts(pg, "/api/filament_attributes/add_choice")] == ["Silk"], "a person's Enter adds it"


@pytest.mark.parametrize("delay", [8, 40], ids=["a fast scanner", "a slow one"])
def test_a_label_scanned_in_the_tag_lists_filter_leaves_it_alone(pg, delay):
    """The box was drawn again at each key: a slower scan stayed in it, unsaid, and a fast one
    went on but left the list filtered by a box that read empty."""
    pg.evaluate("async () => { window.openConfigModal(); await window.configAttrsScan(); }")
    rows = "() => document.querySelectorAll('#config-attrs-results tbody .config-attrs-row-cb').length"
    box = pg.locator("#config-attrs-filter")
    box.focus()
    scan(pg, "ID:57", delay)
    pg.wait_for_timeout(300)
    assert scanned(pg) == ["ID:57"] and box.input_value() == ""
    assert pg.evaluate(rows) == 1 and "1/1" in pg.locator("#config-attrs-results").inner_text()
    pg.keyboard.type("zz", delay=130)
    text = " ".join(pg.locator("#config-attrs-results").inner_text().split())
    assert pg.evaluate(rows) == 0 and '0/1 visible for "zz"' in text and "no matches" in text
    assert pg.evaluate("() => document.activeElement.id") == "config-attrs-filter"
    pg.locator("#config-attrs-filter-clear").click()
    assert pg.evaluate(rows) == 1 and box.input_value() == "" and not pg.locator("#config-attrs-filter-clear").is_visible()


def test_the_tag_lists_ticks_go_by_what_it_shows(pg):
    """Everything on it ticks the ones it shows, and a tick outlives the filter."""
    fils = [{"id": i, "vendor": "Acme", "material": "PLA", "name": n, "attributes": [], "archived": False}
            for i, n in ((12, "Galaxy Black"), (42, "Jet Black"), (57, "Signal Red"))]
    pg.fcc_answers["/api/filament_attributes/report"] = {**ANSWERS["/api/filament_attributes/report"], "filaments": fils}
    pg.evaluate("async () => { window.openConfigModal(); await window.configAttrsScan(); }")
    said = lambda: (pg.locator("#config-attrs-sel-count").inner_text(), pg.locator("#config-attrs-bulk-add").is_enabled(),  # noqa: E731
                    pg.locator("#config-attrs-select-all").is_checked())
    assert said() == ("0", False, False)
    pg.locator("#config-attrs-filter").fill("black")
    pg.locator("#config-attrs-select-all").check()
    assert said() == ("2", True, True)
    pg.locator("#config-attrs-filter").fill("")
    assert said() == ("2", True, False)
    pg.locator('.config-attrs-row-cb[data-fid="57"]').check()
    assert said()[0] == "3"
    pg.locator("#config-attrs-bulk-add").click()
    pg.wait_for_timeout(200)
    assert [sorted(p["filament_ids"]) for p in posts(pg, "/api/filament_attributes/bulk_set")] == [[12, 42, 57]]


def test_a_field_order_preview_that_failed_says_what_it_couldnt_read(pg):
    """Nothing had been tried, and it said some fields could not be moved."""
    none = {"updated": 0, "would_update": 0, "skipped": 0, "changes": [], "errors": []}
    pg.fcc_answers["/api/spoolman/restore_field_order"] = {
        "success": False, "summary": {"filament": {**none, "errors": ["GET failed: 500"]}, "spool": none}}
    pg.evaluate("async () => { window.openConfigModal(); await window.configRestoreFieldOrder(); }")
    text = pg.locator("#config-restore-field-order-results").inner_text()
    assert "FCC couldn't read every field" in text and "could not be moved" not in text


def test_a_double_click_that_closes_the_sweep_presses_nothing_under_it(pg):
    pg.evaluate("() => { window.__clicks = 0; document.addEventListener('click', () => { window.__clicks += 1; }); }")
    for sel in ("#sweep-overlay-cancel", "#sweep-overlay-cancel-x"):
        window(pg, "Sweep Unused Tags")
        spot = _middle(pg, sel)
        pg.mouse.click(*spot)
        before = pg.evaluate("() => window.__clicks")
        pg.wait_for_timeout(100)
        second_press(pg)
        assert pg.locator("#fcc-sweep-unused-overlay").count() == 0
        assert pg.evaluate("() => window.__clicks") == before, sel
        pg.wait_for_timeout(ARM_MS)


def test_a_setting_shows_a_choices_words_and_sends_its_value(pg):
    _settings(pg)
    said = pg.evaluate("() => Array.from(document.querySelectorAll('#configModal select.cfgset-input option'))"
                       ".filter((o) => o.value !== o.text).map((o) => [o.value, o.text])")
    assert ["set_used", "Set Used"] in said and ["gross", "Gross"] in said


@pytest.mark.parametrize("opener, sel", [
    ("window.settingsDangerConfirm({ id: 'fcc-t-danger', title: 'Remove it?', lines: ['Gone.'], yesLabel: 'Remove' })", "#fcc-t-danger"),
    ("window.openConfigModal(); window.configAttrsScan().then(() => document.getElementById('config-attrs-sweep-btn').click())",
     "#fcc-sweep-unused-overlay"),
    (next(w[2] for w in WINDOWS if w[0] == "Import settings"), "#fcc-config-import-overlay")], ids=["a yes or no", "the sweep", "the import"])
def test_a_scan_does_nothing_behind_a_settings_question(pg, opener, sel):
    """It went on behind the question: the scanned spool was in the buffer, or on a toolhead."""
    pg.evaluate(opener if "=>" in opener.split("{")[0] else f"() => {{ {opener}; }}")
    pg.wait_for_selector(sel)
    pg.evaluate("() => window.processScan('ID:57', 'barcode')")
    pg.wait_for_timeout(200)
    assert scanned(pg) == []
    assert "Answer the question on screen first" in toasts(pg)
    assert "Answer the question on screen first" in pg.locator(sel).inner_text(), "the toast lies under it"


QUESTIONS = [("a label printer's question", "#fcc-lps-confirm", '[data-dc="yes"]'),
             ("Sweep Unused Tags", "#fcc-sweep-unused-overlay", "#sweep-overlay-commit"),
             ("Import settings", "#fcc-config-import-overlay", "#cfgio-apply")]


@pytest.mark.parametrize("name, sel, _yes", QUESTIONS, ids=[q[0] for q in QUESTIONS])
def test_the_cancel_code_answers_a_settings_question(pg, name, sel, _yes):
    window(pg, name)
    before = len(pg.fcc_posts)
    pg.evaluate("() => { document.activeElement.blur(); }")
    scan(pg, "CMD:CANCEL")
    pg.wait_for_function("(s) => !document.querySelector(s)", arg=sel, timeout=5000)
    assert pg.fcc_posts[before:] == []


@pytest.mark.parametrize("name, sel, yes", QUESTIONS[1:], ids=[q[0] for q in QUESTIONS[1:]])
def test_a_settings_questions_yes_waits_out_a_double_click(pg, name, sel, yes):
    window(pg, name)
    before = len(pg.fcc_posts)
    pg.locator(f"{sel} {yes}").click()
    pg.wait_for_timeout(200)
    assert pg.locator(sel).count() == 1 and pg.fcc_posts[before:] == []
    assert pg.locator(f"{sel} {yes}").is_enabled()
    pg.wait_for_timeout(ARM_MS)
    pg.locator(f"{sel} {yes}").click()
    pg.wait_for_function("(s) => !document.querySelector(s)", arg=sel, timeout=5000)


LABEL_PRINTERS = {"success": True, "server_now": 1000, "helper_files": "aaa", "printers": [
    {"id": "p1", "name": "Garage", "token": "made-up", "made_at": 1, "seen_at": None, "helper_says": "", "pc": "", "files": None,
     "set_up": "/label-helper/garage", "waits": "added", "by_hand": False, "token_at": 1}]}


@pytest.mark.parametrize("act, method", [("remove", "DELETE"), ("new_token", "POST")])
def test_a_label_printers_yes_waits_out_a_double_click(pg, act, method):
    pg.fcc_answers["/api/label_printers"] = LABEL_PRINTERS
    pg.evaluate("() => { window.openConfigModal(); }")
    if act == "new_token":
        pg.locator('#config-label-printers [data-lps-act="hand"]').click()
    pg.locator(f'#config-label-printers [data-lps-act="{act}"]').click()
    pg.wait_for_selector("#fcc-lps-confirm")
    pg.locator('#fcc-lps-confirm [data-dc="yes"]').click()
    pg.wait_for_timeout(200)
    asked = lambda: [m for m, p, _b in pg.fcc_posts if p.startswith("/api/label_printers/")]  # noqa: E731
    assert asked() == [] and pg.locator("#fcc-lps-confirm").count() == 1
    pg.wait_for_timeout(ARM_MS)
    pg.locator('#fcc-lps-confirm [data-dc="yes"]').click()
    pg.wait_for_timeout(200)
    assert asked() == [method]


@pytest.mark.parametrize("button, sel, path", [
    (".config-attrs-rm-choice", "#fcc-attr-remove-confirm", "/api/filament_attributes/remove_choice"),
    (".config-attrs-purge-choice", "#fcc-attr-purge-confirm", "/api/filament_attributes/remove_choice")])
def test_a_double_clicks_second_press_removes_no_tag(pg, button, sel, path):
    pg.evaluate("async () => { window.openConfigModal(); await window.configAttrsScan(); }")
    pg.locator(button).first.click()
    pg.wait_for_selector(sel)
    pg.locator(f'{sel} [data-dc="yes"]').click()
    pg.wait_for_timeout(100)
    assert posts(pg, path) == [] and pg.locator(sel).is_visible()
    pg.wait_for_timeout(ARM_MS)
    pg.locator(f'{sel} [data-dc="yes"]').click()
    pg.wait_for_timeout(200)
    assert len(posts(pg, path)) == 1


def test_a_save_with_no_answer_says_the_page_cant_tell(pg):
    """It said "Settings save error: Failed to fetch", as if nothing was saved."""
    _settings(pg)
    pg.route("**/api/config", lambda r: r.abort() if r.request.method == "PUT" else r.fallback())
    pg.locator('.cfgset-input[data-key="low_stock_g"]').fill("300")
    pg.locator("#cfgset-save").click()
    pg.wait_for_function("() => !/Saving/.test(document.getElementById('cfgset-status').textContent)")
    for words in (toasts(pg), pg.locator("#cfgset-status").inner_text()):
        assert "can't tell whether that was saved" in words, words
        assert "fetch" not in words


def _saved(page):
    return [p["values"] for p in posts(page, "/api/config")]


def test_settings_save_only_what_was_changed(pg):
    """Every value the window showed went out, so one another browser had changed since came back."""
    pg.fcc_answers["/api/config"] = lambda method, path: ({"ok": True, "saved": ["low_stock_g"]} if method == "PUT" else {
        "schema": config_schema.schema_for_ui(), "values": {"low_stock_g": 250, "server_ip": "10.0.0.9"}})
    _settings(pg)
    save, box = pg.locator("#cfgset-save"), pg.locator('.cfgset-input[data-key="low_stock_g"]')
    save.click()
    pg.wait_for_timeout(200)
    assert _saved(pg) == [] and "Nothing left to save" in toasts(pg)
    for grams in ("300", "250"):            # and back again: the second save counts from the first
        pg.wait_for_timeout(ARM_MS)         # Save takes no double click's second press
        box.fill(grams)
        save.click()
        pg.wait_for_function("() => document.getElementById('cfgset-status').textContent === '✓ Saved'")
        pg.evaluate("() => { document.getElementById('cfgset-status').textContent = ''; }")
    assert _saved(pg) == [{"low_stock_g": "300"}, {"low_stock_g": "250"}]


def test_a_browsers_own_setting_can_be_set_back(pg):
    """Saved once, then set back to what it was: that Save stored nothing."""
    pg.fcc_answers["/api/config"] = lambda method, path: ({"ok": True, "saved": []} if method == "PUT" else {
        "schema": config_schema.schema_for_ui(), "values": {}})
    _settings(pg)
    box = pg.locator('.cfgset-input[data-key="fcc.weighEntry.defaultMode"]')
    was = box.input_value()
    for mode in ("net" if was != "net" else "gross", was):
        pg.wait_for_timeout(ARM_MS)         # Save takes no double click's second press
        box.select_option(mode)
        pg.locator("#cfgset-save").click()
        pg.wait_for_timeout(200)
        assert pg.evaluate("() => localStorage.getItem('fcc.weighEntry.defaultMode')") == mode
    assert _saved(pg) == []


TOOLHEADS = {"ok": True, "entries": [{"location_id": "PRINTER-1", "printer_name": "Printer one", "position": 0}],
             "printer_creds": {}, "printer_rows": []}


def test_the_last_toolhead_isnt_said_to_be_taken_off(pg):
    """The list went out empty, the server kept it as it was, and the page said "Toolheads saved"."""
    pg.fcc_answers["/api/printer_map"] = lambda method, path: ({"ok": True} if method == "PUT" else TOOLHEADS)
    pg.evaluate("() => { window.openConfigModal(); }")
    pg.locator(".pm-row .pm-remove").click()
    pg.locator("#pm-save").click()
    pg.wait_for_selector(".pm-row .pm-loc")            # its row is back
    assert posts(pg, "/api/printer_map") == []
    assert "FCC keeps at least one toolhead" in toasts(pg) and "Toolheads saved" not in toasts(pg)


def test_a_double_click_takes_one_toolhead_off(pg):
    """The next row moved up under the pointer, and the second press took that one off too."""
    heads = [{"location_id": f"PRINTER-1-{i}", "printer_name": "Printer one", "position": i} for i in range(4)]
    pg.fcc_answers["/api/printer_map"] = dict(TOOLHEADS, entries=heads)
    pg.evaluate("() => { window.openConfigModal(); }")
    row = pg.locator(".pm-row .pm-remove").nth(1)
    row.scroll_into_view_if_needed()
    b = row.bounding_box()
    spot = (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    left = lambda: pg.locator(".pm-row .pm-loc").evaluate_all("(n) => n.map((x) => x.value.slice(-1)).join('')")  # noqa: E731
    pg.mouse.click(*spot)
    pg.wait_for_timeout(150)
    second_press(pg)
    pg.wait_for_timeout(50)
    assert left() == "023"
    pg.wait_for_timeout(ARM_MS)
    pg.mouse.click(*spot)
    assert len(left()) == 2, "a press of its own takes another"


def test_a_toolhead_taken_off_says_its_location_went_too(pg):
    two = dict(TOOLHEADS, entries=TOOLHEADS["entries"] + [{"location_id": "PRINTER-2", "printer_name": "Two", "position": 0}])
    pg.fcc_answers["/api/printer_map"] = lambda method, path: (
        {"ok": True, "removed_toolhead_rows": ["PRINTER-2"]} if method == "PUT" else two)
    pg.evaluate("() => { window.openConfigModal(); }")
    pg.locator(".pm-row .pm-remove").nth(1).click()
    pg.locator("#pm-save").click()
    pg.wait_for_function("() => /Toolheads saved/.test((document.getElementById('toast-container') || {}).innerText || '')")
    assert "PRINTER-2 taken off the location list too" in toasts(pg)


@pytest.mark.parametrize("do, path", [("configAttrsAddChoice('Silk')", "add_choice"),
                                      ("configAttrsRemoveChoice('Matte', true)", "remove_choice"),
                                      ("configAttrsUnhideChoice('Old')", "unhide_choice"),
                                      ("configAttrsPurgeChoice('Old')", "remove_choice")])
def test_a_tag_change_with_no_answer_says_the_page_cant_tell(pg, do, path):
    pg.route(f"**/api/filament_attributes/{path}", lambda r: r.abort())
    pg.evaluate("async () => { window.openConfigModal(); await window.configAttrsScan(); }")
    pg.evaluate(f"async () => {{ await window.{do}; }}")
    assert "can't tell whether that was done" in toasts(pg), toasts(pg)


@pytest.mark.parametrize("path, host, do, what", [
    ("/api/config", "#config-generated-settings", "renderConfigSettings()", "the settings can't be shown"),
    ("/api/printer_map", "#config-printer-map", "renderPrinterMap()", "the toolheads can't be listed"),
    ("/api/filament_attributes/report", "#config-attrs-results", "configAttrsScan()", "the tags can't be listed"),
])
def test_a_part_of_settings_that_couldnt_be_read_says_so_in_plain_words(pg, path, host, do, what):
    """It said "Failed to load settings: Failed to fetch", "Load error: Failed to fetch"."""
    pg.evaluate("() => { window.openConfigModal(); }")
    def fail(route):
        if said == "FCC didn't answer":
            route.abort()
        else:
            route.fulfill(status=500, content_type="text/html", body="<h1>no</h1>")

    for said in ("FCC didn't answer", "FCC answered HTTP 500"):
        pg.route(f"**{path}", fail)
        pg.evaluate(f"async () => {{ await window.{do}; }}")
        words = pg.locator(host).inner_text().strip()
        assert words == f"{said}, so {what}. Try again in a moment.", words
        pg.unroute(f"**{path}")


HOLD_ALL = """(path) => { const real = window.fetch; window.__held = [];
    window.fetch = (u, o) => (String(u).split('?')[0] === path ? new Promise((resolve) => {
        window.__held.push((body) => resolve(new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } })));
    }) : real(u, o)); }"""


def test_an_older_tag_report_paints_over_no_newer_one(pg):
    """Two tags added one after the other: the first's report came last, and the second was missing."""
    pg.evaluate("() => { window.openConfigModal(); }")
    pg.evaluate(HOLD_ALL, "/api/filament_attributes/report")
    pg.evaluate("() => { window.configAttrsScan(); window.configAttrsScan(); }")
    report = ANSWERS["/api/filament_attributes/report"]
    for i, choices in ((1, ["Matte", "Silk", "Glow"]), (0, ["Matte", "Silk"])):
        pg.evaluate("([i, body]) => window.__held[i](body)", [i, dict(report, choices=choices)])
        pg.wait_for_timeout(150)
    assert "Glow" in pg.locator("#config-attrs-results").inner_text()
    assert pg.locator("#btn-config-attrs-scan").is_enabled()


def test_settings_opened_again_keep_what_was_typed(pg):
    """The first opening's answer came after the second's, and put a typed value back."""
    pg.evaluate("() => { window.openConfigModal(); }")
    pg.evaluate(HOLD_ALL, "/api/config")
    pg.evaluate("() => { window.renderConfigSettings(); window.renderConfigSettings(); }")
    said = {"schema": config_schema.schema_for_ui(), "values": {"low_stock_g": 250}}
    pg.evaluate("([i, body]) => window.__held[i](body)", [1, said])
    box = pg.locator('.cfgset-input[data-key="low_stock_g"]')
    box.fill("300")
    pg.evaluate("([i, body]) => window.__held[i](body)", [0, said])
    pg.wait_for_timeout(150)
    assert box.input_value() == "300"


@pytest.mark.parametrize("name, sel, yes, path, said", [
    ("Sweep Unused Tags", "#fcc-sweep-unused-overlay", "#sweep-overlay-commit", "/api/filament_attributes/sweep_unused",
     "can't tell whether they were swept"),
    ("Sweep Unused Tags", "#fcc-sweep-unused-overlay", "#sweep-overlay-commit", None, "Sweep failed: Spoolman refused it.")],
    ids=["no answer", "refused"])
def test_a_sweep_that_failed_says_so_on_its_question(pg, name, sel, yes, path, said):
    """Its toast lies under the question: not one word of it could be read."""
    window(pg, name)
    if path:
        pg.route(f"**{path}", lambda r: r.abort())
    else:
        pg.fcc_answers["/api/filament_attributes/sweep_unused"] = {"success": False, "msg": "Spoolman refused it."}
    pg.wait_for_timeout(ARM_MS)
    pg.locator(f"{sel} {yes}").click()
    pg.wait_for_function("(s) => !document.querySelector(s).disabled", arg=yes, timeout=5000)
    assert said in pg.locator(f"{sel} [data-q-flash]").inner_text()


def test_a_sweep_that_finds_nothing_left_says_so(pg):
    """An earlier one had landed, its answer lost: "Swept 0 tags: "."""
    window(pg, "Sweep Unused Tags")
    pg.fcc_answers["/api/filament_attributes/sweep_unused"] = {"success": True, "removed": []}
    pg.wait_for_timeout(ARM_MS)
    pg.locator("#sweep-overlay-commit").click()
    pg.wait_for_function("() => !document.getElementById('fcc-sweep-unused-overlay')", timeout=5000)
    assert "Nothing was left to sweep" in toasts(pg) and "Swept 0" not in toasts(pg)


@pytest.mark.parametrize("do, path, host", [
    ("configRestoreFieldOrderApply()", "/api/spoolman/restore_field_order", "#config-restore-field-order-results"),
    ("fcc_import", "/api/config/import", None), ("fcc_toolheads", "/api/printer_map", None)],
    ids=["the field order", "the import", "the toolheads"])
def test_a_change_in_settings_with_no_answer_says_the_page_cant_tell(pg, do, path, host):
    if do == "fcc_import":
        window(pg, "Import settings")
        pg.evaluate("() => { window.fetch = () => Promise.reject(new TypeError('Failed to fetch')); }")
        pg.wait_for_timeout(ARM_MS)
        pg.locator("#cfgio-apply").click()
    elif do == "fcc_toolheads":
        pg.fcc_answers["/api/printer_map"] = TOOLHEADS
        pg.evaluate("() => { window.openConfigModal(); }")
        pg.wait_for_selector(".pm-row .pm-loc")
        pg.route(f"**{path}", lambda r: r.abort() if r.request.method == "PUT" else r.fallback())
        pg.locator("#pm-save").click()
    else:
        pg.route(f"**{path}", lambda r: r.abort())
        pg.evaluate(f"async () => {{ window.openConfigModal(); await window.{do}; }}")
    said = (lambda: pg.locator(host).inner_text()) if host else (lambda: toasts(pg))
    pg.wait_for_timeout(400)
    assert "FCC didn't answer, so the page can't tell whether" in said(), said()
    assert "fetch" not in said()


def test_a_printer_with_no_login_names_settings_part(pg):
    said = pg.evaluate("() => window.printerCheckNote({ known: false, reason: 'no_credentials', printer_name: 'Printer one' })")
    assert "⚙️ Settings, under 🔌 Printer Connections" in said and "Config" not in said


# --- The search panel ----------------------------------------------------------------------------

def _search(page):
    asked = []
    page.fcc_answers["/api/search"] = lambda _m, path: (asked.append(parse_qs(urlparse(path).query, keep_blank_values=True)),
                                                        {"success": True, "results": SEARCH_ROWS})[1]
    page.evaluate("() => { window.SearchEngine.open(); }")
    return asked


@pytest.mark.parametrize("typed, sent", [("#42", "42"), ("black #42", "black 42"), ("#", "#"), ("c#", "c#"),
                                         ("RAL#3020", "RAL#3020")])
def test_the_search_finds_a_number_written_as_fcc_writes_it(pg, typed, sent):
    asked = _search(pg)
    pg.locator("#global-search-query").fill(typed)
    pg.wait_for_function("() => document.querySelectorAll('#global-search-results .fcc-spool-card, #global-search-results > div').length > 1")
    assert asked[-1]["q"] == [sent]
    assert asked[-1]["strict"] == ["1"], "a search Spoolman didn't answer says so"


def test_a_picked_filter_alone_keeps_its_results_when_the_panel_opens_again(pg):
    asked = _search(pg)
    box = pg.locator("#global-search-deployed")
    value = box.evaluate("(b) => Array.from(b.options).map((o) => o.value).find(Boolean)")
    box.evaluate("(b, v) => { b.value = v; b.dispatchEvent(new Event('change', { bubbles: true })); }", value)
    pg.wait_for_function("() => document.getElementById('global-search-results').innerText.includes('Glow')")
    assert asked[-1]["deployed"] == [value]
    pg.evaluate("() => { bootstrap.Offcanvas.getInstance(document.getElementById('offcanvasSearch')).hide(); window.SearchEngine.open(); }")
    pg.wait_for_timeout(200)
    text = pg.locator("#global-search-results").inner_text()
    assert "Glow" in text and "Type to search" not in text


def _pulse(page, updated=None):
    page.evaluate("""(u) => { document.dispatchEvent(new CustomEvent('inventory:sync-pulse', { detail: u ? { updatedSpool: u } : {} })); }""",
                  updated)


def test_a_change_refreshes_a_list_only_a_filter_made(pg):
    asked = _search(pg)
    pg.locator("#global-search-deployed").evaluate(
        "(b) => { b.selectedIndex = 1; b.dispatchEvent(new Event('change', { bubbles: true })); }")
    pg.wait_for_function("() => document.getElementById('global-search-results').innerText.includes('Glow')")
    n = len(asked)
    _pulse(pg)
    pg.wait_for_timeout(300)
    assert len(asked) > n              # the page's own heartbeat may ask too


@pytest.mark.parametrize("then", ["Spoolman down", "FCC down", "the box emptied"])
def test_the_results_before_dont_come_back_under_newer_words(pg, then):
    """A spool of the search before was weighed: its list was drawn under what is searched now."""
    _search(pg)
    box, said = pg.locator("#global-search-query"), lambda: pg.locator("#global-search-results").inner_text()
    box.fill("glow")
    pg.wait_for_function("() => document.getElementById('global-search-results').innerText.includes('Glow')")
    if then == "Spoolman down":
        pg.fcc_answers["/api/search"] = {"success": False, "msg": "Spoolman didn't answer."}
    elif then == "FCC down":
        pg.route("**/api/search?*", lambda r: r.abort())
    box.fill("" if then == "the box emptied" else "petg blue")
    pg.wait_for_function("() => /didn't answer|Type to search/.test(document.getElementById('global-search-results').innerText)")
    _pulse(pg, {"id": SEARCH_ROWS[0]["id"], "updates": {"remaining_weight": 5}})
    pg.wait_for_timeout(200)
    assert "Glow" not in said(), said()


def test_a_scan_on_the_color_box_is_a_scan(pg):
    """The keyboard stays on it after a pick: the next label was lost, with nothing said."""
    _search(pg)
    pg.evaluate("""() => { window.__stopped = []; window.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') window.__stopped.push(e.defaultPrevented); }); }""")
    pg.locator("#global-search-color-picker").focus()
    scan(pg, "ID:57")
    pg.wait_for_timeout(300)
    assert scanned(pg) == ["ID:57"] and pg.evaluate("() => window.__stopped") == [True]
    pg.locator("#global-search-color-picker").focus()
    pg.wait_for_timeout(2100)
    pg.evaluate("() => { document.getElementById('global-search-color-picker').addEventListener('click', (e) => e.preventDefault()); }")
    pg.keyboard.press("Enter")
    assert pg.evaluate("() => window.__stopped") == [True, False], "a person's Enter still opens the colors"


def test_a_label_scanned_on_spools_or_filaments_is_a_scan(pg):
    """After a press on Filaments the keyboard is on that radio, which swallowed the scan."""
    _search(pg)
    pg.evaluate("() => { document.getElementById('searchTypeFilaments').focus(); }")
    scan(pg, "ID:57")
    pg.wait_for_timeout(300)
    assert scanned(pg) == ["ID:57"]
    assert pg.evaluate("() => document.getElementById('searchTypeSpools').checked")


# --- Low stock -----------------------------------------------------------------------------------

@pytest.mark.parametrize("delay", [8, 40], ids=["a fast scanner", "a slow one"])
@pytest.mark.parametrize("name, box", [("Low stock", "[data-stock-filter]"),
                                       ("Exclude from Low and Out", "[data-stock-note-input]")])
def test_a_label_scanned_in_low_stocks_boxes_goes_on_as_a_scan(pg, name, box, delay):
    """A scanner slower than 30 ms a key left it in the box, unsaid: in the note it was saved with it."""
    window(pg, name)
    field = pg.locator(box)
    field.fill("matte")
    field.press("End")
    scan(pg, "ID:57", delay)
    pg.wait_for_timeout(300)
    assert scanned(pg) == ["ID:57"] and field.input_value() == "matte"


def test_the_second_press_on_exclude_opens_no_filament(pg):
    """It closes once FCC has answered: the second press landed on the list's row under it."""
    pg.fcc_answers["/api/filament/"] = {"success": True}
    window(pg, "Exclude from Low and Out")
    pg.locator('input[name="fcc-stock-reason"]').first.check()
    spot = _middle(pg, "#fcc-low-stock-reason [data-stock-dlg-save]")
    pg.evaluate("() => { window.__heard = 0; document.addEventListener('click', (e) => { if (e.isTrusted) window.__heard += 1; }, true); }")
    pg.mouse.click(*spot)
    pg.wait_for_function("() => !document.getElementById('fcc-low-stock-reason')", timeout=5000)
    second_press(pg)
    pg.wait_for_timeout(50)
    assert pg.evaluate("() => window.__heard") == 1


# --- Edit Filament and Edit Manufacturer ----------------------------------------------------------

@pytest.mark.parametrize("delay", [8, 40], ids=["a fast scanner", "a slow one"])
@pytest.mark.parametrize("name, box, was", [
    ("Edit Filament", "#editfil-name", "Galaxy Black"), ("Edit Filament", "#editfil-spool-weight", "210"),
    ("Edit Filament", "#editfil-weight", "1000"), ("Edit Filament", "#editfil-bed", "60"),
    ("Edit Filament", "#editfil-comment", "Dry it first."), ("Edit Filament", "#editfil-product-url", "https://example.com/a"),
    ("Edit Manufacturer", "#vendoredit-name", "Acme"), ("Edit Manufacturer", "#vendoredit-empty-weight", "200"),
    ("Edit Manufacturer", "#vendoredit-comment", "Old stock.")])
def test_a_label_scanned_in_an_editors_box_goes_on_as_a_scan(pg, name, box, was, delay):
    """It was typed in, and Save sent it: "AcmeID:57" for the name, 20057 g for an empty spool of 200."""
    window(pg, name)
    pg.wait_for_timeout(200)
    field = pg.locator(box)
    field.fill(was)
    field.press("End")
    scan(pg, "ID:57", delay)
    pg.wait_for_timeout(300)
    assert scanned(pg) == ["ID:57"] and field.input_value() == was


def test_a_note_typed_by_hand_keeps_a_line_that_reads_like_a_label(pg):
    """In a box of several lines Enter ends a line: only a scanner's pace makes one a scan."""
    window(pg, "Edit Filament")
    note = pg.locator("#editfil-comment")
    note.fill("")
    note.focus()
    scan(pg, "https://example.com/pla", 110)
    scan(pg, "ID:5 is bent", 110)
    pg.wait_for_timeout(300)
    assert scanned(pg) == [] and note.input_value() == "https://example.com/pla\nID:5 is bent\n"


def test_a_scan_makes_no_weight_the_filaments_own(pg):
    """The manufacturer's weight, shown with ↩, stays the manufacturer's."""
    window(pg, "Edit Filament")
    badge, box = pg.locator("#editfil-spool-weight-inherited-badge"), pg.locator("#editfil-spool-weight")
    pg.wait_for_function("() => document.getElementById('editfil-spool-weight').value === '200'")
    assert badge.is_visible()
    box.focus()
    for text in ("ID:57", "LEG:135"):
        scan(pg, text)
        pg.wait_for_timeout(200)
    assert scanned(pg) == ["ID:57", "LEG:135"]
    assert box.input_value() == "200" and badge.is_visible()


@pytest.mark.parametrize("made_theirs", ["Use Vendor", "typed"])
def test_a_scan_leaves_a_weight_the_person_made_the_filaments_own(pg, made_theirs):
    """The same figure as the manufacturer's, but chosen: Save sends it, a scan or not."""
    window(pg, "Edit Filament")
    badge, box = pg.locator("#editfil-spool-weight-inherited-badge"), pg.locator("#editfil-spool-weight")
    pg.wait_for_function("() => document.getElementById('editfil-spool-weight').value === '200'")
    if made_theirs == "Use Vendor":
        pg.evaluate("() => { document.getElementById('editfil-copy-vendor-wt').click(); }")
    else:
        box.press("ControlOrMeta+a")
        pg.keyboard.type("200", delay=60)
    assert not badge.is_visible()
    box.focus()
    scan(pg, "LEG:135")
    pg.wait_for_timeout(200)
    assert scanned(pg) == ["LEG:135"] and box.input_value() == "200" and not badge.is_visible()


@pytest.mark.parametrize("box", ["#editfil-product-url", "#editfil-external-query"])
def test_a_web_address_scanned_into_a_box_that_takes_one_stays_there(pg, box):
    """Import from External says to scan a Prusament spool's QR into its box."""
    window(pg, "Edit Filament")
    qr = "https://prusament.com/spool/17705/5b1a183b26/"
    pg.locator(box).focus()
    scan(pg, qr)
    pg.wait_for_timeout(300)
    assert scanned(pg) == [] and pg.locator(box).input_value() == qr


# --- Multi-Spool Search --------------------------------------------------------------------------

@pytest.mark.parametrize("button", ["executeMultiSpoolAdd", "closeMultiSpoolModal"])
def test_a_double_click_that_closes_multi_spool_presses_nothing_under_it(pg, button):
    """It lies over the print queue, open under it: the second press landed there."""
    pg.evaluate("() => window.openQueueModal()")
    pg.wait_for_selector("#queueModal.show")
    pg.evaluate("""() => { window.__clicks = 0; document.addEventListener('click', () => { window.__clicks += 1; });
        window.findMultiSpoolFilaments(); }""")
    pg.wait_for_selector("#multiSpoolModal.show")
    at = pg.locator(f'#multiSpoolModal button[onclick*="{button}"]').last.bounding_box()
    x, y = at["x"] + at["width"] / 2, at["y"] + at["height"] / 2
    pg.mouse.click(x, y)
    assert not _shown(pg, "multiSpoolModal")
    before = pg.evaluate("() => window.__clicks")
    pg.wait_for_timeout(120)
    second_press(pg)
    assert pg.evaluate("() => window.__clicks") == before
    pg.wait_for_timeout(ARM_MS)
    pg.mouse.click(x, y)
    assert pg.evaluate("() => window.__clicks") == before + 1, "a later press is its own"


# --- Print Reviews -------------------------------------------------------------------------------

@pytest.mark.parametrize("button, path, said", [
    (".fcc-cr-confirm", "confirm", "can't tell whether that was charged"),
    (".fcc-cr-discard", "dismiss", "can't tell whether this card is gone")])
def test_a_review_with_no_answer_says_the_page_cant_tell(pg, button, path, said):
    """It said "Confirm failed.", and the grams may have been charged."""
    pg.route(f"**/api/cancel_deduct/{path}", lambda r: r.abort())
    pg.evaluate("() => window.openCancelReview()")
    press = pg.locator(f"#fcc-cancel-review-overlay {button}").first
    press.click()
    if path == "dismiss":
        pg.wait_for_timeout(ARM_MS + 50)
        press.click()
    pg.wait_for_function("() => /answer/.test(document.querySelector('#fcc-cancel-review-overlay .fcc-cr-card').innerText)")
    text = " ".join(pg.locator("#fcc-cancel-review-overlay .fcc-cr-card").first.inner_text().split())
    assert "FCC didn't answer, so the page " + said in text and "failed." not in text

# --- A dryer box's label with a list open --------------------------------------------------------

HELD = """() => { state.heldSpools = [{ id: 42, display: '#42 Acme PLA (Black)', color: '000000', location: 'Unassigned' }]; }"""


def picker(page):
    return page.evaluate("() => window.isSlotPickerOpen()")


@pytest.mark.parametrize("name, gone", [
    ("Loose spools", "#fcc-loose-list"), ("Low stock", "#fcc-low-stock-overlay"),
    ("Exclude from Low and Out", "#fcc-low-stock-reason"), ("Matched Prusament spool", "#fcc-prusament-matched-overlay")])
def test_a_list_gives_way_to_the_question_a_boxs_label_asks(pg, name, gone):
    """Nothing seemed to happen: the slot picker opens over no other window, and the toast that
    said so lay under the list. The buffer stayed as it was."""
    window(pg, name)
    pg.evaluate(HELD)
    pg.fcc_answers["/api/identify_scan"] = {"type": "location", "id": "DRYBOX-1", "contents": []}
    assert pg.locator(gone).count() == 1
    pg.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
    scan(pg, "LOC:DRYBOX-1")
    pg.wait_for_function("() => window.isSlotPickerOpen()", timeout=5000)
    assert pg.locator(gone).count() == 0 and pg.locator("#fcc-low-stock-overlay").count() == 0


def test_a_window_with_something_to_finish_keeps_the_picker_out(pg):
    """A weight being typed: the picker doesn't open over it, and says why."""
    window(pg, "the wizard's Weigh from Scale")
    pg.evaluate(HELD)
    pg.fcc_answers["/api/identify_scan"] = {"type": "location", "id": "DRYBOX-1", "contents": []}
    scan(pg, "LOC:DRYBOX-1")
    pg.wait_for_timeout(600)
    assert not picker(pg) and pg.locator("#fcc-weight-entry-overlay").count() == 1
    assert "won't open over it" in pg.evaluate("() => document.getElementById('toast-container').innerText")


# --- Matched Prusament ---------------------------------------------------------------------------

def test_a_new_prusament_spools_wizard_opens_in_front(pg):
    """The QR of a spool FCC doesn't have, scanned while the window about another one is up: the
    wizard opened behind it, and on the screen nothing happened."""
    window(pg, "Matched Prusament spool")
    pg.fcc_answers["/api/identify_scan"] = {
        "type": "prusament_new", "url": "https://prusament.com/spool/17706/aaaa/", "template": {
            "name": "Prusament PLA Galaxy Black", "material": "PLA", "weight": 1000, "spool_weight": 200,
            "color_hex": "111111", "extra": {}, "vendor": {"name": "Prusament"}}}
    scan(pg, "https://prusament.com/spool/17706/aaaa/")
    pg.wait_for_function("() => document.getElementById('wizardModal').classList.contains('show')", timeout=8000)
    assert pg.locator("#fcc-prusament-matched-overlay").count() == 0


# --- Print Reviews ------------------------------------------------------------------------------

def test_print_reviews_dont_say_that_closing_keeps_what_was_typed(pg):
    """The cards wait; a weight typed on one doesn't (typed, closed, opened again: gone)."""
    window(pg, "Print Reviews")
    said = pg.locator("#fcc-cancel-review-overlay").inner_text()
    assert "keeps everything" not in said
    assert "keeps every card" in said


# --- Sweep ---------------------------------------------------------------------------------------

HOLD = """(path) => { const real = window.fetch;
    window.fetch = (u, o) => (String(u).startsWith(path) ? new Promise((resolve) => {
        window.__answer = (body) => resolve(new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } }));
    }) : real(u, o)); }"""


def test_a_sweep_on_its_way_isnt_called_off(pg):
    """Cancel, ✕ and Escape closed the window while the sweep went on: it looked called off. And a
    box ticked meanwhile gave its button back, for a second sweep."""
    window(pg, "Sweep Unused Tags")
    pg.evaluate(HOLD, "/api/filament_attributes/sweep_unused")
    q = pg.locator("#fcc-sweep-unused-overlay")
    pg.wait_for_timeout(ARM_MS)
    q.locator("#sweep-overlay-commit").click()
    pg.wait_for_function("() => typeof window.__answer === 'function'")
    for sel in ("#sweep-overlay-cancel", "#sweep-overlay-cancel-x", "#sweep-overlay-all", "#sweep-overlay-none",
                "#sweep-overlay-commit", ".sweep-overlay-cb"):
        assert q.locator(sel).first.is_disabled(), sel
    pg.keyboard.press("Escape")
    scan(pg, "CMD:CANCEL")
    pg.wait_for_timeout(300)
    assert q.count() == 1, "the window closed over a sweep that goes on"
    pg.evaluate("() => window.__answer({ success: true, removed: ['Matte'] })")
    pg.wait_for_function("() => !document.getElementById('fcc-sweep-unused-overlay')", timeout=5000)


def test_a_sweep_that_failed_gives_its_buttons_back(pg):
    window(pg, "Sweep Unused Tags")
    pg.evaluate(HOLD, "/api/filament_attributes/sweep_unused")
    q = pg.locator("#fcc-sweep-unused-overlay")
    pg.wait_for_timeout(ARM_MS)
    q.locator("#sweep-overlay-commit").click()
    pg.wait_for_function("() => typeof window.__answer === 'function'")
    pg.evaluate("() => window.__answer({ success: false, msg: 'Spoolman refused it.' })")
    pg.wait_for_function("() => !document.querySelector('#sweep-overlay-commit').disabled", timeout=5000)
    assert q.locator("#sweep-overlay-cancel").is_enabled() and q.locator("#sweep-overlay-commit").inner_text().strip() == "🧹 Sweep selected"
    pg.keyboard.press("Escape")
    pg.wait_for_function("() => !document.getElementById('fcc-sweep-unused-overlay')", timeout=5000)


# --- Force Location, a scan ----------------------------------------------------------------------

@pytest.mark.parametrize("delay", [8, 40], ids=["a fast scanner", "a slow one"])
@pytest.mark.parametrize("at", [".swal2-confirm", "#swal-override-search"], ids=["Force Move", "the filter"])
@pytest.mark.parametrize("label", ["LOC:SHELF-1", "ID:42"])
def test_a_scan_over_force_location_presses_nothing(pg, at, label, delay):
    """With the keyboard on Force Move its Enter pressed it: the spool went to the place picked in
    the list, and the label was lost. In the filter it was typed in, and the list went empty."""
    window(pg, "Force Location")
    find = pg.locator("#swal-override-search")
    find.fill("s")
    pg.keyboard.press("ArrowDown")
    pg.locator(at).focus()
    picked = pg.locator("#swal-override-loc").input_value()
    scan(pg, label, delay)
    pg.wait_for_timeout(400)
    assert posts(pg, "/api/manage_contents") == [] and scanned(pg) == []
    assert pg.locator(".fcc-force-location").count() == 1
    assert (find.input_value(), pg.locator("#swal-override-loc").input_value()) == ("s", picked)
    assert label in pg.locator(".fcc-force-location").inner_text(), "nothing on the window says it was ignored"
    # A person's own keys still work there.
    pg.locator(".swal2-confirm").focus()
    pg.wait_for_timeout(2100)
    pg.keyboard.press("Enter")
    pg.wait_for_function("() => !document.querySelector('.fcc-force-location')", timeout=5000)


def test_a_scan_after_force_location_is_a_scan_again(pg):
    window(pg, "Force Location")
    pg.locator(".swal2-cancel").click()
    pg.wait_for_timeout(ARM_MS + 100)
    pg.locator("#fcc-escape-yes").click()
    pg.wait_for_function("() => !document.querySelector('.fcc-force-location')", timeout=5000)
    pg.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
    scan(pg, "ID:42")
    pg.wait_for_timeout(300)
    assert scanned(pg) == ["ID:42"]


def test_a_scan_under_force_locations_help_moves_nothing(pg):
    """With its help open a place's label went on as a scan, and the whole buffer moved to it
    behind the help, which said a scan picks no place here."""
    pg.evaluate("() => { state.heldSpools = [{ id: 57, display: '#57' }, { id: 58, display: '#58' }]; }")
    window(pg, "Force Location")
    pg.evaluate("() => { window.openHelp('force-location'); }")
    assert help_up(pg)
    scan(pg, "LOC:SHELF-1")
    pg.wait_for_timeout(400)
    assert posts(pg, "/api/manage_contents") == [] and scanned(pg) == []
    assert pg.evaluate("() => state.heldSpools.length") == 2


# --- A change whose answer never came -----------------------------------------------------------

def _force_move(page):
    window(page, "Force Location")
    page.locator("#swal-override-search").fill("s")
    page.keyboard.press("ArrowDown")
    return ".swal2-confirm"


def _edit(page):
    window(page, "Edit Filament")
    page.locator("#editfil-name").fill("Galaxy Blue")
    return "#editfil-save"


def _delete(page, name, overlay):
    window(page, name)
    if name == "Delete a filament":
        page.wait_for_timeout(ARM_MS)
        page.locator(f"#{overlay} [data-fcc-delete-confirm]").click()
    page.locator(f"#{overlay}-input").fill(page.locator(f"#{overlay} label code").inner_text())
    page.wait_for_timeout(ARM_MS)
    return f"#{overlay} [data-fcc-delete-confirm]"


def _merge(page):
    window(page, "Merge forever")
    page.locator("#fcc-merge-confirm-input").fill("MERGE")
    page.wait_for_timeout(ARM_MS)
    return "#fcc-merge-confirm-go"


def _location(page):
    window(page, "Edit Location")
    return "#locModal .modal-footer .btn-success, #locModal .modal-footer .btn-primary"


def _location_gone(page):
    page.evaluate("() => { window.deleteLoc('SHELF-1'); }")
    page.locator("#confirmModal").wait_for()
    page.wait_for_timeout(ARM_MS)
    return "#confirmModal button:has-text('YES')"


def _maker(page):
    window(page, "Edit Manufacturer")
    return "#vendoredit-save"


@pytest.mark.parametrize("answer, said_first", [
    (None, "FCC didn't answer"), ("<h1>Internal Server Error</h1>", "FCC's answer couldn't be read")], ids=["none", "an error page"])
@pytest.mark.parametrize("prepare, path, whether", [
    (_force_move, "/api/manage_contents", "#57 was moved"),
    (_edit, "/api/update_filament", "your changes were saved"),
    (lambda p: _delete(p, "Delete a spool, its last step", "fcc-spool-delete-overlay"), "/api/spool/57", "#57 was deleted"),
    (lambda p: _delete(p, "Delete a filament", "fcc-filament-delete-overlay"), "/api/filament/12", "filament #12 was deleted"),
    (_merge, "/api/filament/12/merge_into/42", "they were merged"),
    (_location, "/api/locations", "SHELF-1 was saved"),
    (_location_gone, "/api/locations*", "SHELF-1 was deleted"),
    (_maker, "/api/vendors/35", "your changes were saved"),
], ids=["Force Move", "Edit Filament", "a spool's delete", "a filament's delete", "a merge", "a location", "a location's delete",
        "a manufacturer"])
def test_a_change_with_no_answer_is_never_called_failed(pg, prepare, path, whether, answer, said_first):
    """It may have landed: "Delete failed: Failed to fetch" was said of a spool that was gone."""
    button = prepare(pg)
    lost = []
    pg.route(f"**{path}", lambda r: r.fallback() if r.request.method == "GET" else (lost.append(r.request.method), (
        r.abort() if answer is None else r.fulfill(status=500, content_type="text/html", body=answer)))[1])
    pg.locator(button).first.click()
    pg.wait_for_function("(w) => document.body.innerText.includes(w)", arg=said_first)
    assert len(lost) == 1
    said = pg.evaluate("() => document.body.innerText")
    assert f"{said_first}, so the page can't tell whether {whether}." in said and "ailed" not in said, said


def test_a_filament_merged_into_itself_is_said_so(pg):
    window(pg, "Merge filament")
    pg.locator("#fcc-merge-target-input").fill("#12")
    pg.locator("#fcc-merge-continue").click()
    assert pg.locator("#fcc-merge-target-err").inner_text() == "That is this same filament: pick another."


# --- Edit Location, Auto ------------------------------------------------------------------------

def test_the_auto_line_says_what_save_does(pg):
    """Auto with the ID as it was: the server keeps the parent, and the line said "top level"."""
    window(pg, "Edit Location")
    line, parent, new_id = (pg.locator(s) for s in ("#edit-parent-breadcrumb", "#edit-parent", "#edit-id"))
    pg.evaluate("() => { const s = document.getElementById('edit-parent'); s.value = '__auto__'; s.dispatchEvent(new Event('change', { bubbles: true })); }")
    if parent.input_value() == "":
        pg.evaluate("""() => { const s = document.getElementById('edit-parent');
            s.value = Array.from(s.options).find((o) => /auto/i.test(o.textContent)).value;
            s.dispatchEvent(new Event('change', { bubbles: true })); }""")
    assert "stays in Room one" in line.inner_text(), line.inner_text()
    new_id.fill("DRYBOX-1-A")
    assert "Dry box" in line.inner_text() and "stays" not in line.inner_text(), line.inner_text()
    new_id.fill("SHELF-1")
    assert "stays in Room one" in line.inner_text(), line.inner_text()



# --- A window's own ✕, Close and Cancel ----------------------------------------------------------

_CLOSERS = """(sel) => { const root = document.querySelector(sel); if (!root) return [];
    const word = /^(✕|×|✖|cancel|close|done|keep|no,|don't|leave|hide|not |back to)/i;
    return Array.from(root.querySelectorAll('button')).map((b, i) => { b.setAttribute('data-t-closer', i); return b; })
        .filter((b) => b.getClientRects().length && !b.disabled && !b.classList.contains('fcc-help-btn')
            && (b.matches('.btn-close, [data-bs-dismiss]') || word.test((b.getAttribute('aria-label') || b.innerText || '').trim())))
        .map((b) => Number(b.dataset.tCloser)); }"""


@pytest.mark.parametrize("entry", WINDOWS, ids=[w[0] for w in WINDOWS])
def test_the_second_press_on_a_closing_button_reaches_nothing(pg, entry):
    """A double click on a window's ✕ or Close pressed what lay under it: Print Reviews' Close
    started an audit, Edit Manufacturer's Cancel turned Eject mode on."""
    sel = entry[3]
    n, seen = 0, []
    while True:
        open_window(pg, entry)
        closers = pg.evaluate(_CLOSERS, sel)
        if n >= len(closers):
            break
        b = pg.locator(f'{sel} [data-t-closer="{closers[n]}"]')
        b.scroll_into_view_if_needed()
        name = b.evaluate("(x) => (x.getAttribute('aria-label') || x.innerText || x.className).trim().slice(0, 40)")
        box = b.bounding_box()
        spot = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        pg.wait_for_timeout(ARM_MS)         # a yes that waits, waits no more
        pg.evaluate("""() => { window.__heard = [];
            if (!window.__hears) { window.__hears = true;
                document.addEventListener('click', (e) => { if (e.isTrusted) window.__heard.push(e.target); }, true); } }""")
        pg.mouse.click(*spot)
        pg.wait_for_timeout(150)
        gone = pg.evaluate("(s) => { const el = document.querySelector(s); return !el || !el.getClientRects().length; }", sel)
        first = pg.evaluate("() => window.__heard.length")
        second_press(pg)
        pg.wait_for_timeout(50)
        if gone and pg.evaluate("() => window.__heard.length") > first:
            seen.append(name)
        n += 1
        pg.reload()
        pg.wait_for_function("() => typeof window.fccHelpContextKey === 'function' && typeof window.registerHelp === 'function'")
        pg.evaluate("() => { delete window.fccQuestionArmMs; }")
    assert closers, "no closing button found"
    assert seen == [], "the second press went through"


@pytest.mark.parametrize("name, at", [
    ("Exclude from Low and Out", None),                 # as it opens: on its first reason
    ("Search", "#searchTypeSpools"),
    ("Search", "#offcanvasSearch input[type='color']"),
], ids=["the reason it opens on", "Spools or Filaments", "the color box"])
def test_the_help_key_works_on_a_control_that_holds_no_text(pg, name, at):
    """The ? key opened nothing with the keyboard on a radio or a color box."""
    window(pg, name)
    pg.wait_for_timeout(500)                             # the search panel takes the keyboard as it opens
    if at:
        pg.locator(at).first.focus()
    assert pg.evaluate("() => ['radio', 'color'].includes(document.activeElement.type)"), "the keyboard is elsewhere"
    pg.keyboard.press("?")
    pg.wait_for_timeout(250)
    assert help_up(pg)


LATE_TIMERS = """() => {
    const real = window.setTimeout.bind(window);
    window.setTimeout = (fn, ms, ...rest) => real(fn, ms ? ms : 3000, ...rest);    // a busy page
}"""


def test_a_key_after_a_click_shields_nothing_on_a_busy_page(pg):
    """A click on a window's words, then Escape: the next click at that spot is a new one, and
    reaches the page. On a busy PC the click's own timer hadn't run yet, and the Escape took
    the words' click for a double click's first press (the wide test run, 2026-12-29)."""
    pg.evaluate(LATE_TIMERS)
    pg.evaluate("""() => {
        const w = window.mountOverlay({ id: 'fcc-t-words', onEscape: () => w.cleanup(),
            content: '<div id="fcc-t-said" style="width:300px; height:200px; background:#111">Words</div>' });
    }""")
    at = _middle(pg, "#fcc-t-said")
    pg.mouse.click(*at)
    pg.keyboard.press("Escape")
    assert pg.locator("#fcc-t-words").count() == 0
    pg.evaluate("() => { window.__reached = 0; document.addEventListener('click', () => { window.__reached++; }); }")
    pg.mouse.click(*at)
    assert pg.evaluate("() => window.__reached") == 1


@pytest.mark.parametrize("opener,sel,button", [
    ("requestConfirmation('Empty the buffer?', () => {})", "#confirmModal", "NO"),
    ("requestConfirmation('Empty the buffer?', () => {})", "#confirmModal", "YES"),
    ("promptSafety('A printer is printing.', () => {})", "#safetyModal", "CANCEL"),
    ("promptSafety('A printer is printing.', () => {})", "#safetyModal", "FORCE EXECUTE"),
    ("promptAction('Slot taken', 'Slot 2 holds #42.', [{ label: 'Swap', action: () => {} }])", "#actionModal", "Cancel"),
    ("promptMissingEmptyWeight({ vendor: 'Acme', material: 'PLA', color: 'Black' })", "#fcc-missing-empty-weight-overlay", "Cancel"),
    ("showLegacySpoolPicker({ legacy_id: '135', candidates: [{ id: 42, display: '#42 Acme PLA (Black)', remaining_weight: 640,"
     " location: 'SHELF-1' }] }, { onSelect() {}, onAbort() {} })", "#fcc-legacy-picker-overlay", "Use selected"),
])
def test_the_second_press_on_a_plain_questions_answer_reaches_nothing(pg, opener, sel, button):
    """The questions with no help of their own (the buglist's list of 2026-12-27)."""
    pg.evaluate("() => { %s; }" % opener)
    b = pg.locator(f"{sel} button", has_text=button)
    b.wait_for()
    pg.wait_for_timeout(ARM_MS)
    box = b.bounding_box()
    spot = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    pg.evaluate("""() => { window.__heard = 0;
        document.addEventListener('click', (e) => { if (e.isTrusted) window.__heard += 1; }, true); }""")
    pg.mouse.click(*spot)
    pg.wait_for_timeout(400)            # past the window's fade
    assert pg.evaluate("(s) => { const el = document.querySelector(s); return !el || !el.getClientRects().length; }", sel)
    second_press(pg)
    pg.wait_for_timeout(50)
    assert pg.evaluate("() => window.__heard") == 1, "the second press went through"
