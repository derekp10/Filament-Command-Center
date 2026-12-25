"""Group 66.10 review, cluster 3: the tag rows and the material note (C1, C2, C4), the
filament's colours and label check under fold (ii) (D1, D2, D3), and the density FCC fills
in (D4, D5).

C1: the link row's ✕ took the tags field's touched mark back whenever Apply had added it,
even after the person changed the chips, so a tag list they emptied was never cleared
(Save sent no filament_attributes, and the filament kept the tag they took away).

C2: Make it a tag hands the keyboard to the note's next button, and a double Enter or
Space pressed that one too: the next word became a new tag nobody chose, which joins
Spoolman's list at Create. The offer list's KB1 guard now covers the note's buttons.

C4: the material words were split on ASCII letters, so a word with a letter outside them
was cut ("PLA Café" offered "Caf", and Make it a tag left Material "PLA é"), and a run
that opened a bracket lost its closing one ("Tungsten 75% (high-flow").

D1: fold (ii) compared each filament field with the baseline alone, so a changed colour of
a gradient filament went without its direction, and a changed direction without its
colours. Spoolman checks the two together and refused the whole filament write (422).

D2: the edit open draws #FFFFFF in the hex box for a filament with no colour, and the
baseline took that stand-in as the filament's colour, so a white the person typed, or the
Prusament list's white fill, equalled it and was never sent.

D3: the label check and the record of what was saved read the form, not the write: an
emptied Material, Color Name or hex (none of them a clear, so never sent) and an untouched
Save of a colourless filament claimed "You changed …" and flagged every spool's label.

D4: a Prusament line's density read from the product name (Tungsten 75%: 4.00) turned into
the material's 1.27 at any key typed in Material. It now keeps the template's figure while
the material keeps the template's type, and follows a material of another type.

D5: a density typed equal to FCC's figure still followed the next material change.

Hermetic, on the Group 58.5 wizard harness (and Group 54.5's for the scan guard), under
--offline. Base proof: on 923015db 19 of the 29 cases fail; the 10 marked "Guard" hold what
stays and pass there too.
"""
from __future__ import annotations

import copy

import pytest

from test_material_note_66_10 import _button, _fill, _material
from test_material_note_66_10 import _note as _matnote
from test_prusament_offer_66_10 import TEMPLATE, _apply, _clear_row, _open, _scan
from test_prusament_offer_tags_66_10 import CHIPS, _chips, _only, _open_tags
from test_review5_wizard_66_9 import SENTINEL
from test_vendor_merge_page_66_9 import _save_n
from test_wizard_filament_fields_66_10 import _density, _open_edit_with
from test_wizard_filament_fields_66_10 import _note as _density_note
from test_wizard_label_status_58_5 import _open_new_filament, _save, wizard  # noqa: F401  (the fixture)
from test_wizard_native_clear_54_5 import _details, _scan_into, wiz  # noqa: F401  (the fixture)

EDIT = "/api/edit_spool_wizard"
COLOUR = ("color_hex", "multi_color_hexes", "multi_color_direction")


def _top(sent):
    keys = ("name", "material", "color_hex", "multi_color_hexes", "multi_color_direction", "density")
    return {k: sent[k] for k in keys if k in sent}


def _touched_extras(page):
    return page.evaluate("() => Array.from(wizardState.touchedExtras || []).sort()")


# --- C1: the row's ✕ keeps the tags' mark when the person changed the chips ---------------------

def test_a_tag_the_person_took_away_is_still_cleared_after_the_rows_x(wizard):  # noqa: F811
    """The filament holds Blend. Apply puts in "+ Carbon Fiber"; the person takes Blend away;
    the row's ✕ takes Carbon Fiber back. The form shows no tag, so Save clears them."""
    _open_tags(wizard)                              # held: Blend
    _scan(wizard)
    _only(wizard, "tag:Carbon Fiber")
    _apply(wizard)
    assert [c["value"] for c in _chips(wizard)] == ["Blend", "Carbon Fiber"]
    wizard.locator(CHIPS + "[data-value='Blend']").click()      # the person's own edit
    wizard.wait_for_timeout(50)
    _clear_row(wizard)
    assert _chips(wizard) == []
    assert "fil:filament_attributes" in _touched_extras(wizard)
    extra = _save_n(wizard, 1)["filament_data"].get("extra") or {}
    assert extra.get("filament_attributes") == SENTINEL, extra
    assert wizard.evaluate("window.__errors") == []


def test_an_untouched_x_still_takes_its_mark_back(wizard):  # noqa: F811
    """Guard: with the chips as Apply left them, ✕ leaves the tags as they were, unmarked."""
    _open_tags(wizard)
    _scan(wizard)
    _only(wizard, "tag:Carbon Fiber")
    _apply(wizard)
    _clear_row(wizard)
    assert [c["value"] for c in _chips(wizard)] == ["Blend"]
    assert "fil:filament_attributes" not in _touched_extras(wizard)


