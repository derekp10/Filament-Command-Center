"""Group 54.5: emptying a plain field in Edit Spool clears it.

Five of the wizard's boxes are Spoolman's own fields, not extras: the spool's
Price Paid and empty weight, and the filament's empty weight, Nozzle Min and Bed
Min. Save read an empty one as `null` and then dropped every null from the
payload, so erasing one and saving kept the old value: the field could never be
cleared from the wizard. The delete sentinel is for extras only.

The rule now (edit mode only): a box the user changed this session
(`wizardState.touchedNative`, filled by the wizard's input / change listener,
read per key through `wizardNativeTouched`) and left empty is sent as `null`,
which the server passes through and Spoolman takes as "no value" (checked on
dev's Spoolman 0.27.1, 2026-11-09: each of the six fields PATCHed to null read
back absent, and no other field changed). A box the page drew empty, or blanked
itself, is still left out, so the record keeps what it has. Create, clone and
external modes build a fresh record and are unchanged.

The empty-weight cross-inherit at Save (Spool -> Filament -> Vendor) never
refills a box the user emptied in edit mode. Re-checked here against what the
code really does: it only ever fills the FILAMENT's side. The spool payload's
nulls are dropped before that block runs, so its spool line could never fire
(not since 13654bb, 2026-04-06), and it is gone. An emptied spool empty weight
was therefore missing from the request, never refilled with the filament's
value, and an emptied filament empty weight was refilled with the brand's.

Hermetic and page-level, on the Group 58.5 harness: the REAL
modals_wizard.html, overlay_mount.js, inv_core.js, choice_validation.js,
weight_utils.js, empty_weight_field.js and inv_wizard.js in `isolated_page` (no
network), so it runs under --offline. The boxes are real number inputs, typed
into with real keys, and Save is the real button. One real-dashboard case (the
container) and one offline server pin (the route over SpoolmanHTTPFake) close it.
"""
from __future__ import annotations

import copy
import json
from unittest.mock import patch

import pytest

from spoolman_extra_fake import SpoolmanHTTPFake
from test_wizard_label_status_58_5 import FIELDS, MODULES, PRELUDE, WIZARD_HTML, _discard_changes, _save

EDIT = "/api/edit_spool_wizard"
CREATE = "/api/create_inventory_wizard"

# (box, the payload it goes in, its key there)
BOXES = [
    ("#wiz-spool-price", "spool_data", "price"),
    ("#wiz-spool-empty_weight", "spool_data", "spool_weight"),
    ("#wiz-fil-empty_weight", "filament_data", "spool_weight"),
    ("#wiz-fil-settings_extruder_temp", "filament_data", "settings_extruder_temp"),
    ("#wiz-fil-settings_bed_temp", "filament_data", "settings_bed_temp"),
]


def _vendor(vendor_wt):
    v = {"extra": {}, "id": 2, "name": "Some Brand", "registered": "2026-02-11T04:07:24Z"}
    if vendor_wt is not None:
        v["empty_spool_weight"] = vendor_wt
    return v


def _details(*, price=30.0, spool_wt=196.0, fil_wt=200.0, nozzle=215, bed=60, fil_price=25.0, vendor_wt=None):
    """/api/spool_details for spool #57 of filament #7. A field with no value is
    left out of the record, as Spoolman does (dev 0.27.1, 2026-11-09)."""
    filament = {
        "color_hex": "72071C", "comment": "", "density": 1.24, "diameter": 1.75, "external_id": "3",
        "extra": {}, "id": 7, "material": "PLA", "name": "Red", "registered": "2026-02-11T04:07:24Z",
        "tags": [], "weight": 1000.0, "vendor": _vendor(vendor_wt),
    }
    for key, value in (("spool_weight", fil_wt), ("settings_extruder_temp", nozzle),
                       ("settings_bed_temp", bed), ("price", fil_price)):
        if value is not None:
            filament[key] = value
    spool = {
        "archived": False, "extra": {}, "id": 57, "initial_weight": 1000.0, "location": "SHELF-1",
        "registered": "2026-02-11T04:07:24Z", "remaining_weight": 500.0, "tags": [], "used_weight": 500.0,
        "filament": filament,
    }
    for key, value in (("price", price), ("spool_weight", spool_wt)):
        if value is not None:
            spool[key] = value
    return spool


