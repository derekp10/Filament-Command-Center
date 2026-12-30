"""Group 66.9 review round 6 (2026-11-26), the wizard half: R6W1-R6W5 and R6P2's wizard part.

  - R6W2 (orange, older than 66.9): CREATE INVENTORY (and SAVE CHANGES) came back on while a
    Save was out: a filament picked, a Spool row checked, the quantity changed, a type switched
    or a lock lifted ran a validator that never asked whether a Save was on its way, and a
    second press sent a second create carrying the first batch's rows (a Prusament QR's
    override included: two records held one QR). Now one Save at a time in a form:
    wizardSubmit starts no second one in a session that has one out, the validators keep that
    form's Save off meanwhile, and once it is over they decide the button again, in its own
    session only; every end of a Save leaves the button to them (a pending link check keeps it
    off), never setting it on blindly. A form opened since is a session of its own (Group
    64's UP5): its Save works whatever an older Save is doing, and `saving` (the opener's
    "The wizard is saving" guard) lasts until neither is out.
  - R6W1 (older than 66.9): a Save's 3 s step (the edit's "clear the status, free Save", an
    answered move's) fired after its Save: into the next wizard session (it wiped the
    opener's "Loading…" and freed Save on a form still loading, or wiped a Clone's "Location
    left blank" note) and under a Save sent after it. Each step now acts only for its own
    Save (a number) in its own session, wizardReset clears it, and an answered move writes
    nothing into a form opened since.
  - R6W3: the link row's words went stale at a later Save: "✗ Not linked" stayed after the
    QR's own link was typed back and saved, and (older) "🔗 Linked to this QR" stayed after a
    later Save wrote another Product Link. A settled row says again, at each landed Save,
    what the Product Link that Save sent makes of its QR.
  - R6W4: a "✗ Not linked" row took no deliberate re-scan of its QR (a hidden stop), and a
    dashboard scan of that QR was told "That QR is in the link box already: Save links Spool
    #57 to it.". The QR typed back into the box (a scan, a paste, the scanned-QR question's
    Link it) checks it again; such a row holds the QR "already" no more.
  - R6W5: round 5's `undone` guard (a ✕ that puts nothing back is no change) had no pin.
  - R6P2 (the wizard's part): a merge told with no record (a stale tell, or a settle read
    that failed) left the Vendor box naming the merged manufacturer over the kept one's id.

Hermetic, on the Group 58.5 wizard page (the 66.3 link-row page for the Edit Spool cases),
so it runs under --offline. Each case marked RED fails on ddd962e8 for the reason it names;
the rest pin a rule of this round (or, marked so, stand as controls).
"""
from __future__ import annotations

import pytest

from test_prusament_link_page_66_3 import CANONICAL, QR, ROW, TEMPLATE, _details, _open, _row, _scan, _value
from test_review1_linkrow_66 import HOLD_QUEUE
from test_review5_wizard_66_9 import (SPOOL_SAVED_FILAMENT_REFUSED, _hold_save, _release_save, _status,
                                      _type_comment)
from test_vendor_merge_page_66_9 import _save_n, _set_link
from test_wizard_label_status_58_5 import _save, wizard  # noqa: F401  (the fixture)
from test_wizard_price_mark_54_8 import _open_new_spool, wiz  # noqa: F401  (the fixture)
from test_wizard_vendor_66_1 import HIDDEN, SEARCH, _brand, _open_edit_with

EDIT = "/api/edit_spool_wizard"
CREATE = "/api/create_inventory_wizard"
PRODUCT = "#wiz-spool-product_url"
CLEAR = "[data-spool-row-idx='0'] .wiz-row-clear-btn"
PRUSA_PAGE = "https://www.prusa3d.com/product/prusament-pla-galaxy-black/"
QR_A = "https://prusament.com/spool/17705/aaa111aaa1"
QR_C = "https://prusament.com/spool/17705/ccc333ccc3"
CREATED = {"success": True, "created_spools": [58], "filament_id": 7}
LINKED_NONE = {"success": True, "spool_id": "17705", "spool_hash": "abc123def0", "spools": []}
# An edit whose other changes saved while its Location move asks first.
PARTIAL = {"success": False, "spool_saved": True, "location_moved": False,
           "location_result": {"status": "requires_confirm"}, "msg": "asks"}
TYPED_NOTE = "Saved with the 📄 Product Link you typed, so #57 isn't linked to this QR."
EMPTY_NOTE = "Saved with 📄 Product Link empty, so #57 isn't linked to this QR."

# A create held on its way: window.__createQ[n](answer) answers the n-th.
CREATE_HOLD = r"""() => {
    if (window.__createHold) return;
    window.__createHold = true;
    const base = window.fetch;
    window.__createQ = [];
    window.fetch = (url, opts) => {
        if (String(url).split('?')[0] === '/api/create_inventory_wizard') {
            window.__posts.push({ url: '/api/create_inventory_wizard', body: opts && opts.body ? JSON.parse(opts.body) : null });
            return new Promise((resolve) => { window.__createQ.push((ans) => resolve({ ok: true, status: 200,
                json: () => Promise.resolve(ans) })); });
        }
        return base(url, opts);
    };
}"""

