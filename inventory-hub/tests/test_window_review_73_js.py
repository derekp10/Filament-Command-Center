"""What the last look at Group 73's windows found (2026-12-29), on the whole page offline
(whole_page_harness.py). Each fails on the code before, but for the two that keep what worked (a
scan after a popup, a person's own letter on a list). The first review's are in
test_window_fixes_73_js.py, the wizard's weights in test_wizard_net_weight_73.py.
"""
from __future__ import annotations

import json

import pytest

import config_schema
from test_window_fixes_73_js import (ARM_MS, HOLD_ALL, TOOLHEADS, _delete, _edit, _maker, _merge,  # noqa: F401
                                     _middle, _saved, _settings, _shown, pg, posts, scan, scanned,
                                     second_press, toasts, window)

HEAR = """() => { window.__heard = 0;
    document.addEventListener('click', (e) => { if (e.isTrusted) window.__heard += 1; }, true); }"""
SLOW = """([path, ms]) => { const real = window.fetch.bind(window);
    window.fetch = (u, o) => (String(u).startsWith(path)
        ? new Promise((r) => setTimeout(() => r(real(u, o)), ms)) : real(u, o)); }"""
SHOW = """([modal, idElement, id]) => { document.getElementById(idElement).innerText = id;
    bootstrap.Modal.getOrCreateInstance(document.getElementById(modal)).show(); }"""
QR = "https://prusament.com/spool/17705/5b1a183b26/"
FAST_AND_SLOW = pytest.mark.parametrize("delay", [8, 40], ids=["a fast scanner", "a slow one"])


# --- A double click whose window goes once FCC has answered, or as the button goes down -----------

@pytest.mark.parametrize("prepare, answers", [
    (_edit, {"/api/update_filament": {"success": True, "filament": {"id": 12}}}),
    (_maker, {"/api/vendors/35": {"success": True, "vendor": {"id": 35, "name": "Acme"}}}),
    (lambda p: _delete(p, "Delete a spool, its last step", "fcc-spool-delete-overlay"), {"/api/spool/57": {"success": True}}),
    (_merge, {"/api/filament/12/merge_into/42": {"success": True, "reparented_spool_ids": [57]}}),
], ids=["Edit Filament", "Edit Manufacturer", "Delete forever", "Merge forever"])
def test_the_second_press_on_a_save_fcc_answered_reaches_nothing(pg, prepare, answers):
    """The window closes once FCC has answered, sooner than a double click's second press: that
    landed on what lay under it (a spool's card, a button of the dashboard)."""
    button = prepare(pg)
    pg.fcc_answers.update(answers)
    pg.locator(button).scroll_into_view_if_needed()
    pg.wait_for_timeout(ARM_MS)
    spot = _middle(pg, button)
    pg.evaluate(HEAR)
    pg.mouse.click(*spot)
    pg.wait_for_function("(s) => !Array.from(document.querySelectorAll(s)).some((n) => n.getClientRects().length)", arg=button)
    second_press(pg)
    pg.wait_for_timeout(50)
    assert pg.evaluate("() => window.__heard") == 1


def test_the_second_press_beside_the_search_panel_reaches_nothing(pg):
    """A press beside it closes it as the button goes down (Bootstrap's backdrop), before there is
    a click: the second press landed on the dashboard."""
    pg.evaluate("() => { window.SearchEngine.open(); }")
    pg.evaluate("""() => { const back = document.createElement('div');
        back.style.cssText = 'position:fixed;inset:0;z-index:1085';
        back.addEventListener('mousedown', () => { back.remove();
            bootstrap.Offcanvas.getInstance(document.getElementById('offcanvasSearch')).hide(); });
        document.body.appendChild(back); }""")
    pg.mouse.click(200, 300)
    assert not _shown(pg, "offcanvasSearch")
    pg.evaluate(HEAR)
    second_press(pg)
    pg.wait_for_timeout(50)
    assert pg.evaluate("() => window.__heard") == 0


# --- A popup that comes up late -------------------------------------------------------------------

