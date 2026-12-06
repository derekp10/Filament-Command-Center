"""Group 66.10, the check of the review's fixes (workflow wf_78b88088-7b2), cluster 6: Edit
Spool's Save, and the Add wizard's material words.

  - B1 (the same form): an Edit Spool Save's steps that change the form (where a move put the
    spool, the label chip, "+ Add Printed Wt" emptied) ran after its weights from Prusament
    were answered, over a form the person kept editing meanwhile (it read "Success!"): a
    place picked then was put back to the move's (the next Save moved nothing and read
    "Success!"), and a printed weight typed then was emptied. They run before that post.
  - B2 (the page's half): the weights post names the weighing its keep was chosen against
    (`expected.weighed_at`, null for none: the server refuses the change when FCC weighed the
    spool since, as a scale reading saved in the same Save does), and a read of the list that
    finds another weighing drops a total that waits.
  - [2] (the page's half): a reading that set the total (Weigh from Scale's unknown-net path,
    Total Used left at 0, so Save leaves the used weight out) tells the Save it was a reading
    (`used_based_on.derived`), so FCC stamps it.
  - [7]: a Save FCC got no answer to, or one the route says may have landed, leaves the
    total's and Total Used's baselines unknown, so a figure put back afterwards is sent (the
    lost Save may have written the other one).
  - [8]: an own empty weight goes only when its box changed since the open or the last Save
    or weights write that landed (`tareShown`): Edit Spool opened again while the weights were
    being written showed the old tare, and its next Save, a comment, wrote it back.
  - C2: a key's double press on the last Make it a tag acted on Material (a Space left
    "PETG ", an Enter picked the first entry of Material's list).
  - C4: a letter written with its mark apart was cut, and a bracket around part of a run left
    "PLA (" in Material and put "Recycled) Sparkle" in Spoolman's tag list.
  - D4: a template's figure that came from a word now a tag (PA11 Carbon Fiber, its Carbon
    Fiber a chip) changed at a key that changed nothing.

Hermetic, on the Group 58.5 wizard harness and the list's (test_prusament_offer_66_10.py),
under --offline. Base proof: on d6fee8ba the cases not marked "Guard" fail; the guards pass
there too.
"""
from __future__ import annotations

import copy

import pytest

from test_material_note_66_10 import _button, _fill, _material
from test_prusament_keep_words_66_10 import READING
from test_prusament_keep_words_66_10 import _weigh as _weigh_from_scale
from test_prusament_offer_66_10 import COUNT_GETS, HOLD, TEMPLATE, _apply, _details, _fields, _open, _scan
from test_prusament_offer_tags_66_10 import _chips
from test_prusament_offer_weights_66_10 import (APPLY_W, DIFF, EDIT, _apply_answer, _box, _note, _only,
                                              _open_scanned, _posted, _radio, _ready, _rows, _weights)
from test_prusament_wizard_review_66_10 import MOVED_57, TARE_LANDED, _form
from test_vendor_merge_page_66_9 import SAVE_STUB, _save_n
from test_wizard_filament_fields_66_10 import _density
from test_wizard_label_status_58_5 import _save, wizard  # noqa: F401  (the fixture)
from test_wizard_native_clear_54_5 import wiz  # noqa: F401  (the fixture)
from test_wizard_native_clear_54_5 import _details as _details_54

LOCATIONS = [{"LocationID": "SHELF-1", "Name": "Shelf", "Type": "Section"},
             {"LocationID": "SHELF-3", "Name": "Shelf 3", "Type": "Section"},
             {"LocationID": "SHELF-9", "Name": "Shelf 9", "Type": "Section"}]
WEIGHED = {"at": 1764900000.5, "how": "Quick-Weigh", "scale": True, "left": 480.0}


def _start_57(page, edit_answer):
    """#57's Save with its empty weight waiting on the list's row: the edit answered with
    `edit_answer`, the weights post held."""
    _open_scanned(page)
    _only(page, "weight:spool_weight")
    _apply(page)
    page.evaluate("(a) => { window.__answers[a[0]] = a[1]; }", [EDIT, edit_answer])
    page.evaluate(HOLD, APPLY_W)
    page.evaluate("() => { window.wizardSubmit(); }")
    page.wait_for_function("(u) => !!(window.__held || {})[u]", arg=APPLY_W)
    page.wait_for_timeout(100)