# The next edit Save held (window.__holdNext = true): __answerSave(answer) answers it,
# __dropSave() fails it as a lost connection does.
SAVE_HOLD = r"""() => {
    if (window.__saveHold) return;
    window.__saveHold = true;
    const base = window.fetch;
    window.__holdNext = false;
    window.fetch = (url, opts) => {
        if (String(url).split('?')[0] === '/api/edit_spool_wizard' && window.__holdNext) {
            window.__holdNext = false;
            window.__posts.push({ url: '/api/edit_spool_wizard', body: opts && opts.body ? JSON.parse(opts.body) : null });
            return new Promise((resolve, reject) => {
                window.__answerSave = (ans) => resolve({ ok: true, status: 200, json: () => Promise.resolve(ans) });
                window.__dropSave = () => reject(new TypeError('Failed to fetch'));
            });
        }
        return base(url, opts);
    };
}"""


def _off(page):
    return page.evaluate("() => document.getElementById('btn-wiz-submit').disabled")


def _save_state(page):
    return page.evaluate("""() => ({ off: document.getElementById('btn-wiz-submit').disabled,
        status: document.getElementById('wiz-status-msg').innerText, saving: wizardState.saving })""")


def _posted(page, url):
    return page.evaluate("(u) => window.__posts.filter((p) => p.url === u).map((p) => p.body)", url)


def _add_scan(page, idx, url):
    """A Prusament QR into the Add wizard's Spool row `idx`, its lookup answered."""
    box = page.locator(f"[data-spool-row-idx='{idx}'] input")
    box.fill(url)
    box.press("Tab")
    page.wait_for_function("(i) => (wizardState.spoolRows[i] || {}).status === 'ok'", arg=idx)


def _held_create(wiz):
    """New Spool of filament #7, two Spool rows (QR A in the first), CREATE INVENTORY pressed
    and its create held on its way."""
    _open_new_spool(wiz)
    wiz.evaluate("(t) => { window.__answers['/api/external/search'] = { success: true, results: [t] }; }", TEMPLATE)
    wiz.evaluate("() => { const q = document.getElementById('wiz-spool-qty'); q.value = 2;"
                 " q.dispatchEvent(new Event('input', { bubbles: true })); }")
    wiz.wait_for_function("() => document.querySelectorAll('[data-spool-row-idx]').length === 2")
    _add_scan(wiz, 0, QR_A)
    wiz.evaluate(CREATE_HOLD)
    wiz.locator("#btn-wiz-submit").click()
    wiz.wait_for_function("() => window.__createQ.length === 1")
    st = _save_state(wiz)
    assert st["off"] is True and st["status"] == "Processing..." and st["saving"] is not None, st


def _check_held(page, url=QR):
    """A QR into Edit Spool's link row, its owner check held on its way: the row blocks Save."""
    page.evaluate("() => { window.__answers['/api/prusament/linked_spools'] = '__hold__'; }")
    page.locator(ROW).fill(url)
    page.locator(ROW).press("Tab")
    page.wait_for_function("() => (window.__heldQ['/api/prusament/linked_spools'] || []).length === 1"
                           " && wizardState.spoolRows[0].status === 'pending'")


def _check_answered(page):
    page.evaluate("(a) => window.__heldQ['/api/prusament/linked_spools'].shift()(a)", LINKED_NONE)
    page.wait_for_function("() => wizardState.spoolRows[0].status === 'linked-new'")


def _asking(page):
    """The edit's Location move asks first; its question is held (window.__nm: its options)."""
    page.evaluate("""(a) => { window.__nm = null;
        window.wizardEditLocationNotMoved = (data, opts) => { window.__nm = opts; return 'asking'; };
        window.__answers['/api/edit_spool_wizard'] = a; }""", PARTIAL)


def _spool(sid, location):
    d = _details()
    d["id"] = sid
    d["location"] = location
    return d


def _close_wizard(page):
    """The window closes with a Save still out (the harness's Bootstrap stand-in fires no
    events: its hide only takes the class away)."""
    page.evaluate("() => { wizardState.isDirty = false; document.getElementById('wizardModal').classList.remove('show'); }")


# --- R6W2: one Save at a time ---------------------------------------------------------------

ACTIONS = ["a filament picked", "a Spool row checked", "the quantity changed", "a type switched", "a lock lifted"]