FIELDS = {"success": True, "fields": {"filament": [{"key": "slicer_profile", "choices": ["Fast PLA", "Slow PLA", "PETG"]}], "spool": []}}
LATE = [("spoolModal", "detail-id", "/api/locations", "promptEditLocation('57', 'SHELF-1')"),
        ("filamentModal", "fil-detail-id", "/api/external/fields", "promptEditSlicerProfile(12, '')")]


@pytest.mark.parametrize("then", ["closed", "another one's"])
@pytest.mark.parametrize("modal, id_element, path, opener", LATE, ids=["Force Location", "Slicer Profile"])
def test_a_popup_comes_up_over_no_other_window(pg, modal, id_element, path, opener, then):
    """✏️ pressed, and the window closed while FCC read the list: it opened in the closed window, out
    of sight, held every scan, and lay over the next one's window: Force Move moved the first spool."""
    pg.fcc_answers["/api/external/fields"] = FIELDS
    pg.evaluate(SHOW, [modal, id_element, "57" if modal == "spoolModal" else "12"])
    pg.evaluate(SLOW, [path, 400])
    pg.evaluate("() => { window.%s; }" % opener)
    pg.wait_for_timeout(100)
    if then == "closed":
        pg.evaluate("(m) => { bootstrap.Modal.getInstance(document.getElementById(m)).hide(); }", modal)
    else:
        pg.evaluate("(e) => { document.getElementById(e).innerText = '42'; }", id_element)
    pg.wait_for_timeout(700)
    assert pg.locator(".swal2-popup").count() == 0
    pg.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
    scan(pg, "ID:42")
    pg.wait_for_timeout(300)
    assert scanned(pg) == ["ID:42"]


@pytest.mark.parametrize("modal, id_element, path, opener", LATE, ids=["Force Location", "Slicer Profile"])
def test_two_presses_open_one_popup(pg, modal, id_element, path, opener):
    """The second one took the first's place, and the first's Escape was left behind: every Escape
    after it asked "Cancel Override?" over nothing, until the page was loaded again."""
    pg.fcc_answers["/api/external/fields"] = FIELDS
    pg.evaluate(SHOW, [modal, id_element, "57" if modal == "spoolModal" else "12"])
    pg.evaluate(SLOW, [path, 200])
    pg.evaluate("() => { window.%s; window.%s; }" % (opener, opener))
    pg.wait_for_selector(".swal2-popup")
    pg.wait_for_timeout(300)
    assert pg.locator(".swal2-popup").count() == 1


def test_a_refused_scan_leaves_the_line_that_says_where_the_spool_goes(pg):
    window(pg, "Force Location")
    pg.locator("#swal-override-search").fill("room")
    pg.keyboard.press("ArrowDown")
    where = pg.locator("#swal-override-where").inner_text()
    assert "ROOM-1" in where or "Room one" in where, where
    scan(pg, "ID:42")
    pg.wait_for_timeout(300)
    assert pg.locator("#swal-override-where").inner_text() == where
    assert "ID:42" in pg.locator(".fcc-force-location").inner_text()


# --- The filament window's two popups --------------------------------------------------------------

def _popup(page, which):
    page.fcc_answers["/api/external/fields"] = FIELDS
    page.fcc_answers["/api/filaments/12"] = {"success": True, "data": {"id": 12, "name": "Galaxy Black", "extra": {"sheet_link": '"a"'}}}
    page.fcc_answers["/api/update_filament"] = {"success": True, "filament": {"id": 12}}
    page.evaluate(SHOW, ["filamentModal", "fil-detail-id", "12"])
    page.evaluate("() => { window.%s; }" % ("promptEditSampleStatus(12, 'true')" if which == "Swatch Printed"
                                            else "promptEditSlicerProfile(12, 'PETG')"))
    page.wait_for_selector(".swal2-popup")


def _pick(page, which):
    """Another choice than the one it has."""
    if which == "Swatch Printed":
        page.locator(".swal-sample-item[data-id='false']").click()
    else:
        page.locator(".swal-slicer-item", has_text="Fast PLA").click()


@FAST_AND_SLOW
@pytest.mark.parametrize("which, at", [
    ("Swatch Printed", ".swal2-confirm"), ("Slicer Profile", ".swal2-confirm"),
    ("Slicer Profile", "#swal-slicer-search"), ("Slicer Profile", "#swal-slicer-new")])
