"""Group 72: the question FCC asks right after a spool is changed on a toolhead in the middle
of a print, through BOTH halves: the real browser modules under node, the real app, engine and
print monitor behind them (tests/roundtrip_harness.py; ctl('print') lets the monitor look at a
printer, ctl('latch') reads what FCC keeps of its print).

Job 1142 prints on the XL: #42 on XL-1 out of LR-MDB-1 slot 1, #57 on XL-2. At 42% it runs
out, #229 is scanned into slot 1, and FCC loads it onto XL-1 with nothing asked, as before.
Then it asks what that means for the print.

On the commit before Group 72 no answer carries a change and window.askPrintChange doesn't
exist: every test here that waits for the question fails there.
"""
from __future__ import annotations

import json

import pytest

from roundtrip_harness import ALL_LOCATIONS_JS, LM, QS, SCAN, run, world
from test_core1_return_ejectall_js import NODE, NODE_SKIP_REASON, run_js
from test_head_load_confirm_js import PRELUDE

pytestmark = pytest.mark.skipif(NODE is None, reason=NODE_SKIP_REASON)

PICK = ["overlay_mount.js", "inv_core.js", "ui_builder.js", "slot_picker.js", "inv_cmd.js"]


def _spool(loc, used, name="White", **extra):
    return {"location": loc, "used_weight": used, "remaining_weight": 1000.0 - used, "extra": extra,
            "filament": {"name": name, "material": "PETG", "color_hex": "ffffff", "vendor": {"name": "Acme"}}}


def _shop(printing=()):
    return world({42: _spool("XL-1", 962.0, physical_source="LR-MDB-1", physical_source_slot="1"),
                  57: _spool("XL-2", 10.0, name="Black"),
                  229: _spool("CR-CT-2-R1", 325.0), 300: _spool("CR-CT-2-R1", 5.0)}, printing=printing,
                 buffer=[{"id": 229, "display": "#229"}, {"id": 300, "display": "#300"}])     # FCC's own, which a slot scan reads


# A question's HTML as its words.
WORDS = r"""
const words = (h) => String(h || '').replace(/<\/div>/g, ' ').replace(/<[^>]*>/g, '').replace(/&#39;/g, "'").replace(/\s+/g, ' ').trim();
"""

# Job 1142 to its run-out at 42%, and the page's helpers. `scan`: #229 from this page's buffer
# into the slot that feeds XL-1. `question`: the one on the page now, null with none.
RUN_OUT = ALL_LOCATIONS_JS + WORDS + r"""
const look = (state, progress, over) => ctl('print', Object.assign({ printer: 'XL', state, progress }, over || {}));
const latch = async () => { const l = await ctl('latch', { printer: 'XL' });
  return { start: l.start_spools || null, open: (l.pending_changes || []).map(c => [c.from_sid, c.to_sid, !!c.said]),
           swaps: (l.swap_log || []).map(e => [e.from_sid, e.to_sid, Math.round(e.progress * 100), e.asked || null]) }; };
const question = () => (window._fccOpenMoveQuestions || []).some(q => q.element && q.element.id === 'fcc-print-change-question')
  ? html().filter(h => words(h).includes('changed mid-print')).pop() : null;
const scan = async (sid) => { state.heldSpools = [{ id: sid, display: `#${sid} Acme PETG (White)`, color: 'ffffff' }];
  window.processScan('LOC:LR-MDB-1:SLOT:1', 'barcode'); await __settle(1200); };
const answers = () => posts('/api/print_change').map(b => b.answer);
// A wait lasts until every request sent has its answer, and a moment more: on a busy PC the
// question was looked for before the scan's answer was in.
let out = 0; const fetch0 = window.fetch, settle0 = globalThis.__settle;
window.fetch = (u, o) => { out += 1; return fetch0(u, o).finally(() => { out -= 1; }); };
globalThis.__settle = async (ms) => { await settle0(ms);
  for (let i = 0; out && i < 600; i++) { await settle0(50); if (!out) await settle0(300); } };
await look('PRINTING', 0.40);
await look('ATTENTION', 0.42);
"""

