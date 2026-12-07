"""Group 66.10: Edit Spool's Prusament box lists Prusament's values for the filament.

Derek at Group 66's picture walk (2026-11-25): "The intent of some of these was to allow
me to paste/scann the link into the field, and then get all the proper data from prusa's
website (Color included)." Edit Spool's box (Group 66.3) links the spool to its QR and
never touched the filament, so an older filament kept the colour another site gave it
(Galaxy Black is 292929 in his data, 4B4545 on Prusament's page).

Now, once the box links the QR (or finds the spool linked to it already), it lists the
values on Prusament's page that differ from what the filament's boxes show: the colour
hex, the four temperatures, the filament's product link, Prusament's colour name for
Original Color (Derek, 2026-11-30: "the Galaxy black goes into the original color name";
never the Color Name, which holds his own "Black (Galaxy Black)"), and since his answers of
2026-12-05 the filament's Purchase Link (the store page; its own cases are in
test_prusament_offer_purchase_66_10.py). A blank box's row is ticked and a differing one
unticked, as Edit Filament's import picks ("Ticked when empty is fine", for Original Color
too). "Put ticked values in the form" puts each in its box as typing would, so SAVE CHANGES
writes them with the rest of the filament; nothing is written before Save. Not offered: the
material (the link checks it; Derek's call 2 (a)), the diameter, and the attributes as one
field.

Hermetic, on the Group 58.5 wizard harness (the real modals_wizard.html and modules in
`isolated_page`), so it runs under --offline. Every case fails on the commit before 66.10
(no list exists).
"""
from __future__ import annotations

import copy
from pathlib import Path

import pytest

from test_prusament_link_page_66_3 import _fields as _fields_663
from test_prusament_link_page_66_3 import _row, _value
from test_review5_wizard_66_9 import SENTINEL, _hold_save, _release_save
from test_vendor_merge_page_66_9 import LOST_ANSWER, SAVE_STUB, _save_n
from test_wizard_label_status_58_5 import _save, wizard  # noqa: F401  (the fixture)

EDIT = "/api/edit_spool_wizard"
QR = "https://prusament.com/spool/17705/ABC123DEF0"
CANONICAL = "https://prusament.com/spool/17705/abc123def0/"
OTHER_QR = "https://prusament.com/spool/17705/fff000aaa1"
ROW = "[data-spool-row-idx='0'] input"
HOST = "#wiz-spool-prusa-offer"
APPLY = "#wiz-prusa-offer-apply"
HELP = Path(__file__).resolve().parent.parent / "static" / "js" / "modules" / "help_texts.js"

# What FCC's reader makes of Prusament's page for Galaxy Black (dev, 2026-11-26, #70's
# page), with the reader's made-up density and this spool's own weights.
TEMPLATE = {
    "name": "Prusament PLA Prusa Galaxy Black", "material": "PLA", "vendor": {"name": "Prusament"},
    "color_name": "Prusa Galaxy Black", "color_hex": "4b4545", "weight": 1012.0,
    "weight_is_default": False, "spool_weight": 193.0, "density": 1.24, "diameter": 1.75,
    "settings_extruder_temp": 205, "settings_bed_temp": 60,
    "external_link": CANONICAL, "purchase_link": "https://www.prusa3d.com/product/prusament-pla-galaxy-black/",
    "extra": {"prusament_manufacturing_date": "2026-03-01 10:00:00", "prusament_length_m": "336",
              "nozzle_temp_max": "225", "bed_temp_max": "65"},
}
# The filament as Derek's data has it: his own name, the old site's hex, no max temps,
# no Original Color, no product link, and a density and weights the page would "correct".
FILAMENT_NAME = "Black (Galaxy Black)"


def _fields():
    fields = _fields_663()
    fields["fields"]["filament"] += [
        {"entity_type": "filament", "field_type": "text", "key": "original_color", "name": "Original Color", "order": 7},
        {"entity_type": "filament", "field_type": "text", "key": "product_url", "name": "Product Page Link", "order": 8},
    ]
    return fields


def _details(spool_extra=None, filament_extra=None, **fil):
    filament = {
        "color_hex": "292929", "comment": "", "density": 1.07, "diameter": 1.75, "external_id": "",
        "extra": dict(filament_extra or {}), "id": 7, "material": "PLA", "name": FILAMENT_NAME, "price": 0.0,
        "registered": "2026-02-11T04:07:24Z", "settings_bed_temp": 60, "settings_extruder_temp": 215,
        "spool_weight": 186.0, "tags": [], "weight": 1000.0,
        "vendor": {"extra": {}, "id": 9, "name": "Prusament", "registered": "2026-02-11T04:07:24Z"},
    }
    filament.update(fil)
    return {
        "archived": False, "extra": dict(spool_extra or {}), "id": 57, "initial_weight": 1000.0,
        "location": "SHELF-1", "registered": "2026-02-11T04:07:24Z", "remaining_weight": 500.0,
        "spool_weight": 0.0, "tags": [], "used_weight": 500.0, "filament": filament,
    }


COUNT_GETS = r"""() => {
    if (window.__gets) return;
    window.__gets = [];
    const orig = window.fetch;
    window.fetch = function (url, opts) {
        const method = (opts && opts.method) || 'GET';
        if (method === 'GET') window.__gets.push(String(url).split('?')[0]);
        return orig(url, opts);
    };
}"""

HOLD = r"""(path) => {
    window.__answers[path] = '__hold__';
    if (window.__holding) return;
    window.__holding = true;
    const orig = window.fetch;
    window.fetch = function (url, opts) {
        const p = String(url).split('?')[0];
        if (window.__answers[p] !== '__hold__') return orig(url, opts);
        return new Promise((resolve) => { (window.__held = window.__held || {})[p] = (b) => {
            const t = JSON.stringify(b);
            resolve({ ok: true, status: 200, json: () => Promise.resolve(JSON.parse(t)) }); }; });
    };
}"""