def test_a_scan_answers_neither_popup(pg, which, at, delay):
    """With the keyboard on Save a label's Enter pressed it, and in a box the label was typed in:
    a filament got the slicer profile "ID:57"."""
    _popup(pg, which)
    _pick(pg, which)
    pg.locator(at).focus()
    scan(pg, "ID:57", delay)
    pg.wait_for_timeout(400)
    popup = pg.locator(".swal2-popup")
    assert posts(pg, "/api/update_filament") == [] and scanned(pg) == []
    assert popup.count() == 1 and "ID:57" in popup.inner_text(), "nothing on the popup says it was ignored"
    assert popup.locator("input[type=text]").evaluate_all("(n) => n.map((x) => x.value).join('')") == ""
    # A person's own Enter still saves.
    pg.wait_for_timeout(2100)
    pg.locator(".swal2-confirm").focus()
    pg.keyboard.press("Enter")
    pg.wait_for_function("() => !document.querySelector('.swal2-popup')")
    pg.wait_for_timeout(200)
    extra = posts(pg, "/api/update_filament")[0]["data"]["extra"]
    assert extra == {"sheet_link": '"a"', **({"sample_printed": False} if which == "Swatch Printed" else {"slicer_profile": '"Fast PLA"'})}


def test_a_new_profile_taken_out_again_leaves_the_pick(pg):
    """A name typed and taken out, or a label scanned there, left nothing picked: Save took the
    filament's profile off."""
    _popup(pg, "Slicer Profile")
    _pick(pg, "Slicer Profile")
    lit = lambda: pg.locator(".swal-slicer-item").evaluate_all(  # noqa: E731
        "(n) => n.filter((x) => x.style.background && x.style.background !== 'transparent').map((x) => x.dataset.id)")
    pg.locator("#swal-slicer-new").fill("Silk")
    assert lit() == []
    pg.locator("#swal-slicer-new").fill("")
    assert lit() == ["Fast PLA"]
    pg.locator(".swal2-confirm").click()
    pg.wait_for_function("() => !document.querySelector('.swal2-popup')")
    pg.wait_for_timeout(200)
    assert posts(pg, "/api/update_filament")[0]["data"]["extra"]["slicer_profile"] == '"Fast PLA"'


def test_a_scan_after_a_popup_is_a_scan_again(pg):
    _popup(pg, "Swatch Printed")
    pg.locator(".swal2-cancel").click()
    pg.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
    scan(pg, "ID:42")
    pg.wait_for_timeout(300)
    assert scanned(pg) == ["ID:42"]


@pytest.mark.parametrize("which", ["Swatch Printed", "Slicer Profile"])
@pytest.mark.parametrize("path, fail, title, said", [
    ("update_filament", "lost", "Couldn't tell whether it saved",
     "FCC didn't answer, so the page can't tell whether {} was saved. Open filament #12 again to see."),
    ("update_filament", "an error page", "Couldn't tell whether it saved",
     "FCC's answer couldn't be read, so the page can't tell whether {} was saved. Open filament #12 again to see."),
    ("filaments/12", "lost", "Nothing was saved", "Couldn't read filament #12. Try again in a moment."),
], ids=["no answer", "an error page", "the read before it"])
def test_a_popup_says_what_became_of_its_save(pg, which, path, fail, title, said):
    """It said "Save failed" and "Failed to fetch", whatever had become of it."""
    _popup(pg, which)
    _pick(pg, which)
    pg.route(f"**/api/{path}", lambda r: r.abort() if fail == "lost" else r.fulfill(status=500, content_type="text/html", body="<h1>no</h1>"))
    pg.locator(".swal2-confirm").click()
    pg.wait_for_function("(t) => (document.querySelector('.swal2-title') || {}).textContent === t", arg=title)
    assert pg.locator(".swal2-html-container").inner_text() == said.format(which)


# --- Settings ------------------------------------------------------------------------------------

