"""What Group 73 put right in the windows it wrote help for, on the whole page offline
(whole_page_harness.py): the words had to be true, and reading the code for them found these.
Each fails on the code before. The help itself: test_help_windows_73_js.py.
"""
from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

import pytest

import config_schema
from help_windows_73 import ANSWERS, CANDIDATES, POSTED, ROWS, SEARCH_ROWS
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


def scanned(page):
    return [p.get("text") for p in posts(page, "/api/identify_scan")]


def scan(page, text, delay=8):
    """A scanner's keys into whatever has the keyboard."""
    page.keyboard.type(text, delay=delay)
    page.keyboard.press("Enter")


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


def test_a_label_scanned_in_a_settings_box_goes_on_as_a_scan(pg):
    """It was typed into the box, and the next Save sent it as the setting."""
    _settings(pg)
    box = pg.locator('.cfgset-input[data-key="server_ip"]')
    was = box.input_value()
    box.focus()
    scan(pg, "ID:57")
    pg.wait_for_timeout(300)
    assert box.input_value() == was
    assert scanned(pg) == ["ID:57"]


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


def test_a_setting_shows_a_choices_words_and_sends_its_value(pg):
    _settings(pg)
    said = pg.evaluate("() => Array.from(document.querySelectorAll('#configModal select.cfgset-input option'))"
                       ".filter((o) => o.value !== o.text).map((o) => [o.value, o.text])")
    assert ["set_used", "Set Used"] in said and ["gross", "Gross"] in said


@pytest.mark.parametrize("opener, sel", [
    ("window.settingsDangerConfirm({ id: 'fcc-t-danger', title: 'Remove it?', lines: ['Gone.'], yesLabel: 'Remove' })", "#fcc-t-danger"),
    ("window.openConfigModal(); window.configAttrsScan().then(() => document.getElementById('config-attrs-sweep-btn').click())",
     "#fcc-sweep-unused-overlay")], ids=["a yes or no", "the sweep"])
def test_a_scan_does_nothing_behind_a_settings_question(pg, opener, sel):
    """It went on behind the question: the scanned spool was in the buffer, or on a toolhead."""
    pg.evaluate(f"() => {{ {opener}; }}")
    pg.wait_for_selector(sel)
    pg.evaluate("() => window.processScan('ID:57', 'barcode')")
    pg.wait_for_timeout(200)
    assert scanned(pg) == []
    assert "Answer the question on screen first" in toasts(pg)
    assert pg.locator(sel).is_visible()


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
    pg.locator("#cfgset-save").click()
    pg.wait_for_function("() => !/Saving/.test(document.getElementById('cfgset-status').textContent)")
    for words in (toasts(pg), pg.locator("#cfgset-status").inner_text()):
        assert "can't tell whether that was saved" in words, words
        assert "fetch" not in words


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
    for fail, said in ((lambda r: r.abort(), "FCC didn't answer"),
                       (lambda r: r.fulfill(status=500, content_type="text/html", body="<h1>no</h1>"), "FCC answered HTTP 500")):
        pg.route(f"**{path}", fail)
        pg.evaluate(f"async () => {{ await window.{do}; }}")
        words = pg.locator(host).inner_text().strip()
        assert words == f"{said}, so {what}. Try again in a moment.", words
        pg.unroute(f"**{path}")


# --- The search panel ----------------------------------------------------------------------------

def _search(page):
    asked = []
    page.fcc_answers["/api/search"] = lambda _m, path: (asked.append(parse_qs(urlparse(path).query, keep_blank_values=True)),
                                                        {"success": True, "results": SEARCH_ROWS})[1]
    page.evaluate("() => { window.SearchEngine.open(); }")
    return asked


@pytest.mark.parametrize("typed, sent", [("#42", "42"), ("black #42", "black 42"), ("#", "#"), ("c#", "c#")])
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


def test_a_label_scanned_on_spools_or_filaments_is_a_scan(pg):
    """After a press on Filaments the keyboard is on that radio, which swallowed the scan."""
    _search(pg)
    pg.evaluate("() => { document.getElementById('searchTypeFilaments').focus(); }")
    scan(pg, "ID:57")
    pg.wait_for_timeout(300)
    assert scanned(pg) == ["ID:57"]
    assert pg.evaluate("() => document.getElementById('searchTypeSpools').checked")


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
    pg.mouse.click(x, y, click_count=2)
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