BY = {"the button": "await click('{sel}');",
      "its QR": "window.processScan('CMD:{cmd}:' + Object.keys(window._fccActiveConfirms).pop(), 'barcode'); await __settle(900);"}
ANSWERS = {
    "came_off": (".fcc-apc-yes", "CONFIRM", [[42, 229, 42, "came_off"]], {"0": 42, "1": 57}, [],
                 "🔁 XL-1: #42 came off at ~42% of job 1142, and #229 prints from there."),
    "out_of_date": (".fcc-apc-store", "STORE", [], {"0": 229, "1": 57}, [],
                    "🔁 XL-1: #229 was on it all along in job 1142 (FCC had #42)."),
    "not_sure": (".fcc-apc-no", "CANCEL", [], {"0": 42, "1": 57}, [[42, 229, True]],
                 "🔁 XL-1: left for the review of job 1142."),
}


@pytest.mark.parametrize("by", list(BY))
@pytest.mark.parametrize("answer", list(ANSWERS))
def test_a_slot_scan_at_a_run_out_asks_and_keeps_the_answer(tmp_path, answer, by):
    sel, cmd, swaps, start, still_open, toast = ANSWERS[answer]
    res = run(tmp_path, _shop(), SCAN, RUN_OUT + f"""
await scan(229);
const q = question();
const before = await latch();
{BY[by].format(sel=sel, cmd=cmd)}
const st = await ctl('state');
return {{ q: words(q), before, after: await latch(), gone: question() === null, answers: answers(), toasts: toasts(),
         on: st.spools['229'].location, held: state.heldSpools.map(s => s.id) }};
""")
    assert "XL is paused at ~42% of job 1142. This print had #42" in res["q"], res["q"]
    assert "on XL-1, and #229" in res["q"] and "is on it now. Did #42" in res["q"], res["q"]
    assert res["on"] == "XL-1" and res["held"] == [42]                 # the move itself, as before
    assert res["before"]["open"] == [[42, 229, False]] and res["before"]["swaps"] == []
    assert res["answers"] == [answer] and res["gone"]
    assert (res["after"]["swaps"], res["after"]["start"], res["after"]["open"]) == (swaps, start, still_open), res["after"]
    assert res["toasts"][-1]["msg"] == toast, res["toasts"]
    assert res["toasts"][-1]["type"] == ("info" if answer == "not_sure" else "success")
    assert res["unhandled"] == []


@pytest.mark.parametrize("press", ["Escape", "Enter"])
def test_escape_and_enter_leave_it_for_the_review(tmp_path, press):
    """The question opens on Not sure: an Enter nobody meant for it changes nothing."""
    res = run(tmp_path, _shop(), SCAN, RUN_OUT + f"""
await scan(229);
const focus = lastMount().opts.initialFocus;
document.activeElement = null;
if ('{press}' === 'Escape') {{ lastMount().opts.onEscape(); await __settle(900); }} else await key('Enter');
return {{ focus, answers: answers(), after: await latch() }};
""")
    assert res["focus"] == ".fcc-apc-no" and res["answers"] == ["not_sure"], res
    assert res["after"]["swaps"] == [] and res["after"]["start"] == {"0": 42, "1": 57}


def test_a_move_that_changes_no_print_asks_nothing(tmp_path):
    """The same scan with the XL idle, and a store on a shelf in the middle of the print."""
    res = run(tmp_path, _shop(), SCAN, ALL_LOCATIONS_JS + r"""
state.heldSpools = [{ id: 229, display: '#229' }];
window.processScan('LOC:LR-MDB-1:SLOT:1', 'barcode'); await __settle(1200);
const idle = [html().length, posts('/api/print_change').length];
await ctl('print', { printer: 'XL', state: 'PRINTING', progress: 0.10 });
state.heldSpools = [{ id: 300, display: '#300' }];
window.processScan('LOC:PM-DB-3:SLOT:1', 'barcode'); await __settle(1200);
return { idle, printing: [html().length, posts('/api/print_change').length] };
""")
    assert res == {"idle": [0, 0], "printing": [0, 0], "unhandled": []}, res