@pytest.mark.parametrize("action", ACTIONS)
def test_create_stays_off_while_a_create_is_out_and_only_one_posts(wiz, action):  # noqa: F811
    """R6W2. RED: each of these turned CREATE INVENTORY back on under the create still out
    (wizardValidateSubmit, wizardSelectType's manual branch and _onDirty's lock-lift never
    asked), and a second press sent the first batch's rows again. ("A lock lifted": the
    dropdown rollback can put the post-create lock back while a Save is out; any change then
    lifts it.)"""
    _held_create(wiz)
    if action == "a filament picked":
        wiz.evaluate("""() => { const sel = document.getElementById('wiz-existing-results');
            sel.appendChild(new Option('Other PLA - Blue (ID: 8)', '8'));
            sel.value = '8'; sel.dispatchEvent(new Event('change', { bubbles: true })); }""")
        assert wiz.evaluate("() => String(wizardState.selectedFilamentId)") == "8"
    elif action == "a Spool row checked":
        _add_scan(wiz, 1, QR_C)                    # a forgotten QR scanned into the empty row
    elif action == "the quantity changed":
        wiz.evaluate("() => { const q = document.getElementById('wiz-spool-qty'); q.value = 3;"
                     " q.dispatchEvent(new Event('input', { bubbles: true })); }")
        assert wiz.evaluate("() => document.querySelectorAll('[data-spool-row-idx]').length") == 3
    elif action == "a type switched":
        for card in ("manual", "external", "existing"):
            wiz.locator(f"#btn-type-{card}").click()
            assert _off(wiz) is True, card
    else:
        wiz.evaluate("() => { wizardState.lockedAfterSuccess = true; }")
        _type_comment(wiz, "the next spool")
        assert wiz.evaluate("() => wizardState.lockedAfterSuccess") is False
    assert _off(wiz) is True, (action, _save_state(wiz))
    wiz.evaluate("() => { window.wizardSubmit(); }")      # a press that reaches it all the same
    wiz.wait_for_timeout(150)
    assert len(_posted(wiz, CREATE)) == 1
    wiz.evaluate("(a) => window.__createQ[0](a)", CREATED)
    wiz.wait_for_function("() => wizardState.saving == null")
    assert len(_posted(wiz, CREATE)) == 1
    assert _off(wiz) is True                         # it landed: locked until a change
    assert wiz.evaluate("window.__errors") == []


def test_a_second_press_while_a_save_is_out_does_nothing(wiz):  # noqa: F811
    """R6W2 (wizardSubmit's own rule, beside the button's). RED: each call sent another
    create, and the first one's end cleared `saving` under the second."""
    _held_create(wiz)
    wiz.evaluate("() => { window.wizardSubmit(); window.wizardSubmit(); }")
    wiz.wait_for_timeout(150)
    assert len(_posted(wiz, CREATE)) == 1
    st = _save_state(wiz)
    assert st["off"] is True and st["status"] == "Processing..." and st["saving"] is not None, st
    wiz.evaluate("(a) => window.__createQ[0](a)", CREATED)
    wiz.wait_for_function("() => wizardState.saving == null")
    assert len(_posted(wiz, CREATE)) == 1


def test_a_qr_checked_while_an_edit_save_is_out_leaves_save_changes_off(wizard):  # noqa: F811
    """R6W2 in Edit Spool (R6W1's scenario (b) starts here). RED: the link check turned SAVE
    CHANGES back on, and a second press went out under the first. Once the Save is over the
    validators free it (the link waits for the next Save)."""
    _open(wizard)
    _type_comment(wizard, "a note")
    _hold_save(wizard)
    assert _off(wizard) is True
    _scan(wizard)
    assert _row(wizard)["status"] == "linked-new"
    assert _off(wizard) is True
    wizard.evaluate("() => { window.wizardSubmit(); }")
    wizard.wait_for_timeout(150)
    assert len(_posted(wizard, EDIT)) == 1
    _release_save(wizard)
    assert len(_posted(wizard, EDIT)) == 1
    assert _off(wizard) is False


ENDS = ["refused at its start", "the picker closed", "a suggested choice refused", "an error answer",
        "no answer", "landed", "an answered move", "a move not made"]


