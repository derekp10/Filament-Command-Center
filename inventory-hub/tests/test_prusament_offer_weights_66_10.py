"""Group 66.10, call 1 (Derek, 2026-12-05): Edit Spool's list of Prusament's values offers the
spool's own weights, with the used-weight rule (c).

The list offers Prusament's spool total and empty spool weight for THIS spool, as the
server works them out for the spool as Spoolman has it now (GET
/api/spool/prusament_weights, the dashboard scan's diff): a figure the spool has none of its
own (blank, or one it inherits from its filament or maker: the row says "186 g ↩ from
filament") a ticked fill, one of its own that differs an unticked overwrite. A total change
shows both keeps on its row, "Keep 500 g used: 512 g left" / "Keep 500 g left: 512 g used",
starting on the server's choice (the grams left only after a scale reading whose grams left
still stand, else the used grams: Group 66.10 review, A1) and saying why. They never go into the form's boxes (a total
sent with the form's used weight can be older than a print charged since the window
opened): "Put ticked values in the form" keeps them on the row, and once SAVE CHANGES lands
they go to /api/spool/prusament_apply_weights, which reads the spool again; the Save waits
for that answer (a second Save would send the form's old total over them). Then the form's
weight boxes show what it wrote, so the next Save sends nothing back, and the list reads
the spool again. A spool whose total or empty weight changed since is said, nothing
written.

What can't be confirmed is never sent as old figures: any answer but a landed write reads
the spool back into the boxes (the edit Save sent the total as drawn, and still sends an own
empty weight so, so a write whose answer was lost was undone by the next Save; since the
review's E5 the total goes only when its box changed), and when that read fails too, the
next Save leaves out each weight box still showing what it showed. A failed
read of the list keeps what waits for Save (it was dropped, so it never went again) and says
so beside the rows, and a total neither keep can take says why (the server's `blocked`).

Derek: "We should make sure we don't overwrite the existing used filament if for some
reason it was assumed to just be a base 1kg".

Hermetic, on the list's harness (test_prusament_offer_66_10.py), under --offline. Base
proof: on 63981f00 16 of the 17 cases fail (no weight rows); the other holds that no row is
drawn when the weights match. On the finished code with the read-back, the failed-read
rule, its line and the refused-total line taken back out (a copy), exactly the 6 cases
that test them fail: a spool that changed since, a read that fails, a write FCC couldn't
confirm, no read-back, and the two refused-total cases.
"""
from __future__ import annotations

import copy

import pytest

from test_prusament_offer_66_10 import CANONICAL, HOLD, TEMPLATE, _apply, _clear_row, _details, _offer, _open, _scan
from test_vendor_merge_page_66_9 import _save_n
from test_wizard_label_status_58_5 import wizard  # noqa: F401  (the fixture)

EDIT = "/api/edit_spool_wizard"
WEIGHTS = "/api/spool/prusament_weights"
APPLY_W = "/api/spool/prusament_apply_weights"

# The spool of the list's harness: 1000 g total, 500 g used, no empty weight of its own (its
# filament's is 186 g); Prusament's page says 1012 g and 193 g.
DIFF = {
    "updates": {"initial_weight": 1012.0, "spool_weight": 193.0},
    "rows": [{"key": "initial_weight", "label": "Total (net)", "current": 1000.0, "scanned": 1012.0, "from": "spool"},
             {"key": "spool_weight", "label": "Empty spool (tare)", "current": 186.0, "scanned": 193.0,
              "from": "filament"}],
    "used": 500.0,
    "remaining": {"current": 500.0, "new": 512.0},
    "blocked": None,
    "keep": {"default": "used", "weighed": None,
             "used": {"used": 500.0, "left": 512.0, "blocked": None},
             "left": {"used": 512.0, "left": 500.0, "blocked": None}},
}


# Every GET with its query (the harness keeps POSTs only, COUNT_GETS paths only).
RECORD_GETS = r"""() => {
    if (window.__fullGets) return;
    window.__fullGets = [];
    const orig = window.fetch;
    window.fetch = function (url, opts) {
        if (((opts && opts.method) || 'GET') === 'GET') window.__fullGets.push(String(url));
        return orig(url, opts);
    };
}"""


def _weights(page, diff=None, ok=True, msg=None):
    page.evaluate(RECORD_GETS)
    answer = {"success": True, "offer": copy.deepcopy(DIFF if diff is None else diff)} if ok \
        else {"success": False, "msg": msg or "Couldn't read Spool #57 from Spoolman, so its weights can't be compared. Try again in a moment."}
    page.evaluate("(a) => { window.__answers[a[0]] = a[1]; }", [WEIGHTS, answer])


def _ready(page):
    page.wait_for_function("() => { const o = (wizardState.spoolRows[0] || {}).offer;"
                           " return !!o && o.state === 'ready' && !!o.weights && o.weights.state !== 'loading'; }")
    page.wait_for_timeout(30)


def _open_scanned(page, diff=None):
    _weights(page, diff)
    _open(page)
    _scan(page)
    _ready(page)


def _rows(page):
    return {r["key"]: r for r in _offer(page)["rows"]}


def _weight_gets(page):
    return page.evaluate("(u) => (window.__fullGets || []).filter((f) => f.split('?')[0] === u)", WEIGHTS)


def _only(page, *keys):
    page.evaluate("""(keys) => document.querySelectorAll('#wiz-spool-prusa-offer [data-offer-row]').forEach((r) => {
        const cb = r.querySelector('input[type=checkbox]');
        if (!cb) return;
        const want = keys.includes(r.getAttribute('data-offer-row'));
        if (cb.checked !== want) cb.click();
    })""", list(keys))


KEEP_CHANGE = "#wiz-spool-prusa-offer [data-offer-keep-change]"


def _keeps(page):
    """Change how… pressed, when the row shows FCC's pick alone (66.10's picture walk, walk 1:
    the two keeps show only then), as a pointer's click: the list takes no key's click for
    700 ms after a button press there (review of Group 66.10, KB1), so a test that pressed
    one just before would lose a key's. The shield its press leaves is waited out."""
    if page.evaluate("(s) => { const b = document.querySelector(s); if (!b) return false;"
                     " b.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1 }));"
                     " return true; }", KEEP_CHANGE):
        page.wait_for_selector("#wiz-spool-prusa-offer input[name='wiz-prusa-keep']")
        page.wait_for_timeout(750)


