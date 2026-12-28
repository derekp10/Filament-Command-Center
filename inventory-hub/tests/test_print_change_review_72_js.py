"""Group 72's review (2026-12-28), what the page does with a mid-print change that no other test
held: each was broken there on purpose with every other test green. The real browser modules
under node (test_print_change_question_72_js.py's ways), and the last ones on a real page
(test_print_change_look_72_js.py's).
"""
from __future__ import annotations

import json

import pytest

from roundtrip_harness import SCAN, run
from test_core1_return_ejectall_js import NODE, NODE_SKIP_REASON
from test_print_change_look_72_js import LONG, Q, TOASTS, _ask as _ask_on_page, _later, apage  # noqa: F401
from test_print_change_question_72_js import RUN_OUT, _ask, _change, _shop

pytestmark = pytest.mark.skipif(NODE is None, reason=NODE_SKIP_REASON)

# The toasts as they are drawn: their HTML, and what each was said with.
DRAWN = r"""
const drawn = () => (document.getElementById('toast-container').children || []).map(c => ({
  said: words(c.innerHTML || c.innerText), html: c.innerHTML || '', stays: (c._fccSaid || [])[2] }));
"""


# =========================================================================== #
# A spool named with its swatch and its name                                  #
# =========================================================================== #

def test_a_slot_scans_toast_names_the_spool_it_loaded(tmp_path):
    """"We really should include the name and the swatch color": as the page's buffer held it,
    before the scan took it out of there."""
    res = run(tmp_path, _shop(), SCAN, RUN_OUT + DRAWN + r"""
await scan(229);
return { toasts: drawn(), white: window.makeSwatchHtml('ffffff', 'longitudinal', { size: 26, borderColor: '#fff', marginRight: 5 }) };
""")
    loaded = [t for t in res["toasts"] if t["said"].startswith("✅ Loaded #229 Acme PETG (White) into LR-MDB-1:1")]
    assert len(loaded) == 1 and res["white"] in loaded[0]["html"], res["toasts"]


def test_the_toast_of_a_spool_in_the_buffer_names_it(tmp_path):
    res = _ask(tmp_path, DRAWN + r"""
window.toastIntoBuffer([{ id: 42, display: '#42 [Legacy: 7] Acme PETG (White)', color: 'ffffff', off_head: 'HEAD-1', filed_to: '' }]);
return { toasts: drawn(), white: window.makeSwatchHtml('ffffff', 'longitudinal', { size: 26, borderColor: '#fff', marginRight: 5 }) };
""")
    (t,) = res["toasts"]
    assert t["said"] == "✋ #42 Acme PETG (White) → your buffer (taken off HEAD-1)" and res["white"] in t["html"]


def test_what_names_a_spool_the_page_holds(tmp_path):
    """Its display without its number and its old label's, the short one first."""
    res = _ask(tmp_path, r"""
return { long: window.fccSpoolRef({ display: '#42 [Legacy: 7] Acme PETG (White)', color: 'ffffff', color_direction: 'coaxial' }),
         short: window.fccSpoolRef({ display_short: '#42 Acme PETG (White)', display: '#42 [Legacy: 7] Acme PETG (White) 38g' }).name,
         none: window.fccSpoolRef(undefined) };
""")
    assert res["long"] == {"name": "Acme PETG (White)", "color": "ffffff", "color_direction": "coaxial"}
    assert res["short"] == "Acme PETG (White)" and res["none"] is None


def test_only_a_spools_number_is_drawn(tmp_path):
    """An apostrophe is "&#39;" in the page's HTML, and there is a spool #39."""
    res = _ask(tmp_path, r"""
const spools = { 39: { name: 'N39', color: 'ffffff' }, 42: { name: 'N42', color: '000000' } };
const h = window.fccNameSpools("FCC can't see #39, PLA#42, #421, #42mm, #7 and #42.", spools);
return { said: h.replace(/<[^>]*>/g, '') };
""")
    assert res["said"] == "FCC can&#39;t see #39 N39, PLA#42, #421, #42mm, #7 and #42 N42."


def test_a_swatch_is_in_the_spools_colors_and_never_parts_from_its_number(tmp_path):
    res = _ask(tmp_path, r"""
const h = window.fccNameSpools('#42 went', { 42: { name: 'Rainbow', color: 'ff0000,00ff00', color_direction: 'coaxial' } });
return { h, swatch: window.makeSwatchHtml('ff0000,00ff00', 'coaxial', { size: 14, borderColor: '#444', marginRight: 5 }) };
""")
    assert f'<span class="fcc-keep-whole">{res["swatch"]}#42</span> Rainbow</span> went' in res["h"], res["h"]


