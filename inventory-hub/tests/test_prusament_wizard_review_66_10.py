"""Group 66.10 review (2026-12-05, workflow wf_c3b51542-bcd), cluster 2: Edit Spool's list of
Prusament's values and its Save.

  - B1: the Save's steps after its weights post read the form again. Closed and opened for
    #58 while #57's weights were answered (the form read "Success! Spool Updated.", so the
    close asked nothing), #57's place, its label chip and its words went into #58's form,
    and #58's next Save moved #58 to #57's place.
  - B2 (the page's half): the weights post names the used grams its keep was chosen against
    (`expected.used_weight`), so the server asks again when they moved (a scale reading in
    the same Save, a print's charge, a weighing elsewhere); a read of the list that finds
    them moved drops what waits, and the row offers the keeps again.
  - B3: a ✕ on the row, or another QR in its box, while the edit Save is out takes the
    weights back: nothing is written, and the first QR's answer never lands on the
    second's list.
  - B4 (the page's half): the list says the spool's weights match Prusament's only when they
    were compared; an archived spool, or a page with no weights, says why they weren't.
  - B5 / E1: a label scanned with the keyboard on a keep choice (Edit Spool's list, the
    dashboard's matched window) goes to the scan path. The scan accumulator leaves a radio's
    keys to the radio, so it was lost, with nothing said.
  - B6: the weights post's failure line is escaped in the Activity Log.
  - E5: the total goes only when its box changed since the open or the last Save that
    landed. Sent as drawn from a form opened before the dashboard corrected the total
    keeping the grams left (which moves the used grams with it), it wrote the old total back
    and kept the new used grams: 65 g gone from a spool, unsaid.

Hermetic, on the list's harness (test_prusament_offer_66_10.py, the real inv_wizard.js) and
Group 66.2's dashboard harness (the real inv_cmd.js), with the page's real scan
accumulator, under --offline. Base proof: on 923015db 16 of the 19 cases fail; the 3
guards pass (they hold what stays: an empty weight corrected alone names no used grams,
weights that match are still said to, and a person's keys on the keep choice stay its own).
"""
from __future__ import annotations

import copy

from test_enter_presses_buttons_50_6 import _accumulator
from test_prusament_keep_dashboard_66_10 import _open as _open_matched
from test_prusament_keep_dashboard_66_10 import _radio as _pm_radio
from test_prusament_keep_dashboard_66_10 import _res
from test_prusament_offer_66_10 import HOLD, OTHER_QR, TEMPLATE, _apply, _clear_row, _details, _offer, _open, _scan
from test_prusament_offer_weights_66_10 import (APPLY_W, DIFF, EDIT, LANDED_LEFT, MATCHING, MATCHING_EXTRA,
                                              RECORD_GETS, WEIGHTS, _apply_answer, _box, _note, _only,
                                              _open_scanned, _posted, _radio, _ready, _rows, _weight_gets,
                                              _weights)
from test_vendor_merge_page_66_9 import SAVE_STUB, _save_n
from test_wizard_label_status_58_5 import wizard  # noqa: F401  (the fixture)
from test_wizard_prusament_guard_66_2 import wiz  # noqa: F401  (the dashboard's fixture)

MOVED_57 = {"success": True, "spool_id": 57, "location_moved": True, "location_now": "SHELF-9",
            "location_where": "SHELF-9"}
TARE_LANDED = {"status": "success", "updates": {"spool_weight": 193.0}}
OTHER_CANONICAL = "https://prusament.com/spool/17705/fff000aaa1/"
TARE_CHANGED = ("Spool #57's empty spool weight is 190 g now, not the 186 g shown when you chose, so nothing "
                "was changed. Look at it again and choose.")


def _hold_save(page):
    """The edit Save, held until _release_save answers it."""
    page.evaluate(SAVE_STUB)
    page.evaluate("() => { window.__saveMode = 'hold'; window.wizardSubmit(); }")
    page.wait_for_function("() => typeof window.__releaseSave === 'function'")