QUEUE = r"""(path) => {
    window.__answers[path] = '__queue__';
    if (window.__queueing) return;
    window.__queueing = true;
    window.__queue = [];
    const orig = window.fetch;
    window.fetch = function (url, opts) {
        const p = String(url).split('?')[0];
        if (window.__answers[p] !== '__queue__') return orig(url, opts);
        return new Promise((resolve) => { window.__queue.push((b) => {
            const t = JSON.stringify(b);
            resolve({ ok: true, status: 200, json: () => Promise.resolve(JSON.parse(t)) }); }); });
    };
}"""


def _open(page, spool_extra=None, filament_extra=None, template=TEMPLATE, **fil):
    page.evaluate(COUNT_GETS)
    page.evaluate("""(a) => Object.assign(window.__answers, a)""", {
        "/api/external/fields": _fields(),
        "/api/external/vendors": {"success": True, "vendors": [{"id": 9, "name": "Prusament", "extra": {}}]},
        "/api/spool_details": _details(spool_extra, filament_extra, **fil),
        "/api/prusament/linked_spools": {"success": True, "spool_id": "17705", "spool_hash": "abc123def0",
                                          "spools": []},
        "/api/external/search": {"success": True, "results": [template] if template else []},
    })
    page.evaluate("() => { window.openEditWizard(57); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool'"
                           " && !!document.getElementById('wiz_fil_ef_original_color')"
                           " && document.getElementById('wiz-fil-color_name').value !== ''"
                           " && !document.getElementById('btn-wiz-submit').disabled")


def _scan(page, url=QR):
    page.locator(ROW).fill(url)
    page.locator(ROW).press("Tab")          # its blur reads it, as a scanner's Enter does
    page.wait_for_function("() => (wizardState.spoolRows[0] || {}).status !== 'pending'")
    page.wait_for_timeout(50)


def _settled(page):
    """The list's page read is answered (or there is none)."""
    page.wait_for_function("() => { const o = (wizardState.spoolRows[0] || {}).offer;"
                           " return !o || o.state !== 'loading'; }")


def _offer(page):
    return page.evaluate(r"""() => {
        const host = document.querySelector('#wiz-spool-prusa-offer');
        const squash = (s) => String(s || '').replace(/\s+/g, ' ').trim();
        const rows = Array.from(host ? host.querySelectorAll('[data-offer-row]') : []).map((r) => {
            const cb = r.querySelector('input[type=checkbox]');
            return { key: r.getAttribute('data-offer-row'), kind: r.getAttribute('data-offer-kind'),
                     checked: !!(cb && cb.checked), applied: r.hasAttribute('data-offer-applied'),
                     text: squash(r.textContent) };
        });
        const words = document.getElementById('wiz-prusa-offer-words');
        return { shown: !!host && host.style.display !== 'none',
                 text: host ? squash(host.textContent) : '', rows,
                 words: words ? squash(words.textContent) : '' };
    }""")


def _keys(page):
    return [r["key"] for r in _offer(page)["rows"]]


def _apply(page):
    page.locator(APPLY).click()
    page.wait_for_timeout(30)


def _posts(page):
    return page.evaluate("() => window.__posts.map((p) => p.url)")


def _touched(page):
    return page.evaluate("() => ({ native: Array.from(wizardState.touchedNative || []).sort(),"
                         " extras: Array.from(wizardState.touchedExtras || []).sort() })")


def _clear_row(page):
    page.locator("[data-spool-row-idx='0'] .wiz-row-clear-btn").click()
    page.wait_for_timeout(50)


# --- what is listed --------------------------------------------------------------------------

def test_a_new_link_lists_prusaments_values_that_differ(wizard):  # noqa: F811
    """RED on the base: no list at all."""
    _open(wizard)
    _scan(wizard)
    assert _row(wizard)["status"] == "linked-new"
    o = _offer(wizard)
    assert o["shown"], o
    got = [(r["key"], r["kind"], r["checked"]) for r in o["rows"]]
    # In the form's order. A blank box is a ticked fill; a box holding another value an
    # unticked overwrite; Bed Min (60 both sides) isn't listed.
    assert got == [
        ("color_hex", "overwrite", False),
        ("extra.original_color", "fill", True),
        ("settings_extruder_temp", "overwrite", False),
        ("extra.nozzle_temp_max", "fill", True),
        ("extra.bed_temp_max", "fill", True),
        ("extra.product_url", "fill", True),
        ("extra.purchase_url", "fill", True),      # Derek's call 5 (b), 2026-12-05
    ], got
    # Each row says what the box shows and what Prusament has.
    rows = {r["key"]: r["text"] for r in o["rows"]}
    assert "#292929" in rows["color_hex"] and "#4B4545" in rows["color_hex"], rows
    assert "215" in rows["settings_extruder_temp"] and "205" in rows["settings_extruder_temp"], rows
    assert "Prusa Galaxy Black" in rows["extra.original_color"], rows
    # The filament's weights and density, the diameter and the material are never rows of
    # the filament's boxes, and neither is the Color Name.
    assert not {"weight", "spool_weight", "density", "diameter", "material", "name",
                "extra.filament_attributes"} & set(rows), rows
    assert _posts(wizard) == []                     # nothing is written before Save


def test_original_color_is_ticked_only_when_its_box_is_empty(wizard):  # noqa: F811
    """Derek, 2026-11-30: offered; "Ticked when empty is fine"."""
    _open(wizard, filament_extra={"original_color": "Galaxy"})
    _scan(wizard)
    rows = {r["key"]: (r["kind"], r["checked"]) for r in _offer(wizard)["rows"]}
    assert rows["extra.original_color"] == ("overwrite", False), rows