def _release(page, answer):
    page.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY_W, answer])
    page.wait_for_function("() => wizardState.saving == null")
    page.wait_for_timeout(150)


def _pick(page, loc):
    """The person picks `loc` in the Location combobox, as the list's own pick does
    (wizardBindCombobox: both boxes set, then a bubbling change on the hidden select, which
    the wizard counts as the person's change). Not an `input` on the search box: that is a
    person typing, which lets go of the held place until a pick."""
    page.evaluate("""(l) => { window.wizardComboboxSet('wiz-spool-location-search', 'wiz-spool-location', l, l);
        document.getElementById('wiz-spool-location').dispatchEvent(new Event('change', { bubbles: true })); }""", loc)


# --- B1: the Save's own steps, before its weights are answered ---------------------------------

def test_where_the_move_put_the_spool_shows_before_the_weights_are_answered(wizard):  # noqa: F811
    wizard.evaluate("(l) => { window.__answers['/api/locations'] = l; }", LOCATIONS)
    _start_57(wizard, MOVED_57)
    f = _form(wizard)
    assert (f["location"], f["editSpoolLocation"]) == ("SHELF-9", "SHELF-9"), f
    assert f["chips"], f
    assert wizard.evaluate("window.__errors") == []


def test_a_place_picked_while_the_weights_are_answered_stays(wizard):  # noqa: F811
    wizard.evaluate("(l) => { window.__answers['/api/locations'] = l; }", LOCATIONS)
    _start_57(wizard, MOVED_57)
    _pick(wizard, "SHELF-3")
    _release(wizard, TARE_LANDED)
    f = _form(wizard)
    # Its next Save moves #57 from SHELF-9, where the move put it, to SHELF-3.
    assert (f["location"], f["editSpoolLocation"]) == ("SHELF-3", "SHELF-9"), f
    assert wizard.evaluate("window.__errors") == []


def test_a_printed_weight_typed_while_the_weights_are_answered_stays(wizard):  # noqa: F811
    _start_57(wizard, {"success": True, "spool_id": 57})
    box = wizard.locator("#wiz-spool-recent-usage")
    box.click()
    box.press_sequentially("25", delay=60)
    wizard.wait_for_timeout(300)
    _release(wizard, TARE_LANDED)
    assert box.input_value() == "25"
    assert wizard.evaluate("window.__errors") == []


def test_a_printed_weight_saved_is_still_emptied(wizard):  # noqa: F811
    """Guard: the weight typed before the Save is spent by it, as before."""
    _open_scanned(wizard)
    box = wizard.locator("#wiz-spool-recent-usage")
    box.click()
    box.press_sequentially("25", delay=60)
    wizard.wait_for_timeout(300)
    _save_n(wizard, 1)
    assert box.input_value() == ""


# --- B2: the weighing a keep was chosen against --------------------------------------------------

def test_the_weights_post_names_the_weighing_its_keep_was_chosen_against(wizard):  # noqa: F811
    diff = copy.deepcopy(DIFF)
    diff["keep"].update(weighed=WEIGHED, basis="moved")
    _open_scanned(wizard, diff)
    _only(wizard, "weight:initial_weight")
    _radio(wizard, "used").check()
    _apply(wizard)
    _apply_answer(wizard, {"status": "success", "updates": {"initial_weight": 1012.0}, "keep": "used",
                           "used": 500.0, "left": 512.0})
    _save_n(wizard, 1)
    sent = _posted(wizard, APPLY_W)
    assert sent and sent[0]["expected"] == {"initial_weight": 1000.0, "used_weight": 500.0,
                                            "weighed_at": WEIGHED["at"]}, sent


def test_a_keep_chosen_with_no_weighing_on_record_says_so(wizard):  # noqa: F811
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight")
    _apply(wizard)
    _apply_answer(wizard, {"status": "success", "updates": {"initial_weight": 1012.0}, "keep": "used",
                           "used": 500.0, "left": 512.0})
    _save_n(wizard, 1)
    sent = _posted(wizard, APPLY_W)
    assert sent and "weighed_at" in sent[0]["expected"] and sent[0]["expected"]["weighed_at"] is None, sent