def _config(page, values):
    """FCC's settings, which take what is saved."""
    page.fcc_answers["/api/config"] = lambda method, path: (
        {"ok": True, "saved": ["low_stock_g"]} if method == "PUT" else {"schema": config_schema.schema_for_ui(), "values": values})
    _settings(page)
    return page.locator('.cfgset-input[data-key="low_stock_g"]'), page.locator("#cfgset-save")


def _status(page, words):
    page.wait_for_function("(w) => document.getElementById('cfgset-status').textContent.includes(w)", arg=words)


def test_a_value_put_back_after_a_save_with_no_answer_is_sent(pg):
    """The Save had landed: the value the window opened with was put back, and the next Save had
    nothing to save. FCC kept the other one."""
    box, save = _config(pg, {"low_stock_g": 250})
    pg.route("**/api/config", lambda r: r.abort() if r.request.method == "PUT" else r.fallback())
    box.fill("300")
    save.click()
    _status(pg, "can't tell whether that was saved")
    pg.unroute("**/api/config")
    pg.wait_for_timeout(ARM_MS)          # a press of its own, no double click's second
    box.fill("250")
    save.click()
    _status(pg, "✓ Saved")
    assert _saved(pg) == [{"low_stock_g": "250"}]


def test_a_double_click_on_save_says_it_saved(pg):
    """The second press came after the answer, and said there was nothing to save."""
    box, save = _config(pg, {"low_stock_g": 250})
    box.fill("300")
    save.scroll_into_view_if_needed()
    spot = _middle(pg, "#cfgset-save")
    pg.mouse.click(*spot)
    _status(pg, "✓ Saved")
    second_press(pg)
    pg.wait_for_timeout(200)
    assert pg.locator("#cfgset-status").inner_text() == "✓ Saved"
    assert "to save" not in toasts(pg), toasts(pg)


def test_a_saved_key_isnt_sent_again(pg):
    """It stayed in its box, and went out with every later Save."""
    _box, save = _config(pg, {"low_stock_g": 250})
    key = pg.locator('.cfgset-input[data-type="secret"]').first
    key.fill("made-up-key")
    save.click()
    _status(pg, "✓ Saved")
    assert key.input_value() == "" and "(set" in key.get_attribute("placeholder")
    pg.wait_for_timeout(ARM_MS)
    save.click()
    _status(pg, "Nothing left to save")
    assert len(_saved(pg)) == 1


def test_an_older_read_of_the_toolheads_draws_over_no_newer_one(pg):
    pg.evaluate("() => { window.openConfigModal(); }")
    pg.evaluate(HOLD_ALL, "/api/printer_map")
    pg.evaluate("() => { window.renderPrinterMap(); window.renderPrinterMap(); }")
    pg.evaluate("([i, body]) => window.__held[i](body)", [1, TOOLHEADS])
    box = pg.locator(".pm-row input:not([readonly])").first
    box.fill("7")
    pg.evaluate("([i, body]) => window.__held[i](body)", [0, TOOLHEADS])
    pg.wait_for_timeout(150)
    assert box.input_value() == "7"


@pytest.mark.parametrize("save", [".pc-save", "#pm-save"], ids=["its own Save", "with the toolheads"])
def test_a_connection_answered_by_an_error_page_isnt_called_failed(pg, save):
    """"Save failed (HTTP 500)" and "Connection not saved": it may have been written by then."""
    pg.fcc_answers["/api/printer_map"] = {**TOOLHEADS, "printer_rows": [
        {"location_id": "PRINTER-1", "name": "Printer one", "ip_address": "10.0.0.9", "api_key": config_schema.SECRET_SENTINEL}]}
    pg.evaluate("() => { window.openConfigModal(); }")
    pg.locator(".pc-row .pc-ip").first.fill("10.0.0.7")
    pg.route("**/api/printer_creds", lambda r: r.fulfill(status=500, content_type="text/html", body="<h1>no</h1>"))
    pg.locator(save).first.click()
    pg.wait_for_timeout(400)
    said = toasts(pg)
    assert "FCC's answer couldn't be read, so the page can't tell whether that was saved." in said, said
    assert "not saved" not in said and "failed" not in said, said
    assert posts(pg, "/api/printer_map") == [], "the toolheads' save drew the list anew, and what was typed was gone"