@pytest.fixture
def wiz(isolated_page):
    page = isolated_page
    page.set_content('<!doctype html><html><head><meta charset="utf-8"></head><body>'
                     '<div id="toast-container"></div>' + WIZARD_HTML.read_text(encoding="utf-8")
                     + '</body></html>')
    page.add_script_tag(content=PRELUDE)
    for name in ("overlay_mount.js", "inv_core.js", "choice_validation.js", "weight_utils.js",
                 "empty_weight_field.js", "inv_wizard.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("""(a) => { Object.assign(window.__answers, a); }""", {
        "/api/external/fields": FIELDS,
        "/api/external/vendors": {"success": True, "vendors": [_vendor(None)]},
        "/api/locations": [{"LocationID": "SHELF-1", "Name": "Shelf", "Type": "Section"}],
        "/api/filaments": {"success": True, "filaments": []},
        "/api/edit_spool_wizard": {"success": True, "spool_id": 57},
        "/api/create_inventory_wizard": {"success": True, "created_spools": [58], "filament_id": 7},
    })
    return page


def _open_edit(page, over_changes=False, **kw):
    """`over_changes`: the form open now holds unsaved changes, so the open asks first
    (Group 66.2) and the person presses Discard & Start Over."""
    details = _details(**kw)
    page.evaluate("""(a) => {
        window.__answers['/api/spool_details'] = a.details;
        window.__answers['/api/external/vendors'] = { success: true, vendors: [a.vendor] };
    }""", {"details": details, "vendor": details["filament"]["vendor"]})
    # Not awaited: openEditWizard holds no answer the test needs, and the states
    # are waited on below.
    page.evaluate("() => { window.openEditWizard(57); }")
    if over_changes:
        _discard_changes(page)
    page.wait_for_function("() => wizardState.mode === 'edit_spool' && wizardState.selectedFilamentId === 7"
                           " && !!document.getElementById('wiz_fil_ef_needs_label_print')"
                           " && document.getElementById('wiz-fil-color_name').value === 'Red'"
                           " && !document.getElementById('btn-wiz-submit').disabled")


def _closed_meanwhile(page):
    """The person closes the wizard while its Save is on its way, then opens another
    spool: since Group 66.2 the wizard isn't started over on screen during a Save, so
    that is how a second form comes up then. The harness's modal simply hides (its
    close question answered)."""
    page.evaluate("() => document.getElementById('wizardModal').classList.remove('show')")


def _open_new_filament(page):
    page.evaluate("() => window.openWizardModal()")
    page.wait_for_function("() => !!document.getElementById('wiz_fil_ef_needs_label_print')")
    page.evaluate("() => wizardSelectType('manual')")
    page.locator("#wiz-fil-color_name").fill("Test Red")
    page.locator("#wiz-fil-material").fill("PLA")


def _value(page, box):
    return page.locator(box).input_value()


def _touched(page):
    return page.evaluate("() => Array.from(wizardState.touchedNative || []).sort()")


def _got(part, key):
    """What the request carried for `key`: its value, or "<missing>"."""
    return part[key] if key in part else "<missing>"


# --- an emptied box is a clear --------------------------------------------------------

@pytest.mark.parametrize("box,part,key", BOXES, ids=[b[0][1:] for b in BOXES])
def test_an_emptied_box_is_sent_as_null(wiz, box, part, key):
    """The bug: erase the box, Save, and the key was missing from the request, so
    Spoolman kept the old value. RED on the base for all five: the key is missing."""
    _open_edit(wiz)
    assert _value(wiz, box) != ""                     # the box really held the record's value
    wiz.locator(box).fill("")
    body = _save(wiz, EDIT)
    assert _got(body[part], key) is None, (key, _got(body[part], key))


def test_the_emptied_spool_empty_weight_is_null_although_the_filament_has_200(wiz):
    """The spool's own 196 g emptied, with 200 g on its filament and 180 g on its
    brand: the request says null, never the filament's or the brand's value. RED on
    the base, because the key is missing. (The planning pass expected 200 from the
    cross-inherit, but the spool's nulls were dropped before that block, so it
    never filled the spool's side.)"""
    _open_edit(wiz, vendor_wt=180.0)
    assert _value(wiz, "#wiz-spool-empty_weight") == "196"
    wiz.locator("#wiz-spool-empty_weight").fill("")
    body = _save(wiz, EDIT)
    assert _got(body["spool_data"], "spool_weight") is None, _got(body["spool_data"], "spool_weight")
    # its own box, untouched: no change, so not sent (Group 66.10 fold (ii); it was sent as 200)
    assert _got(body["filament_data"], "spool_weight") == "<missing>", body["filament_data"]


def test_an_emptied_filament_empty_weight_is_not_refilled_from_the_brand(wiz):
    """The cross-inherit fills an empty filament box from the spool's box or the
    brand. In edit mode a box the user emptied means "no value of its own", so it
    is sent as null, never refilled from the brand's 180 or the spool's own 196.
    RED on the base: 180, the brand's, written as the filament's own. (Since the
    Group 54 review's S1 the spool's own 196 stays in its box, where the filament's
    box used to copy itself over it.)"""
    _open_edit(wiz, vendor_wt=180.0)
    wiz.locator("#wiz-fil-empty_weight").fill("")
    body = _save(wiz, EDIT)
    assert _got(body["filament_data"], "spool_weight") is None, _got(body["filament_data"], "spool_weight")


def test_emptying_the_filament_empty_weight_never_clears_the_spools(wiz):
    """The spool keeps its own 196 g, never null. Updated deliberately by the Group 54
    review's S1: the filament's box used to copy itself over the spool's own value
    in Edit Spool (wizardSetupFieldSync), so the spool's box went empty and its key
    was left out; now the spool's own value stays in its box and is sent as before.
    Its first half was a pin against a fix that sends every empty box as null (red
    on such a copy of 54.5); now RED on the code before S1 too: the box emptied.
    Updated deliberately again by the check of Group 66.10's review fixes ([8]): an own
    empty weight goes only when its box changed, so this unchanged one is left out (the
    record keeps its 196), never null."""
    _open_edit(wiz)
    wiz.locator("#wiz-fil-empty_weight").fill("")
    assert _value(wiz, "#wiz-spool-empty_weight") == "196"       # the spool's own, never the filament's copy
    body = _save(wiz, EDIT)
    assert _got(body["spool_data"], "spool_weight") == "<missing>", _got(body["spool_data"], "spool_weight")


def test_typed_then_emptied_is_null(wiz):
    """RED on the base: the key is missing."""
    _open_edit(wiz)
    wiz.locator("#wiz-spool-price").fill("45")
    wiz.locator("#wiz-spool-price").fill("")
    body = _save(wiz, EDIT)
    assert _got(body["spool_data"], "price") is None, _got(body["spool_data"], "price")


def test_emptied_then_retyped_is_the_number(wiz):
    """A pin: green on the base, and on the fix."""
    _open_edit(wiz)
    wiz.locator("#wiz-fil-settings_bed_temp").fill("")
    wiz.locator("#wiz-fil-settings_bed_temp").fill("65")
    wiz.locator("#wiz-spool-price").fill("")
    wiz.locator("#wiz-spool-price").fill("27.5")
    body = _save(wiz, EDIT)
    assert body["filament_data"]["settings_bed_temp"] == 65, body["filament_data"]
    assert body["spool_data"]["price"] == 27.5, body["spool_data"]


# --- what is never a clear -------------------------------------------------------------

def test_an_untouched_save_sends_no_filament_field_and_no_null(wiz):
    """Control: nothing touched, nothing cleared. The filament's fields are no change, so
    Edit Spool's Save leaves them out (Group 66.10 fold (ii); before it they were sent as
    the boxes showed them: 200, 215, 60), and the spool's go as drawn, but for its weights:
    an own empty weight, like the total and Total Used, goes only when its box changed (the
    check of Group 66.10's review fixes, [8]; it went as drawn, 196)."""
    _open_edit(wiz)
    assert _touched(wiz) == []
    body = _save(wiz, EDIT)
    sp, fil = body["spool_data"], body["filament_data"]
    assert (sp["price"], _got(sp, "spool_weight")) == (30, "<missing>"), sp
    assert [_got(fil, k) for k in ("spool_weight", "settings_extruder_temp", "settings_bed_temp")] == ["<missing>"] * 3, fil
    assert [k for k, v in sp.items() if v is None] == [], sp
    assert [k for k, v in fil.items() if v is None and not k.startswith("multi_color_")] == [], fil


def test_an_untouched_empty_box_sends_nothing(wiz):
    """Control: a filament with no temperatures, a spool and filament with no price.
    The page draws the boxes empty, and the record keeps having none. Green on the
    base, and on the fix (proved on a copy that sends every empty box as null)."""
    _open_edit(wiz, price=None, fil_price=None, nozzle=None, bed=None)
    for box in ("#wiz-spool-price", "#wiz-fil-settings_extruder_temp", "#wiz-fil-settings_bed_temp"):
        assert _value(wiz, box) == "", box
    body = _save(wiz, EDIT)
    assert "price" not in body["spool_data"], body["spool_data"]
    for key in ("settings_extruder_temp", "settings_bed_temp"):
        assert key not in body["filament_data"], body["filament_data"]


def test_a_half_typed_number_is_never_a_clear(wiz):
    """A number box holding text that isn't a number yet ("-") reads as '' while it
    shows the text (validity.badInput). The user didn't empty it, so Save leaves
    the field as it is, as before. A pin: green on the base, red on a copy of the
    fix that reads only the box's value."""
    _open_edit(wiz)
    price = wiz.locator("#wiz-spool-price")
    price.fill("")
    price.press_sequentially("-")
    assert wiz.evaluate("() => { const e = document.getElementById('wiz-spool-price');"
                        " return [e.value, e.validity.badInput]; }") == ["", True]
    body = _save(wiz, EDIT)
    assert "price" not in body["spool_data"], body["spool_data"]


def test_create_mode_an_emptied_box_sends_nothing(wiz):
    """Control: a new filament and spool are a fresh record, so an empty box is
    simply left out, as before. Green on the base, and on the fix."""
    _open_new_filament(wiz)
    for box in ("#wiz-fil-settings_bed_temp", "#wiz-spool-price"):
        wiz.locator(box).fill("60")
        wiz.locator(box).fill("")
    body = _save(wiz, CREATE)
    assert "settings_bed_temp" not in body["filament_data"], body["filament_data"]
    assert "price" not in body["spool_data"], body["spool_data"]


def test_create_mode_still_cross_inherits_the_spools_empty_weight_to_the_filament(wiz):
    """Control: on a create the cross-inherit still fills the filament's empty box
    from the spool's, even after the user emptied it (only Edit Spool reads an
    emptied box as a clear). Green on the base, and on the fix (proved on a copy
    that skips the cross-inherit for any touched box)."""
    _open_new_filament(wiz)
    wiz.locator("#wiz-fil-empty_weight").fill("200")
    assert _value(wiz, "#wiz-spool-empty_weight") == "200"          # the copy into the spool's box
    wiz.locator("#wiz-fil-empty_weight").fill("")
    wiz.locator("#wiz-spool-empty_weight").fill("196")
    body = _save(wiz, CREATE)
    assert body["spool_data"]["spool_weight"] == 196, body["spool_data"]
    assert body["filament_data"]["spool_weight"] == 196, body["filament_data"]


def test_only_the_boxes_the_user_changes_count_as_touched(wiz):
    """Values set by code (the edit's prefill, the filament box's copy into the
    spool's) are no touch; a typed value is. Red on the base: there is no set.
    (The spool's own 196 g stays in its box since the Group 54 review's S1, where
    the copy used to put the filament's 205 over it: updated deliberately.)"""
    _open_edit(wiz)
    assert _touched(wiz) == []
    wiz.locator("#wiz-fil-settings_extruder_temp").fill("220")
    wiz.locator("#wiz-fil-empty_weight").fill("205")
    assert _value(wiz, "#wiz-spool-empty_weight") == "196"
    assert _touched(wiz) == ["fil:settings_extruder_temp", "fil:spool_weight"]
    assert wiz.evaluate("() => [wizardNativeTouched('fil', 'spool_weight'),"
                        " wizardNativeTouched('spool', 'spool_weight'), wizardNativeTouched('spool', 'price')]"
                        ) == [True, False, False]


def test_the_next_wizard_session_forgets_a_touch(wiz):
    """A box emptied in one session says nothing about the next spool edited: its
    filament has no bed temperature, the box is drawn empty, and nothing is sent.
    RED on the base at its first step (there is no touched set); its last step is
    a pin, red on a copy of the fix whose wizardReset keeps the set.

    The box keeps the focus from the first session here, so the Save click's blur
    fires a `change` on it in the second (Chromium fires it for an edit made
    before the reset). A first build that counted `change` too sent the new
    spool's empty bed temperature as a clear: only `input` counts as a touch.

    Review round 2 of Group 66 (Q4-01): since Group 66.2 an open over unsaved changes
    asks first, and its question takes the focus, so the box's blur `change` fired in
    the OLD session and this case proved nothing (a `change` listener passed it). The
    first session's edit is marked saved here, as a landed Save leaves it, so the open
    asks nothing and the box keeps the focus into the new session, as before 66.2."""
    _open_edit(wiz)
    wiz.locator("#wiz-fil-settings_bed_temp").fill("")
    assert _touched(wiz) == ["fil:settings_bed_temp"]
    wiz.evaluate("() => { wizardState.isDirty = false; }")
    _open_edit(wiz, bed=None)
    assert wiz.evaluate("() => document.activeElement && document.activeElement.id") == "wiz-fil-settings_bed_temp"
    assert _touched(wiz) == []
    body = _save(wiz, EDIT)
    assert "settings_bed_temp" not in body["filament_data"], body["filament_data"]


# --- a scanner's label in a number box (Group 54 review, R2-2) --------------------------
#
# With a box's value selected (the focus came by Tab), Chromium's number box rejects
# a scanned label's letters, but its first rejected key still deletes the selection
# and fires ONE `input` (insertText, the box now '' with no badInput). The scan goes
# nowhere (the scan accumulator leaves a box's keys to the box, and the wizard has no
# field scan capture), and the emptied box counted as the person's: 54.5's touched
# set took it as a clear, and Spoolman wiped the field at Save. A key the box can't
# take is no edit now: the box gets its value back, still selected, and nothing counts
# it. A label with none of [0-9eE+-.] in it does this (LOC:XL, CMD:UNDO, CMD:AUDIT).

LABELS = ["LOC:XL", "CMD:UNDO"]


def _tab_in(page, box):
    """The focus arrives by Tab, so the box's value is selected, as Chromium does."""
    page.focus(box)
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Tab")
    assert page.evaluate("(s) => document.activeElement === document.querySelector(s)", box)


def _scan_into(page, box, label):
    _tab_in(page, box)
    page.keyboard.type(label, delay=8)          # a scanner types its label, then Enter
    page.keyboard.press("Enter")


@pytest.mark.parametrize("label", LABELS)
def test_a_scanned_label_never_clears_the_bed_temperature(wiz, label):
    """RED on the base: the box empty and `settings_bed_temp: null` sent, which
    Spoolman takes as "no value"."""
    _open_edit(wiz)
    _scan_into(wiz, "#wiz-fil-settings_bed_temp", label)
    assert _value(wiz, "#wiz-fil-settings_bed_temp") == "60"
    assert _touched(wiz) == []
    body = _save(wiz, EDIT)
    # unchanged, so not sent (Group 66.10 fold (ii); it was sent as 60), and never a null
    assert _got(body["filament_data"], "settings_bed_temp") == "<missing>", _got(body["filament_data"], "settings_bed_temp")


@pytest.mark.parametrize("box,part,key", BOXES, ids=[b[0][1:] for b in BOXES])
def test_a_scanned_label_clears_none_of_the_five_boxes(wiz, box, part, key):
    """Every box the touched set reads. RED on the base for all five: null sent."""
    _open_edit(wiz)
    shown = _value(wiz, box)
    assert shown != ""
    _scan_into(wiz, box, "LOC:XL")
    assert _value(wiz, box) == shown
    assert _touched(wiz) == []
    body = _save(wiz, EDIT)
    assert _got(body[part], key) is not None, (key, _got(body[part], key))


def test_a_scanned_label_leaves_a_marked_price_marked_and_unsent(wiz):
    """A spool with no price of its own shows its filament's 25 "↩ from filament"
    (Group 54.8). RED on the base: the box emptied, the mark gone, and `price: null`
    sent."""
    _open_edit(wiz, price=None)
    _scan_into(wiz, "#wiz-spool-price", "LOC:XL")
    assert _value(wiz, "#wiz-spool-price") == "25"
    assert wiz.evaluate("() => [wizardSpoolPriceIsFilaments(), getComputedStyle("
                        "document.getElementById('wiz-spool-price-inherited-badge')).display !== 'none']") == [True, True]
    body = _save(wiz, EDIT)
    assert "price" not in body["spool_data"], _got(body["spool_data"], "price")


def test_a_scanned_label_leaves_an_inherited_empty_weight_marked_and_unsent(wiz):
    """The spool's empty weight it only inherits (its filament's 200, "↩ from
    filament"). RED on the base: the box emptied, its badge hidden, and
    `spool_weight: null` sent."""
    _open_edit(wiz, spool_wt=None)
    _scan_into(wiz, "#wiz-spool-empty_weight", "CMD:UNDO")
    assert _value(wiz, "#wiz-spool-empty_weight") == "200"
    assert wiz.evaluate("() => [wizardSpoolEmptyWeightIsInherited(), getComputedStyle("
                        "document.getElementById('wiz-spool-empty-inherited-badge')).display !== 'none']") == [True, True]
    body = _save(wiz, EDIT)
    assert "spool_weight" not in body["spool_data"], _got(body["spool_data"], "spool_weight")


def test_a_scanned_label_never_zeroes_the_used_weight(wiz):
    """Claude's call: every number box in the wizard, not just the five. An emptied
    Total Used box is sent as 0, a refill of a spool with 500 g used. RED on the
    base: `used_weight: 0`. Since the Group 64 review (S2 / S3) a Total Used box left
    as the record filled it isn't sent at all (it was sent as 500)."""
    _open_edit(wiz)
    assert _value(wiz, "#wiz-spool-used") == "500"
    _scan_into(wiz, "#wiz-spool-used", "LOC:XL")
    assert _value(wiz, "#wiz-spool-used") == "500"
    assert _got(_save(wiz, EDIT)["spool_data"], "used_weight") == "<missing>"


def test_a_persons_backspace_still_empties_the_box(wiz):
    """A person's own Delete or Backspace is an edit, and in Edit Spool a clear. A
    pin: green on the base, red on a fix that also undoes a deletion."""
    _open_edit(wiz)
    _tab_in(wiz, "#wiz-fil-settings_bed_temp")
    wiz.keyboard.press("Backspace")
    assert _value(wiz, "#wiz-fil-settings_bed_temp") == ""
    body = _save(wiz, EDIT)
    assert _got(body["filament_data"], "settings_bed_temp") is None, _got(body["filament_data"], "settings_bed_temp")


def test_a_persons_digits_over_the_selected_value_are_an_edit(wiz):
    """A key the box takes replaces the selection, as before. A pin: green on the
    base, red on a fix that undoes every insert into a selected box."""
    _open_edit(wiz)
    _tab_in(wiz, "#wiz-fil-settings_bed_temp")
    wiz.keyboard.type("65")
    assert _value(wiz, "#wiz-fil-settings_bed_temp") == "65"
    assert _touched(wiz) == ["fil:settings_bed_temp"]
    assert _save(wiz, EDIT)["filament_data"]["settings_bed_temp"] == 65


# --- the real dashboard ------------------------------------------------------------------

@pytest.mark.usefixtures("require_server")
def test_the_real_page_sends_null_for_an_emptied_bed_temperature(page, base_url):
    """The bug on the real dashboard and real Bootstrap: empty the filament's Bed
    Min, Save. Dev's spool data is a stub, and Save's POST is read and answered in
    the browser, so nothing reaches dev. RED on the base: the key is missing."""
    from test_text_size_guard import _read_only

    seen = []

    def grab(route):
        seen.append(route.request.post_data_json)
        route.fulfill(status=200, content_type="application/json", body='{"success": true, "spool_id": 57}')

    _read_only(page, extra_get={"/api/spool_details": _details()})
    page.route("**/api/edit_spool_wizard", grab)
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openEditWizard === 'function' && typeof state !== 'undefined'"
                           " && state.locationsLoaded", timeout=45_000)
    page.evaluate("() => { window.openEditWizard(57); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool'"
                           " && document.getElementById('wiz-fil-settings_bed_temp').value === '60'"
                           " && !document.getElementById('btn-wiz-submit').disabled", timeout=15_000)
    # Every optional section opens collapsed, edit mode too: open Print Temperatures
    # as a person would.
    page.locator('button.fcc-wiz-section-toggle[data-bs-target="#wiz-fil-temps-panel"]').click()
    page.wait_for_function("() => { const p = document.getElementById('wiz-fil-temps-panel');"
                           " return p.classList.contains('show') && !p.classList.contains('collapsing'); }")
    page.locator("#wiz-fil-settings_bed_temp").fill("")
    with page.expect_response("**/api/edit_spool_wizard"):
        page.locator("#btn-wiz-submit").click()
    assert len(seen) == 1, seen
    fil = seen[0]["filament_data"]
    assert "settings_bed_temp" in fil and fil["settings_bed_temp"] is None, fil
    # its neighbour, untouched: no change, so not sent (Group 66.10 fold (ii); it was sent as 215)
    assert "settings_extruder_temp" not in fil, fil