def test_an_empty_weight_alone_names_no_weighing(wizard):  # noqa: F811
    """Guard: only a total's keep was chosen against a weighing."""
    _open_scanned(wizard)
    _only(wizard, "weight:spool_weight")
    _apply(wizard)
    _apply_answer(wizard, TARE_LANDED)
    _save_n(wizard, 1)
    assert _posted(wizard, APPLY_W)[0]["expected"] == {"spool_weight": 186.0}


def test_a_read_that_finds_another_weighing_drops_a_waiting_total(wizard):  # noqa: F811
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight")
    _apply(wizard)
    assert _rows(wizard)["weight:initial_weight"]["applied"]
    weighed = copy.deepcopy(DIFF)
    weighed["keep"].update(weighed=WEIGHED, basis="moved")
    _weights(wizard, diff=weighed)
    wizard.evaluate("() => _wizLoadWeights(wizardState.spoolRows[0])")
    _ready(wizard)
    assert not _rows(wizard)["weight:initial_weight"]["applied"]


def test_a_read_that_finds_the_same_weighing_keeps_a_waiting_total(wizard):  # noqa: F811
    """Guard."""
    diff = copy.deepcopy(DIFF)
    diff["keep"].update(weighed=WEIGHED, basis="moved")
    _open_scanned(wizard, diff)
    _only(wizard, "weight:initial_weight")
    _apply(wizard)
    _weights(wizard, diff=diff)
    wizard.evaluate("() => _wizLoadWeights(wizardState.spoolRows[0])")
    _ready(wizard)
    assert _rows(wizard)["weight:initial_weight"]["applied"]


# --- [2]: a reading that set the total ---------------------------------------------------------

def _open_no_net(page, used):
    """Edit Spool on #57: no total of its own, a filament with no net weight, `used` g used."""
    details = _details_54()
    details.pop("initial_weight", None)
    details.pop("remaining_weight", None)
    details["filament"].pop("weight", None)
    details["used_weight"] = used
    page.evaluate("""(a) => {
        window.__answers['/api/spool_details'] = a.details;
        window.__answers['/api/external/vendors'] = { success: true, vendors: [a.vendor] };
    }""", {"details": details, "vendor": details["filament"]["vendor"]})
    page.evaluate("() => { window.openEditWizard(57); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool' && wizardState.selectedFilamentId === 7"
                           " && document.getElementById('wiz-fil-color_name').value === 'Red'"
                           " && !document.getElementById('btn-wiz-submit').disabled")


DERIVED = dict(READING, mode="gross", used_weight=0.0, remaining=870.0, derived_initial=870.0)


def test_a_reading_that_set_the_total_tells_the_save_it_was_a_reading(wiz):  # noqa: F811
    _open_no_net(wiz, 0.0)
    _weigh_from_scale(wiz, DERIVED)
    body = _save(wiz, EDIT)
    assert body["spool_data"].get("initial_weight") == 870 and "used_weight" not in body["spool_data"], body
    assert body.get("used_based_on") == {"mode": "reading", "scale": True, "derived": True}, body


def test_a_total_typed_over_the_readings_is_no_reading(wiz):  # noqa: F811
    """Guard: the reading's total typed over is the person's figure."""
    _open_no_net(wiz, 0.0)
    _weigh_from_scale(wiz, DERIVED)
    wiz.locator("#wiz-spool-initial_weight").fill("900")
    body = _save(wiz, EDIT)
    assert body["spool_data"].get("initial_weight") == 900, body
    assert "used_based_on" not in body, body


def test_a_total_typed_by_hand_is_no_reading(wiz):  # noqa: F811
    """Guard."""
    _open_no_net(wiz, 0.0)
    wiz.locator("#wiz-spool-initial_weight").fill("870")
    body = _save(wiz, EDIT)
    assert "used_based_on" not in body, body


# --- [7]: after a Save that may have landed, a figure put back is sent ---------------------------

def _lost_save(page):
    page.evaluate("() => { window.__saveMode = 'reject'; window.wizardSubmit(); }")
    page.wait_for_function("() => window.__posts.filter((p) => p.url === '/api/edit_spool_wizard').length >= 1")
    page.wait_for_function("() => wizardState.saving == null")
    page.wait_for_timeout(50)


def _answered_save(page, answer):
    page.evaluate("(a) => { window.__answers[a[0]] = a[1]; }", [EDIT, answer])
    _save_n(page, 1)