def test_original_color_matching_prusaments_name_isnt_listed(wizard):  # noqa: F811
    _open(wizard, filament_extra={"original_color": "Prusa Galaxy Black"})
    _scan(wizard)
    keys = _keys(wizard)
    assert "color_hex" in keys and "extra.original_color" not in keys, keys


def test_a_filament_with_no_colour_gets_its_hex_as_a_ticked_fill(wizard):  # noqa: F811
    """The hex box shows #FFFFFF for a filament with no colour: no value of its own."""
    _open(wizard, color_hex=None)
    _scan(wizard)
    row = next(r for r in _offer(wizard)["rows"] if r["key"] == "color_hex")
    assert (row["kind"], row["checked"]) == ("fill", True), row
    assert "(empty)" in row["text"] and "#FFFFFF" not in row["text"], row


def test_a_multi_colour_filament_gets_no_hex_row(wizard):  # noqa: F811
    _open(wizard, color_hex=None, multi_color_hexes="111111,222222", multi_color_direction="coaxial")
    _scan(wizard)
    keys = _keys(wizard)
    assert keys and "color_hex" not in keys, keys


def test_an_already_linked_spool_lists_them_too(wizard):  # noqa: F811
    """RED on the base: "Already linked" read no page, so nothing could be offered."""
    _open(wizard, spool_extra={"product_url": CANONICAL})
    _scan(wizard)
    assert _row(wizard)["status"] == "linked"
    _settled(wizard)
    assert "color_hex" in _keys(wizard) and _offer(wizard)["shown"]
    gets = wizard.evaluate("() => window.__gets")
    assert gets.count("/api/external/search") == 1, gets
    assert "/api/prusament/linked_spools" not in gets, gets   # its own link: no owner check
    assert _posts(wizard) == []


def test_an_unreadable_page_offers_read_it_again_and_save_still_works(wizard):  # noqa: F811
    _open(wizard, spool_extra={"product_url": CANONICAL}, template=None)
    _scan(wizard)
    _settled(wizard)
    o = _offer(wizard)
    assert o["shown"] and o["rows"] == [] and "couldn't read" in o["text"], o
    assert wizard.locator("#btn-wiz-submit").is_enabled()
    assert _row(wizard)["status"] == "linked"         # the link itself stands
    # The same QR scanned again checks nothing (66.3's rule), so the list has its own retry.
    wizard.evaluate("(t) => { window.__answers['/api/external/search'] = { success: true, results: [t] }; }",
                    TEMPLATE)
    wizard.locator("#wiz-prusa-offer-retry").click()
    _settled(wizard)
    assert "color_hex" in _keys(wizard)


def test_another_products_page_lists_nothing_and_says_why(wizard):  # noqa: F811
    petg = dict(TEMPLATE, material="PETG", color_name="Prusa Orange", name="Prusament PETG Prusa Orange")
    _open(wizard, spool_extra={"product_url": CANONICAL}, template=petg)
    _scan(wizard)
    _settled(wizard)
    o = _offer(wizard)
    assert o["rows"] == [] and "Prusament PETG Prusa Orange" in o["text"], o
    assert "none of its values" in o["text"], o
    assert _row(wizard)["status"] == "linked"


# --- putting them in the form --------------------------------------------------------------------

def test_put_ticked_values_in_the_form_then_save_sends_them(wizard):  # noqa: F811
    """RED on the base: no list, no button."""
    _open(wizard)
    _scan(wizard)
    wizard.evaluate("() => { window.__shields = 0; const s = window.fccShieldNextPress;"
                    " window.fccShieldNextPress = (...a) => { window.__shields++; return s && s(...a); }; }")
    wizard.locator(f"{HOST} [data-offer-row='color_hex'] input[type=checkbox]").check()
    _apply(wizard)
    assert _value(wizard, "#wiz-fil-color_hex_0") == "#4B4545"
    assert wizard.evaluate("() => document.getElementById('wiz-fil-color_hex_0').previousElementSibling.value") == "#4b4545"
    assert _value(wizard, "#wiz_fil_ef_original_color") == "Prusa Galaxy Black"
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "225"
    assert _value(wizard, "#wiz-fil-bed_temp_max") == "65"
    assert _value(wizard, "#wiz_fil_ef_product_url") == CANONICAL
    assert _value(wizard, "#wiz-fil-settings_extruder_temp") == "215"      # unticked: as it was
    assert _value(wizard, "#wiz-fil-color_name") == FILAMENT_NAME            # his own name, always
    t = _touched(wizard)
    assert {"fil:nozzle_temp_max", "fil:bed_temp_max"} <= set(t["native"]), t
    assert {"fil:original_color", "fil:product_url"} <= set(t["extras"]), t
    assert wizard.evaluate("() => wizardState.isDirty") is True
    assert _posts(wizard) == []                                             # still nothing written
    o = _offer(wizard)
    assert "SAVE CHANGES" in o["words"] and "Original Color" in o["words"], o
    assert all(r["applied"] for r in o["rows"] if r["key"] != "settings_extruder_temp"), o
    assert wizard.evaluate("() => window.__shields") == 1                  # the panel shrank under the pointer
    f = _save(wizard, EDIT)["filament_data"]
    assert f["color_hex"] == "4B4545", f
    assert "settings_extruder_temp" not in f, f       # unticked and unchanged: not sent (66.10 fold (ii))
    assert f["extra"]["nozzle_temp_max"] == '"225"' and f["extra"]["bed_temp_max"] == '"65"', f["extra"]
    assert f["extra"]["original_color"] == "Prusa Galaxy Black", f["extra"]
    assert f["extra"]["product_url"] == CANONICAL, f["extra"]
    assert "name" not in f, f                          # his own name, unchanged: not sent