def _radio(page, value):
    _keeps(page)
    return page.locator(f"#wiz-spool-prusa-offer input[name='wiz-prusa-keep'][value='{value}']")


def _box(page, box_id):
    return page.locator(f"#{box_id}").input_value()


def _posted(page, url):
    return page.evaluate("(u) => window.__posts.filter((p) => p.url === u).map((p) => p.body)", url)


def _apply_answer(page, answer):
    page.evaluate("(a) => { window.__answers[a[0]] = a[1]; }", [APPLY_W, answer])


LANDED_LEFT = {"status": "success", "updates": {"initial_weight": 1012.0, "spool_weight": 193.0, "used_weight": 512.0},
               "keep": "left", "used": 512.0, "left": 500.0}

# A write whose answer Spoolman lost, and FCC's read back after it failed too (the route's
# _pm_weights_not_written): it may have landed.
NO_ANSWER = {"status": "error", "may_have_saved": True,
             "msg": "FCC couldn't tell whether Spool #57's weights changed: Spoolman didn't answer in time. "
                    "Check its weights before changing them again."}
UNREAD = "Couldn't read Spool #57 from Spoolman, so its weights can't be compared. Try again in a moment."


def _record(**changes):
    """The spool's record as /api/spool_details answers it, with `changes`."""
    rec = _details()
    rec.update(changes)
    return rec


def _note(page, text="note"):
    """A change of the person's, so the next Save has something to send."""
    page.evaluate("(t) => { const b = document.getElementById('wiz-spool-comment'); b.value = t;"
                  " b.dispatchEvent(new Event('input', { bubbles: true })); }", text)


def test_the_spools_weights_are_rows_of_their_own_with_both_keeps(wizard):  # noqa: F811
    _open_scanned(wizard)
    rows = _rows(wizard)
    total, tare = rows.get("weight:initial_weight"), rows.get("weight:spool_weight")
    assert total and (total["kind"], total["checked"]) == ("overwrite", False), rows
    # Its empty weight is its filament's: Prusament's fills its own blank one.
    assert tare and (tare["kind"], tare["checked"]) == ("fill", True), rows
    assert "186 g ↩ from filament" in tare["text"] and "193 g" in tare["text"], tare
    assert "1000 g" in total["text"] and "1012 g" in total["text"], total
    # PIN UPDATED DELIBERATELY (66.10's picture walk, walk 1): FCC's pick alone, then the two
    # keeps once Change how… is pressed.
    assert "Keeps its 500 g used, so 512 g left (FCC has no scale reading of it on record)." in total["text"], total
    assert _radio(wizard, "used").is_checked() and not _radio(wizard, "left").is_checked()
    total = _rows(wizard)["weight:initial_weight"]
    assert "Keep 500 g used: 512 g left" in total["text"] and "Keep 500 g left: 512 g used" in total["text"], total
    assert "Chosen because FCC has no scale reading of it on record." in total["text"], total
    # Read for this spool, with the page's figures as FCC's reader gave them.
    url = _weight_gets(wizard)[0]
    assert "id=57" in url and "net=1012" in url and "tare=193" in url and "net_default" not in url, url
    assert wizard.evaluate("window.__errors") == []


def test_put_in_the_form_changes_no_weight_box_and_save_sends_them_after_the_edit(wizard):  # noqa: F811
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight", "weight:spool_weight")
    _radio(wizard, "left").check()
    _apply(wizard)
    rows = _rows(wizard)
    assert rows["weight:initial_weight"]["applied"] and rows["weight:spool_weight"]["applied"], rows
    assert "keeping its 500 g left" in rows["weight:initial_weight"]["text"], rows
    assert _box(wizard, "wiz-spool-initial_weight") == "1000"
    assert _box(wizard, "wiz-spool-used") == "500"
    assert _posted(wizard, APPLY_W) == []                       # nothing before Save
    _apply_answer(wizard, LANDED_LEFT)
    _save_n(wizard, 1)
    order = wizard.evaluate("() => window.__posts.map((p) => p.url)")
    assert order.index(EDIT) < order.index(APPLY_W), order
    # Review of Group 66.10 (B2): with the used grams the keep was chosen against, and (the
    # check of the review's fixes) the weighing it was chosen against: none on record here.
    assert _posted(wizard, APPLY_W) == [{"spool_id": 57, "updates": {"initial_weight": 1012.0, "spool_weight": 193.0},
                                         "keep": "left", "expected": {"initial_weight": 1000.0, "spool_weight": 186.0,
                                                                      "used_weight": 500.0, "weighed_at": None}}]


def test_after_the_weights_land_the_form_shows_them_and_the_next_save_sends_nothing_back(wizard):  # noqa: F811
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight", "weight:spool_weight")
    _radio(wizard, "left").check()
    _apply(wizard)
    _apply_answer(wizard, LANDED_LEFT)
    _weights(wizard, diff={})                                   # read again: nothing differs now
    _save_n(wizard, 1)
    assert _box(wizard, "wiz-spool-initial_weight") == "1012"
    assert _box(wizard, "wiz-spool-used") == "512"
    assert _box(wizard, "wiz-spool-empty_weight") == "193"
    assert wizard.locator("#wiz-spool-empty-inherited-badge").is_hidden()
    assert any("Spool #57" in t and "kept its 500 g left" in t for t in wizard.evaluate(
        "() => Array.from(document.querySelectorAll('#toast-container .toast-msg')).map((t) => t.innerText)"))
    assert len(_weight_gets(wizard)) == 2                       # the list read the spool again
    # A second Save in the same window sends no weight back: the boxes show what the spool
    # holds now (review of Group 66.10, E5: the total goes only when its box changed).
    wizard.evaluate("() => { const b = document.getElementById('wiz-spool-comment'); b.value = 'note';"
                    " b.dispatchEvent(new Event('input', { bubbles: true })); }")
    body = _save_n(wizard, 2)
    assert "initial_weight" not in body["spool_data"], body["spool_data"]
    assert "used_weight" not in body["spool_data"], body["spool_data"]
    assert len(_posted(wizard, APPLY_W)) == 1                   # nothing more to send