MAY_HAVE_SAVED = {"success": False, "may_have_saved": True, "error": "Read timed out. (read timeout=15)",
                  "msg": "Failed to update Spool 57: Read timed out. (read timeout=15)"}
REFUSED = {"success": False, "error": 'HTTP 400: {"message": "Unknown extra field x."}',
           "msg": 'Failed to update Spool 57: HTTP 400: {"message": "Unknown extra field x."}'}


@pytest.mark.parametrize("how", ["no answer", "may have saved"])
def test_a_total_put_back_after_a_save_that_may_have_landed_is_sent(wizard, how):  # noqa: F811
    _open(wizard)
    wizard.evaluate(SAVE_STUB)
    wizard.locator("#wiz-spool-initial_weight").fill("1012")
    if how == "no answer":
        _lost_save(wizard)
    else:
        _answered_save(wizard, MAY_HAVE_SAVED)
    wizard.evaluate("(u) => { window.__answers[u] = { success: true, spool_id: 57 }; }", EDIT)
    wizard.locator("#wiz-spool-initial_weight").fill("1000")
    _note(wizard, "n2")
    body = _save_n(wizard, 2)["spool_data"]
    assert body.get("initial_weight") == 1000, body


def test_total_used_put_back_after_a_lost_save_is_sent(wizard):  # noqa: F811
    _open(wizard)
    wizard.evaluate(SAVE_STUB)
    used = wizard.locator("#wiz-spool-used")
    used.fill("520")
    used.dispatch_event("input")
    _lost_save(wizard)
    wizard.evaluate("(u) => { window.__answers[u] = { success: true, spool_id: 57 }; }", EDIT)
    used.fill("500")
    used.dispatch_event("input")
    _note(wizard, "n2")
    body = _save_n(wizard, 2)["spool_data"]
    assert body.get("used_weight") == 500, body


def test_a_total_put_back_after_a_refused_save_is_left_out(wizard):  # noqa: F811
    """Guard: Spoolman refused it, so it wrote nothing: the record holds the old total, and the
    figure put back is no change (E5's rule stands)."""
    _open(wizard)
    wizard.evaluate(SAVE_STUB)
    wizard.locator("#wiz-spool-initial_weight").fill("1012")
    _answered_save(wizard, REFUSED)
    wizard.evaluate("(u) => { window.__answers[u] = { success: true, spool_id: 57 }; }", EDIT)
    wizard.locator("#wiz-spool-initial_weight").fill("1000")
    _note(wizard, "n2")
    body = _save_n(wizard, 2)["spool_data"]
    assert "initial_weight" not in body, body


# --- [8]: an own empty weight goes when its box changed -----------------------------------------

OWN = _details()
OWN["spool_weight"] = 186.0          # the spool's own empty weight


def _open_own(page):
    page.evaluate(COUNT_GETS)
    page.evaluate("""(a) => Object.assign(window.__answers, a)""", {
        "/api/external/fields": _fields(),
        "/api/external/vendors": {"success": True, "vendors": [{"id": 9, "name": "Prusament", "extra": {}}]},
        "/api/spool_details": OWN,
        "/api/prusament/linked_spools": {"success": True, "spool_id": "17705", "spool_hash": "abc123def0",
                                          "spools": []},
        "/api/external/search": {"success": True, "results": [TEMPLATE]},
    })
    page.evaluate("() => { window.openEditWizard(57); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool'"
                           " && !!document.getElementById('wiz_fil_ef_original_color')"
                           " && document.getElementById('wiz-fil-color_name').value !== ''"
                           " && !document.getElementById('btn-wiz-submit').disabled")


