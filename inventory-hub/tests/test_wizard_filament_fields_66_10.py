"""Group 66.10 (Derek, 2026-12-05): the wizard's filament boxes, three of the build's items.

- Density (call 3 (b)): the Density box follows the material from the one table
  (density_table.py, the page's copy pinned by test_density_table_66_10.py) only while it is
  empty or shows the figure FCC last put there; a figure typed, or Edit Spool's filament's
  own, stays. It used to put its own list's figure there at every key typed in Material,
  over a typed one, and read "PVA" as nylon (1.14). When FCC has no figure for a word of
  the material that isn't one of the person's tags, a note under the box says the figure
  is a guess.
- Fold (i), no silent 1000 g: New Manual Form's Net Weight starts at a visible 1000, and
  Create waits for a material and a net weight (Save put 'PLA' and 1000 in for a blank).
- Fold (ii): Edit Spool's Save sends a filament field only when it changed since the open
  or the last Save that landed. Sent as drawn, the boxes' stand-ins reached the filament
  (the hex box's #FFFFFF over a filament with no colour, R-N1; 1000 g over one with no net
  weight).

Hermetic, on the Group 58.5 wizard harness (the real modals_wizard.html and modules in
`isolated_page`), so it runs under --offline. Base proof: 16 of the 17 cases fail on
01e0709a; test_a_lost_filament_answer_sends_the_change_again passes there (it checks only
that a lost answer isn't read as landed, which the base never did: it sent every field as
drawn). Fold (ii)'s lost-answer rule itself is held by
test_after_a_lost_filament_answer_a_change_back_still_goes and
test_after_a_save_with_no_answer_what_it_sent_goes_again (the check of the review's fixes,
[11]: test_after_a_save_that_landed_a_change_back_goes holds nothing of it).
"""
from __future__ import annotations

import copy

import pytest

from test_vendor_merge_page_66_9 import LOST_ANSWER, SAVE_STUB, _save_n
from test_wizard_label_status_58_5 import (CREATE, FIELDS, _open_new_filament, _spool_details,  # noqa: F401
                                           wizard)

TOP = ("name", "material", "weight", "spool_weight", "diameter", "density", "color_hex",
       "settings_extruder_temp", "settings_bed_temp", "multi_color_hexes", "multi_color_direction")


def _fields_with_tags(*tags):
    fields = copy.deepcopy(FIELDS)
    fields["fields"]["filament"].append(
        {"entity_type": "filament", "field_type": "choice", "key": "filament_attributes",
         "name": "Filament Attributes", "order": 3, "multi_choice": True, "choices": list(tags)})
    return fields


def _density(page):
    return page.locator("#wiz-fil-density").input_value()


def _note(page):
    return page.evaluate("""() => { const n = document.getElementById('wiz-fil-density-note');
        return n && n.style.display !== 'none' ? n.textContent : ''; }""")


def _open_edit_with(page, **fil):
    details = _spool_details({})
    details["filament"].update(fil)
    page.evaluate("(d) => { window.__answers['/api/spool_details'] = d; }", details)
    page.evaluate("() => { window.openEditWizard(57); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool' && wizardState.selectedFilamentId === 7"
                           " && !!document.getElementById('wiz_fil_ef_needs_label_print')"
                           " && !document.getElementById('btn-wiz-submit').disabled")


def _posts(page, url):
    return page.evaluate("(u) => window.__posts.filter((p) => p.url === u).map((p) => p.body)", url)


# --- Density -------------------------------------------------------------------------------

def test_the_density_follows_the_material(wizard):
    _open_new_filament(wizard)                  # Material "PLA"
    assert _density(wizard) == "1.24"
    for material, want in (("PETG", "1.27"), ("PVA", "1.22"), ("PCTG", "1.24"), ("PP", "0.89")):
        wizard.locator("#wiz-fil-material").fill(material)
        assert _density(wizard) == want, material
    assert _note(wizard) == ""


def test_a_typed_density_stays(wizard):
    _open_new_filament(wizard)
    wizard.locator("#wiz-fil-density").fill("1.3")
    wizard.locator("#wiz-fil-material").fill("PETG")
    assert _density(wizard) == "1.3"
    wizard.locator("#wiz-fil-density").fill("")          # emptied: FCC fills it again
    wizard.locator("#wiz-fil-material").fill("ASA")
    assert _density(wizard) == "1.07"


