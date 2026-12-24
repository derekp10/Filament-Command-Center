"""The 🛒 Queue window's page, for every hermetic test that drives it (Group 70d.1).

Since 70d.1 one window (#queueModal) lists the print queue, previews its labels and prints
them: inv_print_queue.js draws it over inv_queue.js (the queue itself) and inv_label_print.js
(the print jobs, at its top). The tests of Group 70's label pages each built their page from
the one before; they build it here, so a change of the window's markup, or of what a page
needs, is made once.

- `queue_page(isolated_page, queue, ...)`: the REAL modules, global.css and the window's real
  markup in `isolated_page` (no network, so it runs under --offline). `fetch` answers each
  route in its real shape: FCC's print queue is a stand-in the page keeps (window.__serverQueue;
  routes_state_pulse.py's add, remove, clear, copies and sets), and the print jobs, previews
  and label printers answer from window.__ans (routes_label_jobs.py).
- `open_queue(page)` opens the window as the title bar's 🛒 does, and `close_queue(page)`
  closes it, through a stand-in for Bootstrap's modal that fires its events in Bootstrap's
  order: show, `.show` on, then, its fade over (30 ms here, 0.3 s in Bootstrap), the focus on
  the window and shown; hide, `.show` off, then hidden a task later. Escape, its ✕ and
  data-bs-dismiss close it. (Until the review of 70d.1 it took the focus as it opened, which
  hid that Print never got the keyboard on a real page.)
- `server_page_html()`, `SERVER_FETCH`, `flask_server(client)`: a page whose fetch reaches
  FCC's REAL routes through Flask's test client (Playwright's expose_function: no network),
  for the tests that hold the page and the server together.

**The LOOK_ names and look_ functions are words Derek may still change** (2026-12-23: six
points of the window's look he goes over before they are settled). A test that must read one
of them reads it from here, so a change of one is one line in this file.
"""
from __future__ import annotations

import base64
import json
import re
import struct
import zlib
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent
MODULES = HUB / "static" / "js" / "modules"
GLOBAL_CSS = HUB / "static" / "css" / "global.css"
COMPONENTS = HUB / "templates" / "components"
QUEUE_TEMPLATE = COMPONENTS / "modals_queue.html"
LOC_TEMPLATE = COMPONENTS / "modals_loc_mgr.html"
CONFIG_TEMPLATE = COMPONENTS / "modals_config.html"

# The page's scripts, in the order scripts.html loads them.
QUEUE_MODULES = ("overlay_mount.js", "inv_core.js", "inv_config.js", "inv_queue.js", "inv_label_print.js",
                 "inv_label_sets.js", "inv_place_labels.js", "inv_print_queue.js", "shortcuts_registry.js",
                 "help_texts.js")

# --- the window's selectors ---------------------------------------------------------------

WINDOW = "#queueModal"
LIST = "#queue-list-items"
ROWS = LIST + " [data-queue-key]"
GROUPS = LIST + " .fcc-pq-group"
GO = "#btn-queue-print"
EXPORT = "#btn-queue-send"
CLEAR = WINDOW + " [data-pq-clear]"
CLEAR_CONFIRM = "#fcc-queue-clear-confirm"
REMOVE_CONFIRM = "#fcc-queue-remove-confirm"
PRINTER = WINDOW + " [data-pq-printer]"
LOOK = WINDOW + " [data-pq-look]"
SUB = WINDOW + " [data-pq-sub]"
STATE = WINDOW + " [data-pq-state]"
NOTICE = WINDOW + " [data-pq-notice]"
ALL = WINDOW + " [data-pq-all]"
PREVIEW = WINDOW + " [data-pq-preview]"        # a desktop's preview pane
INLINE = WINDOW + " [data-pq-inline]"          # a phone's, under the picked row
JOBS = "#queue-label-jobs"
LPS = "#config-label-printers"
PLACE_WINDOW = "#fcc-place-labels"


def row(key):
    return f'{LIST} [data-queue-key="{key}"]'


def tick(key):
    return f'{LIST} [data-pq-tick="{key}"]'


def pick(key):
    """The button that shows a row's labels: its words."""
    return f'{LIST} [data-pq-pick="{key}"]'


def choose(key):
    return f'{LIST} [data-pq-choose="{key}"]'


def again(key):
    return f'{LIST} [data-pq-again="{key}"]'


# --- the words Derek picked, A beside B (2026-12-23), each in this one place ------------------

LOOK_LIST_HEAD = "Print queue"                                                 # point 3
LOOK_HELPER_OK = "Its helper is running: it asked FCC for work just now."      # point 4


def look_printer(name):
    """A label printer as the page's sentences name it (Derek, 2026-12-24: "printing on computer
    room seems a bit odd")."""
    return f"the {name} printer"


def look_printing(printer, labels="", rest="", nth=None, of=None):
    """A job being printed, on the print jobs' first line (point 1): `labels` as the line names
    them ("13 labels (…)"), `rest` what follows ("1 printed, printing the 2nd"), and `nth` `of`
    the label it is on ("2nd", 3) where its helper says so. With no `labels`: the line's start."""
    if nth:
        return f"🖨️ Printing on {look_printer(printer)}: the {nth} of {of}"
    labels = re.sub(r" \(.*\)$", "", labels)      # its labels' names are the line's tooltip
    return f"🖨️ Printing on {look_printer(printer)}" + (f": {labels}" if labels else "") + (f" · {rest}" if rest else "")