@pytest.mark.parametrize("end", ENDS)
def test_every_end_of_a_save_leaves_the_button_to_the_validators(wizard, end):  # noqa: F811
    """R6W2: the button at a Save's end (and at its 3 s step) is decided by the validators.
    RED: each end set it on blindly while a link check was still on its way, a check that
    blocks Save (a press then was refused with "still being checked"). It comes on once the
    check is answered."""
    _open(wizard)
    wizard.evaluate(HOLD_QUEUE)
    wizard.evaluate(SAVE_HOLD)
    _type_comment(wizard, "a note")
    if end == "refused at its start":
        _check_held(wizard)
        wizard.evaluate("() => { window.wizardSubmit(); }")
        wizard.wait_for_function("() => wizardState.saving == null")
        assert "still being checked" in _status(wizard)
    elif end == "the picker closed":
        wizard.evaluate("""() => { window.wizardSaveNeedsPicker = () => true;
            window.wizardLocationPicked = () => new Promise((r) => { window.__pick = r; });
            window.wizardSubmit(); }""")
        wizard.wait_for_function("() => typeof window.__pick === 'function'")
        _check_held(wizard)
        wizard.evaluate("() => window.__pick({ outcome: 'cancelled' })")
        wizard.wait_for_function("() => wizardState.saving == null")
        assert _status(wizard).startswith("Nothing was saved")
    elif end == "a suggested choice refused":
        wizard.evaluate("""() => { window.wizardCommitSuggestedChoices = () => new Promise((r) => { window.__commit = r; });
            window.wizardSubmit(); }""")
        wizard.wait_for_function("() => typeof window.__commit === 'function'")
        _check_held(wizard)
        wizard.evaluate("() => window.__commit(false)")
        wizard.wait_for_function("() => wizardState.saving == null")
    elif end in ("an error answer", "no answer", "landed"):
        wizard.evaluate("() => { window.__holdNext = true; window.wizardSubmit(); }")
        wizard.wait_for_function("() => typeof window.__answerSave === 'function'")
        _check_held(wizard)
        if end == "an error answer":
            wizard.evaluate("() => window.__answerSave({ success: false, msg: 'nope' })")
        elif end == "no answer":
            wizard.evaluate("() => window.__dropSave()")
        else:
            wizard.evaluate("() => window.__answerSave({ success: true, spool_id: 57 })")
        wizard.wait_for_function("() => wizardState.saving == null")
        if end == "landed":
            assert _status(wizard) == "Success! Spool Updated."
            wizard.wait_for_timeout(3300)          # past its 3 s step
    else:
        _asking(wizard)
        _save_n(wizard, 1)
        assert wizard.evaluate("() => !!window.__nm")
        _check_held(wizard)
        wizard.evaluate("(o) => window.__nm.onDone(o, {}, {})", "moved" if end == "an answered move" else "cancelled")
        if end == "an answered move":
            wizard.wait_for_timeout(3300)          # past its 3 s step
    assert _off(wizard) is True, (end, _status(wizard))
    _check_answered(wizard)
    assert _off(wizard) is False, end
    assert wizard.evaluate("window.__errors") == []


# Every edit Save held on its way: window.__saveQ[n](answer) answers the n-th.
SAVE_QUEUE = r"""() => {
    if (window.__saveQueued) return;
    window.__saveQueued = true;
    const base = window.fetch;
    window.__saveQ = [];
    window.fetch = (url, opts) => {
        if (String(url).split('?')[0] === '/api/edit_spool_wizard') {
            window.__posts.push({ url: '/api/edit_spool_wizard', body: opts && opts.body ? JSON.parse(opts.body) : null });
            return new Promise((resolve) => { window.__saveQ.push((ans) => resolve({ ok: true, status: 200,
                json: () => Promise.resolve(ans) })); });
        }
        return base(url, opts);
    };
}"""


def _hold_first_save_with_a_held_button(page):
    """#57's Save held on its way, a QR checked meanwhile (its validators keep that form's
    Save off and note it), then the window closed (its Save still out)."""
    _open(page)
    page.evaluate(SAVE_HOLD)
    _type_comment(page, "a note")
    page.evaluate("() => { window.__holdNext = true; window.wizardSubmit(); }")
    page.wait_for_function("() => typeof window.__answerSave === 'function'")
    _scan(page)
    assert _off(page) is True
    _close_wizard(page)


def test_a_form_opened_since_saves_on_its_own_and_saving_lasts_until_both_are_over(wizard):  # noqa: F811
    """R6W2's limits: one Save at a time in a form. A form opened since is a session of its own
    (Group 64's UP5 and VP1-VP4 pins need its Save to work): its Save goes out whatever #57's is
    doing. `saving`, the opener's "The wizard is saving" guard, lasts until neither is out.
    RED: #58's Save ending first cleared `saving` while #57's was still out, so the open went
    ahead over the window."""
    _open(wizard)
    wizard.evaluate(SAVE_QUEUE)
    _type_comment(wizard, "a note")
    wizard.locator("#btn-wiz-submit").click()
    wizard.wait_for_function("() => window.__saveQ.length === 1")
    _close_wizard(wizard)
    wizard.evaluate("(d) => { window.__answers['/api/spool_details'] = d; }", _spool(58, "SHELF-1"))
    wizard.evaluate("() => { window.openEditWizard(58); }")
    wizard.wait_for_function("() => document.getElementById('wiz-status-msg').innerText === 'Editing Spool #58.'")
    _scan(wizard)                                    # #58's validators run while #57's Save is out
    assert _row(wizard)["status"] == "linked-new"
    assert _off(wizard) is False
    _type_comment(wizard, "58's note")
    wizard.locator("#btn-wiz-submit").click()
    wizard.wait_for_function("() => window.__saveQ.length === 2")
    assert [b["spool_id"] for b in _posted(wizard, EDIT)] == [57, 58]
    wizard.evaluate("() => window.__saveQ[1]({ success: true, spool_id: 58 })")
    wizard.wait_for_function("() => document.getElementById('wiz-status-msg').innerText === 'Success! Spool Updated.'")
    assert wizard.evaluate("() => wizardState.saving != null")          # #57's is still out
    session = wizard.evaluate("() => wizardState.session")
    assert wizard.evaluate("() => window.openWizardModal()") is False
    assert wizard.evaluate("() => wizardState.session") == session
    wizard.evaluate("() => window.__saveQ[0]({ success: true, spool_id: 57 })")
    wizard.wait_for_function("() => wizardState.saving == null")
    assert wizard.evaluate("window.__errors") == []


