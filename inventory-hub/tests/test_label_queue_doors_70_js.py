"""Group 70.3 / 70.4 (a): a label queued says whether it was added, and a spool card's
label QR queues the label, under node's `vm` (no browser): the REAL inv_core.js,
ui_builder.js, inv_queue.js and inv_cmd.js.

Every door that queues one label toasted "Added to Print Queue" (or "Label added to
print queue!") whatever happened: addToQueue answers false for a label queued
already, and those doors never read it. Now addToQueue(item, {say: true}) says which,
in one set of words: "Added #57's label to the print queue." (4 s) or "#57's label is
already in the print queue." (4 s); a filament is "filament #12", a place its id.
Without `say` it stays quiet, so a door that queues many labels keeps its summary.
One label is one entry whatever form its id came in (57 or "57").

The QR under a card's 🖨️ LABEL (CMD:PRINT:<id>) called printLabel, February's
browser print, which wrote into an element no page has: every scan ended in
"Connection Error". It now queues the label as the button does, with its INFO
Activity Log line; anything after CMD:PRINT: that isn't a spool number queues nothing
and says so (7 s, a WARNING line, the scan's text escaped).

Group 70b.6 (Derek, 2026-12-17: "pressing multiple times could queue up multiple ... (As
in changes the count)"): a one-label 🖨️ (labelPrintPress) pressed again for a label the
queue holds adds a copy, through /api/state/queue/copies with `add`, and says the count
FCC holds ("Added another copy of #57's label: it prints 2 copies now."), up to 10. The
second press of a double press counts once, and so does a scanner's second read of a
card's QR. addToQueue's own doors still say "already in the print queue".

Base proof (b9d62439): every test fails there.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

import pytest

from test_core1_return_ejectall_js import pytestmark, run_js  # noqa: F401  (pytestmark: skip without node)
from test_head_load_confirm_js import PRELUDE  # noqa: E402

MODULES = ["inv_core.js", "ui_builder.js", "inv_queue.js", "inv_cmd.js"]
ROOT = Path(__file__).resolve().parent.parent

COMMON = r"""
window.labelQueue.length = 0;
window.__extra = (url) => url === '/api/print_queue/set_flag' ? { body: { success: true } } : null;
__rec.toastMs = [];
const __plainTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms, ...rest) => {
  if (fn && fn.name === 'dismiss') __rec.toastMs.push(ms);
  return __plainTimeout(fn, ms, ...rest);
};
const said = () => toasts().map((t, i) => [t.msg, t.type, __rec.toastMs[i]]);
const logs = () => posts('/api/log_event').map(p => [p.level, p.msg]);
const queue = () => window.labelQueue.map(i => `${i.type}:${i.id}`);
"""

ADDED_57 = ["Added #57's label to the print queue.", "success", 4000]
AGAIN_57 = ["#57's label is already in the print queue.", "info", 4000]
COPY_57 = ["Added another copy of #57's label: it prints 2 copies now.", "success", 4000]


def _run(tmp_path, body):
    res = run_js(tmp_path, MODULES, PRELUDE + COMMON + body)
    assert res["unhandled"] == [], res["unhandled"]
    return res


def test_one_label_queued_says_it_was_added_and_again_that_it_already_is(tmp_path):
    res = _run(tmp_path, """