def test_a_box_the_person_changes_redraws_its_row(wizard):  # noqa: F811
    """Review of 66.10 (F4): the list re-reads the boxes when the person changes one, so a
    box typed in before Apply is an unticked overwrite, never filled over."""
    _open(wizard)
    _scan(wizard)
    wizard.locator("#wiz-fil-nozzle_temp_max").fill("230")
    wizard.wait_for_function("() => ((wizardState.spoolRows[0].offer || {}).rows || [])"
                             ".some((r) => r.key === 'extra.nozzle_temp_max' && r.kind === 'overwrite')")
    row = next(r for r in _offer(wizard)["rows"] if r["key"] == "extra.nozzle_temp_max")
    assert (row["kind"], row["checked"]) == ("overwrite", False) and "230" in row["text"], row
    _apply(wizard)
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "230"
    assert _value(wizard, "#wiz-fil-bed_temp_max") == "65"


def test_a_box_changed_unseen_keeps_its_value_and_apply_says_so(wizard):  # noqa: F811
    """A box changed with no event since the list was drawn (by code, not the person) keeps
    what it shows."""
    _open(wizard)
    _scan(wizard)
    wizard.evaluate("() => { document.getElementById('wiz-fil-nozzle_temp_max').value = '230'; }")
    _apply(wizard)
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "230"
    assert _value(wizard, "#wiz-fil-bed_temp_max") == "65"
    words = _offer(wizard)["words"]
    assert "Nozzle Max" in words and "changed" in words, words


def test_a_temperature_its_box_cant_take_isnt_listed(wizard):  # noqa: F811
    """FCC's reader gives whole numbers (external_parsers.temp_pair); this guards a value from
    anywhere else. "225-235" put in a number box empties it, and an emptied box the person
    changed is a clear at Save."""
    odd = copy.deepcopy(TEMPLATE)
    odd["extra"]["nozzle_temp_max"] = "225-235"
    _open(wizard, template=odd)
    _scan(wizard)
    keys = _keys(wizard)
    assert "extra.nozzle_temp_max" not in keys and "extra.bed_temp_max" in keys, keys


def test_a_value_its_box_wont_take_is_put_back_and_said(wizard):  # noqa: F811
    """Apply checks the box took the value. Without the check the box emptied, counted as
    the person's change, and Save cleared the filament's own 240."""
    _open(wizard, filament_extra={"nozzle_temp_max": "240"})
    _scan(wizard)
    wizard.locator(f"{HOST} [data-offer-row='extra.nozzle_temp_max'] input[type=checkbox]").check()
    wizard.evaluate("() => { wizardState.spoolRows[0].offer.rows"
                    ".find((r) => r.key === 'extra.nozzle_temp_max').value = 'about 225'; }")
    _apply(wizard)
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "240"
    assert "fil:nozzle_temp_max" not in _touched(wizard)["native"]
    words = _offer(wizard)["words"]
    assert "couldn't put in" in words and "Nozzle Max" in words, words
    f = _save(wizard, EDIT)["filament_data"]
    assert f["extra"]["nozzle_temp_max"] == '"240"', f["extra"]


def test_a_list_fcc_couldnt_work_out_never_holds_up_the_link(wizard):  # noqa: F811
    """The list is worked out inside the link's own check: a throw there left the row
    pending, and Save held."""
    _open(wizard)
    wizard.evaluate("() => { window.__diff = window.computeFilamentBackfillDiff;"
                    " window.computeFilamentBackfillDiff = () => { throw new Error('boom'); }; }")
    _scan(wizard)
    assert _row(wizard)["status"] == "linked-new"
    assert wizard.locator("#btn-wiz-submit").is_enabled()
    o = _offer(wizard)
    assert o["rows"] == [] and "couldn't work out" in o["text"], o
    wizard.evaluate("() => { window.computeFilamentBackfillDiff = window.__diff; }")
    wizard.locator("#wiz-prusa-offer-retry").click()
    _settled(wizard)
    assert "color_hex" in _keys(wizard)


def test_ticking_a_row_or_hiding_the_list_is_no_change_to_the_form(wizard):  # noqa: F811
    """Its checkboxes and buttons are inside the wizard, whose `input` listener counted any
    tick as a change: closing would ask about nothing."""
    _open(wizard, spool_extra={"product_url": CANONICAL})
    _scan(wizard)
    _settled(wizard)
    before = wizard.evaluate("() => [wizardState.isDirty, wizardState.changeSeq || 0, Array.from(wizardState.touchedExtras)]")
    wizard.locator(f"{HOST} [data-offer-row='color_hex'] input[type=checkbox]").check()
    wizard.locator("#wiz-prusa-offer-hide").click()
    assert _offer(wizard)["rows"] == [] and "Show" in _offer(wizard)["text"]
    wizard.locator("#wiz-prusa-offer-show").click()
    assert "color_hex" in _keys(wizard)
    # The tick it had is kept through hiding.
    assert next(r for r in _offer(wizard)["rows"] if r["key"] == "color_hex")["checked"] is True
    after = wizard.evaluate("() => [wizardState.isDirty, wizardState.changeSeq || 0, Array.from(wizardState.touchedExtras)]")
    assert after == before, (before, after)


def test_a_tick_keeps_the_keyboard_through_a_redraw(wizard):  # noqa: F811
    _open(wizard)
    _scan(wizard)
    box = wizard.locator(f"{HOST} [data-offer-row='extra.nozzle_temp_max'] input[type=checkbox]")
    box.focus()
    wizard.evaluate("() => window.wizardRenderLinkNote()")
    assert wizard.evaluate("() => document.activeElement && document.activeElement.closest('[data-offer-row]')"
                           " && document.activeElement.closest('[data-offer-row]').getAttribute('data-offer-row')") \
        == "extra.nozzle_temp_max"


# --- taking them back ----------------------------------------------------------------------------

