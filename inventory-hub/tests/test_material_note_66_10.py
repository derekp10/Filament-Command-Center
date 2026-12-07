"""Group 66.10, call 6 (c) (Derek, 2026-12-05), the Add wizard's half.

When a source page fills the Add wizard, splitMaterialAndAttributes takes the person's tags
out of its material ("PC Blend Carbon Fiber": Material "PC", chips Blend and Carbon Fiber)
and what is left stays in Material, so a word that isn't one of the tags ("PETG Tungsten
75%") went into the filament's material unseen. Now a note under Material says so while the
box holds what the page gave ('Prusament calls it "PETG Tungsten 75%". "Tungsten 75%" isn't
one of your tags.'), with Make it a tag, which moves the word out of Material into a tag
chip marked new; the new tag joins Spoolman's list only at Save, before the filament that
uses it (Group 48.4's rule, shared with Edit Spool's list of Prusament's values). A word
close to one of the person's tags offers theirs (Use your Carbon Fiber tag).

Derek: "now using prusament QR codes is the go to standard for new prusament spools, as
well as new filaments I don't already own, so we may see some new tags there, or the
parcer might have issues if it's a meterial it's not seen before."

Hermetic, on the Group 58.5 wizard harness, so it runs under --offline. Base proof: every
case but the last two fails on 172d8a51 (no note); those two hold that no note is said
where none belongs, which a page with no note passes too.
"""
from __future__ import annotations

from test_wizard_filament_fields_66_10 import _fields_with_tags
from test_wizard_label_status_58_5 import CREATE, _discard_changes, _open_new_filament, wizard  # noqa: F401

ADD_CHOICE = "/api/external/fields/add_choice"
NOTE = "#wiz-fil-material-note"
CHIPS = "#chip-container-fil-filament_attributes .dynamic-chip[data-selected='true']"


def _template(material, name, density):
    return {"name": name, "material": material, "color_name": "Grey", "color_hex": "808080",
            "vendor": {"name": "Prusament"}, "weight": 1000, "weight_is_default": False,
            "spool_weight": 193, "diameter": 1.75, "density": density, "density_source": "fcc_table",
            "extra": {}}


def _fill(page, material, tags=("Blend", "Carbon Fiber", "Matte"), name="Prusament Test Grey 1kg", density=1.27):
    page.evaluate("(f) => { window.__answers['/api/external/fields'] = f; }", _fields_with_tags(*tags))
    _open_new_filament(page)
    page.wait_for_function("() => !!document.getElementById('chip-container-fil-filament_attributes')")
    page.evaluate("(t) => window.applyFilamentFieldsFromTemplate(t)", _template(material, name, density))


def _note(page):
    return page.evaluate("""(s) => { const n = document.querySelector(s);
        return n && n.style.display !== 'none' ? n.textContent.replace(/\\s+/g, ' ').trim() : ''; }""", NOTE)


def _chips(page):
    return page.evaluate("(s) => Array.from(document.querySelectorAll(s)).map((c) => ({ value: c.getAttribute('data-value'),"
                         " isNew: c.getAttribute('data-new') === '1' }))", CHIPS)


def _material(page):
    return page.locator("#wiz-fil-material").input_value()


def _posts_to(page, url):
    return page.evaluate("(u) => window.__posts.filter((p) => p.url === u).map((p) => p.body)", url)


def _button(page, text):
    return page.locator(f"{NOTE} button", has_text=text)


def _create(page):
    page.locator("#btn-wiz-submit").click()
    page.wait_for_function("(u) => window.__posts.some((p) => p.url === u)", arg=CREATE)
    return _posts_to(page, CREATE)[0]


def test_a_word_that_isnt_one_of_your_tags_is_said_under_material(wizard):
    _fill(wizard, "PETG Tungsten 75%")
    assert _material(wizard) == "PETG Tungsten 75%"
    note = _note(wizard)
    assert 'Prusament calls it "PETG Tungsten 75%".' in note, note
    assert '"Tungsten 75%" isn\'t one of your tags.' in note, note
    assert _button(wizard, "Make it a tag").count() == 1
    assert wizard.evaluate("window.__errors") == []


def test_make_it_a_tag_moves_the_word_into_a_chip_marked_new(wizard):
    # The reader's figure for the line (density_table.py: Tungsten 4.0).
    _fill(wizard, "PETG Tungsten 75%", name="Prusament PETG Tungsten 75% Grey 1kg", density=4.0)
    assert wizard.locator("#wiz-fil-density").input_value() == "4.00"
    _button(wizard, "Make it a tag").click()
    assert _material(wizard) == "PETG"
    assert _chips(wizard) == [{"value": "Tungsten 75%", "isNew": True}]
    assert _note(wizard) == ""
    # The line's own figure stays: it came from the page's whole material and name.
    assert wizard.locator("#wiz-fil-density").input_value() == "4.00"
    assert _posts_to(wizard, ADD_CHOICE) == []                  # not before Save
    assert wizard.evaluate("() => wizardState.isDirty") is True
    # The note's last button gone, the keyboard goes to the Material box.
    assert wizard.evaluate("() => document.activeElement && document.activeElement.id") == "wiz-fil-material"