def test_while_it_prints_the_printing_question_comes_first(tmp_path):
    res = run(tmp_path, _shop(), SCAN, RUN_OUT + r"""
await look('PRINTING', 0.47);
await scan(229);
const first = words(html().pop());
const early = question();
await click('.fcc-apc-yes', 1500);
const second = words(question());
await click('.fcc-apc-yes');
return { first, early, second, asked: html().length, after: await latch() };
""")
    assert "XL is PRINTING" in res["first"] and res["early"] is None, res
    # It went on from the pause at 42%, and a spool can't come off a moving toolhead.
    assert "XL is printing (~47% of job 1142), and was last paused at ~42%." in res["second"], res["second"]
    assert "come off at that pause?" in res["second"] and res["asked"] == 2
    assert res["after"]["swaps"] == [[42, 229, 42, "came_off"]]


def test_a_cancelled_printing_question_moves_nothing_and_asks_nothing(tmp_path):
    res = run(tmp_path, _shop(), SCAN, RUN_OUT + r"""
await look('PRINTING', 0.47);
await scan(229);
await click('.fcc-apc-no', 1200);
return { asked: html().length, posts: posts('/api/print_change').length, after: await latch() };
""")
    assert (res["asked"], res["posts"], res["after"]["open"]) == (1, 0, []), res


def test_other_scans_wait_and_say_so(tmp_path):
    """The next spool scanned over the open question does nothing and is said on it; so does
    a dialog's Cancel QR that has closed. A plain CMD:CANCEL is Not sure."""
    res = run(tmp_path, _shop(), SCAN, RUN_OUT + r"""
await scan(229);
const said = () => lastMount().el.querySelector('.fcc-apc-status').innerText || lastMount().el.querySelector('.fcc-apc-status').textContent;
const sent = __rec.fetches.length;
window.processScan('ID:300', 'barcode'); await __settle(300);
const spool = [said(), question() !== null];
window.processScan('CMD:CANCEL:fcc-cqr-999-zz', 'barcode'); await __settle(300);
const stale = [said(), question() !== null];
const scans = __rec.fetches.slice(sent).filter(f => f.url === '/api/identify_scan').length;
window.processScan('CMD:CANCEL', 'barcode'); await __settle(900);
return { spool, stale, scans, answers: answers(), held: state.heldSpools.map(s => s.id) };
""")
    assert res["spool"] == ["Answer the question on screen first: it came off, FCC had it wrong, or Not sure. "
                            "(Ignored: ID:300)", True], res["spool"]
    assert res["stale"][1] and "belongs to a dialog that has closed" in res["stale"][0]
    assert res["scans"] == 0 and res["answers"] == ["not_sure"] and res["held"] == [42], res


def test_an_answer_that_comes_after_the_print_ended_is_said(tmp_path):
    """Finished with the question still open: the review asks about it instead."""
    res = run(tmp_path, _shop(), SCAN, RUN_OUT + r"""
await scan(229);
await look('FINISHED', 1.0);
await click('.fcc-apc-yes');
return { toast: toasts().pop(), status: __rec.answers.filter(a => a.url === '/api/print_change').map(a => a.status) };
""")
    assert res["status"] == [409] and res["toast"]["type"] == "warning", res
    assert res["toast"]["msg"].startswith("⚠️ Job 1142 ended before your answer"), res["toast"]


def test_undo_takes_the_change_back(tmp_path):
    """Undo Last Move after an answer: its question says so, and the record FCC had for the
    print is back."""
    res = run(tmp_path, _shop(), SCAN, RUN_OUT + r"""
await scan(229);
await click('.fcc-apc-store');
const told = await latch();
const undo = async (b) => (await window.fetch('/api/undo', { method: 'POST', body: JSON.stringify(b) })).json();
const asked = await undo({});
const r = await undo({ confirm: true, undo_id: asked.undo_id, confirmed_toolheads: [], restore: asked.restore });
const st = await ctl('state');
return { told: told.start, asked: asked.msg, after: (await latch()).start, on: st.spools['42'].location, r };
""")
    assert res["told"] == {"0": 229, "1": 57} and res["after"] == {"0": 42, "1": 57}, res
    assert "forgets what you told it about XL-1 for job 1142" in res["asked"] and res["on"] == "XL-1", res