window.addToQueue({ id: 57, type: 'spool', display: 'Spool #57' }, { say: true });
window.addToQueue({ id: '57', type: 'spool', display: 'Spool #57' }, { say: true });
window.addToQueue({ id: 12, type: 'filament', display: 'Galaxy Black' }, { say: true });
window.addToQueue({ id: 12, type: 'filament', display: 'Galaxy Black' }, { say: true });
window.addToQueue({ id: 'SHELF-1', type: 'location', display: 'Location: SHELF-1' }, { say: true });
window.addToQueue({ id: 'SHELF-1', type: 'location', display: 'Location: SHELF-1' }, { say: true });
const quiet = [window.addToQueue({ id: 60, type: 'spool' }), window.addToQueue({ id: 60, type: 'spool' })];
await __settle(60);
return { said: said(), queue: queue(), quiet, flags: posts('/api/print_queue/set_flag') };
""")
    assert res["said"] == [
        ADDED_57, AGAIN_57,
        ["Added filament #12's label to the print queue.", "success", 4000],
        ["Filament #12's label is already in the print queue.", "info", 4000],
        ["Added SHELF-1's label to the print queue.", "success", 4000],
        ["SHELF-1's label is already in the print queue.", "info", 4000],
    ], res["said"]
    assert res["queue"] == ["spool:57", "filament:12", "location:SHELF-1", "spool:60"]
    assert res["quiet"] == [True, False]
    # One flag write for each label queued, none for one queued already.
    assert res["flags"] == [{"id": 57, "type": "spool"}, {"id": 12, "type": "filament"},
                            {"id": 60, "type": "spool"}], res["flags"]


CARD = {"id": 57, "display": "#57 Some Brand PLA (Robin's Egg Blue)", "color": "ff0000",
        "location": "LR-MDB-1", "slot": "2", "details": {}}


def test_every_cards_print_button_lets_the_queue_say_what_happened(tmp_path):
    res = _run(tmp_path, """
state.allLocations = [{ LocationID: 'LR-MDB-1', Name: 'LR box', Type: 'Dryer Box', 'Max Spools': '4' }];
const decode = (s) => s.replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, '<')
  .replace(/&gt;/g, '>').replace(/&amp;/g, '&');
window.fccLabelPressAgainMs = 0;     // every press a person's own (the double press: below)
const out = {};
for (const mode of ['search', 'loc_list', 'loc_grid', 'quickswap', 'buffer']) {
  const html = window.SpoolCardBuilder.buildCard(Object.assign({}, %s), mode,
    { index: 0, locId: 'LR-MDB-1', slotNum: 2, isFirst: true });
  const handlers = [...html.matchAll(/onclick="([^"]*)"/g)].map(m => decode(m[1]))
    .filter(code => code.includes('labelPrintPress('));
  out[mode] = [];
  for (const code of handlers) {
    window.labelQueue.length = 0;
    const before = toasts().length;
    const sent = posts('/api/state/queue/copies').length;
    // Group 70b.6: pressed again, it adds a copy (each press a person's own, apart).
    for (let i = 0; i < 2; i += 1) { new Function('event', code)({ stopPropagation() {} }); await __settle(40); }
    out[mode].push({ said: said().slice(before), copies: posts('/api/state/queue/copies').slice(sent),
                     held: window.labelQueue.map(i => [`${i.type}:${i.id}`, i.copies || 1]) });
  }
}
return { out };
""" % json.dumps(CARD))
    out = res["out"]
    assert set(out) == {"search", "loc_list", "loc_grid", "quickswap", "buffer"}
    for mode, clicks in out.items():
        assert clicks, f"{mode}: no 🖨️ handler found"
        for pair in clicks:
            assert pair == {"said": [ADDED_57, COPY_57], "copies": [{"key": "spool:57", "add": 1}],
                            "held": [["spool:57", 2]]}, (mode, pair)


def test_a_cards_label_qr_queues_the_label(tmp_path):
    """Scanned again it adds a copy, as its button does (Group 70b.6); a scanner's second
    read of it, 80 ms later, counts once."""
    res = _run(tmp_path, """
window.processScan('CMD:PRINT:57', 'barcode');
await __settle(80);
window.processScan('cmd:print:0057', 'barcode');
await __settle(80);
const once = { said: said(), copies: posts('/api/state/queue/copies').length };
window.fccLabelScanAgainMs = 150;
await __settle(200);
window.processScan('CMD:PRINT:57', 'barcode');
await __settle(80);
return { once, said: said(), queue: queue(), logs: logs(), copies: posts('/api/state/queue/copies'),
         held: window.labelQueue.map(i => i.copies || 1),
         labelReads: __rec.fetches.filter(f => f.url === '/api/print_label').length };