def look_tape(on, total, cm, sizes=1):
    """The tape line (point 2): `on` of `total` labels ticked (copies counted), `cm` of tape,
    `sizes` the label lengths among them."""
    def labels(n):
        return f"{n} label" + ("" if n == 1 else "s")
    tape = f"about {cm / 100:.1f} m of tape" if cm >= 100 else f"about {max(1, int(cm + 0.5))} cm of tape"
    return f"{labels(total)}, {tape}" if on == total else f"{on} of {labels(total)} ticked, {tape}"


def look_tape_tip(on, total, sizes=1):
    """The tape line's tooltip: the blank lead-in, and what stays."""
    return ("Plus the printer's blank lead-in"
            + (" (one for each label size when its helper prints through Windows)" if sizes > 1 else "") + "."
            + ("" if on == total else " The others stay in the print queue."))


# --- made-up labels, printers and jobs, in FCC's shapes ---------------------------------------

def _png():
    """A real 1 x 1 white PNG, as the preview's picture."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(b"\x00\xff")) + chunk(b"IEND", b""))
    return base64.b64encode(png).decode("ascii")


PNG = _png()


def _lab(key, kind="spool", mm=48.54, qr="ID:57", cramped="", missing=(), entry=None, member=None, copies=None):
    """A label of the preview's answer (label_sources.describe, plus its key). A label of a
    place's own plan carries `entry` ("location:SHELF-1"), `member` and `copies` too."""
    lab = {"key": key, "kind": kind, "look": "r", "length_dots": 688, "margin_dots": 28, "width_dots": 632,
           "height_dots": 128, "dpi_along": 360, "dpi_across": 180, "length_mm": mm, "qr_text": qr,
           "missing": list(missing), "cramped": cramped, "png": PNG}
    if entry:
        lab.update(entry=entry, member=member, copies=copies if copies is not None else 1)
    return lab


S57 = {"id": 57, "type": "spool", "display": "#57"}
S58 = {"id": 58, "type": "spool", "display": "#58"}
F12 = {"id": 12, "type": "filament", "display": "#12"}
SHELF = {"id": "SHELF-1", "type": "location", "display": "SHELF-1"}
QUEUE = [S57, S58, SHELF]
LABELS = [_lab("spool:57"), _lab("spool:58", qr="ID:58", missing=["é"]),
          _lab("location:SHELF-1", kind="location", mm=60.4, qr="LOC:SHELF-1"),
          _lab("location:SHELF-1", kind="slot", mm=60.4, qr="LOC:SHELF-1:SLOT:1")]
PRINTERS = [{"id": "p1", "name": "Computer room", "made_at": 900, "seen_at": 998, "helper_says": ""},
            {"id": "p2", "name": "Living room", "made_at": 901, "seen_at": None, "helper_says": ""}]


def _job(jid, st, labels=None, printer="p1", name="Computer room", words="", done_at=None, made_at=990):
    return {"id": jid, "printer": printer, "printer_name": name, "kind": "spool", "look": "r", "state": st,
            "attempt": 1, "made_at": made_at, "taken_at": None, "done_at": done_at, "words": words,
            "labels": labels or [{"id": 57, "type": "spool", "display": "#57"}]}


# --- the page ---------------------------------------------------------------------------------

# Bootstrap's CSS comes from its CDN on the page, which an isolated page can't reach: a
# stand-in for the rules these windows use, so the contrast check reads them as the page
# draws them (global.css, loaded after it, sets FCC's own outline colours over it).
BOOTSTRAP_STAND_IN = """
.modal{display:none}.modal.show{display:block} body{background:#111;color:#fff;font-family:sans-serif}
.btn{display:inline-block;background-color:transparent;border:1px solid transparent;color:#fff;padding:.25rem .5rem;
    border-radius:.25rem;font:inherit;cursor:pointer}
.btn-primary{background-color:#0d6efd;border-color:#0d6efd;color:#fff}
.btn-secondary{background-color:#6c757d;border-color:#6c757d;color:#fff}
.btn-success{background-color:#198754;border-color:#198754;color:#fff}
.btn-info{background-color:#0dcaf0;border-color:#0dcaf0;color:#000}
.btn-danger{background-color:#dc3545;border-color:#dc3545;color:#fff}
.btn-outline-light{color:#f8f9fa;border-color:#f8f9fa}
.btn:disabled{opacity:.65}
/* The window laid out as Bootstrap lays one out, over the page: without it the page's other
   buttons lie over the window's foot and take the clicks meant for Print, Export and Clear. */
#queueModal { position:fixed; inset:0; z-index:1055; overflow:auto; }
#queueModal .modal-dialog { display:flex; align-items:center; margin:1.75rem auto; height:calc(100vh - 3.5rem); }
#queueModal .modal-content { display:flex; flex-direction:column; flex:1 1 auto; min-width:0; max-height:calc(100vh - 3.5rem); overflow:hidden; }
#queueModal .modal-header, #queueModal .modal-footer { display:flex; flex-shrink:0; align-items:center; padding:.5rem; }
#queueModal .modal-body { flex:1 1 auto; }
#queueModal .list-group { padding-left:0; list-style:none; }
.bg-warning { background-color:#ffc107 !important; } .bg-dark { background-color:#212529 !important; }
.text-white { color:#fff !important; } .text-dark { color:#212529 !important; }
@media (max-width: 575.98px) { #queueModal .modal-dialog { margin:.5rem; height:calc(100vh - 1rem); } }
"""