# --- the server half needs nothing -------------------------------------------------------

def test_the_route_passes_each_null_through_to_spoolman(monkeypatch):
    """The server half, pinned: the edit's nulls reach Spoolman's PATCH as nulls,
    on the real route and the real update_spool / update_filament over
    SpoolmanHTTPFake. Green on the base: only the page changed."""
    import app as app_module
    import spoolman_api
    import state

    monkeypatch.setattr(state, "add_log_entry", lambda *a, **k: None)
    for name in ("_FIELD_SCHEMA_CACHE", "_SPOOLMAN_VERSION_CACHE"):
        getattr(spoolman_api, name, {}).clear()
    fake = SpoolmanHTTPFake(version="0.27.1")
    fake.add("filament", 7, {}, name="Red", material="PLA", spool_weight=200.0, price=25.0,
             settings_extruder_temp=215, settings_bed_temp=60, weight=1000.0)
    fake.add("spool", 57, {}, location="SHELF-1", used_weight=500.0, initial_weight=1000.0,
             price=30.0, spool_weight=196.0, comment="", archived=False)
    client = app_module.app.test_client()
    with patch.object(spoolman_api.config_loader, "get_api_urls", return_value=("http://sm.test", "http://fb")), \
            patch.object(spoolman_api.requests, "get", side_effect=fake.get), \
            patch.object(spoolman_api.requests, "patch", side_effect=fake.patch):
        res = client.post(EDIT, json={
            "spool_id": 57, "filament_id": 7,
            "spool_data": {"used_weight": 500.0, "initial_weight": 1000.0, "location": "SHELF-1", "comment": "",
                           "price": None, "spool_weight": None, "archived": False, "extra": {}},
            "filament_data": {"name": "Red", "material": "PLA", "weight": 1000.0, "spool_weight": None,
                              "settings_extruder_temp": None, "settings_bed_temp": None, "extra": {}},
        }).get_json()
    for name in ("_FIELD_SCHEMA_CACHE", "_SPOOLMAN_VERSION_CACHE"):
        getattr(spoolman_api, name, {}).clear()
    assert res["success"] is True, res
    spool_patch = [b for e, i, b in fake.patches if (e, i) == ("spool", 57)]
    fil_patch = [b for e, i, b in fake.patches if (e, i) == ("filament", 7)]
    assert len(spool_patch) == 1 and len(fil_patch) == 1, fake.patches
    assert spool_patch[0]["price"] is None and spool_patch[0]["spool_weight"] is None, spool_patch
    assert "price" in spool_patch[0] and "spool_weight" in spool_patch[0], spool_patch
    for key in ("spool_weight", "settings_extruder_temp", "settings_bed_temp"):
        assert key in fil_patch[0] and fil_patch[0][key] is None, fil_patch
    rec = copy.deepcopy(fake.records)
    assert rec["spool"][57]["price"] is None and rec["spool"][57]["spool_weight"] is None, rec["spool"][57]
    assert json.dumps(rec["filament"][7]["settings_bed_temp"]) == "null", rec["filament"][7]