""")
    assert res["once"] == {"said": [ADDED_57], "copies": 0}, res["once"]
    assert res["queue"] == ["spool:57"] and res["held"] == [2]
    assert res["said"] == [ADDED_57, COPY_57], res["said"]
    assert res["copies"] == [{"key": "spool:57", "add": 1}]
    # as the Activity Log draws them: its lines are HTML
    assert [[level, html.unescape(msg)] for level, msg in res["logs"]] == [
        ["INFO", "🏷️ #57's label was queued from its card's QR."],
        ["INFO", "🏷️ Another copy of #57's label was queued from its card's QR: it prints 2 copies now."]], res["logs"]
    assert res["labelReads"] == 0


# --- Group 70b.6: pressed again, a copy ----------------------------------------------

def test_a_double_press_counts_once_whether_it_adds_the_label_or_a_copy(tmp_path):
    """The second press of a double press (a mouse's, a finger's, a double Enter) never adds
    a copy nobody meant; a press after the window does."""
    res = _run(tmp_path, """
window.fccLabelPressAgainMs = 150;
const item = { id: 57, type: 'spool', display: 'Spool #57' };
window.labelPrintPress(item); window.labelPrintPress(item);
await __settle(60);
const first = { said: said(), held: window.labelQueue.map(i => i.copies || 1), copies: posts('/api/state/queue/copies').length };
await __settle(160);
window.labelPrintPress(item); window.labelPrintPress(item);
await __settle(60);
return { first, said: said(), held: window.labelQueue.map(i => i.copies || 1), copies: posts('/api/state/queue/copies') };
""")
    assert res["first"] == {"said": [ADDED_57], "held": [1], "copies": 0}, res["first"]
    assert res["said"] == [ADDED_57, COPY_57], res["said"]
    assert res["held"] == [2]
    assert res["copies"] == [{"key": "spool:57", "add": 1}]


def test_the_default_window_is_seven_tenths_of_a_second_and_a_scans_one_and_a_half():
    js = (ROOT / "static" / "js" / "modules" / "inv_queue.js").read_text(encoding="utf-8")
    assert "const PRESS_AGAIN_MS = 700;" in js and "const SCAN_AGAIN_MS = 1500;" in js


def test_ten_copies_is_the_most_and_a_press_says_so_and_sends_nothing(tmp_path):
    res = _run(tmp_path, """
window.fccLabelPressAgainMs = 0;
window.labelQueue.push({ id: 57, type: 'spool', display: 'Spool #57', copies: 10 });
window.labelPrintPress({ id: 57, type: 'spool', display: 'Spool #57' });
await __settle(60);
return { said: said(), copies: posts('/api/state/queue/copies').length, adds: posts('/api/state/queue/add').length };
""")
    assert res["said"] == [["#57's label prints 10 copies already, the most one label takes.", "warning", 7000]]
    assert res["copies"] == 0 and res["adds"] == 0


def test_fccs_own_count_is_the_one_said(tmp_path):
    """FCC adds to what it holds: another browser's presses count too, and the toast says
    FCC's count; FCC at the most says so."""
    res = _run(tmp_path, """
window.fccLabelPressAgainMs = 0;
window.labelQueue.push({ id: 57, type: 'spool', display: 'Spool #57', copies: 3 });
let atMost = false;
window.__extra = (url) => url === '/api/state/queue/copies'
  ? { body: { success: true, rev: null, copies: atMost ? 10 : 5, at_most: atMost,
              queue: [{ id: 57, type: 'spool', display: 'Spool #57', copies: atMost ? 10 : 5 }] } }
  : (url === '/api/print_queue/set_flag' ? { body: { success: true } } : null);
const item = { id: 57, type: 'spool', display: 'Spool #57' };
window.labelPrintPress(item);
await __settle(60);
const held = window.labelQueue.map(i => i.copies || 1);
atMost = true;
window.labelPrintPress(item);
await __settle(60);
return { said: said(), held, after: window.labelQueue.map(i => i.copies || 1) };
""")
    assert res["said"] == [["Added another copy of #57's label: it prints 5 copies now.", "success", 4000],
                           ["#57's label prints 10 copies already, the most one label takes.", "warning", 7000]]
    assert res["held"] == [5] and res["after"] == [10]