PAGE = """<!doctype html><html><head><meta charset="utf-8">
<style>""" + BOOTSTRAP_STAND_IN + """</style></head><body>
<div id="toast-container"></div>
%s
<div id="configModal" class="modal show"><div class="modal-body" style="background:#000;color:#fff">
  <div id="config-label-printers"></div></div></div>
</body></html>"""

AT_ONCE = "Print the label at once"
QUEUE_IT = "Add the label to the print queue"
# The spool and filament windows' ➕ Queue Label, and Settings' own Label print buttons.
EXTRA = ('<button id="btn-print-action">➕ Queue Label</button>'
         '<button id="btn-fil-print-action">➕ Queue\n    Label</button>'
         '<select class="form-select cfgset-input" id="pref" data-key="fcc.labels.printButton" '
         f'data-initial="{QUEUE_IT}"><option value="{QUEUE_IT}">{QUEUE_IT}</option>'
         f'<option value="{AT_ONCE}">{AT_ONCE}</option></select>')

STUBS = r"""() => {
    // A page from set_content may not use the browser's own storage: a store of its own.
    const store = {};
    Object.defineProperty(window, 'localStorage', { configurable: true, value: {
        getItem: (k) => (Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null),
        setItem: (k, v) => { store[k] = String(v); },
        removeItem: (k) => { delete store[k]; },
        clear: () => { Object.keys(store).forEach((k) => { delete store[k]; }); },
    } });
    window.__errors = [];
    window.addEventListener('error', (e) => window.__errors.push(String(e.message)));
    window.addEventListener('unhandledrejection', (e) => window.__errors.push('unhandled: ' + String(e.reason && e.reason.message || e.reason)));
    window.__req = [];
    window.__toasts = [];
    window.__scans = [];
    window.showToast = (msg, type, ms) => window.__toasts.push({ msg, type, ms });
    window.processScan = (text, source) => window.__scans.push({ text, source });
    window.labelQueue = JSON.parse(JSON.stringify(window.__QUEUE));
    window.__ans = {
        jobs: { status: 200, body: { success: true, jobs: [], printers: window.__PRINTERS, server_now: 1000 } },
        preview: { status: 200, body: { success: true, look: 'r', labels: window.__LABELS, gone: [], server_now: 1000 } },
        make: { status: 200, body: { success: true, jobs: [], not_queued: [], in_job: [], msg: '4 labels sent to the Computer room printer.', server_now: 1000 } },
        act: { status: 200, body: { success: true, job: null, server_now: 1000 } },
        printers: { status: 200, body: { success: true, printers: [], server_now: 1000 } },
        printerChange: { status: 200, body: { success: true, printer: null, warning: null, server_now: 1000 } },
    };
    const answer = (a) => ({ ok: a.status < 400, status: a.status,
        json: () => (a.badJson ? Promise.reject(new SyntaxError('Unexpected token <'))
                               : Promise.resolve(JSON.parse(JSON.stringify(a.body)))) });
    window.fetch = function (url, opts) {
        const u = String(url);
        const method = (opts && opts.method) || 'GET';
        const body = opts && opts.body ? JSON.parse(opts.body) : null;
        window.__req.push({ u, method, body });
        let a = null;
        if (u.indexOf('/api/log_event') === 0) a = { status: 200, body: { success: true } };
        else if (u === '/api/label_jobs' && method === 'GET') a = window.__ans.jobs;
        else if (u === '/api/label_jobs' && method === 'POST') a = window.__ans.make;
        else if (/^\/api\/label_jobs\/[^/]+\/\w+$/.test(u)) {
            a = window.__ans.act;
            // FCC's list changes as it takes the action, never before (`act.jobs`): changed with
            // the answer set up, a read of the jobs could land before the press.
            if (a.jobs) { window.__ans.jobs.body.jobs = a.jobs; a.jobs = null; }
        }
        else if (u.indexOf('/api/labels/preview') === 0) {
            // FCC draws the labels asked for (`key=`), in the look the request names, else its
            // setting's ('r' here).
            const m = /[?&]look=(\w+)/.exec(u);
            const keys = Array.from(u.matchAll(/[?&]key=([^&]+)/g), (x) => decodeURIComponent(x[1]));
            a = JSON.parse(JSON.stringify(window.__ans.preview));
            if (m && a.body && a.body.success) a.body.look = m[1];
            if (keys.length && a.body && Array.isArray(a.body.labels)) {
                a.body.labels = a.body.labels.filter((l) => keys.includes(l.entry || l.key));
            }
        }
        else if (u === '/api/label_printers' && method === 'GET') a = window.__ans.printers;
        else if (u.indexOf('/api/label_printers') === 0) a = window.__ans.printerChange;
        if (!a) return Promise.reject(new TypeError('no stub for ' + method + ' ' + u));
        if (a.network) return Promise.reject(new TypeError('Failed to fetch'));
        if (a.hold) return new Promise((r) => { window.__release = () => r(answer(a)); });
        return Promise.resolve(answer(a));
    };
}"""