def test_each_tile_shows_its_spools_color(tmp_path):
    """Derek's pick (2026-12-27): the colors tell the two spools apart at a glance, and so does
    the tile: gray for the spool that was on, blue for the one that is."""
    res = _ask(tmp_path, f"""
await ask({{ print_changes: [{json.dumps(_change())}] }});
const swatch = (c) => window.makeSwatchHtml(c, 'longitudinal', {{ size: 28, borderColor: '#444' }});
const tiles = html().pop().split('class="fcc-spool-tile"').slice(1);
return {{ n: tiles.length, old: tiles[0].includes(swatch('ffffff')) && tiles[0].includes('data-tone="missing"'),
         now: tiles[1].includes(swatch('000000')) && tiles[1].includes('data-tone="trail"') }};
""")
    assert (res["n"], res["old"], res["now"]) == (2, True, True)


# =========================================================================== #
# When it asks                                                                #
# =========================================================================== #

@pytest.mark.parametrize("window", ["safetyModal", "actionModal"])
def test_it_waits_for_every_question_window(tmp_path, window):
    res = _ask(tmp_path, f"""
const m = document.getElementById('{window}').classList; m.add('show');
await ask({{ print_changes: [{json.dumps(_change())}] }}); await __settle(700);
const held = html().length;
m.remove('show'); await __settle(700);
return {{ held, after: html().length }};
""")
    assert (res["held"], res["after"]) == (0, 1), res


def test_a_question_that_is_off_the_page_holds_nothing_up(tmp_path):
    """Its window went without an answer, as processScan takes it."""
    res = _ask(tmp_path, f"""
window._fccOpenMoveQuestions = [{{ title: 'gone', element: {{ isConnected: false }} }}];
await ask({{ print_changes: [{json.dumps(_change())}] }}); await __settle(700);
return {{ asked: html().length }};
""")
    assert res["asked"] == 1


def test_the_wizards_answer_asks_too(tmp_path):
    """Its save's move is in `location_result`."""
    res = _ask(tmp_path, f"""
const n = await ask({{ success: true, location_result: {{ print_changes: [{json.dumps(_change())}] }} }});
return {{ n, asked: html().length }};
""")
    assert (res["n"], res["asked"]) == (1, 1)


@pytest.mark.parametrize("how", ["placed", "a door that breaks", "a picker that breaks"])
def test_placing_a_spool_holds_the_question_until_it_ends(tmp_path, how):
    """Force Location, the wizard and the loop place through this one door; an error in it must
    not hold the question for the rest of the page's life."""
    from test_core1_return_ejectall_js import run_js
    from test_head_load_confirm_js import PRELUDE
    res = run_js(tmp_path, ["overlay_mount.js", "inv_core.js", "ui_builder.js", "inv_cmd.js"], PRELUDE + f"""
const how = {json.dumps(how)}, seen = [];
window.openSlotPicker = async () => {{ seen.push(window.fccPlacingSpools());
  if (how === 'a picker that breaks') throw new Error('x');
  return {{ kind: 'slot', box: 'LR-MDB-1', slot: '1', free: true }}; }};
const out = await window.placeOneWithPicker({{ loc: 'LR-MDB-1', sid: 57, send: (pl, done) => {{
  if (how === 'a door that breaks') throw new Error('x');
  done({{ outcome: 'moved' }}); }} }}).catch(() => 'threw');
return {{ seen, out: out.outcome || out, after: window.fccPlacingSpools() }};
""")
    assert res["seen"] == [True] and res["after"] is False, res
    assert res["out"] == {"placed": "moved", "a door that breaks": "failed", "a picker that breaks": "threw"}[how]


# =========================================================================== #
# What it says                                                                #
# =========================================================================== #

def test_a_percent_is_rounded_as_the_log_rounds_it(tmp_path):
    res = _ask(tmp_path, f"""
await ask({{ print_changes: [{json.dumps(_change(progress=0.578))}] }});
return {{ msg: part(html().pop(), 'fcc-apc-msg') }};
""")
    assert "paused at ~58% of job 1142" in res["msg"]


def test_a_printer_seen_again_at_a_pause_is_said_to_be_paused(tmp_path):
    lost = {"progress": 0.30, "seen": "14:02", "back": "14:20"}
    res = _ask(tmp_path, f"""
await ask({{ print_changes: [{json.dumps(_change(reached=0.55, lost=lost))}] }});
return {{ msg: part(html().pop(), 'fcc-apc-msg') }};
""")
    assert res["msg"].startswith("XL is paused (~55% of job 1142), and FCC couldn't see it from ~30% (14:02) to 14:20."), res


def test_its_toolhead_is_never_broken_over_two_lines(tmp_path):
    """"SHELF-2-R3" can break after a hyphen: this question keeps an id whole, as Done's does."""
    res = _ask(tmp_path, f"""
await ask({{ print_changes: [{json.dumps(_change())}] }});
return {{ h: html().pop() }};
""")
    whole = '<span class="fcc-keep-whole">HEAD-1</span>'
    assert f"{whole} changed " in res["h"] and f"</span> on {whole}, and " in res["h"], res["h"]