def test_a_spool_that_changed_since_says_so_and_reads_again(wizard):  # noqa: F811
    msg = ("Spool #57's total is 1050 g now, not the 1000 g shown when you chose, so nothing was changed. "
           "Look at it again and choose.")
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight")
    _apply(wizard)
    _apply_answer(wizard, {"status": "changed", "msg": msg})
    # Someone else changed it: the form shows the spool as it is now, so the next Save
    # doesn't write the 1000 g back over the 1050 g.
    wizard.evaluate("(r) => { window.__answers['/api/spool_details'] = r; }", _record(initial_weight=1050.0))
    _save_n(wizard, 1)
    wizard.wait_for_function("(m) => document.getElementById('wiz-spool-prusa-offer').innerText.includes(m)", arg=msg)
    assert _box(wizard, "wiz-spool-initial_weight") == "1050"
    assert len(_weight_gets(wizard)) == 2


def test_the_save_waits_for_the_weights(wizard):  # noqa: F811
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight")
    _apply(wizard)
    wizard.evaluate(HOLD, APPLY_W)
    wizard.evaluate("() => { window.wizardSubmit(); }")
    wizard.wait_for_function("() => !!(window.__held || {})['/api/spool/prusament_apply_weights']")
    assert wizard.evaluate("() => wizardState.saving") is not None
    wizard.evaluate("(a) => window.__held[a[0]](a[1])", [APPLY_W, dict(LANDED_LEFT, keep="used", used=500.0, left=512.0,
                                                                     updates={"initial_weight": 1012.0})])
    wizard.wait_for_function("() => wizardState.saving == null")


def test_a_spool_fcc_weighed_starts_on_keeping_its_grams_left(wizard):  # noqa: F811
    diff = copy.deepcopy(DIFF)
    diff["keep"]["default"] = "left"
    diff["keep"]["weighed"] = {"at": 1763600000, "how": "the Quick-Weigh"}
    _open_scanned(wizard, diff)
    assert _radio(wizard, "left").is_checked() and not _radio(wizard, "used").is_checked()
    text = _rows(wizard)["weight:initial_weight"]["text"]
    assert "Chosen because it was weighed on the Quick-Weigh (" in text, text


def test_a_keep_that_cant_be_made_is_greyed_out_with_why(wizard):  # noqa: F811
    diff = copy.deepcopy(DIFF)
    diff["keep"] = {"default": "left", "weighed": None,
                    "used": {"used": 1100.0, "left": -88.0,
                             "blocked": "Keeping its 1100 g used would leave nothing on a 1012 g spool."},
                    "left": {"used": 912.0, "left": 100.0, "blocked": None}}
    _open_scanned(wizard, diff)
    assert _radio(wizard, "used").is_disabled() and _radio(wizard, "left").is_checked()
    assert "would leave nothing on a 1012 g spool" in _rows(wizard)["weight:initial_weight"]["text"]


def test_the_rows_x_takes_the_weights_back_before_save(wizard):  # noqa: F811
    _open_scanned(wizard)
    _only(wizard, "weight:spool_weight")
    _apply(wizard)
    _clear_row(wizard)
    wizard.evaluate("() => { const b = document.getElementById('wiz-spool-comment'); b.value = 'note';"
                    " b.dispatchEvent(new Event('input', { bubbles: true })); }")
    _save_n(wizard, 1)
    assert _posted(wizard, APPLY_W) == []


def test_a_save_that_didnt_land_sends_no_weights(wizard):  # noqa: F811
    _open_scanned(wizard)
    _only(wizard, "weight:spool_weight")
    _apply(wizard)
    wizard.evaluate("(u) => { window.__answers[u] = { success: false, msg: 'Spoolman refused it: database is locked' }; }",
                    EDIT)
    _save_n(wizard, 1)
    assert _posted(wizard, APPLY_W) == []
    assert _rows(wizard)["weight:spool_weight"]["applied"]      # still waiting for a Save


def test_weights_fcc_couldnt_read_say_so_with_read_them_again(wizard):  # noqa: F811
    _weights(wizard, ok=False)
    _open(wizard)
    _scan(wizard)
    _ready(wizard)
    text = _offer(wizard)["text"]
    assert "Couldn't read Spool #57 from Spoolman" in text, text
    _weights(wizard)
    wizard.locator("#wiz-prusa-weights-retry").click()
    _ready(wizard)
    assert "weight:initial_weight" in _rows(wizard)


def test_no_weight_rows_when_the_weights_match(wizard):  # noqa: F811
    _weights(wizard, diff=None)
    wizard.evaluate("(u) => { window.__answers[u] = { success: true, offer: null }; }", WEIGHTS)
    _open(wizard)
    _scan(wizard)
    wizard.wait_for_timeout(200)
    assert not [k for k in _rows(wizard) if k.startswith("weight:")], _rows(wizard)


# --- a lost answer, a failed read and a total neither keep can take ---------------------------

def test_a_read_that_fails_keeps_what_waits_and_says_so_beside_the_rows(wizard):  # noqa: F811
    """After a weights write FCC couldn't confirm, the list's read failed: what waited for
    Save was dropped, so no Save sent it again, and the read's words showed only when it left
    no weight rows."""
    _open_scanned(wizard)
    _only(wizard, "weight:spool_weight")
    _apply(wizard)
    _apply_answer(wizard, NO_ANSWER)
    _weights(wizard, ok=False)
    _save_n(wizard, 1)
    wizard.wait_for_function("() => (wizardState.spoolRows[0].offer.weights || {}).state === 'unread'")
    wizard.wait_for_timeout(50)
    assert _rows(wizard)["weight:spool_weight"]["applied"]            # still waits for a Save
    text = _offer(wizard)["text"]
    assert UNREAD in text and "The weight rows above are from the last read." in text, text
    assert wizard.locator("#wiz-prusa-weights-retry").is_visible()
    # The next Save sends it again: the server checks the spool first (`expected`).
    _apply_answer(wizard, {"status": "success", "updates": {"spool_weight": 193.0}})
    _note(wizard)
    _save_n(wizard, 2)
    assert [b["updates"] for b in _posted(wizard, APPLY_W)] == [{"spool_weight": 193.0}] * 2
    assert wizard.evaluate("window.__errors") == []