def test_a_quick_swap_tap_asks_after_its_own_confirm(tmp_path):
    """#229 waits in LR-MDB-1 slot 1, which feeds XL-1; its tile is tapped at the run-out."""
    shop = _shop()
    shop["spools"][42] = _spool("XL-1", 962.0, physical_source="CR-CT-2-R1")
    shop["spools"][229] = _spool("LR-MDB-1", 325.0, container_slot="1")
    res = run(tmp_path, shop, QS, RUN_OUT + r"""
window.quickSwapTap({ dataset: { toolhead: 'XL-1', box: 'LR-MDB-1', slot: '1' }, hasAttribute: () => false, querySelector: () => null });
await __settle(1500);
const own = html().pop().includes('fcc-quickswap-confirm');
await click('#fcc-quickswap-yes', 1500);
const q = words(question());
await click('.fcc-apc-yes');
return { own, q, answers: answers(), after: await latch() };
""")
    assert res["own"] and "This print had #42" in res["q"], res
    assert res["answers"] == ["came_off"] and res["after"]["swaps"] == [[42, 229, 42, "came_off"]]


def test_the_location_manager_asks_too(tmp_path):
    res = run(tmp_path, _shop(), LM, RUN_OUT + r"""
state.heldSpools = [{ id: 229, display: '#229' }];
window.doAssign('XL-1', 229, null);
await __settle(1500);
const q = words(question());
await click('.fcc-apc-no');
return { q, answers: answers() };
""")
    assert "XL is paused at ~42% of job 1142." in res["q"] and res["answers"] == ["not_sure"], res


# =========================================================================== #
# Its words and its ways, with an answer made up                              #
# =========================================================================== #

def _change(key="k1", **over):
    """A change as print_monitor hands it to the page."""
    c = {"key": key, "printer": "XL", "job_id": 1142, "position": 0, "toolhead": "HEAD-1", "from_sid": 42,
         "to_sid": 229, "progress": 0.42, "reached": 0.42, "printing": False, "where": "pause", "runout": True,
         "lost": None, "weighed": False, "review": True, "since": None,
         "spools": {"42": {"id": 42, "name": "Acme PETG (White)", "display": "#42 [Legacy: 7] Acme PETG (White)",
                           "color": "ffffff", "color_direction": "longitudinal", "grams": 38.0},
                    "229": {"id": 229, "name": "Acme PETG (Black)", "display": "#229 Acme PETG (Black)",
                            "color": "000000", "color_direction": "longitudinal", "grams": 674.6}}}
    c.update(over)
    return c


ASK = WORDS + r"""
const part = (h, cls) => words((h.match(new RegExp('<(\\w+)[^>]*class="[^"]*' + cls + '[^"]*"[\\s\\S]*?</\\1>')) || [''])[0]);
const upNow = () => (window._fccOpenMoveQuestions || []).length;
const told = [];
window.__extra = (url) => (url === '/api/print_change' ? (told.push(1), window.__told || { body: { success: true, recorded: 'x', msg: 'long', short: 'HEAD-1: short.', spools: {} } }) : null);
const ask = async (answer) => { const n = window.askPrintChange(answer).length; await __settle(120); return n; };
"""


def _ask(tmp_path, body, modules=None):
    res = run_js(tmp_path, modules or ["inv_core.js", "ui_builder.js"], PRELUDE + ASK + body)
    assert res["unhandled"] == [], res["unhandled"]
    return res