# FCC's print queue, kept by the page's stand-in: GET /api/state/queue answers the list,
# POST /api/state/queue/add adds each new label and answers {success, queue, rev}.
SERVER_QUEUE = r"""() => {
    window.__serverQueue = [];
    window.__queueAddFails = false;
    window.__rev = 0;
    const before = window.fetch;
    const answer = (body) => Promise.resolve({ ok: true, status: 200, headers: { get: () => null },
        json: () => Promise.resolve(JSON.parse(JSON.stringify(body))) });
    window.fetch = function (url, opts) {
        const u = String(url);
        const method = (opts && opts.method) || 'GET';
        if (u === '/api/state/queue' && method === 'GET') return answer(window.__serverQueue);
        if (u === '/api/state/queue/add') {
            const body = JSON.parse(opts.body);
            window.__req.push({ u, method, body });
            if (window.__queueAddFails) return Promise.reject(new TypeError('Failed to fetch'));
            body.items.forEach((it) => {
                const k = `${it.type}:${it.id}`;
                if (!window.__serverQueue.some((q) => `${q.type}:${q.id}` === k)) window.__serverQueue.push(it);
            });
            window.__rev += 1;
            return answer({ success: true, queue: window.__serverQueue, rev: 'boot:' + window.__rev });
        }
        if (u === '/api/print_queue/set_flag') {
            window.__req.push({ u, method, body: JSON.parse(opts.body) });
            return answer({ success: true });
        }
        return before.apply(this, arguments);
    };
}"""

# FCC's copies route, kept by the page's stand-in queue (routes_state_pulse.py's shapes).
COPIES_ROUTE = r"""() => {
    const before = window.fetch;
    window.__copiesFails = false;
    const answer = (status, body) => Promise.resolve({ ok: status < 400, status, headers: { get: () => null },
        json: () => Promise.resolve(JSON.parse(JSON.stringify(body))) });
    window.fetch = function (url, opts) {
        const u = String(url);
        if (u === '/api/state/queue/copies') {
            const body = JSON.parse(opts.body);
            window.__req.push({ u, method: 'POST', body });
            if (window.__copiesFails) return Promise.reject(new TypeError('Failed to fetch'));
            const it = window.__serverQueue.find((q) => `${q.type}:${q.id}` === body.key);
            if (!it) return answer(404, { success: false, error: 'not_queued',
                msg: "That label isn't in the print queue any more.", queue: window.__serverQueue, rev: 'boot:' + window.__rev });
            if (body.add != null) {
                // A card's 🖨️ pressed again, and (Group 70b.7) a row's − and +: FCC moves what it
                // holds, from 1 to 10; a step down that stopped at 1 says `at_least`. An older FCC
                // took only 1 to 10 (`__oldCopies`: 400 bad_copies, no queue). `__printing(key, now)`
                // adds the answer's print-job fields (routes_state_pulse.py's printing,
                // printing_way, printing_follows).
                if (window.__oldCopies && body.add < 1) return answer(400, { success: false, error: 'bad_copies',
                    msg: 'Add is a whole number from 1 to 10.' });
                const before = it.copies || 1;
                const now = Math.max(1, Math.min(before + body.add, 10));
                if (now !== before) { if (now > 1) it.copies = now; else delete it.copies; window.__rev += 1; }
                return answer(200, Object.assign({ success: true, queue: window.__serverQueue, rev: 'boot:' + window.__rev,
                    copies: now, at_most: body.add > 0 && before >= 10 },
                    (body.add < 0 && before + body.add < 1) ? { at_least: true } : {},
                    window.__printing ? window.__printing(body.key, now) : {}));
            }
            if (body.copies > 1) it.copies = body.copies; else delete it.copies;
            window.__rev += 1;
            return answer(200, { success: true, queue: window.__serverQueue, rev: 'boot:' + window.__rev, copies: body.copies });
        }
        return before.apply(this, arguments);
    };
}"""

# The rest of what the window asks of FCC's print queue: a label taken off, the queue cleared,
# the places' views (window.__sets), and each row's live words (window.__spools[id] as
# /api/spools/refresh answers it, window.__filaments[id] as /api/filament_details; one FCC
# can't read answers as such, and its row names its number).
QUEUE_ROUTES = r"""() => {
    const before = window.fetch;
    window.__sets = window.__sets || {};
    window.__spools = window.__spools || {};
    window.__filaments = window.__filaments || {};
    window.__queueRemoveFails = false;
    const answer = (status, body) => Promise.resolve({ ok: status < 400, status, headers: { get: () => null },
        json: () => Promise.resolve(JSON.parse(JSON.stringify(body))) });
    const now = () => ({ success: true, queue: window.__serverQueue, rev: 'boot:' + window.__rev });
    window.fetch = function (url, opts) {
        const u = String(url);
        const method = (opts && opts.method) || 'GET';
        const body = opts && opts.body ? JSON.parse(opts.body) : null;
        const note = () => window.__req.push({ u, method, body });
        if (u === '/api/state/queue/sets') {
            note();
            return answer(200, { success: true, sets: window.__sets, rev: 'boot:' + window.__rev });
        }
        if (u === '/api/state/queue/remove') {
            note();
            if (window.__queueRemoveFails) return Promise.reject(new TypeError('Failed to fetch'));
            const keys = Array.isArray(body.keys) ? body.keys : [body.key];
            const left = window.__serverQueue.filter((q) => !keys.includes(`${q.type}:${q.id}`));
            if (left.length !== window.__serverQueue.length) { window.__serverQueue = left; window.__rev += 1; }
            return answer(200, now());
        }
        if (u === '/api/state/queue/clear') {
            note();
            if (window.__serverQueue.length) { window.__serverQueue = []; window.__rev += 1; }
            return answer(200, now());
        }
        if (u === '/api/spools/refresh') {
            note();
            const out = {};
            (body.spools || []).forEach((id) => { if (window.__spools[id]) out[String(id)] = window.__spools[id]; });
            return answer(200, out);
        }
        if (u.indexOf('/api/filament_details?id=') === 0) {
            note();
            const f = window.__filaments[decodeURIComponent(u.split('=')[1])];
            return f ? answer(200, f) : answer(404, { error: 'not found' });
        }
        return before.apply(this, arguments);
    };
}"""