def test_the_rows_clear_puts_back_what_apply_put_in(wizard):  # noqa: F811
    _open(wizard)
    _scan(wizard)
    _apply(wizard)
    wizard.locator("#wiz-fil-bed_temp_max").fill("70")          # the person's own, after Apply: stays
    _clear_row(wizard)
    assert _row(wizard)["status"] == "empty"
    assert _value(wizard, "#wiz_fil_ef_original_color") == ""
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == ""
    assert _value(wizard, "#wiz_fil_ef_product_url") == ""
    assert _value(wizard, "#wiz-fil-bed_temp_max") == "70"
    t = _touched(wizard)
    assert "fil:nozzle_temp_max" not in t["native"] and "fil:bed_temp_max" in t["native"], t
    assert not {"fil:original_color", "fil:product_url"} & set(t["extras"]), t
    assert not _offer(wizard)["shown"]
    f = _save(wizard, EDIT)["filament_data"]
    assert "nozzle_temp_max" not in f["extra"] and "original_color" not in f["extra"], f["extra"]
    assert f["extra"]["bed_temp_max"] == '"70"'


def test_another_qr_linked_over_the_first_takes_back_what_its_list_put_in(wizard):  # noqa: F811
    """66.3's rule for the link's own fills, for the list's too: the new QR is the spool's,
    so what the first QR's page put in goes, and the new page's list is drawn afresh."""
    _open(wizard)
    _scan(wizard)
    _apply(wizard)
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "225"
    _scan(wizard, OTHER_QR)
    assert _row(wizard)["status"] == "linked-new"
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == ""
    assert _value(wizard, "#wiz_fil_ef_original_color") == ""
    o = _offer(wizard)
    assert o["shown"] and not any(r["applied"] for r in o["rows"]), o
    assert ("extra.nozzle_temp_max", True) in [(r["key"], r["checked"]) for r in o["rows"]], o


def test_a_refused_qr_over_a_waiting_link_keeps_its_list_and_values(wizard):  # noqa: F811
    _open(wizard)
    _scan(wizard)
    _apply(wizard)
    wizard.evaluate("() => { window.__answers['/api/prusament/linked_spools'] ="
                    " { success: true, spools: [{ id: 60, display: '#60', archived: false }] }; }")
    _scan(wizard, OTHER_QR)
    assert _row(wizard)["status"] == "refused"
    assert not _offer(wizard)["shown"]
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "225"
    _clear_row(wizard)                                           # back to the link waiting for Save
    assert _row(wizard)["status"] == "linked-new"
    o = _offer(wizard)
    assert o["shown"] and any(r["applied"] for r in o["rows"]), o
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "225"
    assert _value(wizard, "#wiz_fil_ef_original_color") == "Prusa Galaxy Black"


def test_clearing_a_refused_scan_keeps_the_values_an_earlier_qr_put_in(wizard):  # noqa: F811
    """A spool linked already, its values put in, then another QR scanned (refused: its
    Product Link holds this one). ✕ clears the refused scan, and never takes away what the
    person put in from the spool's own QR."""
    _open(wizard, spool_extra={"product_url": CANONICAL})
    _scan(wizard)
    _settled(wizard)
    _apply(wizard)
    _scan(wizard, OTHER_QR)
    assert _row(wizard)["status"] == "refused"
    _clear_row(wizard)
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "225"
    assert _value(wizard, "#wiz_fil_ef_original_color") == "Prusa Galaxy Black"
    assert not _offer(wizard)["shown"]


def test_after_a_landed_save_the_clear_keeps_the_saved_values(wizard):  # noqa: F811
    _open(wizard)
    _scan(wizard)
    _apply(wizard)
    _save(wizard, EDIT)
    wizard.wait_for_function("() => wizardState.spoolRows[0].status === 'linked'")
    # What the Save wrote is the filament's now: the list keeps only what wasn't used.
    assert _keys(wizard) == ["color_hex", "settings_extruder_temp"], _keys(wizard)
    _clear_row(wizard)
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "225"
    assert _value(wizard, "#wiz_fil_ef_original_color") == "Prusa Galaxy Black"


def test_values_put_in_after_a_save_was_built_are_still_taken_back(wizard):  # noqa: F811
    """Apply while a Save is on its way: that Save didn't carry them, so its answer leaves
    them the row's, and ✕ still takes them back."""
    _open(wizard)
    _scan(wizard)
    nozzle_max = wizard.locator(f"{HOST} [data-offer-row='extra.nozzle_temp_max'] input[type=checkbox]")
    nozzle_max.uncheck()
    _apply(wizard)                                   # Original Color, Bed Max, the product link
    wizard.evaluate(HOLD, EDIT)
    wizard.locator("#btn-wiz-submit").click()
    wizard.wait_for_function("() => !!(window.__held && window.__held['/api/edit_spool_wizard'])")
    nozzle_max.check()
    _apply(wizard)                                   # Nozzle Max, after the Save was built
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "225"
    wizard.evaluate("() => window.__held['/api/edit_spool_wizard']({ success: true, spool_id: 57 })")
    wizard.wait_for_function("() => wizardState.spoolRows[0].status === 'linked'")
    # Still listed as in the form: no Save has carried it yet.
    assert ("extra.nozzle_temp_max", True) in [(r["key"], r["applied"]) for r in _offer(wizard)["rows"]]
    _clear_row(wizard)
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == ""          # Apply's after the Save was built
    assert _value(wizard, "#wiz_fil_ef_original_color") == "Prusa Galaxy Black"   # carried, saved