@pytest.mark.parametrize("over,now,asks,yes,caption,border", [
    ({}, "XL is paused at ~42% of job 1142.", "Did #42 Acme PETG (White) come off here?",
     "#42 Acme PETG (White) came off here", "Scan: it came off here", "#0dcaf0"),
    ({"printing": True, "where": "printing"}, "XL is printing (~42% of job 1142).",
     "Did #42 Acme PETG (White) come off here?", "#42 Acme PETG (White) came off here", "Scan: it came off here", "#ff8800"),
    ({"printing": True, "where": "last_pause", "reached": 0.47},
     "XL is printing (~47% of job 1142), and was last paused at ~42%.",
     "Did #42 Acme PETG (White) come off at that pause?", "#42 Acme PETG (White) came off at that pause",
     "Scan: it came off at that pause", "#ff8800"),
    ({"printing": True, "where": "pause", "reached": 0.43},
     "XL is printing (~43% of job 1142), and was last paused at ~42%.",
     "Did #42 Acme PETG (White) come off at that pause?", "#42 Acme PETG (White) came off at that pause",
     "Scan: it came off at that pause", "#ff8800"),
    ({"where": "pause", "lost": {"progress": 0.30, "seen": "14:02", "back": None}},
     "FCC can't see XL: it last saw job 1142 at ~30% (14:02).",
     "Did #42 Acme PETG (White) come off during this print?", "#42 Acme PETG (White) came off during this print",
     "Scan: it came off during this print", "#0dcaf0"),
    ({"printing": True, "where": "printing", "reached": 0.55, "lost": {"progress": 0.30, "seen": "14:02", "back": "14:20"}},
     "XL is printing (~55% of job 1142), and FCC couldn't see it from ~30% (14:02) to 14:20.",
     "Did #42 Acme PETG (White) come off during this print?", "#42 Acme PETG (White) came off during this print",
     "Scan: it came off during this print", "#ff8800"),
], ids=["at a pause", "while it prints", "printing again", "it went on as it was asked", "out of sight", "seen again"])
def test_the_words_name_the_point_fcc_means(tmp_path, over, now, asks, yes, caption, border):
    res = _ask(tmp_path, f"""
await ask({{ print_changes: [{json.dumps(_change(**over))}] }});
const h = html().pop();
const row = (lastMount().el.children || []).map(c => c.innerHTML || '').join('');
return {{ title: part(h, 'fcc-apc-title'), msg: part(h, 'fcc-apc-msg'), yes: part(h, 'fcc-apc-yes'), store: part(h, 'fcc-apc-store'),
         no: part(h, 'fcc-apc-no'), hint: part(h, 'fcc-apc-hint'), captions: words(row), border: (h.match(/border:2px solid (#\\w+)/) || [])[1],
         opts: {{ focus: lastMount().opts.initialFocus, id: lastMount().opts.id }} }};
""")
    assert res["title"] == "🔁 HEAD-1 changed mid-print"
    assert res["msg"] == (f"{now} This print had #42 Acme PETG (White) on HEAD-1, and #229 Acme PETG (Black) is on it now. "
                          f"{asks}"), res["msg"]
    assert (res["yes"], res["store"], res["no"]) == (
        yes, "FCC had it wrong: #229 Acme PETG (Black) was on it all along", "Not sure")
    assert caption in res["captions"] and "Scan: FCC had it wrong" in res["captions"] and "Scan: not sure" in res["captions"]
    assert res["hint"] == "Enter or Esc leaves it for the print's review" and res["border"] == border
    assert res["opts"] == {"focus": ".fcc-apc-no", "id": "fcc-print-change-question"}


def test_each_spool_stands_as_a_tile_with_its_grams(tmp_path):
    """Derek's look of 2026-12-27: the two spools side by side, each with its color, number,
    name and grams. The old one's are what it had before this print, unless it was weighed
    since; grams FCC couldn't read are left out."""
    unread = {k: dict(v, grams=None) for k, v in _change()["spools"].items()}
    res = _ask(tmp_path, f"""
const out = {{}};
await ask({{ print_changes: [{json.dumps(_change())}] }});
out.plain = words(html().pop()); await click('.fcc-apc-no');
await ask({{ print_changes: [{json.dumps(_change("k2", weighed=True))}] }});
out.weighed = words(html().pop()); await click('.fcc-apc-no');
await ask({{ print_changes: [{json.dumps(_change("k3", spools=unread))}] }});
out.unread = words(html().pop()); await click('.fcc-apc-no');
await ask({{ print_changes: [{json.dumps(_change("k4", weighed_in_print=True))}] }});
out.during = words(html().pop()); await click('.fcc-apc-no');
return out;
""")
    assert ("This print had #42 [Legacy: 7] Acme PETG (White)38g before this print On HEAD-1 now "
            "#229 Acme PETG (Black)675g") in res["plain"], res["plain"]
    assert "38g, weighed since it came off" in res["weighed"], res["weighed"]
    assert "38g, weighed during this print" in res["during"], res["during"]
    assert "before this print" not in res["unread"] and "0g" not in res["unread"], res["unread"]