def test_a_weights_write_fcc_couldnt_confirm_is_read_back_into_the_form(wizard):  # noqa: F811
    """After a weights write whose answer was lost, the form kept the old total, and the next
    Save sent it as drawn: 1000 g written back over Prusament's 1012 g."""
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight", "weight:spool_weight")
    _radio(wizard, "left").check()
    _apply(wizard)
    _apply_answer(wizard, NO_ANSWER)
    # It landed all the same: the spool reads back with Prusament's figures, and the list's
    # read finds nothing that differs.
    wizard.evaluate("(r) => { window.__answers['/api/spool_details'] = r; }",
                    _record(initial_weight=1012.0, used_weight=512.0, spool_weight=193.0, remaining_weight=500.0))
    _weights(wizard, diff={})
    _save_n(wizard, 1)
    assert _box(wizard, "wiz-spool-initial_weight") == "1012"
    assert _box(wizard, "wiz-spool-used") == "512"
    assert _box(wizard, "wiz-spool-empty_weight") == "193"
    _ready(wizard)
    assert not [k for k in _rows(wizard) if k.startswith("weight:")], _rows(wizard)
    _note(wizard)
    body = _save_n(wizard, 2)
    assert "initial_weight" not in body["spool_data"], body["spool_data"]    # E5: unchanged since the read-back
    assert "used_weight" not in body["spool_data"], body["spool_data"]
    assert len(_posted(wizard, APPLY_W)) == 1                       # nothing waits any more
    assert wizard.evaluate("window.__errors") == []


def test_with_no_read_back_the_next_save_leaves_the_weight_boxes_out(wizard):  # noqa: F811
    """With the spool unreadable after a weights write FCC couldn't confirm, the next Save
    sent the total as drawn, over whatever that write had put there."""
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight")
    _apply(wizard)
    _apply_answer(wizard, NO_ANSWER)
    wizard.evaluate("() => { window.__answers['/api/spool_details'] = { message: 'Internal Server Error' }; }")
    _weights(wizard, ok=False)
    _save_n(wizard, 1)
    # Its weights still wait, and go again with the next Save (the server finds the spool
    # changed: the first write had landed); the total box, still showing 1000 g, doesn't.
    _apply_answer(wizard, {"status": "changed", "msg": "Spool #57's total is 1012 g now, not the 1000 g shown "
                                                       "when you chose, so nothing was changed. Look at it again and choose."})
    _note(wizard)
    body = _save_n(wizard, 2)
    assert "initial_weight" not in body["spool_data"], body["spool_data"]
    assert body["spool_data"].get("comment") == "note", body["spool_data"]
    assert len(_posted(wizard, APPLY_W)) == 2
    # A total the person types is theirs, and goes.
    wizard.locator("#wiz-spool-initial_weight").fill("1012")
    body = _save_n(wizard, 3)
    assert body["spool_data"].get("initial_weight") == 1012.0, body["spool_data"]
    assert wizard.evaluate("window.__errors") == []


# The filament as Prusament's page gives it, so the list has no row of the filament's own.
MATCHING = {"color_hex": "4b4545", "settings_extruder_temp": 205, "settings_bed_temp": 60}
MATCHING_EXTRA = {"nozzle_temp_max": "225", "bed_temp_max": "65", "original_color": "Prusa Galaxy Black",
                  "product_url": CANONICAL, "purchase_url": TEMPLATE["purchase_link"]}
REFUSED = ("Prusament's total, 1012 g, isn't offered: neither way of changing it works. "
           "Keeping its 1100 g used would leave nothing on a 1012 g spool. "
           "Its record shows 1100 g used against a 1000 g total, so nothing is left to keep.")


def _open_matching(page, offer, why=None):
    """The filament matches Prusament's page; the spool's weights read as `offer` (with the
    server's `why` when it offers none)."""
    page.evaluate(RECORD_GETS)
    answer = {"success": True, "offer": offer}
    if why:
        answer["why"] = why
    page.evaluate("(a) => { window.__answers[a[0]] = a[1]; }", [WEIGHTS, answer])
    _open(page, filament_extra=MATCHING_EXTRA, **MATCHING)
    _scan(page)
    _ready(page)


def test_the_list_says_the_weights_match_too(wizard):  # noqa: F811
    # The server says they are the same (review of Group 66.10, B4: no offer alone is no match).
    _open_matching(wizard, None, why="same")
    offer = _offer(wizard)
    assert offer["rows"] == [], offer
    assert "✓ Prusament's values match this filament's and this spool's weights." in offer["text"], offer


def test_a_total_neither_keep_can_take_says_why(wizard):  # noqa: F811
    """The server sends no total row then, only why (`blocked`): the list said nothing, and
    with nothing else to list it said the spool's weights matched."""
    _open_matching(wizard, {"updates": {}, "rows": [], "used": 1100.0,
                            "remaining": {"current": -100.0, "new": -100.0}, "blocked": REFUSED})
    text = _offer(wizard)["text"]
    assert "⚠️ " + REFUSED in text, text
    assert "✓ Prusament's values match this filament's." in text and "spool's weights" not in text, text


def test_a_refused_total_is_said_beside_the_other_weight_row(wizard):  # noqa: F811
    diff = copy.deepcopy(DIFF)
    diff["rows"] = [r for r in diff["rows"] if r["key"] == "spool_weight"]
    diff["updates"] = {"spool_weight": 193.0}
    diff["blocked"] = REFUSED
    diff.pop("keep")
    _open_scanned(wizard, diff)
    text = _offer(wizard)["text"]
    assert "weight:spool_weight" in _rows(wizard) and "⚠️ " + REFUSED in text, text


# --- Group 66.10's picture walk (Derek, 2026-12-06, picture 5) --------------------------------

FIX = {"total": 1012.0, "empty": False,
       "why": "this spool's record shows 1100 g used against a 1000 g total, which can't be right"}
# PIN UPDATED DELIBERATELY (the walk-check of 66.10, N1): every case says "If it isn't empty".
SAYS_FIX = ("⚠️ Prusament's total, 1012 g, isn't offered yet: this spool's record shows 1100 g used against "
            "a 1000 g total, which can't be right. If it isn't empty, weigh it with ⚖️ Weigh from scale in "
            "Weight & Scale below, then press SAVE CHANGES: this list then offers Prusament's total.")