def test_a_page_read_answered_after_the_wizard_moved_on_draws_nothing(wizard):  # noqa: F811
    _open(wizard, spool_extra={"product_url": CANONICAL})
    wizard.evaluate(HOLD, "/api/external/search")
    _scan(wizard)
    wizard.wait_for_function("() => !!(window.__held && window.__held['/api/external/search'])")
    wizard.evaluate("() => { window.__oldRow = wizardState.spoolRows[0]; }")
    # The scanned link is an unsaved change: since Group 66.2 the open asks first, and its
    # Discard starts the form over (never awaited here: it waits on that answer).
    wizard.evaluate("() => { window.openWizardModal(); }")
    wizard.wait_for_selector("#fcc-wiz-dirty-confirm")
    wizard.locator("#fcc-wiz-dirty-confirm").click()
    wizard.wait_for_function("() => wizardState.mode === 'manual'")
    wizard.evaluate("(t) => window.__held['/api/external/search']({ success: true, results: [t] })", TEMPLATE)
    wizard.wait_for_timeout(100)
    o = _offer(wizard)
    assert not o["shown"] and o["rows"] == [], o
    # The late answer worked nothing out on the old row either (review of 66.10, R-66.10-7:
    # the page outside Edit Spool draws no list whatever the row holds, so only the row tells).
    assert wizard.evaluate("() => window.__oldRow.offer && window.__oldRow.offer.state") == "loading"
    assert wizard.evaluate("() => window.__errors") == []


def test_an_older_page_read_never_replaces_a_newer_qrs_list(wizard):  # noqa: F811
    """A spool linked already: its page read is out when the person clears its Product Link
    and scans another QR. The newer QR's list stands when the older read lands."""
    _open(wizard, spool_extra={"product_url": CANONICAL})
    wizard.evaluate(QUEUE, "/api/external/search")
    _scan(wizard)                                            # its own QR: its read waits
    wizard.wait_for_function("() => window.__queue.length === 1")
    wizard.locator("#wiz-spool-product_url").fill("")
    wizard.locator(ROW).fill(OTHER_QR)
    wizard.locator(ROW).press("Tab")
    wizard.wait_for_function("() => window.__queue.length === 2")
    wizard.evaluate("(t) => window.__queue[1]({ success: true, results: [t] })", TEMPLATE)
    wizard.wait_for_function("() => wizardState.spoolRows[0].status === 'linked-new'")
    assert _offer(wizard)["shown"]
    wizard.evaluate("(t) => window.__queue[0]({ success: true, results: [t] })", TEMPLATE)
    wizard.wait_for_timeout(150)
    assert _offer(wizard)["shown"] and _keys(wizard), _offer(wizard)
    assert wizard.evaluate("() => wizardState.spoolRows[0].offer.key") == "17705/fff000aaa1"
    assert wizard.evaluate("() => window.__errors") == []


def test_a_label_scanned_after_apply_leaves_the_values_put_in(wizard):  # noqa: F811
    """Group 66.4's journal undoes a label's own keys only: Apply is no key."""
    wizard.evaluate("() => { window.__scans = []; window.processScan = (t, s) => { window.__scans.push(t); };"
                    " window.logClientEvent = () => {}; }")
    _open(wizard)
    _scan(wizard)
    _apply(wizard)
    wizard.locator("#wiz-fil-color_name").focus()
    wizard.keyboard.type("ID:57", delay=8)
    wizard.keyboard.press("Enter")
    wizard.wait_for_timeout(100)
    assert wizard.evaluate("() => window.__scans") == ["ID:57"]
    assert _value(wizard, "#wiz-fil-color_name") == FILAMENT_NAME
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "225"
    assert _value(wizard, "#wiz_fil_ef_original_color") == "Prusa Galaxy Black"
    assert wizard.evaluate("() => window.wizardScanUntracked") == []
    assert wizard.evaluate("() => window.__errors") == []


def test_the_wizards_help_names_the_list():
    text = HELP.read_text(encoding="utf-8")
    assert "Put ticked values in the form" in text
    # Call 1 (Derek, 2026-12-05): the list offers the spool's own weights too, so the help no
    # longer sends them to the dashboard scan (review of 66.10, R-66.10-3, had it say so).
    assert "this spool's total (keep the grams used or the grams left) and empty weight" in text
    assert "scan the QR on the dashboard" not in text


# --- the review of Group 66.10 (2026-12-01) --------------------------------------------------------

TWIN = "#wiz_spool_ef_original_color"
OWNED = ("() => { window.__answers['/api/prusament/linked_spools'] ="
         " { success: true, spools: [{ id: 60, display: '#60', archived: false }] }; }")


def _tick(page, key):
    page.locator(f"{HOST} [data-offer-row='{key}'] input[type=checkbox]").check()


def _refused_over_the_waiting_link(page):
    """The QR linked (Links at Save) and its values put in, then another QR refused."""
    _open(page)
    _scan(page)
    _apply(page)
    page.evaluate(OWNED)
    _scan(page, OTHER_QR)
    assert _row(page)["status"] == "refused"


def _cleared(v):
    return str(v or "").strip('"') == SENTINEL


def test_taking_the_list_back_puts_the_spools_own_original_color_back(wizard):  # noqa: F811
    """F1 (orange). RED: the take-back's `input` made the 🔗 twin copy the filament's old
    name, and Save wrote it over the spool's own Original Color."""
    _open(wizard, spool_extra={"original_color": "Spool Own"}, filament_extra={"original_color": "Old Name"})
    _scan(wizard)
    assert _value(wizard, TWIN) == "Spool Own"
    _tick(wizard, "extra.original_color")
    _apply(wizard)
    assert _value(wizard, TWIN) == "Prusa Galaxy Black"         # the 🔗 follows, as typing would
    _clear_row(wizard)
    assert _value(wizard, "#wiz_fil_ef_original_color") == "Old Name"
    assert _value(wizard, TWIN) == "Spool Own"
    extra = _save(wizard, EDIT)["spool_data"].get("extra") or {}
    assert extra.get("original_color") in (None, "Spool Own"), extra