@pytest.mark.parametrize("opener", ["openEditWizard(58)", "openCloneWizard(58)", "openNewSpoolFromFilamentWizard(7)"])
def test_a_save_landing_while_the_next_wizard_loads_leaves_its_save_off(wizard, opener):  # noqa: F811
    """R6W2: a Save that ends decides the button again in its own form only. The next wizard,
    still loading, is its opener's (the validators would free Save on its blank form: R6W1's
    harm by another way). RED on ddd962e8 at its first step (the QR check freed #57's Save
    under its Save); what it pins after that is this round's own-session rule."""
    words = {"openEditWizard(58)": "Loading spool data for edit...", "openCloneWizard(58)": "Cloning spool data...",
             "openNewSpoolFromFilamentWizard(7)": "Loading filament data..."}[opener]
    _hold_first_save_with_a_held_button(wizard)
    wizard.evaluate(HOLD_QUEUE)
    wizard.evaluate("""() => { window.__answers['/api/spool_details'] = '__hold__';
        window.__answers['/api/filament_details'] = '__hold__'; }""")
    wizard.evaluate(f"() => {{ window.{opener}; }}")
    wizard.wait_for_function("(w) => document.getElementById('wiz-status-msg').innerText === w", arg=words)
    wizard.evaluate("() => window.__answerSave({ success: true, spool_id: 57 })")
    wizard.wait_for_function("() => wizardState.saving == null")
    assert (_status(wizard), _off(wizard)) == (words, True)


def test_a_save_landing_after_the_next_wizards_load_failed_leaves_its_save_off(wizard):  # noqa: F811
    """R6W2: the same own-session rule over a form that failed to load ("Couldn't copy spool
    #58…", Save off). RED on ddd962e8 at its first step, as the case above."""
    _hold_first_save_with_a_held_button(wizard)
    wizard.evaluate("() => { window.__answers['/api/spool_details'] = { success: false }; }")
    wizard.evaluate("() => { window.openCloneWizard(58); }")
    wizard.wait_for_function("() => document.getElementById('wiz-status-msg').innerText === "
                             "\"Couldn't copy spool #58: close this window and try again.\"")
    assert _off(wizard) is True
    wizard.evaluate("() => window.__answerSave({ success: true, spool_id: 57 })")
    wizard.wait_for_function("() => wizardState.saving == null")
    assert _off(wizard) is True


# --- R6W1: a Save's 3 s step is its own -------------------------------------------------------

LOADING = {
    "openEditWizard(58)": "Loading spool data for edit...",
    "openCloneWizard(58)": "Cloning spool data...",
    "openNewSpoolFromFilamentWizard(7)": "Loading filament data...",
}


@pytest.mark.parametrize("opener", list(LOADING))
def test_an_edit_saves_step_never_reaches_the_next_wizard(wizard, opener):  # noqa: F811
    """R6W1 (a). RED: 3 s after the Save its step wiped the opener's words and turned Save on
    over the still blank form (a press created an "Unknown" filament and spool)."""
    _open(wizard)
    _type_comment(wizard, "a note")
    _save_n(wizard, 1)
    assert _status(wizard) == "Success! Spool Updated."
    wizard.evaluate(HOLD_QUEUE)
    wizard.evaluate("""() => { window.__answers['/api/spool_details'] = '__hold__';
        window.__answers['/api/filament_details'] = '__hold__'; }""")
    s0 = wizard.evaluate("() => wizardState.session")
    wizard.evaluate(f"() => {{ window.{opener}; }}")           # the person opens the next one at once
    wizard.wait_for_function("(s) => wizardState.session > s", arg=s0)
    wizard.wait_for_function("(w) => document.getElementById('wiz-status-msg').innerText === w", arg=LOADING[opener])
    wizard.wait_for_timeout(3300)
    assert (_status(wizard), _off(wizard)) == (LOADING[opener], True)


def test_a_clone_opened_right_after_an_edit_save_keeps_its_location_note(wizard):  # noqa: F811
    """R6W1 (a), the likelier harm (the verifier's). RED: the edit's step wiped "Location left
    blank: #58 is on XL-1, so pick where the copy goes."."""
    _open(wizard)
    _type_comment(wizard, "a note")
    _save_n(wizard, 1)
    wizard.evaluate("""(d) => { window.__answers['/api/spool_details'] = d;
        window.__answers['/api/locations'] = [{ LocationID: 'SHELF-1', Name: 'Shelf', Type: 'Section' },
            { LocationID: 'XL-1', Name: 'XL-1', Type: 'Tool Head' }]; }""", _spool(58, "XL-1"))
    wizard.evaluate("() => { window.openCloneWizard(58); }")
    wizard.wait_for_function("() => /Location left blank/.test(document.getElementById('wiz-status-msg').innerText)")
    wizard.wait_for_timeout(3300)
    assert "Location left blank: #58 is on XL-1, so pick where the copy goes." in _status(wizard)