def test_a_total_neither_keep_can_take_says_how_to_put_it_right_here(wizard):  # noqa: F811
    """"the resoultion is to weigh the spool, and set it before. How were we to know that it
    was off ... It means the user has to back out of the change, re-weigh it, then come back
    again to fix it." The line says what is wrong with the record and how to put it right in
    this window, and after a Save the list reads the weights again and offers the total, as it
    says. RED on 430db1bb: the server's reasons only."""
    _open_matching(wizard, {"updates": {}, "rows": [], "used": 1100.0,
                            "remaining": {"current": -100.0, "new": -100.0}, "blocked": REFUSED,
                            "blocked_fix": FIX})
    text = _offer(wizard)["text"]
    assert SAYS_FIX in text, text
    assert "neither way of changing it works" not in text, text
    # Weighed (the record now has 500 g used) and saved: the list reads the spool again.
    _weights(wizard)
    wizard.evaluate("() => { const b = document.getElementById('wiz-spool-comment'); b.value = 'weighed';"
                    " b.dispatchEvent(new Event('input', { bubbles: true })); }")
    _save_n(wizard, 1)
    wizard.wait_for_function("(t) => (document.getElementById('wiz-spool-prusa-offer').innerText || '').includes(t)",
                             arg="Spool's total")
    assert "isn't offered" not in _offer(wizard)["text"]
    assert len(_weight_gets(wizard)) == 2
    assert wizard.evaluate("window.__errors") == []


def test_a_fix_on_a_spool_with_nothing_left_says_if_it_isnt_empty(wizard):  # noqa: F811
    fix = {"total": 1000.0, "empty": True,
           "why": "this spool's record shows nothing left on it (1050 g used of its 1050 g total)"}
    _open_matching(wizard, {"updates": {}, "rows": [], "used": 1050.0,
                            "remaining": {"current": 0.0, "new": 0.0}, "blocked": REFUSED, "blocked_fix": fix})
    text = _offer(wizard)["text"]
    assert ("⚠️ Prusament's total, 1000 g, isn't offered yet: this spool's record shows nothing left on it "
            "(1050 g used of its 1050 g total). If it isn't empty, weigh it with ⚖️ Weigh from scale in "
            "Weight & Scale below, then press SAVE CHANGES: this list then offers Prusament's total.") in text, text


# --- Picture walk (Derek, 2026-12-06, picture 2): the weights wait on the list, and Weight &
# Scale says what Save writes there ---------------------------------------------------------
# "the form ... does have spots for weight, so the wording is confusing"; his pick, "Reword +
# note": the list says plainly that the spool's weights aren't put in Weight & Scale's boxes,
# and Weight & Scale says what SAVE CHANGES will write there, open (its line) or closed (its
# summary row, drawn the same either way: this harness has no Bootstrap Collapse).

AT_SAVE = ("() => { const n = document.getElementById('wiz-spool-prusa-at-save');"
           " return n ? { shown: n.style.display !== 'none', text: n.textContent.replace(/\\s+/g, ' ').trim() } : null; }")
WEIGHT_SUMMARY = ("() => (document.querySelector('button.fcc-wiz-section-toggle[data-bs-target$=wiz-spool-weight-panel]"
                  " .fcc-wiz-section-summary') || {}).innerHTML || ''")
WAITS = "The spool's weights wait on this list, not in Weight & Scale's boxes."


def _at_save(page):
    return page.evaluate(AT_SAVE)


def _tick_all(page):
    page.evaluate("() => document.querySelectorAll('#wiz-spool-prusa-offer .fcc-wiz-offer-tick')"
                  ".forEach((cb) => { if (!cb.checked) cb.click(); })")


def test_put_in_the_form_says_the_weights_wait_and_weight_and_scale_says_what_save_writes(wizard):  # noqa: F811
    """RED on 31b18cfd: the words named no box, Weight & Scale said nothing, and its closed
    row showed only the spool's old figures."""
    _open_scanned(wizard)
    assert _at_save(wizard) == {"shown": False, "text": ""}
    assert WAITS in _offer(wizard)["text"]
    _only(wizard, "weight:initial_weight", "weight:spool_weight")
    _radio(wizard, "left").check()
    _apply(wizard)
    offer = _offer(wizard)
    assert ("Spool's total and Spool's empty weight aren't put in their boxes in Weight & Scale: SAVE CHANGES"
            " writes them to this spool alone, after your other changes, so a print charged meanwhile still"
            " counts.") in offer["words"], offer
    assert WAITS in offer["text"], offer
    assert _at_save(wizard) == {"shown": True, "text": (
        "📦 At Save, from Prusament: total 1012 g (keeping 500 g left, so 512 g used), empty weight 193 g."
        " The boxes below show this spool's figures until then.")}
    summary = wizard.evaluate(WEIGHT_SUMMARY)
    assert '<span class="text-info">📦 at Save, from Prusament: total 1012 g, empty weight 193 g</span>' in summary, summary
    # The boxes keep the spool's figures until Save.
    assert _box(wizard, "wiz-spool-initial_weight") == "1000" and _box(wizard, "wiz-spool-used") == "500"
    # Once Save has written them nothing waits: the line and the summary's words go.
    _apply_answer(wizard, LANDED_LEFT)
    _save_n(wizard, 1)
    wizard.wait_for_function("() => document.getElementById('wiz-spool-prusa-at-save').style.display === 'none'")
    assert "at Save" not in wizard.evaluate(WEIGHT_SUMMARY)
    assert wizard.evaluate("window.__errors") == []


def test_the_at_save_line_says_the_keep_and_goes_with_a_take_back(wizard):  # noqa: F811
    """RED on 31b18cfd."""
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight")
    _apply(wizard)                                   # the server's pick: keep the used grams
    assert _at_save(wizard) == {"shown": True, "text": (
        "📦 At Save, from Prusament: total 1012 g (keeping 500 g used, so 512 g left)."
        " The boxes below show this spool's figures until then.")}
    assert ("Spool's total isn't put in its box in Weight & Scale: SAVE CHANGES writes it to this spool alone,"
            " after your other changes, so a print charged meanwhile still counts.") in _offer(wizard)["words"]
    assert "📦 at Save, from Prusament: total 1012 g</span>" in wizard.evaluate(WEIGHT_SUMMARY)
    # The row's ✕ takes the waiting weights back: nothing waits for Save.
    _clear_row(wizard)
    assert _at_save(wizard) == {"shown": False, "text": ""}
    assert "at Save" not in wizard.evaluate(WEIGHT_SUMMARY)
    assert wizard.evaluate("window.__errors") == []