def test_one_change_is_asked_once_and_several_in_turn(tmp_path):
    """A wizard's new spools, each its own answer inside one: asked one after the other, in
    their order, however often the answer is read."""
    answer = {"location_results": {"5": {"print_changes": [_change("a")]},
                                   "6": {"print_changes": [_change("b", toolhead="HEAD-2")]}}}
    res = _ask(tmp_path, f"""
const answer = {json.dumps(answer)};
const n = [await ask(answer), await ask(answer), await ask({{ smart_move: answer.location_results['5'] }})];
const first = [part(html().pop(), 'fcc-apc-title'), upNow()];
await click('.fcc-apc-no'); await __settle(500);
const second = [part(html().pop(), 'fcc-apc-title'), upNow()];
await click('.fcc-apc-no'); await __settle(500);
return {{ n, first, second, left: upNow(), keys: posts('/api/print_change').map(b => b.key), asked: html().length }};
""")
    assert res["n"] == [2, 0, 0]
    assert res["first"] == ["🔁 HEAD-1 changed mid-print", 1] and res["second"] == ["🔁 HEAD-2 changed mid-print", 1]
    assert (res["left"], res["keys"], res["asked"]) == (0, ["a", "b"], 2), res


@pytest.mark.parametrize("busy", ["another question", "a picker loop", "the slot picker", "a confirm window"])
def test_it_waits_until_nothing_else_is_asked(tmp_path, busy):
    res = _ask(tmp_path, {
        "another question": "window.confirmActivePrint({ title: 'Load #57 onto XL-1?', msg: 'x', onConfirm() {}, onCancel() {} });"
                            " const free = () => click('.fcc-apc-no');",
        "a picker loop": "let on = true; window.fccPlacingSpools = () => on; const free = async () => { on = false; };",
        "the slot picker": "let on = true; window.isSlotPickerOpen = () => on; const free = async () => { on = false; };",
        "a confirm window": "const m = document.getElementById('confirmModal').classList; m.add('show');"
                            " const free = async () => m.remove('show');",
    }[busy] + f"""
const asked = () => html().filter(h => words(h).includes('changed mid-print')).length;
await ask({{ print_changes: [{json.dumps(_change())}] }});
await __settle(700);
const held = asked();
await free(); await __settle(700);
return {{ held, after: asked() }};
""")
    assert res["held"] == 0 and res["after"] == 1, res


def test_a_heads_second_change_says_from_where_fcc_had_it_wrong(tmp_path):
    """#42 → #229 at 30% was answered, so "all along" would promise #300 what #42 printed."""
    res = _ask(tmp_path, f"""
await ask({{ print_changes: [{json.dumps(_change(from_sid=229, to_sid=300, since=0.304, spools={"229": _change()["spools"]["229"], "300": dict(_change()["spools"]["42"], id=300)}))}] }});
return {{ store: part(html().pop(), 'fcc-apc-store') }};
""")
    assert res["store"] == "FCC had it wrong: #300 Acme PETG (White) has been on it since ~30%"


@pytest.mark.parametrize("weigh,overlay,no", [
    ("window.askRefillPlace(57, { place: 'HEAD-1', room: '', held_by: [] })", "fcc-refill-place", "#fcc-refill-leave"),
    ("window.showArchiveEmptyWeightPrompt(57, 7)", "fcc-archive-empty-overlay", "#fcc-archive-later")],
    ids=["where a refilled spool goes", "the empty spool's weight"])