def test_a_guess_says_so_and_a_tag_is_no_guess(wizard):
    wizard.evaluate("(f) => { window.__answers['/api/external/fields'] = f; }",
                    _fields_with_tags("Matte", "Wood Filled", "Blend"))
    _open_new_filament(wizard)
    wizard.locator("#wiz-fil-material").fill("PETG Recycled")
    assert _density(wizard) == "1.27"
    assert _note(wizard) == 'PETG\'s usual figure, a guess: FCC has none for "Recycled".'
    wizard.locator("#wiz-fil-material").fill("Greentec")
    assert _density(wizard) == "1.24"
    assert _note(wizard) == 'A guess: FCC has no figure for "Greentec".'
    for material in ("PLA Matte", "PLA Wood Filled", "PLA Blend", "PETG Tungsten 75%"):
        wizard.locator("#wiz-fil-material").fill(material)
        assert _note(wizard) == "", material
    assert _density(wizard) == "4.00"


def test_prusaments_own_figure_follows_a_manufacturer_picked_after(wizard):
    _open_new_filament(wizard)
    wizard.locator("#wiz-fil-material").fill("PC CF")
    assert _density(wizard) == "1.36"
    wizard.evaluate("() => window.wizardComboboxSet('wiz-fil-vendor-search', 'wiz-fil-vendor-sel', '9', 'Prusament')")
    assert _density(wizard) == "1.22"


def test_edit_spools_own_density_stays(wizard):
    _open_edit_with(wizard, density=1.25)
    assert _density(wizard) == "1.25"
    wizard.locator("#wiz-fil-material").fill("PETG")
    assert _density(wizard) == "1.25"


def test_a_prusament_template_keeps_its_line_figure(wizard):
    _open_new_filament(wizard)
    wizard.evaluate("""() => window.applyFilamentFieldsFromTemplate({
        name: 'Prusament PETG Tungsten 75% Grey 1kg', material: 'PETG', color_name: 'Grey', color_hex: '808080',
        vendor: {name: 'Prusament'}, weight: 1000, weight_is_default: false, spool_weight: 193, diameter: 1.75,
        density: 4.0, density_source: 'fcc_table', extra: {}})""")
    assert _density(wizard) == "4.00"
    assert _note(wizard) == ""
    wizard.evaluate("() => window.wizardComboboxSet('wiz-fil-vendor-search', 'wiz-fil-vendor-sel', '', 'Generic')")
    assert _density(wizard) == "4.00"


# --- Fold (i): no silent 1000 g ------------------------------------------------------------

def test_new_manual_form_shows_its_net_weight(wizard):
    _open_new_filament(wizard)
    assert wizard.locator("#wiz-fil-weight").input_value() == "1000"
    wizard.evaluate("() => wizardSelectType('existing')")
    assert wizard.locator("#wiz-fil-weight").input_value() == ""      # Existing Filament: FCC's figure goes
    wizard.evaluate("() => wizardSelectType('manual')")
    assert wizard.locator("#wiz-fil-weight").input_value() == "1000"


def test_create_waits_for_a_net_weight(wizard):
    _open_new_filament(wizard)
    wizard.locator("#wiz-fil-weight").fill("")
    wizard.locator("#btn-wiz-submit").click()
    wizard.wait_for_function("() => /net weight/.test(document.getElementById('wiz-status-msg').textContent)")
    assert _posts(wizard, CREATE) == []
    wizard.wait_for_function("() => !document.getElementById('btn-wiz-submit').disabled")
    assert wizard.evaluate("() => document.activeElement && document.activeElement.id") == "wiz-fil-weight"
    wizard.locator("#wiz-fil-weight").fill("1010")
    wizard.locator("#btn-wiz-submit").click()
    wizard.wait_for_function("(u) => window.__posts.some((p) => p.url === u)", arg=CREATE)
    assert _posts(wizard, CREATE)[0]["filament_data"]["weight"] == 1010
    assert wizard.evaluate("window.__errors") == []