@pytest.mark.parametrize("how", ["while it is out", "after a lost answer", "after no answer"])
def test_a_take_back_after_a_save_carried_the_values_clears_them_at_the_next_save(wizard, how):  # noqa: F811
    """F2 / R-W1 / R-66.10-1 (Group 66.9's R5W2 class). RED: the take-back dropped the marks
    Apply added, so the next Save sent nothing for the emptied boxes, and what the first Save
    wrote stayed in Spoolman under them."""
    _open(wizard)
    _scan(wizard)
    _apply(wizard)                         # Original Color, both max temps, the product link
    wizard.evaluate(SAVE_STUB)
    if how == "after no answer":
        wizard.evaluate("() => { window.__saveMode = 'reject'; window.wizardSubmit(); }")
        wizard.wait_for_function("() => window.__posts.some((p) => p.url === '/api/edit_spool_wizard')")
        wizard.wait_for_function("() => wizardState.saving == null")
    else:
        _hold_save(wizard)
        if how == "after a lost answer":
            _release_save(wizard, LOST_ANSWER)
    _clear_row(wizard)
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == ""
    if how == "while it is out":
        _release_save(wizard)
    extra = _save_n(wizard, 2)["filament_data"]["extra"]
    for k in ("original_color", "nozzle_temp_max", "bed_temp_max", "product_url"):
        assert _cleared(extra.get(k)), (k, extra)
    assert wizard.evaluate("() => window.__errors") == []


def test_a_take_back_never_clears_a_stored_value_its_box_couldnt_show(wizard):  # noqa: F811
    """Group 66's R3-03 kept: a max temperature stored as text a number box can't show
    ("225-235") reads blank. A clear sent for it after a Save that never landed would wipe it."""
    _open(wizard, filament_extra={"nozzle_temp_max": "225-235"})
    _scan(wizard)
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == ""
    _apply(wizard)
    wizard.evaluate(SAVE_STUB)
    _hold_save(wizard)
    _clear_row(wizard)
    _release_save(wizard, {"success": False, "spool_saved": True, "error": "HTTP 500", "msg": "refused"})
    extra = _save_n(wizard, 2)["filament_data"]["extra"]
    assert "nozzle_temp_max" not in extra, extra
    assert _cleared(extra.get("bed_temp_max")), extra


@pytest.mark.parametrize("b", ["refused", "still being checked"])
def test_emptying_the_box_by_hand_takes_the_waiting_links_values_back(wizard, b):  # noqa: F811
    """F3. RED: the empty check dropped the waiting link but kept its list's values, with no
    list left to say so; ✕ then ✕ took them back."""
    _open(wizard)
    _scan(wizard)
    _apply(wizard)
    if b == "refused":
        wizard.evaluate(OWNED)
        _scan(wizard, OTHER_QR)
        assert _row(wizard)["status"] == "refused"
    else:
        wizard.evaluate(HOLD, "/api/prusament/linked_spools")
        wizard.locator(ROW).fill(OTHER_QR)
        wizard.locator(ROW).press("Tab")
        wizard.wait_for_function("() => wizardState.spoolRows[0].status === 'pending'")
    wizard.locator(ROW).fill("")
    wizard.locator(ROW).press("Tab")
    wizard.wait_for_function("() => wizardState.spoolRows[0].status === 'empty'")
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == ""
    assert _value(wizard, "#wiz_fil_ef_original_color") == ""
    assert _value(wizard, "#wiz_fil_ef_product_url") == ""


def test_a_double_click_on_the_x_over_a_refused_qr_keeps_the_waiting_link(wizard):  # noqa: F811
    """KB3. RED: the first press went back to the waiting link, the second, on the same ✕,
    cleared it, and every value its list put in."""
    _refused_over_the_waiting_link(wizard)
    wizard.locator("[data-spool-row-idx='0'] .wiz-row-clear-btn").dblclick()
    wizard.wait_for_timeout(100)
    assert _row(wizard)["status"] == "linked-new"
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "225"
    assert _value(wizard, "#wiz_fil_ef_original_color") == "Prusa Galaxy Black"


def test_a_value_put_in_then_changed_is_no_longer_in_the_form(wizard):  # noqa: F811
    """F4 / R-W3. RED: the rows still read "✓ in the form" with Prusament's value, and an
    emptied Nozzle Min said 205 was going in while Save cleared it."""
    _open(wizard)
    _scan(wizard)
    _tick(wizard, "settings_extruder_temp")
    _apply(wizard)
    _tick(wizard, "color_hex")
    wizard.locator("#wiz-fil-nozzle_temp_max").fill("230")
    wizard.locator("#wiz-fil-settings_extruder_temp").fill("")
    wizard.wait_for_function("() => ((wizardState.spoolRows[0].offer || {}).rows || [])"
                             ".some((r) => r.key === 'settings_extruder_temp' && !r.applied)")
    rows = {r["key"]: r for r in _offer(wizard)["rows"]}
    assert not rows["extra.nozzle_temp_max"]["applied"] and "230" in rows["extra.nozzle_temp_max"]["text"], rows
    assert not rows["settings_extruder_temp"]["applied"] and rows["settings_extruder_temp"]["kind"] == "fill", rows
    assert rows["extra.bed_temp_max"]["applied"], rows            # untouched: still in the form
    assert rows["color_hex"]["checked"], rows                    # a tick kept through the re-read


def test_a_keyboard_double_press_on_the_lists_buttons_acts_once(wizard):  # noqa: F811
    """KB1. RED: Enter, Enter on Not now hid and showed the list again; Space, Space on Show
    ticked the first row (an overwrite that opens unticked)."""
    _open(wizard)
    _scan(wizard)
    wizard.locator("#wiz-prusa-offer-hide").focus()
    wizard.keyboard.press("Enter")
    wizard.wait_for_timeout(120)
    wizard.keyboard.press("Enter")
    wizard.wait_for_timeout(100)
    o = _offer(wizard)
    assert o["rows"] == [] and "Show" in o["text"], o
    wizard.wait_for_timeout(750)
    wizard.locator("#wiz-prusa-offer-show").focus()
    wizard.keyboard.press("Space")
    wizard.wait_for_timeout(120)
    wizard.keyboard.press("Space")
    wizard.wait_for_timeout(100)
    row = next(r for r in _offer(wizard)["rows"] if r["key"] == "color_hex")
    assert row["checked"] is False, row
    # A press meant as one, after the 700 ms, still acts.
    wizard.wait_for_timeout(750)
    wizard.keyboard.press("Space")
    wizard.wait_for_timeout(60)
    assert next(r for r in _offer(wizard)["rows"] if r["key"] == "color_hex")["checked"] is True