def test_an_import_keeps_what_was_typed_and_not_saved(pg):
    """The settings are read again once it is applied, and what was typed was gone, unsaid."""
    box, save = _config(pg, {"low_stock_g": 250, "server_ip": "10.0.0.9"})
    asked = []
    pg.fcc_answers["/api/config/import"] = lambda method, path: (asked.append(path), (
        {"ok": True, "dry_run": True, "ignored": [], "diff": [{"key": "low_stock_g", "label": "Low-stock threshold (g)", "from": 250, "to": 400}]}
        if len(asked) == 1 else {"ok": True, "saved": ["low_stock_g"]}))[1]
    address = pg.locator('.cfgset-input[data-key="server_ip"]')
    address.fill("10.0.0.7")
    pg.set_input_files("#cfgio-file", files=[{"name": "s.json", "mimeType": "application/json", "buffer": b'{"low_stock_g": 400}'}])
    pg.wait_for_selector("#cfgio-apply")
    pg.wait_for_timeout(ARM_MS)
    pg.fcc_answers["/api/config"] = lambda method, path: (
        {"ok": True, "saved": ["server_ip"]} if method == "PUT" else
        {"schema": config_schema.schema_for_ui(), "values": {"low_stock_g": 400, "server_ip": "10.0.0.9"}})
    pg.locator("#cfgio-apply").click()
    pg.wait_for_function("() => (document.querySelector('.cfgset-input[data-key=\"low_stock_g\"]') || {}).value === '400'")
    assert address.input_value() == "10.0.0.7"
    save.click()
    _status(pg, "✓ Saved")
    assert _saved(pg) == [{"server_ip": "10.0.0.7"}], "and only that is left to save"


# --- A scan with the keyboard on a list ------------------------------------------------------------

# A list with a choice that begins as a place's label does, and nothing over it hidden.
A_LIST = """(n) => { for (let p = n.parentElement; p; p = p.parentElement) {
        p.classList.remove('d-none'); if (p.style.display === 'none' && !p.matches('.modal, .offcanvas')) p.style.display = ''; }
    n.add(new Option('Lost and found', 'lost'));
    window.__changed = []; n.addEventListener('change', () => window.__changed.push(n.value)); }"""


@FAST_AND_SLOW
@pytest.mark.parametrize("name, box", [
    ("Settings", '.cfgset-input[data-key="fcc.weighEntry.defaultMode"]'),
    ("Edit Filament", "#editfil-color-direction"), ("Edit Filament", "#editfil-slicer-profile"),
    ("Search", "#global-search-material"), ("Search", "#global-search-deployed"), ("Search", "#global-search-sort")])
def test_a_label_scanned_on_a_list_leaves_its_choice(pg, name, box, delay):
    """The list took the label's first letter for its own, and Save wrote the choice it went to."""
    window(pg, name)
    pg.wait_for_selector(box, state="attached")
    pg.wait_for_timeout(500)
    held = pg.locator(box)
    held.evaluate(A_LIST)
    was = held.input_value()
    held.focus()
    assert held.evaluate("(n) => document.activeElement === n"), "the keyboard is elsewhere"
    scan(pg, "LOC:SHELF-1", delay)
    pg.wait_for_timeout(400)
    assert held.input_value() == was
    assert scanned(pg) == ["LOC:SHELF-1"]


@pytest.mark.parametrize("name, box", [("Edit Filament", "#editfil-color-direction"), ("Search", "#global-search-sort")])
def test_a_persons_own_letter_still_picks_from_a_list(pg, name, box):
    window(pg, name)
    pg.wait_for_timeout(500)
    held = pg.locator(box)
    held.evaluate(A_LIST)
    held.focus()
    pg.keyboard.press("l")
    pg.wait_for_function("() => window.__changed.length > 0", timeout=5000)
    assert held.input_value() == pg.evaluate("() => window.__changed.at(-1)") != ""


# --- A web address --------------------------------------------------------------------------------