def test_a_form_opened_again_while_the_weights_are_written_keeps_the_new_tare(wizard):  # noqa: F811
    diff = copy.deepcopy(DIFF)
    diff["updates"] = {"spool_weight": 193.0}
    diff["rows"] = [r for r in diff["rows"] if r["key"] == "spool_weight"]
    diff["rows"][0]["from"] = "spool"
    diff["keep"] = None
    _weights(wizard, diff)
    _open_own(wizard)
    _scan(wizard)
    _ready(wizard)
    _only(wizard, "weight:spool_weight")
    _apply(wizard)
    wizard.evaluate("(u) => { window.__answers[u] = { success: true, spool_id: 57 }; }", EDIT)
    wizard.evaluate(HOLD, APPLY_W)
    wizard.evaluate("() => { window.wizardSubmit(); }")
    wizard.wait_for_function("(u) => !!(window.__held || {})[u]", arg=APPLY_W)
    # Closed ("Success!" asks nothing) and opened again for #57, whose record still says 186.
    wizard.evaluate("() => document.getElementById('wizardModal').classList.remove('show')")
    session = wizard.evaluate("() => wizardState.session")
    wizard.evaluate("() => { window.openEditWizard(57); }")
    wizard.wait_for_function("(s) => wizardState.session > s && String(wizardState.editSpoolId) === '57'"
                             " && !wizardState.prefilling", arg=session)
    wizard.wait_for_timeout(300)
    assert _box(wizard, "wiz-spool-empty_weight") == "186"
    # #57's weights land: Spoolman holds 193 now.
    _release(wizard, {"status": "success", "updates": {"spool_weight": 193.0}})
    _note(wizard, "n2")
    wizard.evaluate("() => { window.wizardSubmit(); }")
    wizard.wait_for_function("(u) => window.__posts.filter((p) => p.url === u).length >= 2", arg=EDIT)
    wizard.wait_for_function("() => wizardState.saving == null")
    second = wizard.evaluate("(u) => window.__posts.filter((p) => p.url === u)[1].body.spool_data", EDIT)
    assert "spool_weight" not in second, second
    assert wizard.evaluate("window.__errors") == []


def test_an_own_tare_changed_is_sent(wizard):  # noqa: F811
    """Guard."""
    _open_own(wizard)
    wizard.locator("#wiz-spool-empty_weight").fill("190")
    assert _save_n(wizard, 1)["spool_data"].get("spool_weight") == 190


def test_an_own_tare_put_back_after_a_lost_save_is_sent(wizard):  # noqa: F811
    """Guard: the lost Save may have written 190, so 186 put back goes."""
    _open_own(wizard)
    wizard.evaluate(SAVE_STUB)
    wizard.locator("#wiz-spool-empty_weight").fill("190")
    _lost_save(wizard)
    wizard.evaluate("(u) => { window.__answers[u] = { success: true, spool_id: 57 }; }", EDIT)
    wizard.locator("#wiz-spool-empty_weight").fill("186")
    _note(wizard, "n2")
    assert _save_n(wizard, 2)["spool_data"].get("spool_weight") == 186


def test_the_filaments_tare_typed_as_the_spools_own_is_sent(wizard):  # noqa: F811
    """Guard: a box showing the filament's 186 g, typed over with the same figure, is the
    spool's own from then on (Group 54.8), so Save sends it."""
    _open(wizard)
    box = wizard.locator("#wiz-spool-empty_weight")
    assert box.input_value() == "186"
    box.fill("186")
    assert _save_n(wizard, 1)["spool_data"].get("spool_weight") == 186


# --- C2: a key's double press on the last Make it a tag ------------------------------------------

def test_a_double_space_on_the_last_make_it_a_tag_leaves_material_alone(wizard):  # noqa: F811
    _fill(wizard, "PETG Tungsten 75%")
    assert _button(wizard, "Make it a tag").count() == 1
    _button(wizard, "Make it a tag").first.focus()
    wizard.keyboard.press(" ")
    wizard.keyboard.press(" ")
    wizard.wait_for_timeout(100)
    assert _material(wizard) == "PETG"
    assert wizard.evaluate("window.__errors") == []


def test_a_double_enter_on_the_last_make_it_a_tag_picks_nothing_from_materials_list(wizard):  # noqa: F811
    wizard.evaluate("""() => { window.__answers['/api/filaments'] = { success: true,
        filaments: [{ id: 1, material: 'PA11-CF' }, { id: 2, material: 'PLA' }] }; }""")
    _fill(wizard, "PA11 Sparkle")
    assert _material(wizard) == "PA11 Sparkle"
    _button(wizard, "Make it a tag").first.focus()
    wizard.keyboard.press("Enter")
    wizard.keyboard.press("Enter")
    wizard.wait_for_timeout(100)
    assert _material(wizard) == "PA11"