def _release_save(page, answer):
    page.evaluate("(a) => window.__releaseSave(a)", answer)
    page.wait_for_function("() => wizardState.saving == null")
    page.wait_for_timeout(50)


def _weigh(page, used):
    """Edit Spool's Weigh from Scale, its window stood in for: a Gross reading leaving `used`."""
    page.evaluate("""() => { window.WeightEntry = { openModal: (o) => { window.__weOpts = o; } };
                             window.wizardOpenWeightEntry(); }""")
    page.evaluate("""(u) => window.__weOpts.onSubmit({ mode: 'gross', used_weight: u, remaining: 1000 - u,
        empty_spool_weight: 186, derived_initial: null, typed_tare: null, tare_skipped: false })""", used)


# --- B1: a late weights answer, after the form moved on to another spool ----------------

def _form(page):
    return page.evaluate("""() => ({
        spool: wizardState.editSpoolId,
        location: (document.getElementById('wiz-spool-location') || {}).value,
        editSpoolLocation: wizardState.editSpoolLocation,
        status: (document.getElementById('wiz-status-msg') || {}).innerText,
        chips: Array.from(document.querySelectorAll('#wiz-postcreate-actions .fcc-wiz-queue-label')).map((b) => b.innerText),
    })""")


def _late_weights(page, edit_answer, weights_answer):
    """#57's Save with its empty weight waiting on the row: the edit lands, and while its
    weights are answered the person closes the wizard and opens Edit Spool for #58 (on
    SHELF-2); then #57's weights answer comes. The form before and after that answer."""
    _open_scanned(page)
    _only(page, "weight:spool_weight")
    _apply(page)
    page.evaluate("(a) => { window.__answers[a[0]] = a[1]; }", [EDIT, edit_answer])
    page.evaluate(HOLD, APPLY_W)
    page.evaluate("() => { window.wizardSubmit(); }")
    page.wait_for_function("(u) => !!(window.__held || {})[u]", arg=APPLY_W)
    rec = _details()
    rec.update({"id": 58, "location": "SHELF-2", "used_weight": 300.0, "remaining_weight": 700.0})
    page.evaluate("(d) => { window.__answers['/api/spool_details'] = d; }", rec)
    page.evaluate("() => document.getElementById('wizardModal').classList.remove('show')")
    session = page.evaluate("() => wizardState.session")
    page.evaluate("() => { window.openEditWizard(58); }")
    page.wait_for_function("(s) => wizardState.session > s && String(wizardState.editSpoolId) === '58'"
                           " && !wizardState.prefilling", arg=session)
    page.wait_for_timeout(300)
    before = _form(page)
    page.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY_W, weights_answer])
    page.wait_for_function("() => wizardState.saving == null")
    page.wait_for_timeout(100)
    return before, _form(page)


def test_a_late_weights_answer_leaves_another_spools_form_alone(wizard):  # noqa: F811
    before, after = _late_weights(wizard, MOVED_57, TARE_LANDED)
    assert before["location"] == "SHELF-2" and after["spool"] == 58, (before, after)
    assert (after["location"], after["editSpoolLocation"]) == ("SHELF-2", "SHELF-2"), after
    assert after["chips"] == before["chips"], (before, after)
    assert wizard.evaluate("window.__errors") == []


def test_a_late_refusal_says_nothing_on_another_spools_status_line(wizard):  # noqa: F811
    before, after = _late_weights(wizard, {"success": True, "spool_id": 57},
                                  {"status": "changed", "msg": TARE_CHANGED})
    assert after["status"] == before["status"], (before, after)


def test_the_other_spools_next_save_keeps_its_own_place(wizard):  # noqa: F811
    _late_weights(wizard, MOVED_57, TARE_LANDED)
    wizard.evaluate("(u) => { window.__answers[u] = { success: true, spool_id: 58 }; }", EDIT)
    _note(wizard)
    wizard.evaluate("() => { window.wizardSubmit(); }")
    wizard.wait_for_function("(u) => window.__posts.filter((p) => p.url === u).length >= 2", arg=EDIT)
    body = wizard.evaluate("(u) => window.__posts.filter((p) => p.url === u)[1].body", EDIT)
    assert body["spool_id"] == 58 and body["spool_data"].get("location") == "SHELF-2", body