# --- Group 64 review (S2 / S3): Total Used is sent only when it changed -------------

def _open_edit_used(page, used):
    """Edit Spool on #57 with `used` g used (two decimals, as a print's charge leaves it)."""
    details = _details()
    details["used_weight"] = used
    details["remaining_weight"] = round(1000.0 - used, 2)
    page.evaluate("""(a) => {
        window.__answers['/api/spool_details'] = a.details;
        window.__answers['/api/external/vendors'] = { success: true, vendors: [a.vendor] };
    }""", {"details": details, "vendor": details["filament"]["vendor"]})
    page.evaluate("() => { window.openEditWizard(57); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool' && wizardState.selectedFilamentId === 7"
                           " && document.getElementById('wiz-fil-color_name').value === 'Red'"
                           " && !document.getElementById('btn-wiz-submit').disabled")


def test_a_comment_only_edit_sends_no_used_weight(wiz):
    """S2 / S3, RED on 82dbb38 (used_weight 100.4 sent). Total Used shows 100.37 as
    100.4; a Save that changed only the comment sent the box as drawn, which
    rewrote the used weight (and stamped a weighing), and a form opened before a
    print's charge wrote the old used weight back over the charge."""
    _open_edit_used(wiz, 100.37)
    assert _value(wiz, "#wiz-spool-used") == "100.4"
    wiz.locator("#wiz-spool-comment").fill("new note")
    body = _save(wiz, EDIT)
    assert "used_weight" not in body["spool_data"], body["spool_data"]
    assert body["spool_data"]["comment"] == "new note", body["spool_data"]