def _form(page):
    return page.evaluate("""() => [document.getElementById('wiz-spool-location').value, wizardState.editSpoolLocation,
        wizardState.isDirty, document.getElementById('wiz-status-msg').innerText,
        document.getElementById('btn-wiz-submit').disabled]""")


def test_an_answered_move_after_the_next_spool_opened_leaves_its_form_alone(wizard):  # noqa: F811
    """R6W1 (the verifier's step 4, the reviewer's extra repro). RED: #57's move, answered
    after #58 was opened, wrote XL-1 into #58's Location (its next Save moved #58 there),
    marked it changed and said "Success! Spool Updated.", then its 3 s step wiped that."""
    wizard.evaluate("""() => { window.__answers['/api/locations'] = [{ LocationID: 'SHELF-1', Name: 'Shelf', Type: 'Section' },
        { LocationID: 'SHELF-2', Name: 'Shelf 2', Type: 'Section' }, { LocationID: 'XL-1', Name: 'XL-1', Type: 'Tool Head' }]; }""")
    _open(wizard)                                    # #57 at SHELF-1
    _asking(wizard)
    _type_comment(wizard, "a note")
    _save_n(wizard, 1)                               # the move asks; the question is up
    assert wizard.evaluate("() => !!window.__nm")
    wizard.evaluate("""(d) => { window.__answers['/api/spool_details'] = d;
        window.__answers['/api/edit_spool_wizard'] = { success: true, spool_id: 58 }; }""", _spool(58, "SHELF-2"))
    s0 = wizard.evaluate("() => wizardState.session")
    wizard.evaluate("() => { wizardState.isDirty = false; window.openEditWizard(58); }")
    wizard.wait_for_function("(s) => wizardState.session > s && wizardState.editSpoolId === 58"
                             " && document.getElementById('wiz-status-msg').innerText === 'Editing Spool #58.'", arg=s0)
    before = _form(wizard)
    assert before[0] == "SHELF-2" and before[2] is False and before[4] is False, before
    wizard.evaluate("() => window.__nm.onDone('moved', { auto_deployed_to: 'XL-1' }, {})")   # #57's replay lands now
    assert _form(wizard) == before
    wizard.wait_for_timeout(3300)
    assert _form(wizard) == before
    assert _save_n(wizard, 2)["spool_data"]["location"] == "SHELF-2"


def test_an_answered_moves_step_never_acts_under_a_later_save(wizard):  # noqa: F811
    """R6W1 (b), the order a Save's own clear can't see: the first Save's move question is
    answered after a later Save went out. RED: "Success! Spool Updated." replaced the later
    Save's "Processing…" at once, and its 3 s step freed Save under it."""
    _open(wizard)
    wizard.evaluate(SAVE_HOLD)
    _asking(wizard)
    _type_comment(wizard, "a note")
    _save_n(wizard, 1)                               # the move asks
    _type_comment(wizard, "more")
    wizard.evaluate("() => { window.__holdNext = true; window.wizardSubmit(); }")   # a script's Save, the question still up
    wizard.wait_for_function("() => typeof window.__answerSave === 'function'")
    during = (_status(wizard), _off(wizard))
    assert during == ("Processing...", True)
    wizard.evaluate("() => window.__nm.onDone('moved', {}, {})")
    assert (_status(wizard), _off(wizard)) == during
    wizard.wait_for_timeout(3300)
    assert (_status(wizard), _off(wizard)) == during
    assert wizard.evaluate("() => wizardState.saving != null")
    wizard.evaluate("() => window.__answerSave({ success: true, spool_id: 57 })")
    wizard.wait_for_function("() => wizardState.saving == null")


# --- R6W3: a settled link row follows each later Save -----------------------------------------

SECOND_ANSWERS = [{"success": True, "spool_id": 57}, SPOOL_SAVED_FILAMENT_REFUSED]
SECOND_IDS = ["landed", "spool saved, filament refused"]


@pytest.mark.parametrize("answer", SECOND_ANSWERS, ids=SECOND_IDS)
def test_not_linked_reads_linked_once_the_qrs_own_link_is_typed_back_and_saved(wizard, answer):  # noqa: F811
    """R6W3, both callers. RED: the row kept "✗ Not linked" and its note, though the Save
    wrote the QR's link (a dashboard scan finds the spool by it)."""
    _open(wizard)
    _scan(wizard)
    _set_link(wizard, PRUSA_PAGE)
    _save_n(wizard, 1)
    assert _row(wizard)["badge"].startswith("✗ Not linked")
    _set_link(wizard, CANONICAL)                     # typed (or pasted) back
    wizard.evaluate("(a) => { window.__answers['/api/edit_spool_wizard'] = a; }", answer)
    assert _save_n(wizard, 2)["spool_data"]["extra"]["product_url"] == CANONICAL
    row = _row(wizard)
    assert row["status"] == "linked" and row["badge"].startswith("🔗 Linked to this QR"), row
    assert row["note"] == "" and not row["noteShown"], row
    assert wizard.evaluate("() => !!wizardState.spoolRows[0].unlinked") is False