def test_create_waits_for_a_material(wizard):
    _open_new_filament(wizard)
    wizard.locator("#wiz-fil-material").fill("")
    wizard.locator("#btn-wiz-submit").click()
    wizard.wait_for_function("() => /material/.test(document.getElementById('wiz-status-msg').textContent)")
    assert _posts(wizard, CREATE) == []
    wizard.locator("#wiz-fil-material").fill("PETG")
    wizard.locator("#btn-wiz-submit").click()
    wizard.wait_for_function("(u) => window.__posts.some((p) => p.url === u)", arg=CREATE)
    assert _posts(wizard, CREATE)[0]["filament_data"]["material"] == "PETG"


def test_a_template_with_no_net_weight_waits_for_one(wizard):
    _open_new_filament(wizard)
    wizard.evaluate("""() => window.applyFilamentFieldsFromTemplate({
        name: 'Prusament PLA Galaxy Black', material: 'PLA', color_name: 'Galaxy Black', color_hex: '4b4545',
        vendor: {name: 'Prusament'}, weight: 1000, weight_is_default: true, spool_weight: 193, diameter: 1.75,
        density: 1.24, density_source: 'fcc_table', extra: {}})""")
    assert wizard.locator("#wiz-fil-weight").input_value() == ""
    wizard.locator("#btn-wiz-submit").click()
    wizard.wait_for_function("() => /net weight/.test(document.getElementById('wiz-status-msg').textContent)")
    assert _posts(wizard, CREATE) == []


# --- Fold (ii): Edit Spool sends only what changed -----------------------------------------

def test_an_untouched_edit_sends_no_filament_field(wizard):
    _open_edit_with(wizard)
    body = _save_n(wizard, 1)
    sent = body.get("filament_data") or {}
    assert not [k for k in TOP if k in sent], sent


def test_a_filament_with_no_colour_or_net_weight_gets_no_stand_in(wizard):
    """R-N1: the hex box's #FFFFFF was written over a filament with no colour."""
    _open_edit_with(wizard, color_hex=None, weight=None)
    assert wizard.locator("#wiz-fil-weight").input_value() == ""
    sent = _save_n(wizard, 1).get("filament_data") or {}
    assert "color_hex" not in sent and "weight" not in sent, sent


def test_a_changed_field_goes_alone(wizard):
    _open_edit_with(wizard)
    wizard.locator("#wiz-fil-material").fill("PETG")
    sent = _save_n(wizard, 1)["filament_data"]
    assert [k for k in TOP if k in sent] == ["material"], sent
    assert sent["material"] == "PETG"


def test_after_a_save_that_landed_a_change_back_goes(wizard):
    _open_edit_with(wizard)
    wizard.locator("#wiz-fil-material").fill("PETG")
    assert _save_n(wizard, 1)["filament_data"]["material"] == "PETG"
    wizard.locator("#wiz-fil-material").fill("PLA")
    sent = _save_n(wizard, 2)["filament_data"]
    assert sent.get("material") == "PLA", sent
    sent = _save_n(wizard, 3).get("filament_data") or {}
    assert "material" not in sent, sent                     # landed: PLA is the baseline now


def test_a_lost_filament_answer_sends_the_change_again(wizard):
    _open_edit_with(wizard)
    wizard.evaluate("(a) => { window.__answers['/api/edit_spool_wizard'] = a; }", LOST_ANSWER)
    wizard.locator("#wiz-fil-material").fill("PETG")
    assert _save_n(wizard, 1)["filament_data"]["material"] == "PETG"
    wizard.evaluate("() => { window.__answers['/api/edit_spool_wizard'] = {success: true, spool_id: 57}; }")
    assert _save_n(wizard, 2)["filament_data"]["material"] == "PETG"