def test_a_copy_added_while_fcc_is_unsure_of_its_job_is_said_as_information_for_7_seconds(tmp_path):
    """The check of the review of Group 70b.7 (P5): the words ask the person to answer the job,
    and a 4 s success toast said them."""
    res = _run(tmp_path, """
window.fccLabelPressAgainMs = 0;
window.labelQueue.push({ id: 57, type: 'spool', display: 'Spool #57', copies: 2 });
window.__extra = (url) => url === '/api/state/queue/copies'
  ? { body: { success: true, rev: null, copies: 3, printing: 0, printing_way: 'commands', printing_follows: true,
              printing_state: 'unsure', printing_helper: 2,
              queue: [{ id: 57, type: 'spool', display: 'Spool #57', copies: 3 }] } }
  : (url === '/api/print_queue/set_flag' ? { body: { success: true } } : null);
window.labelPrintPress({ id: 57, type: 'spool', display: 'Spool #57' });
await __settle(60);
return { said: said() };
""")
    assert res["said"] == [["Added another copy of #57's label: the print queue holds 3 copies now. Its print job "
                            "may have printed: answer it at the top of the 🛒 Queue.", "info", 7000]]


def test_a_label_fcc_no_longer_holds_is_queued_again_by_the_press(tmp_path):
    """Printed, or taken off, since this page last read the queue: FCC's 404 says so, and
    the press queues it again, as a first press would."""
    res = _run(tmp_path, """
window.fccLabelPressAgainMs = 0;
window.labelQueue.push({ id: 57, type: 'spool', display: 'Spool #57' });
window.__extra = (url) => url === '/api/state/queue/copies'
  ? { status: 404, body: { success: false, error: 'not_queued', rev: null, queue: [],
                           msg: "That label isn't in the print queue any more." } }
  : (url === '/api/print_queue/set_flag' ? { body: { success: true } } : null);
window.labelPrintPress({ id: 57, type: 'spool', display: 'Spool #57' });
await __settle(80);
return { said: said(), queue: queue(), held: window.labelQueue.map(i => i.copies || 1),
         adds: posts('/api/state/queue/add').map(p => p.items) };
""")
    assert res["said"] == [ADDED_57], res["said"]
    assert res["queue"] == ["spool:57"] and res["held"] == [1]
    assert res["adds"] == [[{"id": 57, "type": "spool", "display": "Spool #57"}]]


def test_a_copy_fcc_didnt_answer_says_so(tmp_path):
    res = _run(tmp_path, """
window.fccLabelPressAgainMs = 0;
window.labelQueue.push({ id: 57, type: 'spool', display: 'Spool #57' });
window.__extra = (url) => url === '/api/state/queue/copies' ? { status: 502, body: { error: 'down' } } : null;
window.labelPrintPress({ id: 57, type: 'spool', display: 'Spool #57' });
await __settle(80);
return { said: said(), logs: logs() };
""")
    words = "FCC didn't answer, so #57's label may not have another copy. Check the 🛒 Queue."
    assert res["said"] == [["⚠️ " + words, "warning", 7000]], res["said"]
    # The Activity Log draws its lines as HTML: the page escapes its words there.
    assert res["logs"] == [["WARNING", "⚠️ Print Queue: " + words.replace("'", "&#39;")]], res["logs"]