# --- C2: a double press on Make it a tag makes one tag ----------------------------------------

def _note_state(page):
    return {"material": _material(page),
            "chips": sorted((c["value"], c["isNew"]) for c in _chips(page))}


@pytest.mark.parametrize("key", ["Enter", " "], ids=["double Enter", "double Space"])
def test_a_double_key_press_on_make_it_a_tag_makes_one_tag(wizard, key):  # noqa: F811
    _fill(wizard, "PLA Recycled Matte Sparkle")
    assert _material(wizard) == "PLA Recycled Sparkle"
    assert _button(wizard, "Make it a tag").count() == 2
    _button(wizard, "Make it a tag").first.focus()
    wizard.keyboard.press(key)
    wizard.keyboard.press(key)
    wizard.wait_for_timeout(100)
    s = _note_state(wizard)
    assert s == {"material": "PLA Sparkle", "chips": [("Matte", False), ("Recycled", True)]}, s
    assert wizard.evaluate("window.__errors") == []


def test_a_second_press_after_a_pause_still_acts(wizard):  # noqa: F811
    """Guard: a press meant for the next word, after the 700 ms, makes it a tag."""
    _fill(wizard, "PLA Recycled Matte Sparkle")
    _button(wizard, "Make it a tag").first.focus()
    wizard.keyboard.press("Enter")
    wizard.wait_for_timeout(900)
    wizard.keyboard.press("Enter")
    wizard.wait_for_timeout(100)
    assert _material(wizard) == "PLA", _note_state(wizard)


# --- C4: a material's words are read whole ------------------------------------------------------

@pytest.mark.parametrize("material,words", [
    ("PLA Café", ["Café"]),
    ("PLA Über Glanz", ["Über Glanz"]),
    ("PLA Ñandú", ["Ñandú"]),
    ("PETG Tungsten 75% (high-flow)", ["Tungsten 75% (high-flow)"]),
], ids=["Café", "Über Glanz", "Ñandú", "a bracket closed"])
def test_a_material_word_is_never_cut(wizard, material, words):  # noqa: F811
    got = wizard.evaluate("([m, k]) => window.fccMaterialTagWords(m, k)", [material, []])
    assert got["unknown"] == words, got


def test_ascii_words_read_as_before(wizard):  # noqa: F811
    """Guard: a plain line's words, and a tag between two words keeping them apart."""
    got = wizard.evaluate("([m, k]) => window.fccMaterialTagWords(m, k)",
                          ["PETG Tungsten 75%", []])
    assert got == {"tags": [], "unknown": ["Tungsten 75%"]}, got
    got = wizard.evaluate("([m, k]) => window.fccMaterialTagWords(m, k)",
                          ["PLA Recycled Matte Sparkle", ["Matte"]])
    assert got == {"tags": ["Matte"], "unknown": ["Recycled", "Sparkle"]}, got


def test_make_it_a_tag_takes_a_whole_word_out_of_material(wizard):  # noqa: F811
    _fill(wizard, "PLA Café")
    assert '"Café" isn\'t one of your tags.' in _matnote(wizard), _matnote(wizard)
    _button(wizard, "Make it a tag").first.click()
    wizard.wait_for_timeout(50)
    assert _note_state(wizard) == {"material": "PLA", "chips": [("Café", True)]}, _note_state(wizard)


# --- D1: a gradient's colours and direction go together ------------------------------------------

GRADIENT = dict(color_hex=None, multi_color_hexes="FF0000,00FF00", multi_color_direction="coaxial")


def test_one_colour_of_a_gradient_changed_goes_with_its_direction(wizard):  # noqa: F811
    _open_edit_with(wizard, **GRADIENT)
    assert wizard.locator("#wiz-fil-color_hex_1").input_value().upper() == "#00FF00"
    wizard.locator("#wiz-fil-color_hex_1").fill("#0000FF")
    sent = _save_n(wizard, 1).get("filament_data") or {}
    assert (sent.get("multi_color_hexes"), sent.get("multi_color_direction")) == ("FF0000,0000FF", "coaxial"), _top(sent)
    assert "color_hex" not in sent, _top(sent)


def test_a_gradients_direction_changed_goes_with_its_colours(wizard):  # noqa: F811
    _open_edit_with(wizard, **GRADIENT)
    wizard.locator("#wiz-fil-color-direction").select_option("longitudinal")
    sent = _save_n(wizard, 1).get("filament_data") or {}
    assert (sent.get("multi_color_hexes"), sent.get("multi_color_direction")) == ("FF0000,00FF00", "longitudinal"), _top(sent)


