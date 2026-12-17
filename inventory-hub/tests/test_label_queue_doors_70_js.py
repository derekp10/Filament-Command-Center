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

Base proof (b9d62439): every test fails there.
"""
from __future__ import annotations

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
    for (let i = 0; i < 2; i += 1) new Function('event', code)({ stopPropagation() {} });
    out[mode].push(said().slice(before));
  }
}
await __settle(60);
return { out };
""" % json.dumps(CARD))
    out = res["out"]
    assert set(out) == {"search", "loc_list", "loc_grid", "quickswap", "buffer"}
    for mode, clicks in out.items():
        assert clicks, f"{mode}: no 🖨️ handler found"
        for pair in clicks:
            assert pair == [ADDED_57, AGAIN_57], (mode, pair)


def test_a_cards_label_qr_queues_the_label(tmp_path):
    res = _run(tmp_path, """
window.processScan('CMD:PRINT:57', 'barcode');
await __settle(80);
window.processScan('cmd:print:0057', 'barcode');
await __settle(80);
return { said: said(), queue: queue(), logs: logs(), labelReads: __rec.fetches.filter(f => f.url === '/api/print_label').length };
""")
    assert res["queue"] == ["spool:57"]
    assert res["said"] == [ADDED_57, AGAIN_57], res["said"]
    assert res["logs"] == [["INFO", "🏷️ #57's label was queued from its card's QR."]], res["logs"]
    assert res["labelReads"] == 0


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
    for gone in ("'Added to Print Queue'", "'Added to Queue'", "Label added to print queue!",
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