@pytest.mark.parametrize("answer", SECOND_ANSWERS, ids=SECOND_IDS)
def test_linked_reads_not_linked_once_another_product_link_is_saved(wizard, answer):  # noqa: F811
    """R6W3 (older, 66.3), both callers. RED: "🔗 Linked to this QR" stayed after a Save wrote
    another Product Link. Its unchanged text is then checked no more, as round 5's is."""
    _open(wizard)
    _scan(wizard)
    _save_n(wizard, 1)
    assert _row(wizard)["badge"].startswith("🔗 Linked to this QR")
    _set_link(wizard, PRUSA_PAGE)
    wizard.evaluate("(a) => { window.__answers['/api/edit_spool_wizard'] = a; }", answer)
    assert _save_n(wizard, 2)["spool_data"]["extra"]["product_url"] == PRUSA_PAGE
    row = _row(wizard)
    assert row["status"] == "refused" and row["badge"].startswith("✗ Not linked"), row
    assert row["note"] == TYPED_NOTE and row["noteShown"], row
    wizard.locator(ROW).focus()
    wizard.locator(ROW).press("Tab")
    wizard.wait_for_timeout(600)
    assert _row(wizard)["status"] == "refused" and _value(wizard, PRODUCT) == PRUSA_PAGE


def test_not_linkeds_words_follow_what_a_later_save_sent(wizard):  # noqa: F811
    """R6W3: emptied, then a page typed and saved: the note says what is saved now. RED:
    "Saved with 📄 Product Link empty" stayed."""
    _open(wizard)
    _scan(wizard)
    _set_link(wizard, "")
    _save_n(wizard, 1)
    assert _row(wizard)["note"] == EMPTY_NOTE
    _set_link(wizard, PRUSA_PAGE)
    _save_n(wizard, 2)
    row = _row(wizard)
    assert row["badge"].startswith("✗ Not linked") and row["note"] == TYPED_NOTE, row


@pytest.mark.parametrize("how", ["another spool holds it", "the spool's own link holds it"])
def test_a_checks_own_answer_stays_as_it_was_at_a_later_save(wizard, how):  # noqa: F811
    """R6W3's limits (controls, green on ddd962e8 too): a check's own refusal is no "Not
    linked" and stays; a row the spool's own link holds still reads "Already linked"."""
    if how == "another spool holds it":
        _open(wizard, owners=[{"id": 60, "display": "#60 Galaxy Black", "archived": False}])
    else:
        _open(wizard, spool_extra={"product_url": "https://prusament.com/spool/?spoolId=abc123def0"})
    _scan(wizard)
    before = _row(wizard)
    assert before["status"] == ("refused" if how == "another spool holds it" else "linked"), before
    _type_comment(wizard, "a note")
    _save_n(wizard, 1)
    assert _row(wizard) == before


# --- R6W4: a "Not linked" row takes its QR again ------------------------------------------------

def test_after_not_linked_the_qr_scanned_into_the_row_again_links_it(wizard):  # noqa: F811
    """R6W4 (the verifier's pin). A Tab through the row still checks nothing (round 5); the QR
    scanned over its selected text is a deliberate re-scan. RED: nothing happened and nothing
    was said (only ✕ and then a new scan linked it)."""
    _open(wizard)
    _scan(wizard)
    _set_link(wizard, "")
    _save_n(wizard, 1)
    assert _row(wizard)["badge"].startswith("✗ Not linked")
    box = wizard.locator(ROW)
    box.focus()
    box.press("Tab")
    wizard.wait_for_timeout(600)
    assert _row(wizard)["status"] == "refused" and _value(wizard, PRODUCT) == ""
    box.focus()
    wizard.keyboard.press("Control+a")
    wizard.keyboard.type(QR, delay=5)                # the scanner types the QR over the selection
    wizard.keyboard.press("Enter")
    wizard.wait_for_function("() => wizardState.spoolRows[0].status === 'linked-new'", timeout=5000)
    assert _row(wizard)["badge"].startswith("🔗 Links at Save")
    assert _value(wizard, PRODUCT) == CANONICAL