# --- B2: the used grams a keep was chosen against --------------------------------------

def test_the_weights_post_names_the_used_grams_its_keep_was_chosen_against(wizard):  # noqa: F811
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight", "weight:spool_weight")
    _radio(wizard, "used").check()
    _apply(wizard)
    _apply_answer(wizard, {"status": "success", "updates": {"initial_weight": 1012.0, "spool_weight": 193.0},
                           "keep": "used", "used": 500.0, "left": 512.0})
    _save_n(wizard, 1)
    # The check of the review's fixes: and the weighing the keep was chosen against (none here).
    assert _posted(wizard, APPLY_W) == [{
        "spool_id": 57, "updates": {"initial_weight": 1012.0, "spool_weight": 193.0}, "keep": "used",
        "expected": {"initial_weight": 1000.0, "spool_weight": 186.0, "used_weight": 500.0, "weighed_at": None}}]


def test_an_empty_weight_alone_names_no_used_grams(wizard):  # noqa: F811
    """Guard: only a total's keep was chosen against the used grams."""
    _open_scanned(wizard)
    _only(wizard, "weight:spool_weight")
    _apply(wizard)
    _apply_answer(wizard, TARE_LANDED)
    _save_n(wizard, 1)
    assert _posted(wizard, APPLY_W) == [{"spool_id": 57, "updates": {"spool_weight": 193.0},
                                         "expected": {"spool_weight": 186.0}}]


def test_a_scale_reading_in_the_same_save_has_its_keep_checked_again(wizard):  # noqa: F811
    """The keep was chosen against 500 g used. The Save's own reading (486 g used: 514 g
    left on the scale) is written first, so the total, posted after it, would be refused (it
    would have left 526 g where the scale said 514). PIN UPDATED DELIBERATELY (the walk-check
    of 66.10, W3): it isn't posted at all (posted, the server's `changed` refusal raised a
    warning for the person's own weighing); Weight & Scale said so before the Save, and the
    list asks again once it lands, now that the reading is on record."""
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight")
    _radio(wizard, "used").check()
    _apply(wizard)
    _weigh(wizard, 486.0)
    assert "so this Save writes your figure, not Prusament's total" in wizard.evaluate(
        "() => document.getElementById('wiz-spool-prusa-at-save').textContent")
    body = _save_n(wizard, 1)
    assert body["spool_data"]["used_weight"] == 486.0, body["spool_data"]
    assert _posted(wizard, APPLY_W) == []
    wizard.wait_for_function("(u) => (window.__fullGets || []).filter((f) => f.split('?')[0] === u).length >= 2",
                             arg=WEIGHTS, timeout=5000)
    assert not [f for f in wizard.evaluate("() => (wizardState.spoolRows[0].offerFills || []).map((f) => f.id)")
                if f.startswith("weight:")]


def test_a_read_that_finds_the_used_grams_moved_drops_what_waits(wizard):  # noqa: F811
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight")
    _apply(wizard)
    assert _rows(wizard)["weight:initial_weight"]["applied"]
    moved = copy.deepcopy(DIFF)
    moved["used"] = 470.0
    moved["remaining"] = {"current": 530.0, "new": 542.0}
    moved["keep"]["used"] = {"used": 470.0, "left": 542.0, "blocked": None}
    moved["keep"]["left"] = {"used": 482.0, "left": 530.0, "blocked": None}
    _weights(wizard, diff=moved)
    wizard.evaluate("() => _wizLoadWeights(wizardState.spoolRows[0])")
    _ready(wizard)
    row = _rows(wizard)["weight:initial_weight"]
    assert not row["applied"], row
    # PIN UPDATED DELIBERATELY (66.10's picture walk, walk 1): the pick's own line.
    assert "Keeps its 470 g used, so 542 g left" in row["text"], row
    assert not [f for f in wizard.evaluate("() => (wizardState.spoolRows[0].offerFills || []).map((f) => f.id)")
                if f.startswith("weight:")]


