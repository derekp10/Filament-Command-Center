"""Group 70's review (r2-1, r2-5, r2-6, critic-1), the page: FCC keeps the print queue,
and the page sends it each change, under node's `vm` (the REAL inv_core.js and
inv_queue.js, over a small model of FCC's queue routes loaded before them).

The page kept its own copy of the queue (localStorage), posted its whole list at each
change, and its first read after a load put that copy back whenever FCC's list was
empty. So:
  * r2-1: a label another browser had sent came back from this browser's stale copy,
    and was written and printed again;
  * r2-5: two windows wrote over each other's changes (each posted its whole list);
  * a read sent before a change and answered after it took the change back off the
    page until the next read;
  * r2-6: a label queued while the 🛒 Queue window was open wasn't listed there, and
    📄 Send wrote it all the same;
  * critic-1: ❌ took off the label at its row's number when pressed, and the list
    was drawn again under the pointer, so a double click took off the next label too.

Now the page shows FCC's queue from its first read; the copy a browser saved before FCC
kept the queue goes to FCC once, only while FCC has no queue file, and is forgotten;
each change goes on its own (add, remove, clear) and its answer is FCC's queue; an
answer older than one taken is dropped, and so is a read answered while a change is out;
the open window is drawn again at each change; and ❌ takes off its own row's label and
shields the next press.

Red on a8bec395 (the group before its review's fixes): every test.

Since Group 70d.1 inv_print_queue.js draws the window's list, so the open window's test is a
page test (print_queue_page_harness.py), hermetic too.
"""
from __future__ import annotations

import json

from print_queue_page_harness import LIST, GO, keys_drawn, no_errors, queue_page, row
from test_core1_return_ejectall_js import pytestmark, run_js  # noqa: F401  (pytestmark: skip without node)

# FCC's queue routes as print_queue_store and routes_state_pulse answer them, and this
# browser's localStorage, set up before inv_queue.js loads (it read the saved copy as it
# loaded). `FCC.holdReads` / `FCC.holdChanges` keep a read or a change out until
# __releaseReads() / __releaseChanges(); a held read is answered with the queue as it
# was when it was sent (the server read it then).
MODEL_JS = r"""
globalThis.__store = { fcc_label_queue: __SAVED__ };
globalThis.localStorage = {
  getItem: (k) => (k in __store ? __store[k] : null),
  setItem: (k, v) => { __store[k] = String(v); },
  removeItem: (k) => { delete __store[k]; },
};
const FCC = globalThis.FCC = { queue: __FCC_QUEUE__, n: 0, boot: 'b1', kept: __KEPT__,
                               holdReads: false, holdChanges: false };
const __heldReads = [], __heldChanges = [];
globalThis.__releaseReads = () => __heldReads.splice(0).forEach(f => f());
globalThis.__releaseChanges = () => __heldChanges.splice(0).forEach(f => f());
globalThis.__qposts = [];
const qkey = (i) => `${i.type || 'spool'}:${i.id}`;
const qclean = (i) => ({ id: i.id, type: i.type || 'spool', display: i.display == null ? '' : String(i.display) });
const answerOf = (body, headers) => ({ ok: true, status: 200,
  headers: { get: (h) => ((headers || {})[h] === undefined ? null : headers[h]) },
  json: () => Promise.resolve(JSON.parse(JSON.stringify(body))) });
const rev = () => `${FCC.boot}:${FCC.n}`;
const change = (u, body) => {
  __qposts.push([u, body]);
  if (u === '/api/state/queue/add') {
    (body.items || []).forEach(i => { if (!FCC.queue.some(q => qkey(q) === qkey(i))) FCC.queue.push(qclean(i)); });
  } else if (u === '/api/state/queue/remove') {
    FCC.queue = FCC.queue.filter(q => !(body.keys || []).includes(qkey(q)));
  } else if (u === '/api/state/queue/clear') {
    FCC.queue = [];
  } else {
    FCC.queue = (body.queue || []).map(qclean);     // an older page's whole list
  }
  FCC.n += 1;
  FCC.kept = 'yes';
  return answerOf({ success: true, queue: FCC.queue.map(qclean), rev: rev() });
};
globalThis.fetch = (url, opts) => {
  const u = String(url);
  const method = String((opts && opts.method) || 'GET').toUpperCase();
  const body = opts && opts.body ? JSON.parse(opts.body) : null;
  __rec.fetches.push({ url: u, method, body });
  if (u === '/api/state/queue' && method === 'GET') {
    const snap = answerOf(FCC.queue.map(qclean), { 'X-FCC-Queue-Rev': rev(), 'X-FCC-Queue-Kept': FCC.kept });
    if (FCC.holdReads) return new Promise(r => __heldReads.push(() => r(snap)));
    return Promise.resolve(snap);
  }
  if (method === 'POST' && u.startsWith('/api/state/queue')) {
    if (FCC.holdChanges) return new Promise(r => __heldChanges.push(() => r(change(u, body))));
    return Promise.resolve(change(u, body));
  }
  return Promise.resolve(answerOf({ success: true }));
};
window.fetchT = (url, opts) => globalThis.fetch(url, opts);
"""