def test_a_weigh_question_waits_for_its_answer(tmp_path, weigh, overlay, no):
    """It opened behind this one, unseen, and took the next scan: a place's label moved the spool
    there. The second press of a double Enter on this one's answer isn't the next one's either."""
    res = _ask(tmp_path, f"""
const extra = window.__extra;
window.__extra = (url) => (/filament_details/.test(url) ? {{ body: {{ id: 7, name: 'Blue', material: 'PLA', spool_weight: null, vendor: {{ id: 3, name: 'Acme' }} }} }} : extra(url));
const up = () => __rec.overlays.filter((o) => o.id === '{overlay}' && !o.closed).length;
await ask({{ print_changes: [{json.dumps(_change())}] }});
{weigh}; await __settle(700);
const behind = up();
delete window.fccQuestionArmMs;
await click('.fcc-apc-no'); await __settle(450);
const opened = up();
const leave = () => {{ const b = lastMount().el.querySelector('{no}'); b.onclick({{ type: 'click', detail: 0, preventDefault() {{}}, stopPropagation() {{}} }}); }};
leave(); await __settle(60);
const second = up();
await __settle(700); leave(); await __settle(60);
return {{ behind, opened, second, later: up() }};
""", ["inv_core.js", "ui_builder.js", "inv_details.js"])
    assert res == {"behind": 0, "opened": 1, "second": 1, "later": 0, "unhandled": []}, res


def test_with_no_review_to_come_none_is_promised(tmp_path):
    """Print files aren't downloaded there (dev): no review will ask."""
    res = _ask(tmp_path, f"""
await ask({{ print_changes: [{json.dumps(_change(review=False))}] }});
const hint = part(html().pop(), 'fcc-apc-hint');
window.__told = {{ status: 502, body: {{}} }};
await click('.fcc-apc-yes'); await __settle(200);
return {{ hint, toast: toasts().pop() }};
""")
    assert res["hint"] == "Enter or Esc leaves it unanswered" and "HTTP 502" in res["toast"]["msg"], res
    assert "review" not in res["toast"]["msg"], res["toast"]


@pytest.mark.parametrize("answer,said", [
    ("no answer", "FCC didn't answer"),
    ({"status": 502, "body": {}}, "FCC answered with an error (HTTP 502)"),
    ({"status": 200, "body": {}}, "FCC's answer couldn't be read"),
], ids=["none", "an error", "no words in it"])
def test_an_answer_that_says_nothing_is_not_called_lost(tmp_path, answer, said):
    """It may have landed all the same, so FCC says it can't tell, and what it was answered."""
    res = _ask(tmp_path, f"""
await ask({{ print_changes: [{json.dumps(_change())}] }});
const answer = {json.dumps(answer)}, fetch0 = window.fetch;
if (answer === 'no answer') window.fetch = (u, o) => (u === '/api/print_change' ? Promise.reject(new Error('timed out')) : fetch0(u, o));
else window.__told = answer;
await click('.fcc-apc-yes'); await __settle(200);
return {{ toast: toasts().pop(), log: posts('/api/log_event').map(b => b.msg) }};
""")
    assert res["toast"] == {"msg": f"⚠️ {said}, so it can't say whether your answer about HEAD-1 was recorded. If it "
                                   "wasn't, the print's review asks when the print ends.", "type": "error"}
    assert any("can&#39;t say whether your answer about HEAD-1 was recorded" in m for m in res["log"]), res["log"]


def test_with_finished_prints_left_alone_a_lost_answer_promises_a_cancelled_prints_review_only(tmp_path):
    res = _ask(tmp_path, f"""
await ask({{ print_changes: [{json.dumps(_change(review="cancelled"))}] }});
window.__told = {{ status: 502, body: {{}} }};
const hint = part(html().pop(), 'fcc-apc-hint');
await click('.fcc-apc-yes'); await __settle(200);
return {{ toast: toasts().pop(), hint }};
""")
    assert res["hint"] == "Enter or Esc leaves it for the print's review"
    assert res["toast"]["msg"].endswith("If it wasn't, the print's review asks if it is cancelled."), res