def test_with_everything_put_in_the_heading_says_where_each_kind_waits(wizard):  # noqa: F811
    """RED on 31b18cfd: it said "Prusament's values are in the form" with the weights on the list."""
    _open_scanned(wizard)
    _tick_all(wizard)
    _apply(wizard)
    offer = _offer(wizard)
    assert ("📥 The filament's values are in its boxes, and the spool's weights wait on this list, not in"
            " Weight & Scale's boxes: SAVE CHANGES writes the filament's to the filament, for every spool"
            " of it, and the weights to this spool alone.") in offer["text"], offer
    assert offer["words"].startswith("Put in the filament's boxes: "), offer
    wizard.wait_for_timeout(750)                     # a press shields the next for 700 ms
    wizard.locator("#wiz-prusa-offer-hide").click()
    assert ("The filament's values are in its boxes, and the spool's weights wait for SAVE CHANGES."
            in _offer(wizard)["text"])
    assert wizard.evaluate("window.__errors") == []


def test_a_list_of_weights_alone_says_they_wait_on_it(wizard):  # noqa: F811
    """RED on 31b18cfd. The filament matches Prusament's page; only the weights differ."""
    _open_matching(wizard, copy.deepcopy(DIFF))
    text = _offer(wizard)["text"]
    assert ("📥 Prusament's page differs from this spool's weights. Tick the ones you want and press Put ticked"
            " values in the form: SAVE CHANGES then writes them to this spool alone. " + WAITS) in text, text
    _tick_all(wizard)
    _apply(wizard)
    assert ("📥 Prusament's weights wait on this list, not in Weight & Scale's boxes: SAVE CHANGES writes them"
            " to this spool alone, after your other changes.") in _offer(wizard)["text"]
    assert _at_save(wizard)["shown"] is True
    assert wizard.evaluate("window.__errors") == []


# --- Picture walk (Derek, 2026-12-06, walk 1): FCC's pick alone, and "Change how…" ---------
# "Only FCC's pick (Recommended)": one plain line saying what FCC keeps and why, plus a
# small "Change how…" that shows the two keeps as before, for the rare case he knows better.

def _focused_value(page):
    return page.evaluate("() => document.activeElement ? document.activeElement.value || null : null")


def test_the_list_shows_fccs_pick_alone_until_change_how(wizard):  # noqa: F811
    """RED on <base>: both keeps were drawn every time."""
    _open_scanned(wizard)
    total = _rows(wizard)["weight:initial_weight"]
    assert ("Keeps its 500 g used, so 512 g left (FCC has no scale reading of it on record). Change how…"
            in total["text"]), total
    assert "When the total changes" not in total["text"] and "Chosen because" not in total["text"], total
    assert wizard.locator("#wiz-spool-prusa-offer input[name='wiz-prusa-keep']").count() == 0
    wizard.locator(KEEP_CHANGE).click()
    wizard.wait_for_selector("#wiz-spool-prusa-offer input[name='wiz-prusa-keep']")
    total = _rows(wizard)["weight:initial_weight"]
    assert "Keep 500 g used: 512 g left" in total["text"] and "Keep 500 g left: 512 g used" in total["text"], total
    assert "Chosen because FCC has no scale reading of it on record." in total["text"], total
    assert "Keeps its" not in total["text"] and "Change how" not in total["text"], total
    assert _focused_value(wizard) == "used"                      # the keyboard on the pick
    # They stay open through a redraw, and through a read of the same figures.
    wizard.evaluate("() => window.wizardRenderPrusaOffer()")
    wizard.evaluate("() => _wizLoadWeights(wizardState.spoolRows[0])")
    _ready(wizard)
    assert wizard.locator("#wiz-spool-prusa-offer input[name='wiz-prusa-keep']").count() == 2
    assert wizard.evaluate("window.__errors") == []


def test_the_picks_line_says_a_scale_weighing_and_its_day(wizard):  # noqa: F811
    """RED on <base>. Weighed on the scale: the grams left, and the day."""
    diff = copy.deepcopy(DIFF)
    diff["keep"].update(default="left", basis="scale", weighed={"at": 1763600000, "how": "the Quick-Weigh"})
    _open_scanned(wizard, diff)
    when = wizard.evaluate("() => new Date(1763600000 * 1000).toLocaleDateString(undefined,"
                           " { year: 'numeric', month: 'short', day: 'numeric' })")
    text = _rows(wizard)["weight:initial_weight"]["text"]
    assert f"Keeps its 500 g left, so 512 g used (weighed on the scale, {when})." in text, text
    assert wizard.evaluate("window.__errors") == []


def test_a_pick_the_other_keep_cant_make_says_the_others_reason(wizard):  # noqa: F811
    """RED on <base>."""
    diff = copy.deepcopy(DIFF)
    diff["keep"] = {"default": "left", "weighed": None,
                    "used": {"used": 1100.0, "left": -88.0,
                             "blocked": "Keeping its 1100 g used would leave nothing on a 1012 g spool."},
                    "left": {"used": 912.0, "left": 100.0, "blocked": None}}
    _open_scanned(wizard, diff)
    text = _rows(wizard)["weight:initial_weight"]["text"]
    assert ("Keeps its 100 g left, so 912 g used. Keeping its 1100 g used would leave nothing on a 1012 g"
            " spool.") in text, text
    assert wizard.evaluate("window.__errors") == []