def test_after_a_lost_filament_answer_a_change_back_still_goes(wizard):
    """The Save that carried PETG may have landed (its filament answer was lost), so the
    material changed back to PLA, the open's, goes out too, until a Save carrying it lands.
    Sent only when it differed from the baseline, the filament could stay PETG unseen."""
    _open_edit_with(wizard)
    wizard.evaluate("(a) => { window.__answers['/api/edit_spool_wizard'] = a; }", LOST_ANSWER)
    wizard.locator("#wiz-fil-material").fill("PETG")
    assert _save_n(wizard, 1)["filament_data"]["material"] == "PETG"
    wizard.evaluate("() => { window.__answers['/api/edit_spool_wizard'] = {success: true, spool_id: 57}; }")
    wizard.locator("#wiz-fil-material").fill("PLA")
    sent = _save_n(wizard, 2)["filament_data"]
    assert [k for k in TOP if k in sent] == ["material"] and sent["material"] == "PLA", sent
    sent = _save_n(wizard, 3).get("filament_data") or {}
    assert "material" not in sent, sent                     # landed: PLA is the baseline again


def test_after_a_save_with_no_answer_what_it_sent_goes_again(wizard):
    """The same for a Save that went out and got no answer FCC could read: only what it
    sent goes out again as the boxes show it."""
    _open_edit_with(wizard)
    wizard.evaluate(SAVE_STUB)
    wizard.locator("#wiz-fil-material").fill("PETG")
    wizard.evaluate("() => { window.__saveMode = 'reject'; }")
    assert _save_n(wizard, 1)["filament_data"]["material"] == "PETG"
    wizard.locator("#wiz-fil-material").fill("PLA")
    sent = _save_n(wizard, 2)["filament_data"]
    assert [k for k in TOP if k in sent] == ["material"] and sent["material"] == "PLA", sent


# --- Found at the picture walk (2026-12-06): Create's warning goes once its box is filled --------

MISSING = "() => (document.getElementById('wiz-status-msg') || {}).textContent || ''"
TEMPLATE_PLA = {"name": "Prusament PLA Galaxy Black", "material": "PLA", "color_name": "Galaxy Black",
                "color_hex": "4b4545", "vendor": {"name": "Prusament"}, "weight": 1000, "weight_is_default": False,
                "spool_weight": 193, "diameter": 1.75, "density": 1.24, "density_source": "fcc_table", "extra": {}}


def _warned(page, box):
    _open_new_filament(page)
    page.locator(box).fill("")
    page.locator("#btn-wiz-submit").click()
    page.wait_for_function("() => /before creating it/.test(document.getElementById('wiz-status-msg').textContent)")
    assert _posts(page, CREATE) == []


@pytest.mark.parametrize("box,how", [
    ("#wiz-fil-material", "typed"), ("#wiz-fil-material", "a page's fill"),
    ("#wiz-fil-weight", "typed"), ("#wiz-fil-material", "Existing Filament"),
])
def test_creates_warning_goes_once_its_box_is_filled(wizard, box, how):
    """New Manual Form's warning that a box is missing goes once the person types it, a source
    page fills it, or the form is no new filament's. RED on d983f4f5 (came with fold (i)): it
    stayed until the next press of Create."""
    _warned(wizard, box)
    if how == "typed":
        wizard.locator(box).fill("PETG" if box.endswith("material") else "1000")
    elif how == "a page's fill":
        wizard.evaluate("(t) => window.applyFilamentFieldsFromTemplate(t)", TEMPLATE_PLA)
    else:
        wizard.evaluate("() => wizardSelectType('existing')")
    wizard.wait_for_timeout(100)
    assert "before creating it" not in wizard.evaluate(MISSING), wizard.evaluate(MISSING)
    assert wizard.evaluate("window.__errors") == []


def test_creates_warning_stays_while_its_box_is_still_empty(wizard):
    """A change elsewhere leaves the warning while its box is still empty (a guard: that half
    holds on d983f4f5 too). Filled, it goes even while another box is missing, and the next
    press names that one (RED on d983f4f5 at that step: it stayed)."""
    _warned(wizard, "#wiz-fil-material")
    wizard.locator("#wiz-fil-color_name").fill("Grey")
    wizard.wait_for_timeout(100)
    assert "material" in wizard.evaluate(MISSING)
    wizard.locator("#wiz-fil-weight").fill("")
    wizard.locator("#wiz-fil-material").fill("PETG")
    wizard.wait_for_timeout(100)
    assert "before creating it" not in wizard.evaluate(MISSING)
    wizard.locator("#btn-wiz-submit").click()
    wizard.wait_for_function("() => /net weight/.test(document.getElementById('wiz-status-msg').textContent)")
    assert _posts(wizard, CREATE) == []