COMMON = r"""
const queue = () => window.labelQueue.map(i => `${i.type}:${i.id}`);
const fcc = () => FCC.queue.map(i => `${i.type}:${i.id}`);
const posts = () => __qposts.map(([u, b]) => [u, b]);
const count = () => document.getElementById('btn-queue-count').title || '';
const row = (key) => ({ closest: () => ({ getAttribute: () => key }) });   // a ❌'s row
"""


def _run(tmp_path, body, saved=None, fcc_queue=(), kept="yes"):
    model = (MODEL_JS.replace("__SAVED__", json.dumps(json.dumps(saved)) if saved is not None else "undefined")
             .replace("__FCC_QUEUE__", json.dumps(list(fcc_queue)))
             .replace("__KEPT__", json.dumps(kept)))
    if saved is None:
        model = model.replace("globalThis.__store = { fcc_label_queue: undefined };", "globalThis.__store = {};")
    path = tmp_path / "fcc_queue_model.js"
    path.write_text(model, encoding="utf-8")
    res = run_js(tmp_path, ["inv_core.js", str(path), "inv_queue.js"], COMMON + body)
    assert res["unhandled"] == [], res["unhandled"]
    return res


S57 = {"id": 57, "type": "spool", "display": "#57"}
S58 = {"id": 58, "type": "spool", "display": "#58"}
S59 = {"id": 59, "type": "spool", "display": "#59"}


def test_a_copy_saved_in_this_browser_never_comes_back_once_fcc_keeps_the_queue(tmp_path):
    """r2-1: another browser sent #57 and #58, and FCC's queue is empty; this browser's
    stale copy went back to FCC at its first read, and they were printed again."""
    res = _run(tmp_path, """
await __settle(60);
return { queue: queue(), fcc: fcc(), posts: posts(), saved: 'fcc_label_queue' in __store, count: count() };
""", saved=[S57, S58], fcc_queue=[], kept="yes")
    assert res["posts"] == [], res["posts"]
    assert res["queue"] == [] and res["fcc"] == []
    assert res["saved"] is False                       # forgotten
    assert res["count"] == "Queue (0). Opens the label print queue."


def test_the_copy_goes_to_fcc_once_while_fcc_has_no_queue_file(tmp_path):
    """The first load after the update: FCC has no queue file yet, so this browser's copy
    is given to it once, as labels added, and forgotten."""
    res = _run(tmp_path, """
await __settle(60);
loadQueue();
await __settle(60);
return { queue: queue(), fcc: fcc(), posts: posts(), saved: 'fcc_label_queue' in __store };
""", saved=[S57, S58], fcc_queue=[], kept="no")
    assert res["posts"] == [["/api/state/queue/add", {"items": [S57, S58]}]], res["posts"]
    assert res["queue"] == ["spool:57", "spool:58"] == res["fcc"]
    assert res["saved"] is False


def test_the_count_waits_for_fccs_queue(tmp_path):
    """The 🛒 Queue count keeps its "(–)" until FCC's queue is read, then shows it."""
    res = _run(tmp_path, """
const before = count();
await __settle(60);
return { before, after: count() };
""", fcc_queue=[S57, S58, S59])
    assert res["before"] == ""                         # not painted: its "(–)" stays
    assert res["after"] == "Queue (3). Opens the label print queue."


def test_each_change_goes_to_fcc_on_its_own_never_the_whole_list(tmp_path):
    res = _run(tmp_path, """
await __settle(60);
window.addToQueue({ id: 58, type: 'spool', display: '#58' });
await __settle(30);
window.removeFromQueue(0, row('spool:57'));
await __settle(30);
window.executeClearQueue();
await __settle(30);
return { posts: posts(), fcc: fcc(), queue: queue() };
""", fcc_queue=[S57])
    assert res["posts"] == [["/api/state/queue/add", {"items": [S58]}],
                            ["/api/state/queue/remove", {"keys": ["spool:57"]}],
                            # Clear takes the labels its question counted (the review of 70d.1).
                            ["/api/state/queue/remove", {"keys": ["spool:58"]}]], res["posts"]
    assert res["fcc"] == [] and res["queue"] == []