def test_the_new_tag_joins_spoolmans_list_at_create_before_the_filament(wizard):
    _fill(wizard, "PETG Tungsten 75%")
    _button(wizard, "Make it a tag").click()
    body = _create(wizard)
    assert _posts_to(wizard, ADD_CHOICE) == [{"entity_type": "filament", "key": "filament_attributes",
                                              "new_choice": "Tungsten 75%"}]
    order = wizard.evaluate("() => window.__posts.map((p) => p.url)")
    assert order.index(ADD_CHOICE) < order.index(CREATE), order
    assert body["filament_data"]["material"] == "PETG", body["filament_data"]
    assert body["filament_data"]["extra"]["filament_attributes"] == ["Tungsten 75%"], body["filament_data"]
    assert wizard.evaluate("window.__errors") == []


def test_a_new_tag_spoolman_refuses_stops_the_create_and_says_why(wizard):
    _fill(wizard, "PETG Tungsten 75%")
    _button(wizard, "Make it a tag").click()
    wizard.evaluate("(u) => { window.__answers[u] = { success: false, msg: 'database is locked' }; }", ADD_CHOICE)
    wizard.locator("#btn-wiz-submit").click()
    wizard.wait_for_function("() => /Tungsten 75%/.test(document.getElementById('wiz-status-msg').textContent)")
    assert "database is locked" in wizard.locator("#wiz-status-msg").inner_text()
    wizard.wait_for_function("() => wizardState.saving == null")
    assert _posts_to(wizard, CREATE) == []


def test_a_word_close_to_one_of_your_tags_offers_yours(wizard):
    _fill(wizard, "PC Carbon Fibre")
    note = _note(wizard)
    assert '"Carbon Fibre" is close to your tag "Carbon Fiber".' in note, note
    _button(wizard, "Use your Carbon Fiber tag").click()
    assert _material(wizard) == "PC"
    assert _chips(wizard) == [{"value": "Carbon Fiber", "isNew": False}]
    _create(wizard)
    assert _posts_to(wizard, ADD_CHOICE) == []                  # one of the list's: nothing to add


def test_words_apart_each_get_their_own_button(wizard):
    """A tag between two words keeps them apart (they are read from the page's own text)."""
    _fill(wizard, "PLA Recycled Matte Sparkle")
    assert _material(wizard) == "PLA Recycled Sparkle"
    assert _button(wizard, "Make it a tag").count() == 2
    _button(wizard, "Make it a tag").first.click()
    assert _material(wizard) == "PLA Sparkle"
    assert sorted((c["value"], c["isNew"]) for c in _chips(wizard)) == [("Matte", False), ("Recycled", True)]
    note = _note(wizard)
    assert '"Sparkle" isn\'t one of your tags.' in note, note
    assert '"Recycled" isn\'t' not in note, note          # its line went with it
    assert _button(wizard, "Make it a tag").count() == 1
    # The keyboard goes to the next button in the note.
    assert wizard.evaluate("() => !!document.activeElement && document.activeElement.closest('#wiz-fil-material-note') !== null")


def test_the_note_goes_while_material_is_changed(wizard):
    _fill(wizard, "PETG Tungsten 75%")
    wizard.locator("#wiz-fil-material").fill("PETG Tungsten")
    assert _note(wizard) == ""
    wizard.locator("#wiz-fil-material").fill("PETG Tungsten 75%")     # what the page gave again
    assert '"Tungsten 75%"' in _note(wizard)


def test_a_new_wizard_starts_with_no_note(wizard):
    _fill(wizard, "PETG Tungsten 75%")
    wizard.evaluate("() => { window.openWizardModal(); }")
    _discard_changes(wizard)
    assert _note(wizard) == ""
    assert wizard.evaluate("(s) => document.querySelector(s).innerHTML", NOTE) == ""


def test_no_note_when_every_word_is_a_tag_or_the_type(wizard):
    _fill(wizard, "PC Blend Carbon Fiber")
    assert _material(wizard) == "PC"
    assert sorted(c["value"] for c in _chips(wizard)) == ["Blend", "Carbon Fiber"]
    assert _note(wizard) == ""


def test_a_short_word_is_no_tag(wizard):
    """validateNewChoice's floor (3 characters): "CF" would be refused as a choice."""
    _fill(wizard, "PETG CF")
    assert _note(wizard) == ""
    assert wizard.evaluate("window.__errors") == []