# A stand-in for Bootstrap 5.3's Modal on #queueModal (its script comes from the CDN): its
# events in its order, `.show` on after `show.bs.modal`, `shown` and `hidden` a task later, the
# window's element focused once its fade is over, right before `shown` (with another window up,
# that one's focus trap then pulls the keyboard to its first control); Escape, the ✕ and any
# data-bs-dismiss close it. `data-shown` on it: `shown` has fired (open_queue waits for it).
MODAL_STAND_IN = r"""() => {
    window.__bsModal = (id) => {
        const el = document.getElementById(id);
        const fire = (type) => { const e = new Event(type, { bubbles: true, cancelable: true }); el.dispatchEvent(e); return !e.defaultPrevented; };
        const api = {
            show() {
                if (el.classList.contains('show') || !fire('show.bs.modal')) return;
                el.classList.add('show');
                setTimeout(() => {
                    if (!el.classList.contains('show')) return;
                    el.focus({ preventScroll: true });
                    const under = Array.from(document.querySelectorAll('.modal.show')).filter((m) => m !== el).pop();
                    if (under) (under.querySelector('button:not([disabled]), input:not([type="hidden"]), select') || under).focus({ preventScroll: true });
                    fire('shown.bs.modal');
                    el.dataset.shown = '1';
                }, 30);
            },
            hide() {
                if (!el.classList.contains('show') || !fire('hide.bs.modal')) return;
                el.classList.remove('show');
                delete el.dataset.shown;
                setTimeout(() => fire('hidden.bs.modal'), 0);
            },
        };
        el.addEventListener('keydown', (e) => { if (e.key === 'Escape') api.hide(); });
        el.addEventListener('click', (e) => { if (e.target.closest('[data-bs-dismiss="modal"]')) api.hide(); });
        return api;
    };
    modals.queueModal = window.__bsModal('queueModal');
}"""


def queue_page(isolated_page, queue=(), printers=(PRINTERS[0],), labels=None, jobs=None, sets=None, live=None,
               open_=True, size=None, html=""):
    """A page with the 🛒 Queue window and FCC's print queue holding `queue`; the page.

    `jobs`: the print jobs FCC lists from the start. `sets`: the queued places' views
    (label_sets.views). `live`: {"spool:57": {...}, "filament:12": {...}}, each row's record in
    /api/spools/refresh's and /api/filament_details' shapes. `open_=False` leaves the window
    closed. `size`: (width, height). `html`: more markup for the page's body."""
    page = isolated_page
    page.set_default_timeout(15_000)        # a red test waits this long, not Playwright's 30 s
    if size:
        page.set_viewport_size({"width": size[0], "height": size[1]})
    page.set_content(PAGE % (QUEUE_TEMPLATE.read_text(encoding="utf-8") + EXTRA + html))
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    page.evaluate("([q, p, l]) => { window.__QUEUE = q; window.__PRINTERS = p; window.__LABELS = l; }",
                  [[], list(printers), LABELS if labels is None else labels])
    page.evaluate(STUBS)
    page.evaluate(SERVER_QUEUE)
    page.evaluate(COPIES_ROUTE)
    page.evaluate(QUEUE_ROUTES)
    live = live or {}
    page.evaluate("""([q, jobs, sets, spools, filaments]) => {
        window.__serverQueue = q; window.__sets = sets; window.__spools = spools; window.__filaments = filaments;
        if (jobs) window.__ans.jobs.body.jobs = jobs; }""",
                  [[dict(i) for i in queue], jobs, sets or {},
                   {k.split(":", 1)[1]: v for k, v in live.items() if k.startswith("spool:")},
                   {k.split(":", 1)[1]: v for k, v in live.items() if k.startswith("filament:")}])
    for name in QUEUE_MODULES:
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    # inv_core.js draws toasts itself: each one is noted instead. The page follows a job
    # every 40 ms here (2.5 s on a real page). A press takes effect at once on what came under it
    # by itself, where a real page waits 400 ms: conftest sets fccSlidMs, and a test of that wait
    # deletes it.
    page.evaluate("() => { window.showToast = (msg, type, ms) => window.__toasts.push({ msg, type, ms }); "
                  "window.fccLabelFollowMs = 40; }")
    page.evaluate(MODAL_STAND_IN)
    page.wait_for_function("(n) => window.labelQueue.length === n", arg=len(queue))
    if open_:
        open_queue(page, len(queue))
    return page