def test_a_label_scanned_into_a_not_linked_rows_box_links_nothing(wizard):  # noqa: F811
    """R6W4's limit: only the row's own QR typed back counts. A label scanned into its box goes
    on as a scan and the box is put back with no `input` event, so a Tab after it still checks
    nothing. (Clearing the mark on any `input` would have filled the emptied Product Link here.)
    Holds on ddd962e8 too (no `input` cleared the mark there): it pins this round's rule."""
    _open(wizard)
    _scan(wizard)
    _set_link(wizard, "")
    _save_n(wizard, 1)
    box = wizard.locator(ROW)
    box.focus()
    wizard.keyboard.press("Control+a")
    wizard.keyboard.type("ID:57", delay=5)
    wizard.keyboard.press("Enter")
    wizard.wait_for_timeout(300)
    assert _value(wizard, ROW) == QR                 # the label went on; the box is as it was
    box.focus()
    box.press("Tab")
    wizard.wait_for_timeout(600)
    assert _row(wizard)["status"] == "refused" and _value(wizard, PRODUCT) == ""


def test_after_not_linked_a_dashboard_scan_of_its_qr_is_asked_about_and_link_it_links(wizard):  # noqa: F811
    """R6W4. RED: wizardTakePrusamentLink answered {already: 0}, so the dashboard said "That QR
    is in the link box already: Save links Spool #57 to it." (a Save links nothing); and the
    scanned-QR question's Link it changed nothing (the row's early return)."""
    _open(wizard)
    _scan(wizard)
    _set_link(wizard, "")
    _save_n(wizard, 1)
    assert _row(wizard)["badge"].startswith("✗ Not linked")
    assert wizard.evaluate("(u) => window.wizardTakePrusamentLink(u)", QR) is False
    wizard.evaluate("(u) => { window.wizardAskQrInEdit(u); }", QR)   # what the dashboard then asks
    wizard.locator("#fcc-wiz-qr-link").click()
    wizard.wait_for_function("() => wizardState.spoolRows[0].status === 'linked-new'")
    assert _value(wizard, PRODUCT) == CANONICAL


def test_a_row_that_links_at_save_still_holds_its_qr(wizard):  # noqa: F811
    """R6W4's limit (a control, green on ddd962e8 too): the QR being linked, read again on the
    dashboard, is said and nothing more (review round 1, R5-03)."""
    _open(wizard)
    _scan(wizard)
    assert _row(wizard)["status"] == "linked-new"
    assert wizard.evaluate("(u) => window.wizardTakePrusamentLink(u)", QR) == {"already": 0}


# --- R6W5: a ✕ that puts nothing back is no change ------------------------------------------------

@pytest.mark.parametrize("how", ["linked", "not linked"])
def test_a_clear_on_a_row_a_save_settled_changes_nothing(wizard, how):  # noqa: F811
    """R6W5 (round 5's `undone` guard in _wizUndoLink). Killed by its mutant (a change marked
    on every call): the form read as changed over nothing, so a close asked "Unsaved
    Changes"."""
    _open(wizard)
    _scan(wizard)
    if how == "not linked":
        _set_link(wizard, PRUSA_PAGE)
    _save_n(wizard, 1)
    settled = "linked" if how == "linked" else "refused"
    assert wizard.evaluate("() => [wizardState.isDirty, wizardState.spoolRows[0].status]") == [False, settled]
    wizard.locator(CLEAR).click()
    wizard.wait_for_timeout(60)
    assert wizard.evaluate("() => [wizardState.isDirty, wizardState.spoolRows[0].status]") == [False, "empty"]


# --- R6P2 (the wizard's part): a merge told with no record ----------------------------------------

@pytest.mark.parametrize("stale", [True, False], ids=["stale tell", "settle read failed"])
def test_a_merge_told_with_no_record_names_the_kept_manufacturer(wiz, stale):  # noqa: F811
    """R6P2. RED: the Vendor box kept "Overture" over the kept id 4, and a filament record the
    wizard read kept Overture's fields under id 4. Its Save sends no manufacturer change."""
    _open_edit_with(wiz, {"success": True, "vendors": [_brand(2, "Overture", 200), _brand(4, "Sunlu", 167)]})
    assert (_value(wiz, SEARCH), _value(wiz, HIDDEN)) == ("Overture", "2")
    wiz.evaluate("""() => { wizardState.existingFilaments = [{ id: 7, name: 'Red', material: 'PLA',
        vendor: { id: 2, name: 'Overture', empty_spool_weight: 200 } }];
        window.__answers['/api/external/vendors'] = { success: false, msg: 'Spoolman did not answer' }; }""")
    detail = {"from": "2", "into": "4", "vendor": None, "moved": [7]}
    if stale:
        detail["stale"] = True
    wiz.evaluate("(d) => document.dispatchEvent(new CustomEvent('vendor:merged', { detail: d }))", detail)
    wiz.wait_for_timeout(300)
    assert (_value(wiz, SEARCH), _value(wiz, HIDDEN)) == ("Sunlu", "4")
    vendor = wiz.evaluate("() => wizardState.existingFilaments[0].vendor")
    assert (vendor["id"], vendor["name"], vendor.get("empty_spool_weight")) == (4, "Sunlu", 167), vendor
    assert _save(wiz, EDIT)["filament_data"].get("vendor_id") is None