def test_a_total_used_the_person_changed_is_sent(wiz):
    """Passes on 82dbb38 by design: a typed Total Used goes out as before."""
    _open_edit_used(wiz, 100.37)
    wiz.locator("#wiz-spool-used").fill("130")
    body = _save(wiz, EDIT)
    assert body["spool_data"]["used_weight"] == 130, body["spool_data"]


def test_a_total_used_worked_out_by_the_recent_usage_box_is_sent(wiz):
    """The wizard's own weigh boxes change Total Used too (here "recent usage",
    added to the used weight): that is a change, and is sent."""
    _open_edit_used(wiz, 100.37)
    wiz.locator("#wiz-spool-recent-usage").press_sequentially("20")      # its keyup works it out
    assert _value(wiz, "#wiz-spool-used") != "100.4"
    body = _save(wiz, EDIT)
    assert body["spool_data"]["used_weight"] == pytest.approx(120.4, abs=0.05), body["spool_data"]


def test_a_second_save_sends_total_used_only_if_it_changed_again(wiz):
    """S3: after a Save, the box shows what that Save wrote, so the next Save in the
    same session (a comment fixed after the weight) sends no used weight."""
    _open_edit_used(wiz, 100.37)
    wiz.locator("#wiz-spool-used").fill("130")
    assert _save(wiz, EDIT)["spool_data"]["used_weight"] == 130
    wiz.wait_for_function("() => !document.getElementById('btn-wiz-submit').disabled")
    wiz.locator("#wiz-spool-comment").fill("fixed note")
    wiz.locator("#btn-wiz-submit").click()
    wiz.wait_for_function("(u) => window.__posts.filter((p) => p.url === u).length === 2", arg=EDIT)
    second = wiz.evaluate("(u) => window.__posts.filter((p) => p.url === u)[1].body", EDIT)
    assert "used_weight" not in second["spool_data"], second["spool_data"]
    assert second["spool_data"]["comment"] == "fixed note", second["spool_data"]


# --- Group 64 fix review (FP2 / FP3): an addition goes with the weight it was added to ---

def test_add_printed_wt_sends_the_used_weight_it_was_added_to(wiz):
    """FP2 / FP3, red on abb67aa (no base: the server wrote the sum over a charge that
    landed behind the open form, and stamped it as a weighing)."""
    _open_edit_used(wiz, 100.37)
    wiz.locator("#wiz-spool-recent-usage").press_sequentially("50")
    body = _save(wiz, EDIT)
    assert body["used_based_on"] == {"mode": "additive", "used": 100.37}, body.get("used_based_on")
    assert body["spool_data"]["used_weight"] == pytest.approx(150.4, abs=0.05)


def _weigh_from_scale(page, mode, add=50.0):
    """The wizard's Weigh from Scale, its overlay stood in for: what the wizard gives
    the window, and the window's answer in `mode` (Additive adds `add` grams)."""
    page.evaluate("""() => { window.WeightEntry = { openModal: (o) => { window.__weOpts = o; } };
                             window.wizardOpenWeightEntry(); }""")
    page.evaluate("""([mode, add]) => {
        const o = window.__weOpts;
        const used = mode === 'additive' ? o.spool.used_weight + add : 130.0;
        o.onSubmit({ mode, used_weight: used, remaining: 1000 - used, empty_spool_weight: null,
                     derived_initial: undefined, typed_tare: null });
    }""", [mode, add])


def test_weigh_from_scales_additive_mode_sends_the_records_own_used_weight(wiz):
    """FP2 / FP3, red on abb67aa. The box showed 100.37 as 100.4; while untouched, the
    record's own figure is the base, so the server's check matches it exactly."""
    _open_edit_used(wiz, 100.37)
    _weigh_from_scale(wiz, "additive")
    body = _save(wiz, EDIT)
    assert body["used_based_on"] == {"mode": "additive", "used": 100.37}, body.get("used_based_on")