@FAST_AND_SLOW
@pytest.mark.parametrize("box", ["#editfil-product-url", "#editfil-external-query"])
def test_a_scanned_address_takes_the_old_ones_place(pg, box, delay):
    """It went in behind the one that was there, and the two were saved as one."""
    window(pg, "Edit Filament")
    held = pg.locator(box)
    held.fill("https://example.com/a")
    held.press("End")
    scan(pg, QR, delay)
    pg.wait_for_timeout(300)
    assert held.input_value() == QR and scanned(pg) == []


@FAST_AND_SLOW
def test_a_spools_qr_is_no_manufacturers_website(pg, delay):
    window(pg, "Edit Manufacturer")
    held = pg.locator("#vendoredit-website")
    held.fill("https://acme.example")
    held.press("End")
    scan(pg, QR, delay)
    pg.wait_for_timeout(300)
    assert held.input_value() == "https://acme.example" and scanned(pg) == [QR]


# --- Matched Prusament ---------------------------------------------------------------------------

def test_a_slow_window_of_an_earlier_scan_leaves_the_questions_up(pg):
    """The spool window of the scan before it came up late, and the window with the questions went,
    with nothing said."""
    window(pg, "Matched Prusament spool")
    pg.evaluate("() => { bootstrap.Modal.getOrCreateInstance(document.getElementById('spoolModal')).show(); }")
    pg.wait_for_timeout(100)
    assert pg.locator("#fcc-prusament-matched-overlay").count() == 1


# --- A popup another takes the place of, and one whose window goes (the last reader, 2026-12-29) ---

def _spool_window(page, sid="57"):
    page.evaluate(SHOW, ["spoolModal", "detail-id", sid])


def _force(page):
    _spool_window(page)
    page.evaluate("() => { window.promptEditLocation('57', 'SHELF-1'); }")
    page.wait_for_selector(".swal2-popup")


OPENERS = {"Swatch Printed": lambda p: _popup(p, "Swatch Printed"), "Slicer Profile": lambda p: _popup(p, "Slicer Profile"),
           "Force Location": _force}
POPUPS = pytest.mark.parametrize("which", list(OPENERS))


def _caret(page):
    """Where ↓ puts the caret in a text box of the page: 0 while something eats the key."""
    page.evaluate("""() => { const t = document.createElement('textarea'); t.value = 'a\\nb\\nc'; t.style.cssText = 'position:fixed;z-index:99999;top:0';
        document.body.appendChild(t); t.focus(); t.setSelectionRange(0, 0); }""")
    page.keyboard.press("ArrowDown")
    return page.evaluate("() => { const t = document.activeElement, at = t.selectionStart; t.remove(); return at; }")


def test_the_newest_pencil_opens_its_popup(pg):
    """✏️ on the slicer profile, its list slow, then ✏️ on the swatch: the profile's popup came up in
    the swatch's place, the pick there was lost, and ↑ ↓ did nothing on the whole page from then on."""
    pg.fcc_answers["/api/external/fields"] = FIELDS
    pg.evaluate(SHOW, ["filamentModal", "fil-detail-id", "12"])
    pg.evaluate(SLOW, ["/api/external/fields", 500])
    pg.evaluate("() => { window.promptEditSlicerProfile(12, 'PETG'); window.promptEditSampleStatus(12, 'true'); }")
    pg.wait_for_timeout(900)
    assert pg.locator(".swal2-title").all_inner_texts() == ["🎨 Swatch Printed?"]
    pg.locator(".swal2-cancel").click()
    assert _caret(pg) == 2


@pytest.mark.parametrize("which", ["Swatch Printed", "Force Location"])
def test_a_popup_another_took_the_place_of_leaves_the_keyboard(pg, which):
    """A save's late error in its place: its key listener stayed, for good."""
    OPENERS[which](pg)
    pg.evaluate("() => { Swal.fire({ title: 'Save failed' }); }")
    pg.locator(".swal2-confirm").click()
    assert _caret(pg) == 2
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(100)
    assert pg.locator("#fcc-escape-confirm-overlay").count() == 0