def test_change_how_by_a_pointer_shields_the_next_press(wizard):  # noqa: F811
    """RED on <base>. The keeps come where the button was: a double click's second press must
    change no keep; a key's press has no second press (the check of the review's fixes, [10]:
    shielded, a click a person made just before it went nowhere)."""
    _open_scanned(wizard)
    wizard.evaluate("() => { window.__shields = 0; const f = window.fccShieldNextPress;"
                    " window.fccShieldNextPress = (...a) => { window.__shields += 1; return f && f(...a); }; }")
    wizard.locator(KEEP_CHANGE).click()
    wizard.wait_for_selector("#wiz-spool-prusa-offer input[name='wiz-prusa-keep']")
    assert wizard.evaluate("window.__shields") == 1
    # Folded again, as a new list is, then pressed from the keyboard.
    wizard.evaluate("() => { (wizardState.spoolRows[0].offer.rows || []).forEach((r) => { r.keepOpen = false; });"
                    " window.wizardRenderPrusaOffer(); }")
    wizard.wait_for_timeout(750)           # the list takes no key's click for 700 ms after a press
    wizard.locator(KEEP_CHANGE).focus()
    wizard.keyboard.press("Enter")
    wizard.wait_for_selector("#wiz-spool-prusa-offer input[name='wiz-prusa-keep']")
    assert wizard.evaluate("window.__shields") == 1
    assert _focused_value(wizard) == "used"
    assert wizard.evaluate("window.__errors") == []


# --- The walk-check of Group 66.10 (W1): the keep put in is the keep the line says ---------

def _after_a_save_read(page, diff=None):
    """A Save that lands (a change of the person's in it), and the list's read of the spool's
    weights after it (`diff`: what that read answers)."""
    _weights(page, diff=diff)
    _note(page)
    _save_n(page, 1)
    page.wait_for_function("(u) => (window.__fullGets || []).filter((f) => f.split('?')[0] === u).length >= 2",
                           arg=WEIGHTS)
    _ready(page)


def _weight_fills(page):
    return page.evaluate("() => (wizardState.spoolRows[0].offerFills || []).filter((f) => f.weight)"
                         ".map((f) => [f.weight, f.keep])")


def test_the_picks_line_is_the_keep_put_in_after_a_read_changes_fccs_pick(wizard):  # noqa: F811
    """The walk-check of 66.10, W1 (red). The first read has no scale reading on record, so
    FCC keeps the used grams. The person saves (in real use with a weighing in Weight &
    Scale, whose stamp makes the next read's pick the grams left), and the line then says
    FCC keeps the grams left; its keeps and Put ticked values in the form must say the same.
    RED on 70dff623: the keeps showed the used grams, and Put in kept them, against the
    line."""
    _open_scanned(wizard)                        # DIFF: FCC's pick "used", no weighing on record
    assert "Keeps its 500 g used, so 512 g left" in _rows(wizard)["weight:initial_weight"]["text"]
    diff = copy.deepcopy(DIFF)
    diff["keep"].update(default="left", basis="scale", weighed={"at": 1765000000, "how": "Edit Spool"})
    _after_a_save_read(wizard, diff)
    text = _rows(wizard)["weight:initial_weight"]["text"]
    assert "Keeps its 500 g left, so 512 g used (weighed on the scale" in text, text
    assert _radio(wizard, "left").is_checked() and not _radio(wizard, "used").is_checked()
    _only(wizard, "weight:initial_weight")
    _apply(wizard)
    assert _weight_fills(wizard) == [["initial_weight", "left"]]
    assert "keeping its 500 g left (512 g used)" in _rows(wizard)["weight:initial_weight"]["text"]
    assert wizard.evaluate("window.__errors") == []


def test_a_keep_the_person_chose_carries_over_a_read_with_the_same_figures(wizard):  # noqa: F811
    """W1's guard: a keep the person picked stays picked through a read of the same figures
    whose own pick is the other keep, and Put in puts in the person's."""
    _open_scanned(wizard)                        # FCC's pick: the used grams
    _radio(wizard, "left").check()               # the person's: the grams left
    _after_a_save_read(wizard)                   # the same figures, FCC's pick still "used"
    assert _radio(wizard, "left").is_checked() and not _radio(wizard, "used").is_checked()
    _only(wizard, "weight:initial_weight")
    _apply(wizard)
    assert _weight_fills(wizard) == [["initial_weight", "left"]]
    assert wizard.evaluate("window.__errors") == []


# --- The walk-check of Group 66.10 (W3): a weight whose box the Save changes is held -------

HELD_TOTAL = ("You changed Total Used Wt since the list read the spool, so this Save writes your figure, not"
              " Prusament's total; once it lands, the list offers it again if it still differs.")


def _moved_diff(used):
    """DIFF as read once the spool has `used` g used."""
    d = copy.deepcopy(DIFF)
    d["used"] = used
    d["remaining"] = {"current": 1000.0 - used, "new": 1012.0 - used}
    d["keep"]["used"] = {"used": used, "left": 1012.0 - used, "blocked": None}
    d["keep"]["left"] = {"used": 12.0 + used, "left": 1000.0 - used, "blocked": None}
    return d


def _weigh_reading(page, used):
    """Edit Spool's Weigh from Scale, its window stood in for: a Gross reading leaving `used`
    (test_prusament_wizard_review_66_10's _weigh)."""
    page.evaluate("""() => { window.WeightEntry = { openModal: (o) => { window.__weOpts = o; } };
                             window.wizardOpenWeightEntry(); }""")
    page.evaluate("""(u) => window.__weOpts.onSubmit({ mode: 'gross', used_weight: u, remaining: 1000 - u,
        empty_spool_weight: 186, derived_initial: null, typed_tare: null, tare_skipped: false })""", used)


def test_a_total_whose_used_grams_the_save_changes_is_held_and_said(wizard):  # noqa: F811
    """The walk-check of 66.10, W3. A total put in waits with the used grams its keep was
    chosen against (500 g). The person types 450 in Total Used, which this Save writes, so
    Prusament's total, posted after it, would be refused as changed. Weight & Scale's line,
    its closed row, the list's words and the total's row say this Save writes the person's
    figure; the Save posts no total, and the list reads the spool again once it lands. RED on
    70dff623: the line said Save would write Prusament's 1012 g (and the post was refused)."""
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight")
    _apply(wizard)
    wizard.locator("#wiz-spool-used").fill("450")
    wizard.wait_for_timeout(50)
    assert _at_save(wizard) == {"shown": True, "text": "📦 " + HELD_TOTAL}
    summary = wizard.evaluate(WEIGHT_SUMMARY)
    assert "📦 at Save: your Total Used Wt, not Prusament's total</span>" in summary, summary
    assert _offer(wizard)["words"].endswith(HELD_TOTAL), _offer(wizard)
    row = _rows(wizard)["weight:initial_weight"]
    assert row["applied"] and "not at this Save" in row["text"] and "keeping its" not in row["text"], row
    _weights(wizard, diff=_moved_diff(450.0))
    body = _save_n(wizard, 1)
    assert body["spool_data"]["used_weight"] == 450.0, body["spool_data"]
    wizard.wait_for_function("(u) => (window.__fullGets || []).filter((f) => f.split('?')[0] === u).length >= 2",
                             arg=WEIGHTS, timeout=5000)
    _ready(wizard)
    assert _posted(wizard, APPLY_W) == []
    row = _rows(wizard)["weight:initial_weight"]
    assert not row["applied"] and "Keeps its 450 g used, so 562 g left" in row["text"], row
    assert _at_save(wizard) == {"shown": False, "text": ""}
    assert wizard.evaluate("window.__errors") == []