def test_a_scale_reading_says_it_is_one(wiz):
    """Group 64 full review (PI2), red on c1ee3e0 (it said nothing, and the server
    stamped every used weight as a weighing, a label's digits scanned into the box
    included). A Gross reading is a weighing: it says so, and the server stamps it."""
    _open_edit_used(wiz, 100.37)
    _weigh_from_scale(wiz, "gross")
    body = _save(wiz, EDIT)
    # Group 66.10 review (A1): and that it was a scale reading (a Gross one).
    assert body.get("used_based_on") == {"mode": "reading", "scale": True} and body["spool_data"]["used_weight"] == 130, body


def test_the_scale_boxs_figure_is_no_reading_fcc_can_vouch_for(wiz):
    """Group 64 fix review 2 (CP1 / CX2), red on d0d51d7 ({mode: "reading"}): the Scale
    box works Total Used out from a gross figure (1066 g, 1000 g net, a 196 g spool: 130
    g used), but it is a number box with no scan capture, so a spool label scanned into
    it leaves its digits there and they are worked out the same way. Its figure is sent
    as the person's own, never stamped as FCC's weighing (Weigh from Scale's is)."""
    _open_edit_used(wiz, 100.37)
    wiz.locator("#wiz-spool-scale").press_sequentially("1066")
    assert _value(wiz, "#wiz-spool-used") == "130"
    body = _save(wiz, EDIT)
    assert "used_based_on" not in body and body["spool_data"]["used_weight"] == 130, body


def test_a_total_used_typed_by_hand_or_over_a_reading_says_nothing(wiz):
    """PI2: a figure typed in Total Used (or a label's digits a scan left there) is no
    reading FCC can place, so the server stamps no weighing for it (passes on c1ee3e0,
    which sent nothing either)."""
    _open_edit_used(wiz, 100.37)
    _weigh_from_scale(wiz, "gross")
    wiz.locator("#wiz-spool-used").fill("57")
    body = _save(wiz, EDIT)
    assert "used_based_on" not in body and body["spool_data"]["used_weight"] == 57, body


def test_a_total_used_typed_over_an_addition_sends_no_base(wiz):
    _open_edit_used(wiz, 100.37)
    wiz.locator("#wiz-spool-recent-usage").press_sequentially("50")
    wiz.locator("#wiz-spool-used").fill("140")
    body = _save(wiz, EDIT)
    assert "used_based_on" not in body and body["spool_data"]["used_weight"] == 140, body


def test_a_failed_save_keeps_total_useds_baseline(wiz):
    """S3: a Save the server refused leaves the box's baseline as the record filled
    it, so the next Save sends the changed Total Used again (moved to after any
    answer, it was dropped from the retry)."""
    _open_edit_used(wiz, 100.37)
    wiz.evaluate("() => { window.__answers['/api/edit_spool_wizard'] = { success: false, msg: 'refused (test)' }; }")
    wiz.locator("#wiz-spool-used").fill("130")
    assert _save(wiz, EDIT)["spool_data"]["used_weight"] == 130
    wiz.wait_for_function("() => !document.getElementById('btn-wiz-submit').disabled")
    wiz.evaluate("() => { window.__answers['/api/edit_spool_wizard'] = { success: true, spool_id: 57 }; }")
    wiz.locator("#btn-wiz-submit").click()
    wiz.wait_for_function("(u) => window.__posts.filter((p) => p.url === u).length === 2", arg=EDIT)
    second = wiz.evaluate("(u) => window.__posts.filter((p) => p.url === u)[1].body", EDIT)
    assert second["spool_data"]["used_weight"] == 130, second["spool_data"]



def test_a_save_after_spool_saved_but_filament_refused_sends_total_used_only_if_it_changes(wiz):
    """Group 64 fix review 2 (CP6), red on d0d51d7 (the second Save sent 130 again, over
    a print's charge that landed in between, and a reading's second stamp). The spool's
    own write landed and the filament's was refused; the next Save sends Total Used only
    if it changed since."""
    _open_edit_used(wiz, 100.37)
    wiz.evaluate("""() => { window.__answers['/api/edit_spool_wizard'] = {
        success: false, spool_saved: true, msg: 'Filament update failed (test)' }; }""")
    wiz.locator("#wiz-spool-used").fill("130")
    assert _save(wiz, EDIT)["spool_data"]["used_weight"] == 130
    wiz.wait_for_function("() => !document.getElementById('btn-wiz-submit').disabled")
    wiz.evaluate("() => { window.__answers['/api/edit_spool_wizard'] = { success: true, spool_id: 57 }; }")
    wiz.locator("#wiz-spool-comment").fill("filament fixed")
    wiz.locator("#btn-wiz-submit").click()
    wiz.wait_for_function("(u) => window.__posts.filter((p) => p.url === u).length === 2", arg=EDIT)
    second = wiz.evaluate("(u) => window.__posts.filter((p) => p.url === u)[1].body", EDIT)
    assert "used_weight" not in second["spool_data"] and "used_based_on" not in second, second



GATE_JS = r"""() => {
  const real = window.fetch;
  window.fetch = function (url, opts) {
    const path = String(url).split('?')[0];
    if (path === '/api/edit_spool_wizard' && window.__gateNext) {
      window.__gateNext = false;
      window.__posts.push({ url: path, body: opts.body ? JSON.parse(opts.body) : null });
      const answer = JSON.parse(JSON.stringify(window.__answers[path]));
      return new Promise((res) => { window.__release = () => res({ ok: true, status: 200,
          json: () => Promise.resolve(answer) }); });
    }
    return real.apply(this, arguments);
  };
}"""


@pytest.mark.parametrize("first_answer", [{"success": False, "spool_saved": True, "msg": "Filament update failed (test)"},
                                          {"success": True, "spool_id": 57}], ids=["spool_saved", "success"])
def test_a_total_used_corrected_while_the_save_is_out_is_sent_next_time(wiz, first_answer):
    """Group 64 fix review 3 (TP5), red on a5857f84 (the baseline was read from the box
    when the answer came, so a correction typed while the Save was out was never sent):
    the baseline is what the Save sent."""
    _open_edit_used(wiz, 100.37)
    wiz.evaluate(GATE_JS)
    wiz.evaluate("(a) => { window.__answers['/api/edit_spool_wizard'] = a; window.__gateNext = true; }", first_answer)
    wiz.locator("#wiz-spool-used").fill("130")
    wiz.locator("#btn-wiz-submit").click()
    wiz.wait_for_function("() => typeof window.__release === 'function'")
    wiz.locator("#wiz-spool-used").fill("140")
    wiz.evaluate("() => window.__release()")
    wiz.wait_for_function("() => !document.getElementById('btn-wiz-submit').disabled")
    wiz.evaluate("() => { window.__answers['/api/edit_spool_wizard'] = { success: true, spool_id: 57 }; }")
    wiz.locator("#wiz-spool-comment").fill("again")
    wiz.locator("#btn-wiz-submit").click()
    wiz.wait_for_function("(u) => window.__posts.filter((p) => p.url === u).length === 2", arg=EDIT)
    second = wiz.evaluate("(u) => window.__posts.filter((p) => p.url === u)[1].body", EDIT)
    assert second["spool_data"].get("used_weight") == 140, second["spool_data"]