def open_queue(page, rows=None):
    """🛒 Queue pressed: the window up, `rows` rows drawn (when given), its labels drawn."""
    page.evaluate("() => window.openQueueModal()")
    page.wait_for_selector(WINDOW + ".show[data-shown]")
    if rows is not None:
        page.wait_for_function("([s, n]) => document.querySelectorAll(s).length === n", arg=[ROWS, rows])
    drawn(page)


def drawn(page):
    """Every label asked for has its answer (the tape line no longer says it is drawing)."""
    page.wait_for_function("(s) => { const t = document.querySelector(s).textContent; "
                           "return t && !t.startsWith('Drawing'); }", arg=SUB)


def close_queue(page):
    """The window closed, and Bootstrap's `hidden` fired."""
    page.evaluate("""() => new Promise((done) => {
        document.getElementById('queueModal').addEventListener('hidden.bs.modal', () => done(), { once: true });
        modals.queueModal.hide(); })""")


def keys_drawn(page):
    """The rows' keys, in the order drawn."""
    return page.evaluate("(s) => Array.from(document.querySelectorAll(s)).map((r) => r.dataset.queueKey)", ROWS)


def groups_drawn(page):
    """[[group heading, [its rows' keys]]], as drawn."""
    return page.evaluate("""(s) => { const out = [];
        Array.from(document.querySelector(s).children).forEach((li) => {
            if (li.classList.contains('fcc-pq-group')) out.push([li.textContent.trim(), []]);
            else if (li.dataset.queueKey) (out.length ? out : (out.push(['', []]), out))[out.length - 1][1].push(li.dataset.queueKey);
        });
        return out; }""", LIST)


# --- what the page did ------------------------------------------------------------------------

def reqs(page, method=None, start=""):
    return [r for r in page.evaluate("window.__req")
            if (method is None or r["method"] == method) and r["u"].startswith(start)]


def no_errors(page):
    assert page.evaluate("window.__errors") == []


def _toasts(page):
    """The toasts asked for through window.showToast (inv_label_print.js, inv_print_queue.js)."""
    return [(t["msg"], t["type"], t["ms"]) for t in page.evaluate("window.__toasts")]


def _wait_toasts(page, n):
    page.wait_for_function(f"() => window.__toasts.length >= {n}")


def _drawn_toasts(page):
    """The toasts inv_core.js draws itself (inv_queue.js calls its top-level showToast)."""
    return page.evaluate("""() => Array.from(document.querySelectorAll('#toast-container .toast-msg'))
        .map((t) => [t.innerText, t.className])""")


def _at_once(page, printer=None):
    """This Browser's Label print buttons on Print the label at once."""
    page.evaluate("(v) => localStorage.setItem('fcc.labels.printButton', v)", AT_ONCE)
    if printer:
        page.evaluate("(p) => localStorage.setItem('fcc.labels.printer', p)", printer)


def _made(page, job):
    """The next print makes `job`."""
    page.evaluate("""(job) => { window.__ans.make = { status: 200, body: { success: true, jobs: [job],
        not_queued: [], in_job: [], msg: '1 label sent to the Computer room printer.', server_now: 1000 } }; }""", job)


def _press(page, item=S57):
    page.evaluate("(item) => window.labelPrintPress(item)", item)


# --- a page answered by FCC's real routes -------------------------------------------------------

def _div_block(html, marker):
    """The whole <div> whose opening tag holds `marker`, from a template."""
    i = html.index(marker)
    start = html.rindex("<div", 0, i)
    depth = 0
    for m in re.finditer(r"<div\b|</div>", html[start:]):
        depth += 1 if m.group(0) == "<div" else -1
        if depth == 0:
            return html[start:start + m.end()]
    raise AssertionError(marker)


def server_page_html():
    """The queue window, Settings' 📍 Location label defaults, the location window's 🖨️ Print
    labels… and Edit Location's 📍 Label default, from the real templates."""
    loc = LOC_TEMPLATE.read_text(encoding="utf-8")
    section = _div_block(loc, 'id="edit-label-set"')
    button = re.search(r'<button[^>]*id="manage-print-labels".*?</button>', loc, re.S).group(0)
    card = _div_block(CONFIG_TEMPLATE.read_text(encoding="utf-8"), 'id="config-label-sets"')
    return ("<!doctype html><html><head><meta charset='utf-8'><style>" + BOOTSTRAP_STAND_IN
            + "[hidden]{display:none!important}</style></head><body>"
            + '<div id="toast-container"></div>'
            + QUEUE_TEMPLATE.read_text(encoding="utf-8")
            + '<div id="configModal" class="modal show"><div class="modal-body" style="background:#000;color:#fff">'
            + card + "</div></div>"
            + '<div id="manageModal" class="modal show"><div class="modal-header" style="background:#212529">'
            + '<input type="hidden" id="manage-loc-id">' + button + "</div></div>"
            + '<div id="locModal" class="modal show"><div class="modal-content modal-body" '
            + 'style="background:#212529;color:#fff">'
            + '<select id="edit-type"><option>Dryer Box</option><option>Wall Shelf</option><option>Section</option></select>'
            + '<input type="text" id="edit-type-custom"><input type="number" id="edit-max" value="1">'
            + section + "</div></div></body></html>")