@POPUPS
def test_a_popup_goes_with_its_window(pg, which):
    """A label read just before the popup came up opens another window, which closes this one: the popup
    stayed in it, out of sight, and held every scan."""
    OPENERS[which](pg)
    pg.evaluate("""() => { const m = document.querySelector('.swal2-popup').closest('.modal');
        bootstrap.Modal.getInstance(m).hide(); }""")
    pg.wait_for_function("() => !document.querySelector('.swal2-popup')")
    pg.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
    scan(pg, "ID:42")
    pg.wait_for_timeout(300)
    assert scanned(pg) == ["ID:42"]


@POPUPS
def test_a_popup_goes_when_its_window_shows_another(pg, which):
    """Its Save changed the one before, over the window of the next."""
    OPENERS[which](pg)
    pg.evaluate("(n) => { _shownAs(n, n === 'spool' ? 57 : 12, {}); }", "spool" if which == "Force Location" else "filament")
    assert pg.locator(".swal2-popup").count() == 1
    # (Only now: the page reads the open window's record again by itself, and had the next one's answer.)
    pg.fcc_answers["/api/spool_details"] = {"id": 60, "location": "", "extra": {}, "filament": {"id": 12, "name": "Blue", "extra": {}}}
    pg.fcc_answers["/api/filament_details"] = {"id": 42, "name": "Blue", "extra": {}}
    pg.evaluate("() => { %s; }" % ("openSpoolDetails(60)" if which == "Force Location" else "openFilamentDetails(42)"))
    pg.wait_for_function("() => !document.querySelector('.swal2-popup')")


def test_a_late_error_is_drawn_in_the_window_that_is_up(pg):
    """The save of #12's swatch gets no answer, and the window has gone on to #42: the error lay on the
    page behind it, where the window's focus trap kept the keyboard, and named no filament."""
    _popup(pg, "Swatch Printed")
    _pick(pg, "Swatch Printed")
    pg.route("**/api/update_filament", lambda r: r.abort())
    pg.evaluate(SLOW, ["/api/filaments/12", 300])
    pg.locator(".swal2-confirm").click()
    pg.evaluate("() => { document.getElementById('fil-detail-id').innerText = '42'; }")
    pg.wait_for_selector(".swal2-popup")
    assert pg.evaluate("() => { const m = document.querySelector('.swal2-popup').closest('.modal'); return m && m.id; }") == "filamentModal"
    said = pg.locator(".swal2-html-container").inner_text()
    assert said.startswith("Filament #12: ") and "Open filament #12 again" in said, said


def test_the_newest_cards_pencil_opens(pg):
    """✏️ on one card, its record slow, then on another: the first one's came up in the second's place,
    and Force Move moved the first spool."""
    pg.fcc_answers["/api/spool_details"] = lambda _m, path: {"id": int(path.split("id=")[1]), "location": "SHELF-1", "filament": {}, "extra": {}}
    pg.evaluate(SLOW, ["/api/spool_details?id=57", 500])
    pg.evaluate("() => { window.moveSpoolFromCard(57, 'buffer'); window.moveSpoolFromCard(60, 'buffer'); }")
    pg.wait_for_selector(".swal2-popup")
    pg.wait_for_timeout(800)
    assert pg.locator(".swal2-popup").count() == 1
    pg.keyboard.press("ArrowDown")
    n = len(pg.fcc_posts)
    pg.locator(".swal2-confirm").click()
    pg.wait_for_timeout(300)
    sent = [b for _m, p, b in pg.fcc_posts[n:] if p.startswith(("/api/manage_contents", "/api/spool", "/api/force"))]
    assert sent and all('60' in b and '57' not in b for b in sent), sent


def test_cancel_scanned_again_closes_force_location(pg):
    """CMD:CANCEL asks, as the button does. Scanned again it did nothing, and said nothing; a scanner's
    second read of the first one still answers nothing."""
    window(pg, "Force Location")
    pg.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
    scan(pg, "CMD:CANCEL")
    pg.wait_for_selector("#fcc-escape-confirm-overlay")
    scan(pg, "CMD:CANCEL")
    pg.wait_for_timeout(300)
    assert pg.locator("#fcc-escape-confirm-overlay").count() == 1
    pg.wait_for_timeout(1500)
    scan(pg, "CMD:CANCEL")
    pg.wait_for_function("() => !document.querySelector('.fcc-force-location') && !document.getElementById('fcc-escape-confirm-overlay')")