def test_read_it_again_keeps_the_keyboard_in_the_list(wizard):  # noqa: F811
    """KB2. RED: the list's redraw left the keyboard on the page."""
    _open(wizard, spool_extra={"product_url": CANONICAL}, template=None)
    _scan(wizard)
    _settled(wizard)
    wizard.evaluate("(t) => { window.__answers['/api/external/search'] = { success: true, results: [t] }; }",
                    TEMPLATE)
    wizard.locator("#wiz-prusa-offer-retry").focus()
    wizard.keyboard.press("Enter")
    _settled(wizard)
    wizard.wait_for_timeout(60)
    assert wizard.evaluate("() => { const a = document.activeElement;"
                           " return !!a && a.classList.contains('fcc-wiz-offer-tick'); }")


def test_the_lists_words_name_the_step_and_count_right(wizard):  # noqa: F811
    """R-66.10-2: the heading named no step, and SAVE CHANGES pressed after it saved none of
    the ticked rows. R-66.10-8: "1 … differ", one plural for every refusal, and the tick
    words over a list with nothing left to tick."""
    _open(wizard)
    _scan(wizard)
    assert "press Put ticked values in the form" in _offer(wizard)["text"]
    _tick(wizard, "color_hex")
    _apply(wizard)                                           # all but Nozzle Min
    wizard.wait_for_timeout(750)
    wizard.locator("#wiz-prusa-offer-hide").click()
    assert "1 of Prusament's values differs from this filament's." in _offer(wizard)["text"]
    wizard.wait_for_timeout(750)
    wizard.locator("#wiz-prusa-offer-show").click()
    _tick(wizard, "settings_extruder_temp")
    _apply(wizard)
    text = _offer(wizard)["text"]
    assert "Prusament's values are in the form" in text and "Tick the ones" not in text, text


def test_two_values_their_boxes_wont_take_are_said_in_the_plural(wizard):  # noqa: F811
    _open(wizard)
    _scan(wizard)
    wizard.evaluate("() => { for (const r of wizardState.spoolRows[0].offer.rows)"
                    " if (r.key === 'extra.nozzle_temp_max' || r.key === 'extra.bed_temp_max') r.value = 'about'; }")
    _apply(wizard)
    words = _offer(wizard)["words"]
    assert "Prusament's values for Nozzle Max (°C), Bed Max (°C): left as they were." in words, words


def test_the_same_qr_linked_again_keeps_the_values_its_list_put_in(wizard):  # noqa: F811
    """R-66.10-6 (a): no case held the same-QR exception at a new link."""
    _refused_over_the_waiting_link(wizard)
    wizard.evaluate("() => { window.__answers['/api/prusament/linked_spools'] = { success: true, spools: [] }; }")
    _scan(wizard, QR)
    assert _row(wizard)["status"] == "linked-new"
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "225"
    assert _value(wizard, "#wiz_fil_ef_original_color") == "Prusa Galaxy Black"
    assert any(r["applied"] for r in _offer(wizard)["rows"])


def test_a_persons_clear_survives_apply_then_the_clear(wizard):  # noqa: F811
    """R-66.10-6 (b): Apply records the mark only when it added it, so a box the person
    emptied before the scan is still a clear at Save after Apply and ✕."""
    _open(wizard, filament_extra={"nozzle_temp_max": "220"})
    wizard.locator("#wiz-fil-nozzle_temp_max").fill("")
    _scan(wizard)
    _apply(wizard)
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == "225"
    _clear_row(wizard)
    assert _value(wizard, "#wiz-fil-nozzle_temp_max") == ""
    f = _save(wizard, EDIT)["filament_data"]
    assert _cleared(f["extra"].get("nozzle_temp_max")), f["extra"]


def test_a_save_that_leaves_the_spool_unlinked_hides_the_list(wizard):  # noqa: F811
    """R-66.10-6 (c): a landed Save with a hand-typed Product Link reads "✗ Not linked", and
    the list (its values for this QR) goes."""
    _open(wizard)
    _scan(wizard)
    wizard.locator("#wiz-spool-product_url").fill("https://example.com/another-page")
    _save(wizard, EDIT)
    wizard.wait_for_function("() => wizardState.spoolRows[0].status === 'refused'")
    assert not _offer(wizard)["shown"]


def test_not_now_show_and_read_it_again_each_shield_a_double_click(wizard):  # noqa: F811
    """R-66.10-6: no case counted these shields."""
    _open(wizard, spool_extra={"product_url": CANONICAL}, template=None)
    _scan(wizard)
    _settled(wizard)
    wizard.evaluate("() => { window.__shields = 0; const s = window.fccShieldNextPress;"
                    " window.fccShieldNextPress = (...a) => { window.__shields++; return s && s(...a); }; }")
    wizard.evaluate("(t) => { window.__answers['/api/external/search'] = { success: true, results: [t] }; }",
                    TEMPLATE)
    wizard.locator("#wiz-prusa-offer-retry").click()
    _settled(wizard)
    wizard.wait_for_timeout(750)
    wizard.locator("#wiz-prusa-offer-hide").click()
    wizard.wait_for_timeout(750)
    wizard.locator("#wiz-prusa-offer-show").click()
    assert wizard.evaluate("() => window.__shields") == 3