# --- B3: weights taken back while the edit Save is out ---------------------------------

def test_the_rows_clear_while_the_save_is_out_takes_the_weights_back(wizard):  # noqa: F811
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight", "weight:spool_weight")
    _radio(wizard, "left").check()
    _apply(wizard)
    _apply_answer(wizard, LANDED_LEFT)
    _hold_save(wizard)
    _clear_row(wizard)
    _release_save(wizard, {"success": True, "spool_id": 57})
    assert _posted(wizard, APPLY_W) == []
    assert (_box(wizard, "wiz-spool-initial_weight"), _box(wizard, "wiz-spool-used")) == ("1000", "500")
    assert wizard.evaluate("window.__errors") == []


def test_another_qr_while_the_save_is_out_takes_the_first_qrs_weights_back(wizard):  # noqa: F811
    _open_scanned(wizard)
    _only(wizard, "weight:spool_weight")
    _apply(wizard)
    _apply_answer(wizard, TARE_LANDED)
    _hold_save(wizard)
    wizard.locator("[data-spool-row-idx='0'] input").fill(OTHER_QR)
    wizard.locator("[data-spool-row-idx='0'] input").press("Tab")
    wizard.wait_for_function("() => (wizardState.spoolRows[0] || {}).status !== 'pending'")
    _release_save(wizard, {"success": True, "spool_id": 57})
    assert _posted(wizard, APPLY_W) == []
    assert _box(wizard, "wiz-spool-empty_weight") == "186"


def test_a_weights_answer_says_nothing_on_another_qrs_list(wizard):  # noqa: F811
    """By the time the first QR's weights are answered, the row holds another QR's list (a
    new QR's link check puts it there: _wizSetOffer). The answer is about the first QR's
    weights, so its words never land on the second's list."""
    _open_scanned(wizard)
    _only(wizard, "weight:spool_weight")
    _apply(wizard)
    wizard.evaluate(HOLD, APPLY_W)
    wizard.evaluate("() => { window.wizardSubmit(); }")
    wizard.wait_for_function("(u) => !!(window.__held || {})[u]", arg=APPLY_W)
    other = dict(TEMPLATE, external_link=OTHER_CANONICAL)
    wizard.evaluate("(a) => { _wizSetOffer(wizardState.spoolRows[0], a[0], a[1]); }", [OTHER_CANONICAL, other])
    assert wizard.evaluate("() => wizardState.spoolRows[0].offer.key") == "17705/fff000aaa1"
    wizard.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY_W, {"status": "changed", "msg": TARE_CHANGED}])
    wizard.wait_for_function("() => wizardState.saving == null")
    wizard.wait_for_timeout(100)
    words = wizard.evaluate("() => wizardState.spoolRows[0].offer.words || ''")
    assert "190 g" not in words, words
    assert wizard.evaluate("window.__errors") == []


# --- B4: weights never compared are never said to match --------------------------------

def _no_offer(page, why):
    page.evaluate(RECORD_GETS)
    page.evaluate("(a) => { window.__answers[a[0]] = a[1]; }", [WEIGHTS, {"success": True, "offer": None, "why": why}])


def test_an_archived_spools_weights_are_never_said_to_match(wizard):  # noqa: F811
    _no_offer(wizard, "archived")
    _open(wizard, filament_extra=MATCHING_EXTRA, **MATCHING)
    _scan(wizard)
    _ready(wizard)
    text = _offer(wizard)["text"]
    assert "this spool's weights" not in text, text
    assert "archived" in text, text


def test_a_page_with_no_weights_never_says_the_spools_match(wizard):  # noqa: F811
    tpl = copy.deepcopy(TEMPLATE)
    tpl.pop("weight")
    tpl.pop("spool_weight")
    _weights(wizard)
    _open(wizard, template=tpl, filament_extra=MATCHING_EXTRA, **MATCHING)
    _scan(wizard)
    _ready(wizard)
    text = _offer(wizard)["text"]
    assert "this spool's weights" not in text, text
    assert "gives no weights" in text, text
    assert _weight_gets(wizard) == []