def test_a_key_on_material_after_a_pause_is_the_persons(wizard):  # noqa: F811
    """Guard: a Space typed after the 700 ms is typing."""
    _fill(wizard, "PETG Tungsten 75%")
    _button(wizard, "Make it a tag").first.focus()
    wizard.keyboard.press("Enter")
    wizard.wait_for_timeout(900)
    wizard.keyboard.press(" ")
    wizard.wait_for_timeout(50)
    assert _material(wizard) == "PETG "


# --- C4: a word's mark, and brackets -------------------------------------------------------------

@pytest.mark.parametrize("material,words", [
    ("PLA Café", ["Café"]),
    ("PLA (Recycled) Sparkle", ["Recycled", "Sparkle"]),
    ("PLA [Silk] (Matte)", ["Silk", "Matte"]),
], ids=["a mark apart", "a bracketed word then another", "two bracketed words"])
def test_a_material_word_is_read_whole_and_without_a_stray_bracket(wizard, material, words):  # noqa: F811
    got = wizard.evaluate("([m, k]) => window.fccMaterialTagWords(m, k)", [material, []])
    assert got["unknown"] == words, got


@pytest.mark.parametrize("material,words", [
    ("PETG Tungsten 75% (high-flow)", ["Tungsten 75% (high-flow)"]),
    ("PETG (Tungsten 75%)", ["Tungsten 75%"]),
], ids=["the review's C4 case", "a run in brackets"])
def test_a_run_keeps_the_brackets_it_holds_and_none_around_it(wizard, material, words):  # noqa: F811
    """Guard."""
    got = wizard.evaluate("([m, k]) => window.fccMaterialTagWords(m, k)", [material, []])
    assert got["unknown"] == words, got


@pytest.mark.parametrize("material,left,tags", [
    ("PETG (Tungsten 75%)", "PETG", ["Tungsten 75%"]),
    ("PLA (Recycled) Sparkle", "PLA", ["Recycled", "Sparkle"]),
    ("PLA Café", "PLA", ["Café"]),
], ids=["a bracketed run", "a bracketed word then another", "a mark apart"])
def test_make_it_a_tag_leaves_no_stray_bracket_in_material(wizard, material, left, tags):  # noqa: F811
    _fill(wizard, material, tags=("Blend",))
    for _ in tags:
        _button(wizard, "Make it a tag").first.click()
        wizard.wait_for_timeout(800)            # past the double press's 700 ms
    assert _material(wizard) == left
    assert sorted(c["value"] for c in _chips(wizard)) == sorted(tags)


# --- D4: a template's figure from a word that became a tag ---------------------------------------

PA11_NAME = "Prusament PA11 Carbon Fiber Black 800g"


def test_a_templates_figure_from_a_word_now_a_tag_stays_at_a_key(wizard):  # noqa: F811
    want = wizard.evaluate("(n) => window.fccDensityFor('PA11 Carbon Fiber', { name: n, prusament: true })"
                           ".density.toFixed(2)", PA11_NAME)
    plain = wizard.evaluate("(n) => window.fccDensityFor('PA11', { name: n, prusament: true }).density.toFixed(2)",
                            PA11_NAME)
    assert want != plain, (want, plain)
    _fill(wizard, "PA11 Carbon Fiber", tags=("Carbon Fiber",), name=PA11_NAME, density=float(want))
    assert (_material(wizard), _density(wizard)) == ("PA11", want)
    mat = wizard.locator("#wiz-fil-material")
    mat.click()
    mat.press("End")
    mat.press(" ")
    mat.press("Backspace")
    assert (mat.input_value(), _density(wizard)) == ("PA11", want)


def test_another_filler_of_the_type_follows_its_own_figure(wizard):  # noqa: F811
    """Guard: a filler typed in Material is the person's: PA11 Glass Fiber is PA-GF's."""
    want = wizard.evaluate("(n) => window.fccDensityFor('PA11 Carbon Fiber', { name: n, prusament: true })"
                           ".density.toFixed(2)", PA11_NAME)
    _fill(wizard, "PA11 Carbon Fiber", tags=("Carbon Fiber",), name=PA11_NAME, density=float(want))
    wizard.locator("#wiz-fil-material").fill("PA11 Glass Fiber")
    gf = wizard.evaluate("(n) => window.fccDensityFor('PA11 Glass Fiber', { name: n, prusament: true })"
                         ".density.toFixed(2)", PA11_NAME)
    assert gf != want and _density(wizard) == gf, (gf, want, _density(wizard))