# The page's fetch, answered by FCC's real routes (the queue, the label defaults, the print
# jobs and preview, the log): anything else is refused, as the network is.
SERVER_FETCH = r"""() => {
    const store = {};
    Object.defineProperty(window, 'localStorage', { configurable: true, value: {
        getItem: (k) => (Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null),
        setItem: (k, v) => { store[k] = String(v); },
        removeItem: (k) => { delete store[k]; },
        clear: () => { Object.keys(store).forEach((k) => { delete store[k]; }); },
    } });
    window.__errors = [];
    window.addEventListener('error', (e) => window.__errors.push(String(e.message)));
    window.__req = [];
    window.__toasts = [];
    window.showToast = (msg, type, ms) => window.__toasts.push({ msg, type, ms });
    window.processScan = () => {};
    const FORWARD = /^\/api\/(state\/queue|label_sets\/|labels\/preview|label_jobs(\?|$)|log_event)/;
    window.fetch = function (url, opts) {
        const u = String(url);
        const method = (opts && opts.method) || 'GET';
        const body = opts && typeof opts.body === 'string' ? opts.body : null;
        window.__req.push({ u, method, body: body ? JSON.parse(body) : null });
        if (!FORWARD.test(u)) return Promise.reject(new TypeError('not forwarded: ' + method + ' ' + u));
        return window.__fccServer(u, method, body).then((r) => ({
            ok: r.status < 400, status: r.status,
            headers: { get: (h) => { const v = r.headers[String(h).toLowerCase()]; return v == null ? null : v; } },
            json: () => (r.body === null ? Promise.reject(new SyntaxError('not JSON')) : Promise.resolve(r.body)),
        }));
    };
}"""


def flask_server(client):
    """What the page's window.__fccServer calls: FCC's real route, through Flask's test client."""
    def server(u, method, body):
        kw = {"method": method}
        if body is not None:
            kw.update(data=body, content_type="application/json")
        r = client.open(u, **kw)
        try:
            data = json.loads(r.get_data(as_text=True))
        except ValueError:
            data = None
        return {"status": r.status_code, "body": data, "headers": {k.lower(): v for k, v in r.headers.items()}}
    return server


def counts_of(lid):
    """The counts FCC holds for a queued place: {member key: count}."""
    import label_sets
    import print_queue_store
    entry = print_queue_store.location("location:" + lid)
    tree, sett = label_sets.read()
    return label_sets.counts(entry, tree, label_sets.members(tree, lid), sett)


# --- the real page (dev's container), its queue, jobs and drawings made up ---------------------

BOX9 = {"id": "BOX-9", "type": "location", "display": "BOX-9", "mode": "set"}
SHELF_SUM = "3 labels: its own label and 2 Sections"


def _view(prints, summary, gone=False, members=()):
    """A queued place's view (label_sets.view)."""
    return {"mode": "set", "members": list(members), "prints": prints, "gone": gone, "summary": summary}


def real_queue_page(page, base_url, size=None, jobs=()):
    """The dashboard as dev's container serves it, 🛒 Queue open on #57 (×3), #58, filament #12,
    SHELF-1 (three labels) and BOX-9 (no longer in the locations file), with one label printer
    and `jobs` under way. The page's own queue, jobs, views and drawings are made up in the
    browser, every write answered there: nothing reaches dev."""
    import conftest
    from test_text_size_guard import _read_only
    if size:
        page.set_viewport_size({"width": size[0], "height": size[1]})
    shelf = [{"key": k, "name": n, "depth": d, "kind": "Section", "count": 1, "default": 1, "changed": False, "also": []}
             for k, n, d in (("location:SHELF-1", "Top shelf", 0), ("location:SHELF-1-S1", "Left", 1),
                             ("location:SHELF-1-S2", "Right", 1))]
    drawn_labels = [_lab("spool:57"), _lab("spool:58", qr="ID:58", missing=["é"]),
                    _lab("filament:12", kind="filament", qr="FIL:12", cramped="The words are small on it.")]
    drawn_labels += [_lab("part:SHELF-1|" + m["key"], kind="location", mm=60.4, qr=m["key"].upper(),
                          entry="location:SHELF-1", member=m["key"], copies=1) for m in shelf]
    queue = [dict(S57, copies=3), S58, F12, dict(SHELF, mode="set"), BOX9]
    _read_only(page, extra_get={
        "/api/label_jobs": {"success": True, "jobs": list(jobs), "printers": [PRINTERS[0]], "server_now": 1000},
        "/api/labels/preview": {"success": True, "look": "r", "labels": drawn_labels, "gone": [], "server_now": 1000},
    })
    conftest.own_the_queue(page, queue)
    # What its places print: made up too (own_the_queue works them out from dev's locations file,
    # which holds neither). After it: the newest route answers first.
    sets = {"SHELF-1": _view(3, SHELF_SUM, members=shelf), "BOX-9": _view(0, "", gone=True)}
    page.route("**/api/state/queue/sets", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps({"success": True, "rev": "x:1", "sets": sets})))
    conftest.quiet_heartbeat(page)          # after: the newest route answers first
    page.goto(base_url)
    page.wait_for_function("() => typeof window.openQueueModal === 'function' && window.fccPrintQueue"
                           " && typeof bootstrap !== 'undefined' && window.labelQueue.length === 5", timeout=30_000)
    page.evaluate("() => window.openQueueModal()")
    conftest.wait_modal_settled(page, "queueModal")
    page.wait_for_function("([s, n]) => document.querySelectorAll(s).length === n", arg=[ROWS, 5])
    drawn(page)
    return page