def test_a_label_scanned_into_the_empty_box_leaves_the_warning(wizard):
    """Create's refusal gives Material the keyboard, and a label scanned there goes to the
    scan path with the box put back empty (66.4), so the warning stays; the material typed
    afterwards takes it away. A check run at each key took it away at the label's first
    letter, and 66.4's key journal put the line back, but not the check's memory of it, so
    the warning then stayed under the material typed afterwards (that variant fails here;
    d983f4f5 fails at the last step too: it never took the warning away)."""
    wizard.evaluate("() => { window.__scans = []; window.processScan = (t, s) => { window.__scans.push(t); }; }")
    _warned(wizard, "#wiz-fil-material")
    wizard.locator("#wiz-fil-material").focus()
    wizard.keyboard.type("ID:57", delay=8)          # a scanner types its label, then Enter
    wizard.keyboard.press("Enter")
    wizard.wait_for_timeout(700)
    assert wizard.evaluate("() => window.__scans") == ["ID:57"]
    assert wizard.locator("#wiz-fil-material").input_value() == ""
    assert "before creating it" in wizard.evaluate(MISSING), wizard.evaluate(MISSING)
    wizard.locator("#wiz-fil-material").fill("PETG")
    wizard.wait_for_timeout(400)
    assert "before creating it" not in wizard.evaluate(MISSING), wizard.evaluate(MISSING)
    assert wizard.evaluate("window.__errors") == []


# --- Found at the picture walk (2026-12-06; older): a page's fill redraws the summaries -----

TEMPLATE_ZIRCON = {"name": "PETG Zircon Grey", "material": "PETG Zircon", "color_name": "Grey",
                   "color_hex": "808080", "weight": 1000, "weight_is_default": False, "spool_weight": 193,
                   "diameter": 1.75, "density": 1.27, "density_source": "fcc_table", "extra": {}}
PHYSICAL = ("() => (document.querySelector('button.fcc-wiz-section-toggle[data-bs-target$=wiz-fil-physical-panel]"
            " .fcc-wiz-section-summary') || {}).textContent || ''")


@pytest.mark.parametrize("vendor", [None, "Some Brand"])
def test_a_pages_fill_redraws_the_physical_specs_summary(wizard, vendor):
    """A source page's fill left the Physical Specs summary at the figures from before it,
    "1.24 g/cm³" beside a Density box showing 1.27 and no tare, unless its vendor was one FCC
    didn't know (that branch's change bubbles). RED on d983f4f5 for both: no vendor, and one
    FCC knows ("Some Brand", the harness's)."""
    _open_new_filament(wizard)
    assert "1.24 g/cm³" in wizard.evaluate(PHYSICAL)
    template = dict(TEMPLATE_ZIRCON, **({"vendor": {"name": vendor}} if vendor else {}))
    wizard.evaluate("(t) => window.applyFilamentFieldsFromTemplate(t)", template)
    assert wizard.locator("#wiz-fil-density").input_value() == "1.27"
    summary = wizard.evaluate(PHYSICAL)
    assert "1.27 g/cm³" in summary and "193g tare" in summary, summary
    assert wizard.evaluate("window.__errors") == []


# --- Picture walk (Derek, 2026-12-06): a closed section says when it holds a caution ---------
# "if that row is collapsed, we don't know theres an issue ... We might want to mark that when
# the data is collapsed with a caution symble or something."

WEIGHT_ROW = ("() => (document.querySelector('button.fcc-wiz-section-toggle[data-bs-target$=wiz-spool-weight-panel]"
              " .fcc-wiz-section-summary') || {}).innerHTML || ''")
PHYSICAL_HTML = PHYSICAL.replace(".textContent", ".innerHTML")
# The row is drawn the same open or closed (wizardRefreshSectionSummary), and closed it is
# all the section shows; this harness has no Bootstrap Collapse or CSS, so the tests read it.