# --- Group 64 fix review 4 (UP4 / UP5): what a Save sent, and in which session ---------

def _weigh_reading(page, mode, used):
    page.evaluate("""() => { window.WeightEntry = { openModal: (o) => { window.__weOpts = o; } };
                             window.wizardOpenWeightEntry(); }""")
    page.evaluate("""([mode, used]) => {
        const o = window.__weOpts;
        o.onSubmit({ mode, used_weight: used, remaining: 1000 - used, empty_spool_weight: null,
                     derived_initial: undefined, typed_tare: null });
    }""", [mode, used])


def _gated_save(page, during):
    """A Save held while `during` runs, then answered; then a second Save (a comment):
    both posts."""
    page.evaluate(GATE_JS)
    page.evaluate("() => { window.__answers['/api/edit_spool_wizard'] = { success: true, spool_id: 57 };"
                  " window.__gateNext = true; }")
    page.locator("#btn-wiz-submit").click()
    page.wait_for_function("() => typeof window.__release === 'function'")
    during()
    page.evaluate("() => window.__release()")
    page.wait_for_function("() => !document.getElementById('btn-wiz-submit').disabled")
    page.locator("#wiz-spool-comment").fill("again")
    page.locator("#btn-wiz-submit").click()
    page.wait_for_function("(u) => window.__posts.filter((p) => p.url === u).length === 2", arg=EDIT)
    return page.evaluate("(u) => window.__posts.filter((p) => p.url === u).map((p) => p.body)", EDIT)


def test_a_scale_reading_taken_while_the_save_is_out_keeps_its_own(wiz):
    """UP4, red on 5af23516 (the answer spent the newer reading, the box showing its figure,
    and the second Save went without {mode: "reading"}): only what the Save sent is spent."""
    _open_edit_used(wiz, 100.37)
    _weigh_reading(wiz, "gross", 130.0)
    posts = _gated_save(wiz, lambda: _weigh_reading(wiz, "gross", 135.0))
    assert posts[0].get("used_based_on") == {"mode": "reading", "scale": True}, posts[0]
    assert posts[1]["spool_data"].get("used_weight") == 135 and posts[1].get("used_based_on") == {"mode": "reading", "scale": True}, posts[1]


def test_an_addition_made_while_the_save_is_out_keeps_its_base(wiz):
    """UP4's other half, red on 5af23516 (the addition went without its base, so the
    server could neither refuse it over a charge nor leave it unstamped)."""
    _open_edit_used(wiz, 100.37)
    wiz.locator("#wiz-spool-used").fill("130")
    posts = _gated_save(wiz, lambda: wiz.locator("#wiz-spool-recent-usage").press_sequentially("35"))
    assert posts[1]["spool_data"].get("used_weight") == pytest.approx(135.4, abs=0.05), posts[1]
    assert posts[1].get("used_based_on") == {"mode": "additive", "used": 100.37}, posts[1]


def test_a_saves_late_answer_leaves_a_form_opened_since_for_another_spool_alone(wiz):
    """UP5, red on 5af23516 (#57's answer set #58's Total Used baseline to #57's figure, so
    #58's comment-only Save sent its untouched 200, rewriting 199.97 and anything charged
    since #58's form opened). The Save's answer, coming after Edit Spool was opened again
    for #58, changes nothing on #58's form; a toast says #57 was saved."""
    _open_edit_used(wiz, 100.37)
    wiz.evaluate(GATE_JS)
    wiz.evaluate("() => { window.__answers['/api/edit_spool_wizard'] = { success: true, spool_id: 57,"
                 " archived_now: true }; window.__gateNext = true; }")
    wiz.locator("#wiz-spool-used").fill("130")
    wiz.locator("#btn-wiz-submit").click()
    wiz.wait_for_function("() => typeof window.__release === 'function'")
    d58 = _details()
    d58.update(id=58, used_weight=199.97, remaining_weight=800.03)
    _closed_meanwhile(wiz)
    wiz.evaluate("(d) => { window.__answers['/api/spool_details'] = d; window.openEditWizard(58); }", d58)
    wiz.wait_for_function("() => wizardState.mode === 'edit_spool' && wizardState.editSpoolId == 58"
                          " && document.getElementById('wiz-fil-color_name').value === 'Red'"
                          " && wizardState.usedShown != null && !document.getElementById('btn-wiz-submit').disabled")
    wiz.evaluate("() => window.__release()")
    # The answer is handled: said in a toast (or, before the fix, on the form's status line).
    toast = ("Array.from(document.querySelectorAll('#toast-container .toast-msg'))"
             ".some((t) => t.innerText === 'Spool #57 saved.' && t.classList.contains('toast-success'))")
    wiz.wait_for_function(f"() => {toast} || document.getElementById('wiz-status-msg').innerText.includes('Success')")
    after = wiz.evaluate(f"() => ({{ shown: wizardState.usedShown, id: wizardState.editSpoolId, toast: {toast},"
                         f" archived: document.getElementById('wiz-spool-archived').checked }})")
    assert after == {"shown": "200", "archived": False, "id": 58, "toast": True}, after
    wiz.locator("#wiz-spool-comment").fill("58's note")
    wiz.locator("#btn-wiz-submit").click()
    wiz.wait_for_function("(u) => window.__posts.filter((p) => p.url === u).length === 2", arg=EDIT)
    second = wiz.evaluate("(u) => window.__posts.filter((p) => p.url === u)[1].body", EDIT)
    assert second["spool_id"] == 58 and "used_weight" not in second["spool_data"], second



# --- Group 64 fix review 5 (VP1-VP5): a Save's answer in another session, a failed load ---

REJECT_JS = r"""() => {
  const real = window.fetch;
  window.fetch = function (url, opts) {
    const path = String(url).split('?')[0];
    if (path === '/api/edit_spool_wizard' && window.__gateNext) {
      window.__gateNext = false;
      window.__posts.push({ url: path, body: opts.body ? JSON.parse(opts.body) : null });
      return new Promise((res, rej) => { window.__release = () => rej(new TypeError('Failed to fetch')); });
    }
    return real.apply(this, arguments);
  };
}"""


def _recording(page):
    page.evaluate("""() => {
        window.__reprint = [];
        window._maybePromptLabelReprint = (...a) => { window.__reprint.push(a); };
        window.renderBuffer = () => {};
    }""")


def _open_sid(page, sid, used):
    d = _details()
    d.update(id=sid, used_weight=used, remaining_weight=round(1000 - used, 2))
    page.evaluate("(d) => { window.__answers['/api/spool_details'] = d; window.openEditWizard(d.id); }", d)
    page.wait_for_function("(sid) => wizardState.mode === 'edit_spool' && wizardState.editSpoolId == sid"
                           " && document.getElementById('wiz-fil-color_name').value === 'Red'"
                           " && wizardState.usedShown != null"
                           " && !document.getElementById('btn-wiz-submit').disabled", arg=sid)