def test_print_at_once_still_prints_each_press(tmp_path):
    """With Label print buttons on Print the label at once, a press prints (a copy is the
    queue's way); the second press of a double press still counts once."""
    res = _run(tmp_path, """
const printed = [];
window.labelPrintsAtOnce = () => true;
window.labelPrintNow = (item) => { printed.push(item.id); };
window.fccLabelPressAgainMs = 150;
const item = { id: 57, type: 'spool', display: 'Spool #57' };
window.labelPrintPress(item); window.labelPrintPress(item);
await __settle(200);
window.labelPrintPress(item);
await __settle(40);
return { printed, copies: posts('/api/state/queue/copies').length, adds: posts('/api/state/queue/add').length, said: said() };
""")
    got = {k: res[k] for k in ("printed", "copies", "adds", "said")}
    assert got == {"printed": [57, 57], "copies": 0, "adds": 0, "said": []}, got


@pytest.mark.parametrize("text", ["CMD:PRINT:ABC", "CMD:PRINT:0", "CMD:PRINT:57X", "CMD:PRINT:<b>1"])
def test_a_label_qr_that_isnt_a_spool_number_queues_nothing_and_says_so(tmp_path, text):
    res = _run(tmp_path, """
window.processScan(%s, 'barcode');
await __settle(80);
return { said: said(), queue: queue(), logs: logs() };
""" % json.dumps(text))
    assert res["queue"] == []
    assert res["said"] == [["That label QR couldn't be read: scan it again.", "warning", 7000]], res["said"]
    escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    assert res["logs"] == [["WARNING", f"⚠️ A card's label QR couldn't be read ({escaped}), so nothing was "
                                       "queued."]], res["logs"]


def test_no_door_toasts_added_on_its_own_any_more():
    """Every door that queues one label lets addToQueue say it; the old copies and
    the helper only one door used are gone."""
    texts = [p.read_text(encoding="utf-8") for p in (ROOT / "static" / "js" / "modules").glob("*.js")]
    texts += [p.read_text(encoding="utf-8") for p in (ROOT / "templates").rglob("*.html")]
    for gone in ("'Added to Print Queue'", "'Added to Queue'", "Label added to print queue!", "to Print Queue`",
                 "addToQueueWithToast", "handleLabelClick"):
        assert not any(gone in t for t in texts), gone
    loc_mgr = (ROOT / "static" / "js" / "modules" / "inv_loc_mgr.js").read_text(encoding="utf-8")
    # READY TO SLOT's 🖨️ passes its display as a JS string (CLAUDE.md's inline rule), and
    # goes through labelPrintPress (Group 70b.6), which queues it with {say: true} unless
    # This Browser's Label print buttons print it at once.
    assert ("window.labelPrintPress({ id: ${curItem.id}, type: 'spool', "
            "display: ${window.SpoolCardBuilder.jsArg(curItem.display || '')} });") in loc_mgr


def test_februarys_browser_print_is_gone():
    """Group 70.3: February 2026's browser print is gone, and so is the location-label
    route no page called. printLabel wrote into an element no page had (every CMD:PRINT
    scan ended in "Connection Error"), /api/print_label was a stub, label_spool.html made
    Ctrl+P on the dashboard print a blank page, and /api/print_location_label ran only in
    its own tests. Git keeps them all (d339e692 holds the tuned one-label print). RED on
    the base, where every one of them was there."""
    files = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "static" / "js" / "modules").glob("*.js")}
    files.update({str(p.relative_to(ROOT)): p.read_text(encoding="utf-8")
                  for p in (ROOT / "templates").rglob("*.html")})
    for name, text in files.items():
        for gone in ("printLabel(", "window.printLabel", "/api/print_label", "/api/print_location_label",
                     "window.print(", "label_spool.html", "printable-queue-container"):
            assert gone not in text, f"{name} still holds {gone}"
    assert not (ROOT / "templates" / "components" / "label_spool.html").exists()
    py = (ROOT / "labels_csv.py").read_text(encoding="utf-8")
    for gone in ("def api_print_label(", "def api_print_location_label("):
        assert gone not in py, gone