@pytest.mark.parametrize("answer,stays", [("no answer", 7000), ("refused", 7000)])
def test_an_answer_that_went_wrong_stays_long_enough_to_read(tmp_path, answer, stays):
    told = {"no answer": {"status": 502, "body": {}},
            "refused": {"status": 409, "body": {"success": False, "why": "stale", "msg": "FCC no longer waits."}}}[answer]
    res = _ask(tmp_path, DRAWN + f"""
await ask({{ print_changes: [{json.dumps(_change())}] }});
window.__told = {json.dumps(told)};
await click('.fcc-apc-yes'); await __settle(200);
return {{ stays: drawn().pop().stays }};
""")
    assert res["stays"] == stays


def test_a_refused_answer_names_its_toolhead(tmp_path):
    """The page says which head it asked about: a print that is over no longer can."""
    res = run(tmp_path, _shop(), SCAN, RUN_OUT + r"""
await scan(229);
await look('FINISHED', 1.0);
await click('.fcc-apc-yes');
return { toast: toasts().pop() };
""")
    assert "its review asks about XL-1 if the print used it" in res["toast"]["msg"], res["toast"]


# =========================================================================== #
# On a real page: the move's toasts                                           #
# =========================================================================== #

def test_toasts_the_door_says_after_its_answer_wait_too(apage):
    """Every door takes the answer in first and says its own toasts after: the question opens
    once the door is done, so they are held with the rest."""
    apage.evaluate("""(c) => { window.takeIntoBuffer({ print_changes: [c] });
        showToast('✅ Loaded #229 into DRYBOX-1:1', 'success', 4000); }""", _change())
    apage.wait_for_selector(Q)
    assert apage.evaluate(TOASTS) == []
    _later(apage)
    apage.keyboard.press("Enter")
    apage.wait_for_function("() => document.querySelectorAll('#toast-container .toast-msg').length === 2")
    assert apage.evaluate(TOASTS)[0] == "✅ Loaded #229 into DRYBOX-1:1"


def test_its_answers_stay_in_their_place_on_a_narrow_phone(apage):
    """360 px wide, a name's longest word made the three answers' row 9 px wider than its place;
    and where words may break for that, a swatch still stands on its number's line."""
    apage.set_viewport_size({"width": 360, "height": 844})
    _ask_on_page(apage, _change(spools=LONG))
    apage.wait_for_timeout(100)
    has, needs, apart = apage.evaluate("""(q) => { const b = document.querySelector(q + ' .fcc-apc-btns');
        return [b.clientWidth, b.scrollWidth, Array.from(document.querySelectorAll(q + ' .fcc-spool-ref .fcc-keep-whole'))
            .filter((e) => e.getClientRects().length > 1).length]; }""", Q)
    assert needs <= has + 1 and apart == 0, (has, needs, apart)


def test_the_two_tiles_stand_as_on_dereks_picture(apage):
    """2026-12-27: the question 44rem wide, and each tile as wide as its list, also where the one
    list stands above the other."""
    _ask_on_page(apage)
    assert round(apage.locator(Q + " .fcc-apc-panel").bounding_box()["width"]) == 44 * 16
    apage.set_viewport_size({"width": 600, "height": 1000})
    apage.wait_for_timeout(100)
    spare = apage.evaluate("""(q) => Array.from(document.querySelectorAll(q + ' .fcc-apc-section')).map((s) => Math.round(
        s.getBoundingClientRect().width - s.querySelector('.fcc-spool-tile').getBoundingClientRect().width))""", Q)
    assert spare == [0, 0], spare


@pytest.mark.parametrize("gone", ["cleared by hand", "its time over"])
def test_a_toast_on_its_way_out_is_not_said_again(apage, gone):
    """It is on the page for a moment yet when the question opens."""
    apage.evaluate("""([change, byHand]) => new Promise((done) => {
        showToast('⚠️ read already', 'warning', byHand ? 7000 : 60); showToast('✅ Loaded #229', 'success', 4000);
        const el = Array.from(document.querySelectorAll('#toast-container .toast-msg')).find((t) => t.textContent.includes('read already'));
        if (byHand) el.click();
        const look = setInterval(() => { if (el.style.opacity !== '0') return;
            clearInterval(look); window.askPrintChange({ print_changes: [change] }); done(); }, 5); })""",
                   [_change(), gone == "cleared by hand"])
    apage.wait_for_selector(Q)
    _later(apage)
    apage.keyboard.press("Escape")
    apage.wait_for_function("() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))"
                            ".some((t) => t.innerText.includes('HEAD-1'))")
    said = apage.evaluate(TOASTS)
    assert len(said) == 2 and said[0].startswith("✅ Loaded #229"), said


def test_a_toast_its_names_make_long_is_a_long_one(apage):
    """The smaller text of a long toast on a phone goes by what is drawn."""
    apage.evaluate("""() => { const s = { 229: { name: 'Another Maker PETG (Transparent Orange Glow)', color: 'ff8c1a' } };
        showToast('✅ Loaded #229', 'success', 4000, s); showToast('✅ Loaded #229', 'success', 4000); }""")
    assert apage.evaluate("() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))"
                          ".map((t) => t.dataset.long || '')") == ["1", ""]