def _save_held(page, answer, fail=False):
    """Save on the open form, its answer (or its failure) held until window.__release()."""
    page.evaluate(REJECT_JS if fail else GATE_JS)
    page.evaluate("(a) => { window.__answers['/api/edit_spool_wizard'] = a; window.__gateNext = true; }", answer)
    page.locator("#btn-wiz-submit").click()
    page.wait_for_function("() => typeof window.__release === 'function'")


def _released_in_58s_form(page):
    """#57's answer, let go once Edit Spool shows #58 (the wizard closed meanwhile);
    waits for the toast naming #57."""
    _closed_meanwhile(page)
    _open_sid(page, 58, 199.97)
    page.evaluate("() => window.__release()")
    page.wait_for_function("() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))"
                           ".some((t) => t.innerText.includes('#57'))")


def _toast_list(page):
    return page.evaluate("() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))"
                         ".map((t) => [t.className.replace('toast-msg toast-', ''), t.innerText])")


def test_a_late_answer_still_flags_the_filaments_labels(wiz):
    """VP1, red on 0e6db3ea (UP5's guard skipped it: the filament's spools were never flagged
    for a new label, and the reprint nudge never showed). The Save renamed #57's filament;
    its answer comes after Edit Spool was opened for #58: the label check runs, from the
    filament as #57's form opened it."""
    _recording(wiz)
    _open_sid(wiz, 57, 100.37)
    wiz.locator("#wiz-fil-color_name").fill("Crimson")
    _save_held(wiz, {"success": True, "spool_id": 57})
    _released_in_58s_form(wiz)
    calls = wiz.evaluate("() => window.__reprint.map((a) => [a[0], Object.keys(a[2] || {})])")
    assert calls and calls[0][0] == 7 and "name" in calls[0][1], calls


def test_a_late_not_moved_answer_still_takes_a_swaps_spool_and_says_why(wiz):
    """VP2, red on 0e6db3ea (in another session the answer was one generic toast: the Swap's
    old spool never reached this page's scan buffer, which then drops it from the server's
    copy, and the refusal's own words were never said)."""
    _recording(wiz)
    _open_sid(wiz, 57, 100.37)
    msg = "Saved your other changes, but #57 was not moved to SHELF-1: Spoolman refused the write (test)."
    _save_held(wiz, {"success": False, "spool_saved": True, "location_moved": False,
                     "location_result": {"status": "error", "msg": "Spoolman refused the write (test)"},
                     "to_buffer": [{"id": 99, "display": "#99 Old Spool"}], "msg": msg})
    _released_in_58s_form(wiz)
    out = wiz.evaluate("() => ({ buffer: (state.heldSpools || []).map((s) => s.id), id: wizardState.editSpoolId })")
    assert 99 in out["buffer"] and out["id"] == 58, out
    assert ["error", "❌ " + msg] in _toast_list(wiz), _toast_list(wiz)


@pytest.mark.parametrize("answer,toast", [
    ({"success": False, "spool_saved": True, "archived_now": False,
      "msg": "Spool saved, but filament update rejected: Spoolman refused it (test)"},
     "Spool #57: Spool saved, but filament update rejected: Spoolman refused it (test)"),
    ({"success": False, "spool_saved": False, "location_moved": False, "may_have_saved": True,
      "msg": "Couldn't tell whether Spool #57 saved: Spoolman didn't answer in time. Check where FCC shows it, "
             "then save again."},
     "FCC couldn't tell whether all of Spool #57's changes saved: open it in Edit Spool again to check, and make "
     "them again if they aren't there.")], ids=["spool_saved", "may_have_saved"])
def test_a_late_answer_whose_spool_write_landed_is_never_said_not_saved(wiz, answer, toast):
    """VP3, red on 0e6db3ea ("Spool #57 wasn't saved: Spool saved, but ..."; a person told so
    may do it again, an addition charging twice): the server's own words, the spool named. Since
    the check of Group 66.10's review fixes, its round 3 (N3), an answer that may have landed says
    FCC couldn't tell and to check the spool: its own "save again" would send none of those
    changes from the form open now. Its round 4: to open it in Edit Spool again, since a form
    open now may have been read before the write landed."""
    _open_sid(wiz, 57, 100.37)
    wiz.locator("#wiz-spool-used").fill("130")
    _save_held(wiz, answer)
    _released_in_58s_form(wiz)
    toasts = _toast_list(wiz)
    assert ["error", toast] in toasts, toasts
    assert not [t for _ty, t in toasts if "wasn't saved" in t], toasts


def test_a_save_with_no_answer_after_a_reopen_is_said_in_a_toast(wiz):
    """VP4, red on 0e6db3ea ("Frontend Error: Failed to fetch" on #58's form, its Save
    enabled, and nothing said of #57, whose write may have landed)."""
    _open_sid(wiz, 57, 100.37)
    wiz.locator("#wiz-spool-used").fill("130")
    _save_held(wiz, {}, fail=True)
    _released_in_58s_form(wiz)
    out = wiz.evaluate("() => ({ status: document.getElementById('wiz-status-msg').innerText,"
                       " id: wizardState.editSpoolId })")
    assert "Frontend Error" not in out["status"] and out["id"] == 58, out
    assert ["error", "FCC didn't answer #57's Save, so it may or may not have landed: open it in Edit Spool "
                     "to check."] in _toast_list(wiz), _toast_list(wiz)


@pytest.mark.parametrize("how", ["no_answer", "no_filament"])
def test_an_edit_that_never_loaded_offers_no_save(wiz, how):
    """VP5 (fix review 5's skeptic, a follow-up older than this group), red on 0e6db3ea: after
    "Failed to connect for edit." Save was enabled on wizardReset's create form under a SAVE
    CHANGES label (and after "Failed to fetch spool data." any typing enabled it), and a press
    created an "Unknown" filament and spool. Save stays off, also after typing, and a press
    by any means posts nothing."""
    if how == "no_answer":
        wiz.evaluate("""() => { const real = window.fetch; window.fetch = function (url, opts) {
            if (String(url).split('?')[0] === '/api/spool_details') return Promise.reject(new TypeError('Failed to fetch'));
            return real.apply(this, arguments); }; }""")
    else:
        wiz.evaluate("() => { window.__answers['/api/spool_details'] = { success: false }; }")
    wiz.evaluate("() => { window.openEditWizard(58); }")
    wiz.wait_for_function("() => /Failed to (connect for edit|fetch spool data)/"
                          ".test(document.getElementById('wiz-status-msg').innerText)")
    wiz.locator("#wiz-spool-comment").fill("typed")
    for kind in ("manual", "external"):      # New Manual Form sets Save itself; Import Database runs the check
        wiz.evaluate("(k) => wizardSelectType(k)", kind)
        assert wiz.evaluate("() => document.getElementById('btn-wiz-submit').disabled") is True, kind
    wiz.evaluate("() => window.wizardSubmit()")
    wiz.wait_for_timeout(200)
    posted = wiz.evaluate("() => window.__posts.filter((p) => /inventory_wizard|edit_spool_wizard/.test(p.url))"
                          ".map((p) => p.url)")
    assert posted == [], posted