def test_an_empty_weight_still_goes_while_the_total_is_held(wizard):  # noqa: F811
    """W3's guard: only the weight whose box changed is held; the empty weight, its box as the
    list read it, is said and posted after the edit as before."""
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight", "weight:spool_weight")
    _apply(wizard)
    wizard.locator("#wiz-spool-used").fill("450")
    wizard.wait_for_timeout(50)
    assert _at_save(wizard) == {"shown": True, "text": (
        "📦 At Save, from Prusament: empty weight 193 g. The boxes below show this spool's figures until then. "
        + HELD_TOTAL)}
    summary = wizard.evaluate(WEIGHT_SUMMARY)
    assert ("📦 at Save, from Prusament: empty weight 193 g; your Total Used Wt, not Prusament's total</span>"
            in summary), summary
    _apply_answer(wizard, {"status": "success", "updates": {"spool_weight": 193.0}})
    _save_n(wizard, 1)
    assert _posted(wizard, APPLY_W) == [{"spool_id": 57, "updates": {"spool_weight": 193.0},
                                         "expected": {"spool_weight": 186.0}}]
    assert wizard.evaluate("window.__errors") == []


def test_a_scale_reading_within_a_gram_holds_the_total_too(wizard):  # noqa: F811
    """W3: a scale reading in the same Save is stamped as a weighing, which the total's keep
    was chosen before, so the server refuses the total even when the used grams moved less
    than a gram: it is held too."""
    _open_scanned(wizard)
    _only(wizard, "weight:initial_weight")
    _apply(wizard)
    _weigh_reading(wizard, 500.4)
    assert _at_save(wizard) == {"shown": True, "text": "📦 " + HELD_TOTAL}
    _weights(wizard)
    _save_n(wizard, 1)
    assert _posted(wizard, APPLY_W) == []
    assert wizard.evaluate("window.__errors") == []


# --- The walk-check of Group 66.10 (N4): "Save sends them again" goes once nothing waits ----

def test_once_nothing_waits_the_list_stops_saying_save_sends_them_again(wizard):  # noqa: F811
    """N4. A weights post FCC got no answer to says Save sends them again; a read that then
    finds nothing of theirs waits (the write had landed) leaves no such words. RED on
    70dff623: they stayed under a list with nothing to send."""
    _open_scanned(wizard)
    _only(wizard, "weight:spool_weight")
    _apply(wizard)
    _apply_answer(wizard, None)                                  # no answer FCC could read
    wizard.evaluate("(r) => { window.__answers['/api/spool_details'] = r; }", _record(spool_weight=193.0))
    _weights(wizard, diff={})                                    # read again: nothing differs now
    _save_n(wizard, 1)
    wizard.wait_for_function("(u) => (window.__fullGets || []).filter((f) => f.split('?')[0] === u).length >= 2",
                             arg=WEIGHTS, timeout=5000)
    _ready(wizard)
    assert "weight:spool_weight" not in _rows(wizard)
    assert "Save sends them again" not in _offer(wizard)["words"], _offer(wizard)
    assert wizard.evaluate("window.__errors") == []


# --- The walk-check of Group 66.10 (N1, N2): a total neither keep can take ----------------

@pytest.mark.parametrize("why", [
    "this spool has no total on record, so FCC can't tell how much is left on it",
    "this spool's record shows 500 g used and 600 g left, which can't both be right on a 1012 g spool",
])
def test_every_fix_says_if_it_isnt_empty(wizard, why):  # noqa: F811
    """N1. RED on 70dff623: "Weigh it with ..." outright, though such a record may be on an
    empty spool (only a record with nothing left said "If it isn't empty")."""
    fix = {"total": 1012.0, "empty": False, "why": why}
    _open_matching(wizard, {"updates": {}, "rows": [], "used": 500.0,
                            "remaining": {"current": 600.0, "new": 512.0}, "blocked": REFUSED, "blocked_fix": fix})
    text = _offer(wizard)["text"]
    assert (f"⚠️ Prusament's total, 1012 g, isn't offered yet: {why}. If it isn't empty, weigh it with ⚖️ Weigh"
            " from scale in Weight & Scale below, then press SAVE CHANGES: this list then offers Prusament's"
            " total.") in text, text
    assert wizard.evaluate("window.__errors") == []


def test_a_save_whose_filament_write_was_refused_still_reads_the_weights_again(wizard):  # noqa: F811
    """N2. The spool's write landed (a weighing with it) and the filament's was refused: the
    list reads the spool's weights again, as after a Save that landed, and offers the total
    its line said it would. RED on 70dff623: no read, so the line still said it wasn't."""
    _open_matching(wizard, {"updates": {}, "rows": [], "used": 1100.0,
                            "remaining": {"current": -100.0, "new": -100.0}, "blocked": REFUSED,
                            "blocked_fix": FIX})
    assert "isn't offered" in _offer(wizard)["text"]
    _weights(wizard)                             # the record reads 500 g used now
    wizard.evaluate("(a) => { window.__answers[a[0]] = a[1]; }", [EDIT, {
        "success": False, "spool_saved": True,
        "msg": "Saved Spool #57, but filament #7's changes weren't saved: Spoolman refused it: database is locked"}])
    _note(wizard, "weighed")
    _save_n(wizard, 1)
    wizard.wait_for_function("(u) => (window.__fullGets || []).filter((f) => f.split('?')[0] === u).length >= 2",
                             arg=WEIGHTS, timeout=5000)
    _ready(wizard)
    text = _offer(wizard)["text"]
    assert "isn't offered" not in text and "Spool's total" in text, text
    assert wizard.evaluate("window.__errors") == []