def test_a_single_colour_changed_goes_alone(wizard):  # noqa: F811
    """Guard: one colour, changed, is sent alone, as fold (ii) sends a changed field."""
    _open_edit_with(wizard)
    wizard.locator("#wiz-fil-color_hex_0").fill("#00FF00")
    sent = _save_n(wizard, 1).get("filament_data") or {}
    assert {k: sent[k] for k in COLOUR if k in sent} == {"color_hex": "00FF00"}, _top(sent)


def test_an_untouched_gradient_sends_no_colour(wizard):  # noqa: F811
    """Guard."""
    _open_edit_with(wizard, **GRADIENT)
    wizard.locator("#wiz-fil-density").fill("1.3")
    sent = _save_n(wizard, 1).get("filament_data") or {}
    assert not set(COLOUR) & set(sent), _top(sent)


# --- D2: a white chosen for a filament with no colour is sent ------------------------------------

def test_a_white_typed_for_a_filament_with_no_colour_is_sent(wizard):  # noqa: F811
    _open_edit_with(wizard, color_hex=None)
    assert wizard.locator("#wiz-fil-color_hex_0").input_value().upper() == "#FFFFFF"
    wizard.locator("#wiz-fil-color_hex_0").fill("#FFFFFF")
    sent = _save_n(wizard, 1).get("filament_data") or {}
    assert sent.get("color_hex") == "FFFFFF", _top(sent)
    assert wizard.evaluate("() => wizardState.editFilamentOriginal.color_hex") == "ffffff"


def test_the_lists_white_for_a_filament_with_no_colour_is_sent(wizard):  # noqa: F811
    _open(wizard, color_hex=None, template=dict(copy.deepcopy(TEMPLATE), color_hex="ffffff"))
    _scan(wizard)
    _only(wizard, "color_hex")
    _apply(wizard)
    sent = _save_n(wizard, 1).get("filament_data") or {}
    assert sent.get("color_hex") == "FFFFFF", _top(sent)


def test_the_rows_x_puts_back_no_colour(wizard):  # noqa: F811
    """Guard: the list's white taken back by the row's ✕ is the stand-in again, unsent."""
    _open(wizard, color_hex=None, template=dict(copy.deepcopy(TEMPLATE), color_hex="ffffff"))
    _scan(wizard)
    _only(wizard, "color_hex")
    _apply(wizard)
    _clear_row(wizard)
    sent = _save_n(wizard, 1).get("filament_data") or {}
    assert "color_hex" not in sent, _top(sent)


SCAN_STUB = r"""() => {
    window.__scans = [];
    window.processScan = (t, s) => { window.__scans.push([t, s]); };
}"""


def test_a_label_scanned_into_the_hex_box_leaves_it_with_no_colour(wiz):  # noqa: F811
    """Guard: a label's keys in the hex box are the scan's, so the box is still the
    stand-in (the scan journal puts back what those keys changed)."""
    details = _details()
    details["filament"].pop("color_hex")
    wiz.evaluate(SCAN_STUB)
    wiz.evaluate("""(a) => {
        window.__answers['/api/spool_details'] = a.details;
        window.__answers['/api/external/vendors'] = { success: true, vendors: [a.vendor] };
    }""", {"details": details, "vendor": details["filament"]["vendor"]})
    wiz.evaluate("() => { window.openEditWizard(57); }")
    wiz.wait_for_function("() => wizardState.mode === 'edit_spool' && wizardState.selectedFilamentId === 7"
                          " && document.getElementById('wiz-fil-color_name').value === 'Red'"
                          " && !document.getElementById('btn-wiz-submit').disabled")
    _scan_into(wiz, "#wiz-fil-color_hex_0", "ID:57")
    assert wiz.evaluate("() => window.__scans.map((s) => s[0])") == ["ID:57"]
    assert wiz.locator("#wiz-fil-color_hex_0").input_value().upper() == "#FFFFFF"
    wiz.locator("#wiz-spool-comment").fill("note")
    sent = (_save(wiz, EDIT).get("filament_data") or {})
    assert "color_hex" not in sent, _top(sent)
    assert wiz.evaluate("() => window.__errors") == []
    assert wiz.evaluate("() => window.wizardScanUntracked") == []


# --- D3: the label check reads what the Save writes ----------------------------------------------

LABEL_STUB = r"""() => {
    window.__labelCalls = [];
    window._maybePromptLabelReprint = (fid, name, cn, ce) => {
        window.__labelCalls.push({ fid, name, native: Object.keys(cn || {}).sort(), extras: Object.keys(ce || {}).sort() });
    };
}"""