def test_a_closed_physical_specs_row_says_the_density_is_a_guess(wizard):
    """The note under Density says FCC's figure is a guess; closed, the section showed
    "1.27 g/cm³" with no sign of it. RED on 430db1bb."""
    _open_new_filament(wizard)
    wizard.evaluate("(t) => window.applyFilamentFieldsFromTemplate(t)", TEMPLATE_ZIRCON)
    assert wizard.locator("#wiz-fil-density-note").is_visible()
    row = wizard.evaluate(PHYSICAL)
    assert "⚠ 1.27 g/cm³, a guess" in row, row
    assert 'class="text-warning"' in wizard.evaluate(PHYSICAL_HTML)
    # A material FCC knows the figure for: the note goes, and the row's mark with it.
    wizard.locator("#wiz-fil-material").fill("PLA")
    assert not wizard.locator("#wiz-fil-density-note").is_visible()
    row = wizard.evaluate(PHYSICAL)
    assert "⚠" not in row and "a guess" not in row and "1.24 g/cm³" in row, row
    assert wizard.evaluate("window.__errors") == []


def test_a_closed_weight_and_scale_row_says_a_scale_reading_isnt_used(wizard):
    """With no empty weight known, a Scale Gross reading works out nothing and the note under
    it says why; closed, the section showed nothing of it. RED on 430db1bb."""
    _open_new_filament(wizard)
    wizard.locator("#wiz-fil-empty_weight").fill("")
    wizard.locator("#wiz-spool-empty_weight").fill("")
    wizard.locator("#wiz-spool-scale").press_sequentially("875", delay=20)
    assert wizard.locator("#wiz-spool-scale-note").is_visible()
    row = wizard.evaluate(WEIGHT_ROW)
    assert "⚠ 875g on the scale isn't used yet: enter an empty weight" in row, row
    assert 'class="text-warning"' in row, row
    # An empty weight typed: the reading is worked out, the note goes, and so does the mark.
    wizard.locator("#wiz-spool-empty_weight").press_sequentially("200", delay=20)
    assert not wizard.locator("#wiz-spool-scale-note").is_visible()
    row = wizard.evaluate(WEIGHT_ROW)
    assert "⚠" not in row and "on the scale" not in row, row
    assert "g left" in row, row
    assert wizard.evaluate("window.__errors") == []


GLOBAL_CSS = __import__("pathlib").Path(__file__).resolve().parent.parent / "static" / "css" / "global.css"
WEIGHT_TOGGLE = "button.fcc-wiz-section-toggle[data-bs-target='#wiz-spool-weight-panel']"


def test_a_click_on_a_rows_words_right_after_a_box_changed_reaches_its_toggle(wizard):
    """Found taking the picture walk's after-pictures: a click on a section row's words (the
    caution above) right after a box in the wizard was changed. The box's blur fires
    `change`, which draws every row again, so the word under the pointer was replaced before
    the mouse came up, and Chromium dropped the click: the section stayed open. The row's
    words take no pointer (global.css), so the click is the toggle's. This harness has no
    Bootstrap Collapse, so the test counts the toggle's clicks; the real page's CSS is added.
    RED on 3c4b407e."""
    wizard.add_style_tag(path=str(GLOBAL_CSS))
    _open_new_filament(wizard)
    wizard.locator("#wiz-fil-empty_weight").fill("")
    wizard.locator("#wiz-spool-empty_weight").fill("")
    wizard.evaluate("""(sel) => { window.__toggleClicks = 0;
        document.querySelector(sel).addEventListener('click', () => { window.__toggleClicks += 1; }); }""",
                    WEIGHT_TOGGLE)
    wizard.locator("#wiz-spool-scale").press_sequentially("875", delay=20)
    words = wizard.locator(f"{WEIGHT_TOGGLE} .fcc-wiz-section-summary .text-warning")
    box = words.bounding_box()
    assert box and box["width"] > 0 and box["height"] > 0, box
    # Near the words' start, where they show (the row cuts a long one with "…").
    wizard.mouse.click(box["x"] + min(box["width"] / 2, 40), box["y"] + box["height"] / 2)
    assert wizard.evaluate("window.__toggleClicks") == 1
    # The press took the keyboard from the box (its blur is what drew the row again).
    assert wizard.evaluate("() => document.activeElement !== document.getElementById('wiz-spool-scale')")
    assert wizard.evaluate("window.__errors") == []


# --- The walk-check of Group 66.10 (W2): a typed density is no guess ----------------------