def test_two_windows_keep_each_others_labels(tmp_path):
    """r2-5: another window queued #58 after this page's last read; this page's change
    posted its own list, without #58."""
    res = _run(tmp_path, """
await __settle(60);
FCC.queue.push({ id: 58, type: 'spool', display: '#58' }); FCC.n += 1;     // another window
window.addToQueue({ id: 59, type: 'spool', display: '#59' });
await __settle(30);
return { fcc: fcc(), queue: queue() };
""", fcc_queue=[S57])
    assert res["fcc"] == ["spool:57", "spool:58", "spool:59"], res["fcc"]
    assert res["queue"] == res["fcc"]


def test_a_read_sent_before_a_change_and_answered_after_it_is_dropped(tmp_path):
    res = _run(tmp_path, """
await __settle(60);
FCC.holdReads = true;
loadQueue();                                              // sent now, answered later
FCC.holdReads = false;
window.addToQueue({ id: 60, type: 'spool', display: '#60' });
await __settle(30);
__releaseReads();                                         // the queue as it was: #57 alone
await __settle(30);
return { queue: queue() };
""", fcc_queue=[S57])
    assert res["queue"] == ["spool:57", "spool:60"], res["queue"]


def test_a_read_answered_while_a_change_is_out_is_dropped(tmp_path):
    res = _run(tmp_path, """
await __settle(60);
FCC.holdChanges = true;
window.addToQueue({ id: 61, type: 'spool', display: '#61' });   // out, not yet made
await __settle(10);
loadQueue();                                              // FCC's queue without #61
await __settle(30);
const meanwhile = queue();
__releaseChanges();
await __settle(30);
return { meanwhile, after: queue() };
""", fcc_queue=[S57])
    assert res["meanwhile"] == ["spool:57", "spool:61"], res["meanwhile"]
    assert res["after"] == ["spool:57", "spool:61"]


def test_the_rows_cross_takes_off_its_own_label_and_shields_the_next_press(tmp_path):
    """critic-1: ❌ took off the label at the number its row had when it was drawn, and
    the list was drawn again under the pointer: a double click's second press took off
    the next label. Now it takes off its own row's label, and shields the next press."""
    res = _run(tmp_path, """
await __settle(60);
let shields = 0;
window.fccShieldNextPress = () => { shields += 1; };
window.removeFromQueue(0, row('spool:58'));               // drawn as row 0; the list moved since
await __settle(30);
return { queue: queue(), fcc: fcc(), shields, posts: posts() };
""", fcc_queue=[S57, S58, S59])
    assert res["queue"] == ["spool:57", "spool:59"] == res["fcc"], res["queue"]
    assert res["shields"] == 1
    assert res["posts"] == [["/api/state/queue/remove", {"keys": ["spool:58"]}]]


def test_a_label_queued_while_the_window_is_open_is_listed_there(isolated_page):
    """r2-6: a label queued while the 🛒 Queue window was open (a card's QR, say) wasn't
    listed in it, and 📄 Send wrote it all the same."""
    page = queue_page(isolated_page, [S57])
    page.evaluate("() => window.addToQueue({ id: 62, type: 'spool', display: '#62 Acme PLA' })")
    page.wait_for_function("([s]) => document.querySelectorAll(s + ' [data-queue-key]').length === 2", arg=[LIST])
    assert keys_drawn(page) == ["spool:57", "spool:62"]
    assert "Acme PLA" in page.locator(row("spool:62")).inner_text()
    # One another window queued, read at this page's next look at FCC's queue.
    page.evaluate("""() => { window.__serverQueue.push({ id: 58, type: 'spool', display: '#58' });
        window.__rev += 1; loadQueue(); }""")
    page.wait_for_function("([s]) => document.querySelectorAll(s + ' [data-queue-key]').length === 3", arg=[LIST])
    assert keys_drawn(page) == ["spool:57", "spool:62", "spool:58"]
    # And Print counts it, once its label is drawn (FCC's stand-in draws #57's and #58's).
    page.wait_for_function("(s) => document.querySelector(s).textContent === '🖨️ Print 2 labels'", arg=GO)
    no_errors(page)
