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

The check's round 3 (fixcheck3, 2026-12-06):

  - N2: C2's hold asked whether a scan was arriving, from the scan accumulator's buffer, which
    skips a text box's keys, so every Space and Enter in Material was held off for 700 ms after
    a key's press on the last Make it a tag: a label holding a Space, scanned there, lost it,
    no scan went, and Material read "PETGLOC:SHELF2". Only the key right after the press, and
    its repeats, is held now.
  - B1 (the partial Save's half) and N5: where a Save put the spool replaced a place picked
    while the Save itself, or the move it asked about, was out. It goes in the field only while
    the field shows the place that Save sent; the baseline follows the spool either way.
  - N1: a link put back after a Save the route answered as one that may have landed was left
    out (only a Save with no answer at all marked the link boxes).
  - N3: a Save answered after the wizard was opened again, whose write may have landed, said
    "Save again" in its toast, which the form open now can't do.
  - N4: a tag in brackets in a source page's material left "( )" in Material.

N1, N4 and N5 are older than 66.10 (fixcheck3's probes found them on 072fee6b, 66.9's merge),
and N2 came with C2's fix (34175a43).

Hermetic, on the Group 58.5 wizard harness and the list's (test_prusament_offer_66_10.py),
under --offline. Base proof: on d6fee8ba the cases not marked "Guard" fail; the guards pass
there too. Round 3's cases fail on 4d868f6d but for its guards, which pass there too.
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
from test_wizard_label_status_58_5 import FIELDS, _open_new_filament, _save, wizard  # noqa: F401  (the fixture)
from test_wizard_native_clear_54_5 import wiz  # noqa: F401  (the fixture)
from test_wizard_native_clear_54_5 import _details as _details_54
from test_wizard_scan_capture_66_4 import SCAN_STUB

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


def test_a_total_typed_over_the_readings_keeps_what_the_scale_read(wiz):  # noqa: F811
    """The reading's total typed over is the person's figure, and the 870 g the scale read are
    still on the spool (Group 73): 30 g used of 900, a reading. Before, the Save recorded 900 g
    left, and no reading."""
    _open_no_net(wiz, 0.0)
    _weigh_from_scale(wiz, DERIVED)
    wiz.locator("#wiz-spool-initial_weight").fill("900")
    body = _save(wiz, EDIT)
    assert (body["spool_data"].get("initial_weight"), body["spool_data"].get("used_weight")) == (900, 30), body
    assert body.get("used_based_on") == {"mode": "reading", "scale": True}, body


def test_a_used_weight_typed_after_that_total_is_the_persons(wiz):  # noqa: F811
    """The scale was wrong, say: a full spool of 900 g."""
    _open_no_net(wiz, 0.0)
    _weigh_from_scale(wiz, DERIVED)
    wiz.locator("#wiz-spool-initial_weight").fill("900")
    wiz.locator("#wiz-spool-used").fill("0")
    body = _save(wiz, EDIT)
    assert body["spool_data"].get("initial_weight") == 900 and "used_weight" not in body["spool_data"], body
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


# --- The check's round 3 (fixcheck3, 2026-12-06) -------------------------------------------------

# N2: C2's hold looks only at the key right after the press.

@pytest.mark.parametrize("by", ["Enter", " "], ids=["after an Enter", "after a Space"])
def test_a_label_scanned_into_material_right_after_make_it_a_tag_is_a_scan(wizard, by):  # noqa: F811
    """A label holding a Space, scanned into Material within 700 ms of a key's press on the last
    Make it a tag, goes to the scan path whole, and Material is as it was. RED on 4d868f6d: its
    Space and its Enter were held off, so no scan went, and Material read "PETGLOC:SHELF2"."""
    wizard.evaluate(SCAN_STUB)
    _fill(wizard, "PETG Tungsten 75%")
    _button(wizard, "Make it a tag").first.focus()
    wizard.keyboard.press(by)
    wizard.keyboard.type("LOC:SHELF 2", delay=5)
    wizard.keyboard.press("Enter")
    wizard.wait_for_timeout(300)
    scans = wizard.evaluate("() => window.__scans.map((s) => s[0])")
    assert (scans, _material(wizard)) == (["LOC:SHELF 2"], "PETG")
    assert wizard.evaluate("window.__errors") == []


def test_only_the_double_presss_key_and_its_repeats_are_held(wizard):  # noqa: F811
    """The key right after the press is held when it is an Enter or a Space, and so are its
    repeats while it is held down; any other key ends the hold. RED on 4d868f6d: a key that
    wasn't an Enter or a Space ended nothing, so every Space and Enter for 700 ms was held."""
    _fill(wizard, "PETG Tungsten 75%")
    _button(wizard, "Make it a tag").first.focus()
    wizard.keyboard.press("Enter")
    got = wizard.evaluate("""() => {
        const box = document.getElementById('wiz-fil-material');
        const fire = (key, repeat) => {
            const e = new KeyboardEvent('keydown', { key, repeat, bubbles: true, cancelable: true });
            box.dispatchEvent(e);
            return e.defaultPrevented;
        };
        return [document.activeElement === box, fire(' ', false), fire(' ', true), fire('x', false),
                _wizMatNoteByKey];
    }""")
    assert got == [True, True, True, False, False], got


# B1 (the partial Save's half) and N5: where a Save put the spool, only over the place it sent.

def test_a_place_picked_while_the_save_is_out_stays(wizard):  # noqa: F811
    """N5 (older than 66.10): a place picked while the Save itself is out stays in the field,
    and the baseline is where the Save put the spool, so the next Save moves it there. RED on
    4d868f6d: the move's place (SHELF-9) replaced the pick."""
    wizard.evaluate("(l) => { window.__answers['/api/locations'] = l; }", LOCATIONS)
    _open(wizard)
    _pick(wizard, "SHELF-9")
    wizard.evaluate(HOLD, EDIT)
    wizard.evaluate("() => { window.wizardSubmit(); }")
    wizard.wait_for_function("(u) => !!(window.__held || {})[u]", arg=EDIT)
    _pick(wizard, "SHELF-3")
    wizard.evaluate("(a) => window.__held[a[0]](a[1])", [EDIT, MOVED_57])
    wizard.wait_for_function("() => wizardState.saving == null")
    wizard.wait_for_timeout(150)
    f = _form(wizard)
    assert (f["location"], f["editSpoolLocation"]) == ("SHELF-3", "SHELF-9"), f
    assert wizard.evaluate("window.__errors") == []


PARTIAL = {"success": False, "spool_saved": True, "location_moved": False,
           "location_result": {"status": "requires_confirm"}, "msg": "SHELF-9 asks first."}
NOT_MOVED_STUB = """(a) => { window.__nm = null;
    window.wizardEditLocationNotMoved = (data, opts) => { window.__nm = opts; return 'asking'; };
    window.__answers[a[0]] = a[1]; }"""


@pytest.mark.parametrize("pick", [True, False], ids=["a place picked meanwhile", "nothing picked (guard)"])
def test_an_answered_moves_place_goes_only_over_the_place_the_save_sent(wizard, pick):  # noqa: F811
    """#57's Save with SHELF-9 picked and its empty weight waiting on the list's row: the edit
    answers that the move asks first (stubbed: its question's onDone is the test's), the
    weights post is out, then the move is answered and lands. Where it put the spool goes in
    the field only while the field still shows the place that Save sent; over a place picked
    meanwhile only the baseline follows. RED on 4d868f6d with a pick: SHELF-1 replaced
    SHELF-3. The guard, with nothing picked, shows where the move put the spool (SHELF-1 here,
    as a head its slot loaded would be), on both."""
    wizard.evaluate("(l) => { window.__answers['/api/locations'] = l; }", LOCATIONS)
    _open_scanned(wizard)
    _only(wizard, "weight:spool_weight")
    _apply(wizard)
    _pick(wizard, "SHELF-9")
    wizard.evaluate(NOT_MOVED_STUB, [EDIT, PARTIAL])
    wizard.evaluate(HOLD, APPLY_W)
    wizard.evaluate("() => { window.wizardSubmit(); }")
    wizard.wait_for_function("(u) => !!(window.__held || {})[u]", arg=APPLY_W)
    if pick:
        _pick(wizard, "SHELF-3")
    _release(wizard, TARE_LANDED)
    wizard.wait_for_function("() => !!window.__nm")
    wizard.evaluate("() => window.__nm.onDone('moved', { auto_deployed_to: 'SHELF-1' }, {})")
    f = _form(wizard)
    want = ("SHELF-3", "SHELF-1") if pick else ("SHELF-1", "SHELF-1")
    assert (f["location"], f["editSpoolLocation"]) == want, f
    assert wizard.evaluate("window.__errors") == []


# N1: the link boxes after the route's may_have_saved.

LINK_A, LINK_B = "https://shop.example/a", "https://shop.example/b"
LOST_WRITE = {"success": False, "may_have_saved": True, "error": "Read timed out. (read timeout=15)",
              "msg": "FCC couldn't tell whether Spool #57's changes saved: Spoolman didn't answer in time. "
                     "Save again to send them again."}


@pytest.mark.parametrize("answer,sent", [(LOST_WRITE, True), (REFUSED, False)],
                         ids=["may have saved", "refused (guard)"])
@pytest.mark.parametrize("box,key", [("wiz-spool-purchase_url", "purchase_url"),
                                     ("wiz-spool-product_url", "product_url")])
def test_a_link_put_back_after_a_save_that_may_have_landed_is_sent(wizard, box, key, answer, sent):  # noqa: F811
    """N1 (older than 66.10): the route answered that the spool's write may have landed, so the
    link it carried may be in Spoolman, and the open's link put back goes at the next Save. RED
    on 4d868f6d: it matched the open's and was left out (only a Save with no answer at all
    marked the link boxes). The guard: Spoolman refused the write, which wrote nothing, so the
    link put back is no change."""
    _open(wizard, spool_extra={key: LINK_A})
    wizard.evaluate(SAVE_STUB)
    wizard.locator(f"#{box}").fill(LINK_B)
    _answered_save(wizard, answer)
    wizard.evaluate("(u) => { window.__answers[u] = { success: true, spool_id: 57 }; }", EDIT)
    wizard.locator(f"#{box}").fill(LINK_A)
    _note(wizard, "n2")
    extra = _save_n(wizard, 2)["spool_data"].get("extra") or {}
    assert (extra.get(key) == LINK_A) is sent, extra


# N3: an answer that may have landed, after the wizard was opened again.

FIL_LOST = {"success": False, "spool_saved": True, "filament_may_have_saved": True,
            "error": "Read timed out. (read timeout=2)",
            "msg": "FCC couldn't tell whether filament #7's changes saved: Spoolman didn't answer in time. "
                   "Save again to send them again."}
CHECK_IT = ("FCC couldn't tell whether all of Spool #57's changes saved: open it in Edit Spool again to "
            "check, and make them again if they aren't there.")
TOAST_TEXTS = r"""() => Array.from(document.querySelectorAll('#toast-container > *'))
    .map((t) => t.textContent.replace(/\s+/g, ' ').trim())"""


@pytest.mark.parametrize("answer,want", [
    (LOST_WRITE, CHECK_IT),
    (FIL_LOST, CHECK_IT),
    (REFUSED, "Spool #57: " + REFUSED["msg"]),
], ids=["the spool's write", "the filament's write", "refused (guard)"])
def test_a_lost_answer_after_the_wizard_opened_again_says_to_check_the_spool(wizard, answer, want):  # noqa: F811
    """A Save answered after the wizard was opened again (#57 read afresh here), whose write
    may have landed, says so and to check the spool: the form open now holds none of that
    Save's changes, so the answer's own "Save again" would send none of them. RED on 4d868f6d:
    the toast was the answer's own words, "Save again" and all. The guard: a refusal keeps its
    own words."""
    _open(wizard)
    wizard.locator("#wiz-spool-initial_weight").fill("1012")
    wizard.evaluate(HOLD, EDIT)
    wizard.evaluate("() => { window.wizardSubmit(); }")
    wizard.wait_for_function("(u) => !!(window.__held || {})[u]", arg=EDIT)
    wizard.evaluate("() => document.getElementById('wizardModal').classList.remove('show')")
    session = wizard.evaluate("() => wizardState.session")
    wizard.evaluate("() => { window.openEditWizard(57); }")
    wizard.wait_for_function("(s) => wizardState.session > s && !wizardState.prefilling", arg=session)
    wizard.wait_for_timeout(200)
    wizard.evaluate("(a) => window.__held[a[0]](a[1])", [EDIT, answer])
    wizard.wait_for_function("() => wizardState.saving == null")
    wizard.wait_for_timeout(100)
    toasts = wizard.evaluate(TOAST_TEXTS)
    assert any(want in t for t in toasts), toasts
    assert not any("Save again" in t for t in toasts), toasts


# N4: a tag in brackets in a source page's material.

CHIPS = "#chip-container-fil-filament_attributes .dynamic-chip[data-selected='true']"


def _fields_with_tags(*tags):
    fields = copy.deepcopy(FIELDS)
    fields["fields"]["filament"].append(
        {"entity_type": "filament", "field_type": "choice", "key": "filament_attributes",
         "name": "Filament Attributes", "order": 3, "multi_choice": True, "choices": list(tags)})
    return fields


def _material_from_page(page, material):
    """New Manual Form filled from a source page whose material is `material`, the person's
    tags being Carbon Fiber, Matte and Blend: what Material holds, and the chips."""
    page.evaluate("(f) => { window.__answers['/api/external/fields'] = f; }",
                  _fields_with_tags("Carbon Fiber", "Matte", "Blend"))
    _open_new_filament(page)
    page.wait_for_function("() => !!document.getElementById('chip-container-fil-filament_attributes')")
    page.evaluate("(t) => window.applyFilamentFieldsFromTemplate(t)", {
        "name": "Prusament Test Grey 1kg", "material": material, "color_name": "Grey", "color_hex": "808080",
        "vendor": {"name": "Prusament"}, "weight": 1000, "weight_is_default": False, "spool_weight": 193,
        "diameter": 1.75, "density": 1.27, "density_source": "fcc_table", "extra": {}})
    page.wait_for_timeout(100)
    chips = page.evaluate("(s) => Array.from(document.querySelectorAll(s)).map((c) => c.getAttribute('data-value'))",
                          CHIPS)
    return page.locator("#wiz-fil-material").input_value(), sorted(chips)


@pytest.mark.parametrize("material,left,tags", [
    ("PETG (Carbon Fiber)", "PETG", ["Carbon Fiber"]),
    ("PLA [Matte]", "PLA", ["Matte"]),
    ("PETG Carbon Fiber (Matte)", "PETG", ["Carbon Fiber", "Matte"]),
], ids=["a tag in brackets", "a tag in square brackets", "a tag, then one in brackets"])
def test_a_tag_in_brackets_leaves_no_empty_brackets_in_material(wizard, material, left, tags):  # noqa: F811
    """N4 (older than 66.10): brackets a tag leaves empty go with it, as Make it a tag's do
    (C4). RED on 4d868f6d: Material read "PETG ( )", which Create saved."""
    assert _material_from_page(wizard, material) == (left, tags)


def test_a_bracketed_word_that_isnt_a_tag_stays_in_material(wizard):  # noqa: F811
    """Guard: only empty brackets go; a word in brackets that isn't one of the tags stays (its
    note offers Make it a tag)."""
    assert _material_from_page(wizard, "PLA (Recycled)") == ("PLA (Recycled)", [])


# --- The check's round 4 (fixcheck4, 2026-12-06) -------------------------------------------------

# N5's class: a place or slot picked while a Save is out stays, whatever path put the spool.

PICKER_SEND = """(a) => { wizardState.pendingPlacement = { location: a.loc, picked_slot: a.slot, expected_feed: '',
        auto_deploy: undefined, swap: false, record_source: undefined, noStore: false, label: 'slot ' + a.slot,
        via: a.loc };
    const h = document.getElementById('wiz-spool-location'); h.value = a.loc;
    document.getElementById('wiz-spool-location-search').value = a.loc + ' — slot ' + a.slot;
    h.dispatchEvent(new Event('change', { bubbles: true })); }"""
HELD_STATE = """() => ({ pp: wizardState.pendingPlacement, loc: document.getElementById('wiz-spool-location').value,
    base: wizardState.editSpoolLocation })"""
OWN_WRITE = {"success": True, "spool_id": 57, "archived_now": True, "location_now": "",
             "location_where": "Unassigned"}


def _held_save(page, url, answer, during):
    """Press Save with its request to `url` held, run `during` while it is out, then answer."""
    page.evaluate(HOLD, url)
    page.evaluate("() => { window.wizardSubmit(); }")
    page.wait_for_function("(u) => !!(window.__held || {})[u]", arg=url)
    during()
    page.evaluate("(a) => window.__held[a[0]](a[1])", [url, answer])
    page.wait_for_function("() => wizardState.saving == null")
    page.wait_for_timeout(150)
    assert page.evaluate("window.__errors") == []
    return page.evaluate(HELD_STATE)


@pytest.mark.parametrize("repick", [True, False], ids=["another slot picked meanwhile", "nothing picked (guard)"])
def test_another_slot_of_the_same_box_picked_while_the_save_is_out_stays(wizard, repick):  # noqa: F811
    """A Save sent SHELF-9 slot 1 (the picker's choice); while it was out the person picked slot 2
    of the same place. That choice stays held for the next Save. RED on 991ca400: only places were
    compared, so the new slot was dropped (the field read SHELF-9 and nothing was held). The guard:
    with nothing picked meanwhile, the choice the Save used is used up and the field shows where
    the move put the spool."""
    wizard.evaluate("(l) => { window.__answers['/api/locations'] = l; }", LOCATIONS)
    _open(wizard)
    _pick(wizard, "SHELF-9")
    wizard.evaluate(PICKER_SEND, {"loc": "SHELF-9", "slot": "1"})
    got = _held_save(wizard, EDIT, MOVED_57,
                     (lambda: wizard.evaluate(PICKER_SEND, {"loc": "SHELF-9", "slot": "2"})) if repick
                     else (lambda: None))
    if repick:
        assert got["pp"] and got["pp"].get("picked_slot") == "2", got
    else:
        assert got["pp"] is None, got
    assert (got["loc"], got["base"]) == ("SHELF-9", "SHELF-9"), got


@pytest.mark.parametrize("pick", [True, False], ids=["a place picked meanwhile", "nothing picked (guard)"])
def test_where_a_saves_own_write_put_the_spool_goes_only_over_the_place_it_sent(wizard, pick):  # noqa: F811
    """A Save with no Location change whose own write moved the spool (an archive took it off its
    place: location_now ''), while the person picked SHELF-3: the pick stays in the field and the
    baseline is where the spool is, so the next Save moves it to SHELF-3. RED on 991ca400: the
    field read Unassigned (wizardAfterOwnWrite, Group 63's code), and the next Save moved
    nothing. The guard: with nothing picked, the field shows Unassigned."""
    wizard.evaluate("(l) => { window.__answers['/api/locations'] = l; }", LOCATIONS)
    _open(wizard)
    _note(wizard, "n1")
    got = _held_save(wizard, EDIT, OWN_WRITE, (lambda: _pick(wizard, "SHELF-3")) if pick else (lambda: None))
    assert (got["loc"], got["base"]) == (("SHELF-3" if pick else ""), ""), got


@pytest.mark.parametrize("pick", [True, False], ids=["another place picked meanwhile", "nothing picked (guard)"])
def test_a_creates_held_choice_is_put_back_only_while_it_is_still_held(wizard, pick):  # noqa: F811
    """A create made with the picker's choice for SHELF-9; while it was out the person picked
    SHELF-3 slot 2. That choice stays held and the field shows it. RED on 991ca400 (Group 40.7's
    code): the field went back to SHELF-9 and the new choice was dropped. The guard: with nothing
    picked, the create used its choice up and the field shows its place."""
    wizard.evaluate("(l) => { window.__answers['/api/locations'] = l; }", LOCATIONS)
    _open_new_filament(wizard)
    wizard.locator("#wiz-fil-weight").fill("1000")
    wizard.evaluate(PICKER_SEND, {"loc": "SHELF-9", "slot": "1"})
    got = _held_save(wizard, "/api/create_inventory_wizard", {"success": True, "created_spools": [58], "filament_id": 7},
                     (lambda: wizard.evaluate(PICKER_SEND, {"loc": "SHELF-3", "slot": "2"})) if pick
                     else (lambda: None))
    if pick:
        assert got["loc"] == "SHELF-3" and got["pp"] and got["pp"]["location"] == "SHELF-3", got
    else:
        assert got["loc"] == "SHELF-9" and got["pp"] is None, got


# A move not made, answered after the wizard was opened again.

ASKED_AFTER = {"success": False, "spool_saved": True, "location_moved": False,
               "location_result": {"status": "requires_confirm"},
               "msg": "Saved your other changes, but #57 was not moved to SHELF-9: FCC has to ask first."}


def test_a_move_asked_about_after_the_wizard_opened_again_names_the_place(wizard):  # noqa: F811
    """The Save moved #57 to SHELF-9 and the engine asked first, answered after the wizard was
    opened again: the toast names the place to choose again. RED on 991ca400: "open it in Edit
    Spool and Save again to move it", while a form opened again shows where the spool still is,
    so that Save moves nothing (older, VP2)."""
    wizard.evaluate("(l) => { window.__answers['/api/locations'] = l; }", LOCATIONS)
    _open(wizard)
    _pick(wizard, "SHELF-9")
    wizard.evaluate(HOLD, EDIT)
    wizard.evaluate("() => { window.wizardSubmit(); }")
    wizard.wait_for_function("(u) => !!(window.__held || {})[u]", arg=EDIT)
    wizard.evaluate("() => document.getElementById('wizardModal').classList.remove('show')")
    session = wizard.evaluate("() => wizardState.session")
    wizard.evaluate("() => { window.openEditWizard(57); }")
    wizard.wait_for_function("(s) => wizardState.session > s && !wizardState.prefilling", arg=session)
    wizard.wait_for_timeout(200)
    wizard.evaluate("(a) => window.__held[a[0]](a[1])", [EDIT, ASKED_AFTER])
    wizard.wait_for_function("() => wizardState.saving == null")
    wizard.wait_for_timeout(100)
    toasts = wizard.evaluate(TOAST_TEXTS)
    want = ("Saved your other changes to #57, but it wasn't moved to SHELF-9: open it in Edit Spool and choose "
            "SHELF-9 again to move it.")
    assert any(want in t for t in toasts), toasts
    assert wizard.evaluate("window.__errors") == []


# C2's hold: a pointer's press ends it.

def test_a_click_into_material_after_a_keys_press_on_a_word_that_isnt_the_last_types_its_space(wizard):  # noqa: F811
    """A key's press on a Make it a tag that isn't the last (the keyboard goes to the next one),
    then, under 700 ms, a click into Material and a Space: the Space is the person's. RED on
    991ca400 (came with C2): it was held off. (Matte, one of the tags, keeps the page's two
    words apart: a Make it a tag each.)"""
    _fill(wizard, "PETG Tungsten Matte Sparkle")
    assert _button(wizard, "Make it a tag").count() == 2
    _button(wizard, "Make it a tag").first.focus()
    wizard.keyboard.press("Enter")
    wizard.locator("#wiz-fil-material").click()
    before = _material(wizard)
    wizard.keyboard.press(" ")
    assert len(_material(wizard)) == len(before) + 1, (before, _material(wizard))


# What a tag's words leave in Material.

@pytest.mark.parametrize("material,known,want", [
    ("PETG (Carbon Fiber, Matte)", ["Carbon Fiber", "Matte"], "PETG"),
    ("PLA (Matte/Silk)", ["Matte", "Silk"], "PLA"),
    ("PETG (Carbon Fiber", ["Carbon Fiber"], "PETG"),
    ("PETG (Carbon Fiber, Recycled)", ["Carbon Fiber"], "PETG (Recycled)"),
    ("PETG (Recycled, Carbon Fiber, Blend)", ["Carbon Fiber"], "PETG (Recycled, Blend)"),
    ("PETG, Carbon Fiber", ["Carbon Fiber"], "PETG"),
    ("PA-CF", ["CF"], "PA"),
], ids=["two tags and their comma", "two tags and their slash", "a bracket left open",
        "a comma left inside", "a comma doubled", "a comma left at the end", "a hyphen left at the end"])
def test_what_a_tags_words_leave_in_material_goes_with_them(wizard, material, known, want):  # noqa: F811
    """RED on 991ca400 (older: C4's rule and N4's shared it): "PETG ( , )", "PLA ( / )", "PETG (",
    "PETG (, Recycled)", "PETG (Recycled, , Blend)", "PETG," and "PA-"."""
    got = wizard.evaluate("(a) => window.splitMaterialAndAttributes(a[0], a[1])", [material, known])
    assert got["base"] == want, got


@pytest.mark.parametrize("material,known", [
    ("PLA+", ["Matte"]), ("PLA+ Matte", ["Matte"]), ("PETG-CF (Recycled)", ["Matte"]),
    ("PLA (Recycled)", ["Matte"]), ("PA6-GF", ["Matte"]),
], ids=["a plus", "a plus before a tag", "a hyphen inside a word", "a word in brackets", "a hyphen and digits"])
def test_a_material_with_nothing_left_by_a_tag_keeps_its_words(wizard, material, known):  # noqa: F811
    """Guard: a '+', a hyphen inside a word and a word in brackets stay."""
    got = wizard.evaluate("(a) => window.splitMaterialAndAttributes(a[0], a[1])", [material, known])
    assert got["base"] == material.replace(" Matte", ""), got


@pytest.mark.parametrize("material", ["PETG, Tungsten", "PETG (Matte, Tungsten)"],
                         ids=["a comma before the word", "a tag's comma, then the word in brackets"])
def test_make_it_a_tag_leaves_no_separator_behind(wizard, material):  # noqa: F811
    """Make it a tag on a source page's word leaves no separator it stood by in Material. RED on
    991ca400: "PETG," and "PETG (, )" (the page's Matte, a tag, left "PETG (, Tungsten)")."""
    _fill(wizard, material)
    _button(wizard, "Make it a tag").first.click()
    assert _material(wizard) == "PETG", _material(wizard)