def test_a_key_typed_on_while_its_save_is_out_is_still_to_be_saved(pg):
    """The answer emptied its box: FCC kept the half of it that had gone out, and Save found nothing left."""
    pg.fcc_answers["/api/config"] = lambda method, path: (
        {"ok": True, "saved": ["SCRAPER_API_KEY"]} if method == "PUT" else {"schema": config_schema.schema_for_ui(), "values": {}})
    _settings(pg)
    key, save = pg.locator('.cfgset-input[data-key="SCRAPER_API_KEY"]'), pg.locator("#cfgset-save")
    pg.evaluate("""() => { const real = window.fetch.bind(window); window.fetch = (u, o) => ((o || {}).method === 'PUT'
        ? new Promise((r) => setTimeout(() => r(real(u, o)), 400)) : real(u, o)); }""")
    key.fill("made-up")
    save.click()
    pg.wait_for_timeout(50)
    key.fill("made-up-key")
    _status(pg, "✓ Saved")
    assert key.input_value() == "made-up-key"
    pg.wait_for_timeout(ARM_MS)
    save.click()
    _status(pg, "Saving")
    _status(pg, "✓ Saved")
    assert key.input_value() == ""
    assert [json.loads(b)["values"] for m, p, b in pg.fcc_posts if m == "PUT" and p.startswith("/api/config")] == [
        {"SCRAPER_API_KEY": "made-up"}, {"SCRAPER_API_KEY": "made-up-key"}]


def test_the_prusament_window_gives_way_to_a_scan_that_waited(pg):
    """A label read while FCC still answered the QR goes out once this window is up: its window opened
    behind it, with the keyboard, and nothing seemed to happen."""
    pg.fcc_answers["/api/identify_scan"] = {"type": "prusament_matched", "status": "success", "spool_id": 57, "filament_id": 12,
                                            "filament_name": "Galaxy Black", "filled": ["settings_bed_temp"], "conflicts": [], "spool_weight": None}
    pg.fcc_answers["/api/filament_details"] = {"id": 12, "name": "Galaxy Black", "extra": {}}
    pg.evaluate(SLOW, ["/api/identify_scan", 500])
    scan(pg, QR)
    pg.wait_for_timeout(100)
    scan(pg, "FIL:12")
    assert pg.evaluate("() => state.scanQueue.length") == 1
    pg.wait_for_selector("#fcc-prusament-matched-overlay")
    pg.fcc_answers["/api/identify_scan"] = {"type": "filament", "id": 12, "display": "#12"}
    pg.wait_for_function("() => document.getElementById('filamentModal').classList.contains('show')")
    pg.wait_for_function("() => !document.getElementById('fcc-prusament-matched-overlay')", timeout=2000)


def test_two_imports_in_a_row_keep_what_was_typed(pg):
    """The second reads the settings while the first still does: there were no boxes to keep from."""
    box, _save = _config(pg, {"low_stock_g": 250})
    box.fill("300")
    pg.evaluate(SLOW, ["/api/config", 200])
    pg.evaluate("() => { window.renderConfigSettings({ keepTyped: true }); setTimeout(() => window.renderConfigSettings({ keepTyped: true }), 50); }")
    pg.wait_for_timeout(700)
    assert box.input_value() == "300"
    pg.evaluate("() => { window.renderConfigSettings(); }")           # the window opened afresh keeps nothing
    pg.wait_for_timeout(500)
    assert box.input_value() == "250"


def test_an_older_pencils_failed_list_says_nothing(pg):
    """It said the spool "wasn't moved" over the popup of the one pressed since."""
    _spool_window(pg)
    n = []

    def places(route):
        n.append(1)
        if len(n) > 1:
            route.fulfill(status=200, content_type="application/json", body="[]")
        else:
            pg.wait_for_timeout(300)
            route.abort()
    pg.route("**/api/locations", places)
    pg.evaluate("() => { window.promptEditLocation('57', 'SHELF-1'); window.promptEditLocation('57', 'SHELF-1'); }")
    pg.wait_for_selector(".swal2-popup")
    pg.wait_for_timeout(500)
    assert "wasn't moved" not in toasts(pg)