def test_weights_that_match_are_still_said_to(wizard):  # noqa: F811
    """Guard: compared and the same."""
    _no_offer(wizard, "same")
    _open(wizard, filament_extra=MATCHING_EXTRA, **MATCHING)
    _scan(wizard)
    _ready(wizard)
    assert "Prusament's values match this filament's and this spool's weights." in _offer(wizard)["text"]


# --- B5 / E1: a label scanned with the keyboard on a keep choice -------------------------

RECORD_SCANS = r"""() => {
    window.__scans = [];
    window.processScan = function (buf, source) { window.__scans.push([buf, source]); };
}"""


def _type(page, keys):
    for k in keys:
        page.keyboard.press(k)
        page.wait_for_timeout(10)
    page.wait_for_timeout(300)


def _with_accumulator(page):
    page.evaluate(RECORD_SCANS)
    page.add_script_tag(content=_accumulator())
    assert page.evaluate("window.__errors || []") == []


def test_a_label_scanned_on_edit_spools_keep_choice_reaches_the_scan_path(wizard):  # noqa: F811
    _open_scanned(wizard)
    _with_accumulator(wizard)
    _radio(wizard, "left").focus()
    _type(wizard, list("ID:58") + ["Enter"])
    assert [s[0] for s in wizard.evaluate("() => window.__scans")] == ["ID:58"]


def test_a_persons_keys_on_the_keep_choice_are_still_its_own(wizard):  # noqa: F811
    """Guard: the arrows choose, and a person's Enter scans nothing."""
    _open_scanned(wizard)
    _with_accumulator(wizard)
    _radio(wizard, "used").focus()
    _type(wizard, ["ArrowDown", "Enter"])
    assert wizard.evaluate("() => window.__scans") == []
    assert _radio(wizard, "left").is_checked()


def test_a_label_scanned_on_the_dashboards_keep_choice_reaches_the_scan_path(wiz):  # noqa: F811
    _open_matched(wiz, _res())
    _with_accumulator(wiz)
    _pm_radio(wiz, "left").focus()                 # shown by Change how… (66.10's picture walk)
    _type(wiz, list("ID:58") + ["Enter"])
    assert [s[0] for s in wiz.evaluate("() => window.__scans")] == ["ID:58"]


# --- B6: the weights post's failure line is escaped ------------------------------------

def test_the_weights_failure_line_is_escaped_in_the_activity_log(wizard):  # noqa: F811
    _open_scanned(wizard)
    _only(wizard, "weight:spool_weight")
    _apply(wizard)
    wizard.evaluate("() => { window.__logs = []; window.logClientEvent = (m, c) => window.__logs.push([m, c]); }")
    _apply_answer(wizard, {"status": "error",
                           "msg": "Spool #57's weights weren't changed: Spoolman refused it: <b>locked</b> & gone"})
    _save_n(wizard, 1)
    logs = wizard.evaluate("() => window.__logs")
    assert ["❌ Spool #57&#39;s weights weren&#39;t changed: Spoolman refused it: &lt;b&gt;locked&lt;/b&gt; &amp; gone",
            "ERROR"] in logs, logs


# --- E5: the total goes only when its box changed -----------------------------------------

def test_an_unchanged_total_isnt_sent(wizard):  # noqa: F811
    _open(wizard)
    _note(wizard)
    body = _save_n(wizard, 1)
    assert "initial_weight" not in body["spool_data"], body["spool_data"]
    assert body["spool_data"].get("comment") == "note", body["spool_data"]


def test_a_total_the_person_types_is_sent_once(wizard):  # noqa: F811
    _open(wizard)
    wizard.locator("#wiz-spool-initial_weight").fill("1050")
    assert _save_n(wizard, 1)["spool_data"].get("initial_weight") == 1050.0
    _note(wizard)
    body = _save_n(wizard, 2)
    assert "initial_weight" not in body["spool_data"], body["spool_data"]