def _member(mid, name, kind, depth, slot=None, rel="down", count=1):
    """One label of a place's list, as /api/label_sets/preview answers it."""
    return {"key": f"slot:{mid}:{slot}" if slot else f"location:{mid}", "id": mid, "name": name,
            "kind": "slot" if slot else "location", "slot": slot, "type": "Slots" if slot else kind,
            "depth": depth, "rel": rel, "count": count, "default": count, "changed": False, "also": []}


def big_room():
    """A room with every kind of place in it: 62 labels in 8 kinds, two boxes with long names."""
    out = [_member("ROOM-1", "Example Room", "Room", 0, rel="self")]
    for c in range(1, 7):
        out.append(_member(f"ROOM-1-CART-{c}", f"Example Room Cart {c}", "Cart", 1))
        out += [_member(f"ROOM-1-CART-{c}-R{r}", f"Example Room Cart {c} Row {r}", "Cart Row", 2) for r in (1, 2, 3)]
    for b in (1, 2):
        box = f"ROOM-1-DRYBOX-{b}"
        out.append(_member(box, f"Example Room Multi-Dryer Box Number {b}", "Dryer Box", 1))
        out += [_member(box, f"Example Room Multi-Dryer Box Number {b} Slot {s}", "Dryer Box", 2, slot=s)
                for s in range(1, 7)]
    for w in (1, 2):
        shelf = f"ROOM-1-WALL-{w}"
        out.append(_member(shelf, f"Example Room Wall {w}", "Wall Shelf", 1))
        for r in (1, 2):
            out.append(_member(f"{shelf}-R{r}", f"Example Room Wall {w} Row {r}", "Row", 2))
            out += [_member(f"{shelf}-R{r}-S{s}", f"Example Room Wall {w} Row {r} Section {s}", "Section", 3)
                    for s in (1, 2, 3)]
    out += [_member(f"ROOM-1-BENCH-{n}", f"Example Room Bench {n}", "Bench", 1) for n in range(1, 5)]
    return out


def real_place_page(page, base_url, members, contents=None, size=None, queued=(), notes=None, live=False):
    """The dashboard as dev's container serves it, the window of a place's labels open on a plan
    (`members`, the place itself first), one label printer known; `live`: on a place the print
    queue holds. The place, its spools (`contents`: {place: [spools]}), the labels queued beside
    it (`queued`: queue items), what FCC says of a label it draws (`notes`: {its member or spool
    key: {"cramped": …, "missing": […]}}), the pictures and every write are made up in the
    browser: nothing reaches dev."""
    import io
    from urllib.parse import parse_qs, urlsplit

    import conftest
    from PIL import Image
    from test_text_size_guard import _read_only
    if size:
        page.set_viewport_size({"width": size[0], "height": size[1]})
    place = members[0]["id"]
    n = sum(m["count"] for m in members)
    plan = {"success": True, "id": place, "members": members, "prints": n, "inside": len(members) - 1, "slots": 0,
            "kind": members[0]["type"], "kind_choice": "print", "slots_choice": "print", "own": "", "own_slots": "",
            "summary": f"{n} labels", "server_now": 1000}
    _read_only(page, extra_get={
        "/api/label_sets/preview": plan,
        "/api/get_contents": {"read_ok": True, "read_error": None, "contents": contents or {}},
        "/api/label_jobs": {"success": True, "jobs": [], "printers": [PRINTERS[0]], "server_now": 1000},
    })
    png = io.BytesIO()
    Image.new("RGB", (855, 256), "white").save(png, "PNG")          # a place's label, 60 x 18 mm
    picture = base64.b64encode(png.getvalue()).decode("ascii")

    def pictures(route):
        labels = [dict({"key": k, "png": picture, "length_mm": 60.4, "cramped": "", "missing": []},
                       **(notes or {}).get(k.split("|")[-1], {}))
                  for k in parse_qs(urlsplit(route.request.url).query).get("key", [])]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(
            {"success": True, "look": "r", "labels": labels, "gone": [], "server_now": 1000}))

    page.route("**/api/labels/preview?**", pictures)
    entry = [{"id": place, "type": "location", "display": members[0]["name"], "mode": "set"}] if live else []
    conftest.own_the_queue(page, entry + list(queued))
    if live:
        page.route("**/api/state/queue/sets", lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(
                {"success": True, "rev": "x:1", "sets": {place: _view(n, f"{n} labels", members=members)}})))
    conftest.quiet_heartbeat(page)          # after: the newest route answers first
    page.goto(base_url)
    page.wait_for_function("(n) => typeof window.openPlaceLabels === 'function' && typeof bootstrap !== 'undefined'"
                           " && typeof state !== 'undefined' && state.locationsLoaded && window.labelQueue.length === n",
                           arg=len(entry) + len(queued), timeout=30_000)
    page.evaluate("(id) => window.openPlaceLabels({ id })", place)
    page.wait_for_selector(PLACE_WINDOW + " .fcc-pl-group")
    page.wait_for_selector(PLACE_WINDOW + (" [data-pl-done]" if live else " [data-pl-now]"))   # its printer is known
    return page