def test_a_head_that_changed_again_before_it_was_asked_about_is_asked_once(tmp_path):
    """Two spools picked onto one toolhead in one picker loop, the second to put the first right:
    FCC waits for the second's answer alone, and refused any to a question about the first."""
    other = _change("c", toolhead="HEAD-2")
    res = _ask(tmp_path, f"""
let on = true; window.fccPlacingSpools = () => on;
await ask({{ print_changes: [{json.dumps(_change("a"))}] }});
await ask({{ print_changes: [{json.dumps(other)}] }});
await ask({{ print_changes: [{json.dumps(_change("b", to_sid=300, spools={"42": _change()["spools"]["42"], "300": dict(_change()["spools"]["229"], id=300)}))}] }});
on = false; await __settle(500);
const first = part(html().pop(), 'fcc-apc-title'); await click('.fcc-apc-no'); await __settle(500);
const second = part(html().pop(), 'fcc-apc-msg'); await click('.fcc-apc-no'); await __settle(500);
return {{ first, second, keys: posts('/api/print_change').map(b => b.key), left: upNow() }};
""")
    assert res["keys"] == ["c", "b"] and res["left"] == 0, res
    assert res["first"] == "🔁 HEAD-2 changed mid-print" and "and #300 Acme PETG (Black) is on it now" in res["second"], res


def test_the_page_says_while_that_question_waits_or_is_up(tmp_path):
    """window.fccPrintChangeWaits: a weigh question (inv_details.js) stays behind it, and behind
    its answer, whose words come first."""
    res = _ask(tmp_path, f"""
const seen = [window.fccPrintChangeWaits()];
let on = true; window.fccPlacingSpools = () => on;
await ask({{ print_changes: [{json.dumps(_change())}] }}); seen.push(window.fccPrintChangeWaits());
on = false; await __settle(500); seen.push(window.fccPrintChangeWaits());
let answer; const fetch0 = window.fetch;
window.fetch = (u, o) => (u === '/api/print_change' ? new Promise((r) => {{ answer = () => r(fetch0(u, o)); }}) : fetch0(u, o));
await click('.fcc-apc-no'); seen.push(window.fccPrintChangeWaits());
answer(); await __settle(100); seen.push(window.fccPrintChangeWaits());
return {{ seen }};
""")
    assert res["seen"] == [False, True, True, True, False], res


def test_a_name_from_spoolman_is_only_text(tmp_path):
    bad = {"id": 42, "name": '<img src=x onerror="hack()">', "display": '#42 <img src=x onerror="hack()">',
           "color": '"><script>hack()</script>', "grams": 5}
    res = _ask(tmp_path, f"""
await ask({{ print_changes: [{json.dumps(_change(toolhead="<b>H</b>", spools={"42": bad, "229": bad}))}] }});
return {{ h: html().pop() }};
""")
    assert "<img" not in res["h"] and "<script" not in res["h"] and "<b>H" not in res["h"], res["h"]


def test_no_other_question_changes(tmp_path):
    """The options this one adds, left out: the load question still opens on its store."""
    res = _ask(tmp_path, r"""
const calls = [];
window.confirmActivePrint({ title: 'Load #42 onto HEAD-1?', msg: '#42 feeds HEAD-1', loadLabel: 'Load it instead',
    storeLabel: 'Just store it', onConfirm: () => calls.push('load'), onStore: () => calls.push('store'), onCancel() {} });
const h = html().pop();
document.activeElement = null; await key('Enter');
return { title: part(h, 'fcc-apc-title'), hint: part(h, 'fcc-apc-hint'), focus: lastMount().opts.initialFocus, calls,
         pair: h.includes('fcc-apc-pair'), named: h.includes('fcc-spool-ref') };
""")
    assert res == {"title": "🔁 Load #42 onto HEAD-1?", "hint": "Enter stores it · Esc cancels", "focus": ".fcc-apc-store",
                   "calls": ["store"], "pair": False, "named": False, "unhandled": []}, res