def test_a_typed_density_drops_the_guess_and_fcc_filling_it_again_says_it_again(wizard):
    """The walk-check of 66.10, W2. A figure typed in Density is the person's (review D5), so
    the note calling FCC's figure a guess goes, and so does the Physical Specs row's mark.
    Emptied and filled by FCC again, the note comes back. RED on 70dff623: the note and the
    row's "⚠ 1.30 g/cm³, a guess" stayed under the person's own figure."""
    _open_new_filament(wizard)
    wizard.evaluate("(t) => window.applyFilamentFieldsFromTemplate(t)", TEMPLATE_ZIRCON)
    assert "a guess" in _note(wizard)
    wizard.locator("#wiz-fil-density").fill("1.30")
    assert _note(wizard) == ""
    row = wizard.evaluate(PHYSICAL)
    assert "1.30 g/cm³" in row and "⚠" not in row and "a guess" not in row, row
    # Emptied, then FCC fills it from the material again (the page's Zircon still unknown to
    # FCC): a guess again, said again.
    wizard.locator("#wiz-fil-density").fill("")
    wizard.locator("#wiz-fil-material").fill("PETG")
    assert _density(wizard) == "1.27"
    assert "a guess" in _note(wizard), _note(wizard)
    assert "⚠ 1.27 g/cm³, a guess" in wizard.evaluate(PHYSICAL)
    assert wizard.evaluate("window.__errors") == []


def test_a_label_scanned_into_density_leaves_the_guess_as_it_was(wizard):
    """W2's guard: a label scanned into the Density box goes to the scan path, and the box,
    FCC's figure, its note and the row's mark are as they were (66.4's put-back)."""
    from test_wizard_native_clear_54_5 import _scan_into
    wizard.evaluate("() => { window.__scans = []; window.processScan = (t, s) => { window.__scans.push(t); }; }")
    _open_new_filament(wizard)
    wizard.evaluate("(t) => window.applyFilamentFieldsFromTemplate(t)", TEMPLATE_ZIRCON)
    note = _note(wizard)
    assert "a guess" in note
    _scan_into(wizard, "#wiz-fil-density", "ID:57")
    wizard.wait_for_timeout(700)
    assert wizard.evaluate("() => window.__scans") == ["ID:57"]
    assert _density(wizard) == "1.27"
    assert _note(wizard) == note
    assert wizard.evaluate("() => wizardState.densityFilled") == "1.27"
    assert "⚠ 1.27 g/cm³, a guess" in wizard.evaluate(PHYSICAL)
    assert wizard.evaluate("window.__errors") == []
    assert wizard.evaluate("() => window.wizardScanUntracked") == []


# --- The walk-check of Group 66.10 (N3): the warning names what is still missing ----------

BOTH_MISSING = ("⚠ Enter the filament's material (PLA, PETG, ...) and its net weight in Physical Specs"
                " (1000 for a 1 kg spool) before creating it.")
WEIGHT_MISSING = "⚠ Enter the filament's net weight in Physical Specs (1000 for a 1 kg spool) before creating it."


def test_emptying_material_under_the_net_weights_warning_names_both(wizard):
    """The walk-check of 66.10, N3. Create's warning names the net weight; Material emptied
    meanwhile leaves the net weight blank all the same, so the warning stays and names both;
    the material typed again, it names the net weight; the net weight typed, it goes. RED on
    70dff623: emptying Material took the warning away."""
    _warned(wizard, "#wiz-fil-weight")
    assert wizard.evaluate(MISSING) == WEIGHT_MISSING
    wizard.locator("#wiz-fil-material").fill("")
    wizard.wait_for_timeout(100)
    assert wizard.evaluate(MISSING) == BOTH_MISSING
    wizard.locator("#wiz-fil-material").fill("PLA")
    wizard.wait_for_timeout(100)
    assert wizard.evaluate(MISSING) == WEIGHT_MISSING
    wizard.locator("#wiz-fil-weight").fill("1000")
    wizard.wait_for_timeout(100)
    assert "before creating it" not in wizard.evaluate(MISSING), wizard.evaluate(MISSING)
    assert _posts(wizard, CREATE) == []
    assert wizard.evaluate("window.__errors") == []