def _label_calls(page):
    return page.evaluate("() => window.__labelCalls")


@pytest.mark.parametrize("box,key", [
    ("#wiz-fil-material", "material"),
    ("#wiz-fil-color_name", "name"),
    ("#wiz-fil-color_hex_0", "color_hex"),
], ids=["Material", "Color Name", "the hex"])
def test_an_emptied_box_the_save_leaves_out_is_no_label_change(wizard, box, key):  # noqa: F811
    _open_edit_with(wizard)
    wizard.evaluate(LABEL_STUB)
    held = wizard.evaluate("(k) => wizardState.editFilamentOriginal[k]", key)
    wizard.locator(box).fill("")
    sent = _save_n(wizard, 1).get("filament_data") or {}
    assert key not in sent, _top(sent)
    assert not any(key in c["native"] for c in _label_calls(wizard)), _label_calls(wizard)
    # Spoolman keeps it, and so does the window's record of the filament.
    assert wizard.evaluate("(k) => wizardState.editFilamentOriginal[k]", key) == held


def test_an_untouched_save_of_a_filament_with_no_colour_asks_nothing(wizard):  # noqa: F811
    _open_edit_with(wizard, color_hex=None)
    wizard.evaluate(LABEL_STUB)
    wizard.locator("#wiz-spool-comment").fill("note")
    sent = _save_n(wizard, 1).get("filament_data") or {}
    assert "color_hex" not in sent, _top(sent)
    assert not any(c["native"] for c in _label_calls(wizard)), _label_calls(wizard)
    assert wizard.evaluate("() => wizardState.editFilamentOriginal.color_hex") == ""


def test_a_material_changed_is_still_a_label_change(wizard):  # noqa: F811
    """Guard."""
    _open_edit_with(wizard)
    wizard.evaluate(LABEL_STUB)
    wizard.locator("#wiz-fil-material").fill("PETG")
    sent = _save_n(wizard, 1).get("filament_data") or {}
    assert sent.get("material") == "PETG", _top(sent)
    assert any("material" in c["native"] for c in _label_calls(wizard)), _label_calls(wizard)
    assert wizard.evaluate("() => wizardState.editFilamentOriginal.material") == "PETG"


# --- D4 / D5: the density FCC fills in -----------------------------------------------------------

def _tungsten(page, material="PETG"):
    page.evaluate("""(m) => window.applyFilamentFieldsFromTemplate({
        name: 'Prusament PETG Tungsten 75% Grey 1kg', material: m, color_name: 'Grey', color_hex: '808080',
        vendor: {name: 'Prusament'}, weight: 1000, weight_is_default: false, spool_weight: 193, diameter: 1.75,
        density: 4.0, density_source: 'fcc_table', extra: {}})""", material)


def test_a_key_typed_in_material_keeps_the_lines_figure(wizard):  # noqa: F811
    _open_new_filament(wizard)
    _tungsten(wizard)
    assert _density(wizard) == "4.00"
    mat = wizard.locator("#wiz-fil-material")
    mat.click()
    mat.press("End")
    mat.press(" ")
    mat.press("Backspace")
    assert (mat.input_value(), _density(wizard)) == ("PETG", "4.00")


def test_the_line_taken_out_of_material_by_hand_keeps_its_figure(wizard):  # noqa: F811
    _open_new_filament(wizard)
    _tungsten(wizard, "PETG Tungsten 75%")
    assert _density(wizard) == "4.00"
    wizard.locator("#wiz-fil-material").fill("PETG")
    assert _density(wizard) == "4.00"


def test_a_material_of_another_type_follows_its_own_figure(wizard):  # noqa: F811
    """Guard: PETG → PLA is another material, whatever the product name says."""
    _open_new_filament(wizard)
    _tungsten(wizard)
    wizard.locator("#wiz-fil-material").fill("PLA")
    want = wizard.evaluate("() => window.fccDensityFor('PLA', { prusament: _wizVendorIsPrusament() }).density.toFixed(2)")
    assert _density(wizard) == want, (_density(wizard), want, _density_note(wizard))


def test_a_density_typed_equal_to_fccs_stays_the_persons(wizard):  # noqa: F811
    _open_new_filament(wizard)                  # Material PLA: 1.24
    assert _density(wizard) == "1.24"
    wizard.locator("#wiz-fil-density").fill("1.24")
    wizard.locator("#wiz-fil-material").fill("PETG")
    assert _density(wizard) == "1.24"


def test_fccs_own_figure_still_follows_the_material(wizard):  # noqa: F811
    """Guard."""
    _open_new_filament(wizard)
    assert _density(wizard) == "1.24"
    wizard.locator("#wiz-fil-material").fill("PETG")
    assert _density(wizard) == "1.27"
