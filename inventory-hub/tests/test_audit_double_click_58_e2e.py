"""Group 58 re-review, item 2g: a real double click on every control of an audit, at the
window sizes and list lengths where its buttons land on something, on the real dashboard
with Bootstrap.

A press that takes away, or brings, what lies under the pointer hands the second press of
a double click to whatever lies beneath: the deck behind the panel (Drop or Eject mode
armed, Undo asked, the weigh window, a new audit), the panel's own Cancel Audit under the
deck's AUDIT tile, the Last found strip's Needs a label under a tile. For every control, the
first click must do what one click does and the second nothing at all: the only request
sent is the first click's own, no command mode is armed, no window opened, and the
keyboard is where one click leaves it.

FCC's routes are answered in this browser on their real shapes (the audit's session,
question and answers, test_audit_page_58_js / test_audit_question_dialog_58_js), and every
request that isn't a GET is answered here and recorded, so nothing a stray press could do
reaches dev, and dev's own audit stays idle. A page per window size: each case puts the
page back as it was. The logic is pinned hermetically by test_audit_no_label_58_js.py's
double-click twins and test_audit_stacking_58_js.py's covers.

Derek's answers of 2026-11-03 add three: an Extra's tile, which a press takes back (A3,
`an-extra-tile`), the panel's 🔎 Find a spool, which a press opens over the panel (A2,
`find-open`), and a row of it, which a pick closes (`find-row`); and the panel's 🔎 button
among those a first click on the deck's AUDIT tile can bring up. The review of 7e3720f adds
Find's ↻ Try again (`try-again`, P-1), whose answer paints the rows under the pointer.
Their hermetic twins are in test_audit_find_and_tiles_58_js.py. Derek's second look
(2026-11-03, section H) adds a found tile's own 🏷️ (`a-tag`), whose mark grows its tile and
moves the tiles under it, and the Last found box's "↩ Put back" (`put-back`), which empties
the box; their hermetic twins are in test_audit_panel_look_58_js.py. Builder B adds the report
window, which a press brings up under the pointer: Done's Yes (`park-report`, the park's answer
carrying its report) and the report line's 📝 Read the report in Live Activity
(`report-open`); its Close is laid over the spot, and the second press waits until it is
there, so the shield that opens with the window is proved: one click leaves the window up, the
keyboard on Close. Review 3 (R3-1) adds the window's own Close (`report-close`), whose first
click takes the window from under the pointer: the deck's DROP tile is laid under Close, as
what lies there on the dashboard (a Printer Status head, the title bar's 🛒 Queue) differs by
window size, and the second press must reach nothing. Their hermetic twins are in
test_audit_report_window_58_js.py. Since the
dock (sample 1b), Done, Cancel Audit and Needs a label sit under the list, in view with no
scroll; when the panel comes up over the deck, only their QR boxes, which press nothing, lie
over its AUDIT tile at these five sizes, so where no button lands there `deck-tile` lays Cancel
Audit over the tile, as its hermetic twin in test_audit_no_label_58_js.py does, and its second
press waits until Cancel Audit is under the pointer: the shield that opens with the panel is
still proved on the real page.

A run too slow for a double click can't stage one, and the case skips, saying why. A press
whose first click brings something under the pointer waits for it a double click's time at
most (Group 68.9), and every double click then reads how far apart the page handled its two
presses, on the page's own clock (Group 68's full run, 2026-12-08). The page reads a second
press as a double click's only under 700 ms after the first (inv_cmd.js's DOUBLE_PRESS_MS);
one later is a person's next press, which it rightly lets through. In that run a second press
on Done reached the page late, landed on the question its first press had opened, and left
the keyboard on the page: a red that said nothing about the page. A second press the page
saw in time that still reaches something fails, as before.
"""
from __future__ import annotations

import json
import time

import pytest
from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError

import conftest
from test_audit_page_58_e2e import _dashboard
from test_audit_page_58_js import SESSION, _row
from test_audit_find_and_tiles_58_js import search_row
from test_audit_question_dialog_58_js import _question
from test_scanner_safe_dialogs_61_js import LEGACY

pytestmark = pytest.mark.usefixtures("require_server")

SIZES = [(1366, 640), (1366, 768), (1280, 800), (1600, 900), (1600, 1300)]
LENGTHS = [3, 6, 10, 14, 24]
CONTROLS = ["done-ends", "done-asks", "cancel-audit", "hide", "needs-a-label", "a-tile", "undo-that",
            "back", "park", "deck-tile", "an-extra-tile", "find-open", "a-tag", "put-back",
            "park-report", "report-open", "report-close"]
GAP_MS = 120                 # a person's double click (p12.py's)
SHIELD_S = 0.75              # DOUBLE_PRESS_MS (inv_cmd.js) and a little: a case starts past it
DOUBLE_PRESS_MS = 700        # inv_cmd.js: a second press under this after the last is the double click's
PERSON_PRESS_MS = 100        # how long a person holds a double click's first press down
IN_WINDOW_MS = DOUBLE_PRESS_MS - 5   # a second press the page handled sooner is inside its window

PANEL = "#fcc-audit-panel-overlay"
BODY = "#fcc-audit-panel-body"
QUESTION = "#fcc-audit-done-question"
CONTROL_SEL = {
    "done-ends": "#fcc-audit-panel-done", "done-asks": "#fcc-audit-panel-done",
    "cancel-audit": "#fcc-audit-panel-cancel", "hide": "#fcc-audit-panel-close",
    "needs-a-label": "#fcc-audit-panel-needlabel", "undo-that": "#fcc-audit-label-undo",
    "back": QUESTION + " .fcc-apc-no", "park": QUESTION + " .fcc-apc-yes", "deck-tile": "#btn-deck-audit",
    "find-open": "#fcc-audit-panel-find",
    "a-tag": "[data-audit-tag='100']", "put-back": "#fcc-audit-put-back",
    "park-report": QUESTION + " .fcc-apc-yes", "report-open": "#live-logs .fcc-audit-report-open",
    "report-close": "#fcc-audit-report #fcc-audit-report-close",
}
REPORT = "#fcc-audit-report"
REPORT_CLOSE = REPORT + " #fcc-audit-report-close"
# The panel's buttons a first click on the deck's AUDIT tile can bring up under the second.
PANEL_BUTTONS = ["#fcc-audit-panel-find", "#fcc-audit-panel-loose", "#fcc-audit-panel-close", "#fcc-audit-panel-done",
                 "#fcc-audit-panel-cancel", "#fcc-audit-panel-needlabel", ".fcc-audit-tile", ".fcc-audit-tile-tag",
                 "#fcc-audit-put-back"]

# What one click leaves: the requests it sends ((path, scan text)), the overlays up, and
# where the keyboard is.
ONE_CLICK = {
    "done-ends": ([("/api/identify_scan", "CMD:DONE")], [], "BODY"),
    "done-asks": ([("/api/identify_scan", "CMD:DONE")], [PANEL[1:], QUESTION[1:]], "back"),
    "cancel-audit": ([("/api/identify_scan", "CMD:CANCEL")], [], "BODY"),
    "hide": ([], [], "BODY"),
    "needs-a-label": ([("/api/identify_scan", "CMD:NEEDLABEL")], [PANEL[1:]], "fcc-audit-panel-needlabel"),
    "a-tile": ([("/api/audit/found", None)], [PANEL[1:]], "tile"),
    "undo-that": ([("/api/audit/needs_label_undo", None)], [PANEL[1:]], "fcc-audit-panel-needlabel"),
    "back": ([("/api/log_event", None)], [PANEL[1:]], "fcc-audit-panel-done"),
    "park": ([("/api/audit/park", None)], [], "BODY"),
    "deck-tile": ([], [PANEL[1:]], "BODY"),
    # Taken back, its tile goes: the keyboard is nowhere, as after any tile that goes.
    "an-extra-tile": ([("/api/audit/found", None)], [PANEL[1:]], "BODY"),
    # Find opens over the panel, its box takes the keyboard, and the second click finds it there.
    "find-open": ([], [PANEL[1:], "fcc-audit-find"], "find-box"),
    # A found tile's 🏷️: marked once, the keyboard kept on it through the redraw.
    "a-tag": ([("/api/audit/needs_label", None)], [PANEL[1:]], "tag:100"),
    # Put back: the find taken back once, and the keyboard nowhere, as after any button that goes.
    "put-back": ([("/api/audit/found", None)], [PANEL[1:]], "BODY"),
    # The park, its report window up where the panel was, the keyboard on its Close.
    "park-report": ([("/api/audit/park", None)], [REPORT[1:]], "fcc-audit-report-close"),
    # The report asked for once (a GET, recorded here), its window up, the keyboard on Close.
    "report-open": ([("/api/audit/report", None)], [REPORT[1:]], "fcc-audit-report-close"),
    # Review 3, R3-1: the window closed, nothing pressed under it, the keyboard back on the
    # line's 📝 button it was asked from.
    "report-close": ([], [], "report-line"),
}

# What sits over the panel (item 2f): its first click closes it, and the second lands on
# the panel. Measured on this page at these sizes: the 🧺 list's ✕ lies on the panel's own
# 🧺 button and the ⌨️ list's ✕ on Hide, at every length; the legacy picker's buttons on the
# strip, or on tiles (1280 x 800 with 10 spools or more). A row of the 🧺 list opens nothing
# during an audit, so the list stays and takes the second click too.
COVERS = ["loose-close", "loose-row", "shortcut-close", "picker-use", "picker-print", "picker-cancel", "find-row",
          "try-again"]
COVER_LENGTHS = [6, 14]
LOOSE_LIST = "#fcc-loose-list"
PICKER = "#fcc-legacy-picker-overlay"
FIND = "#fcc-audit-find"
FIND_BOX = FIND + " [data-find-box]"
PICKED = 101                 # the first spool not found in every audit below: a Find row picks it
EXTRA = 900                  # the first Extra
COVER_CONTROL = {
    "loose-close": LOOSE_LIST + " [data-loose-close]", "loose-row": LOOSE_LIST + " .fcc-loose-row",
    "shortcut-close": "#fcc-shortcuts-overlay .btn-close", "picker-use": "#fcc-legacy-picker-use",
    "picker-print": "#fcc-legacy-picker-print", "picker-cancel": "#fcc-legacy-picker-cancel",
    "find-row": f"{FIND} .fcc-find-row[data-find-id='{PICKED}']",
    "try-again": f"{FIND} [data-find-retry]",
}
# One click's requests (None: Print new label's, the label queue's own, which it skips for a
# spool already queued), overlays and keyboard.
COVER_CLICK = {
    "loose-close": ([], [PANEL[1:]], "fcc-audit-panel-loose"),
    "loose-row": ([], [PANEL[1:], LOOSE_LIST[1:]], "loose-row"),
    "shortcut-close": ([], [PANEL[1:]], "fcc-audit-panel-done"),
    "picker-use": ([("/api/identify_scan", "ID:134")], [PANEL[1:]], "BODY"),
    "picker-print": (None, [PANEL[1:]], "BODY"),
    "picker-cancel": ([], [PANEL[1:]], "BODY"),
    # The pick, and the keyboard back on 🔎, which opened Find.
    "find-row": ([("/api/identify_scan", f"ID:{PICKED}")], [PANEL[1:]], "fcc-audit-panel-find"),
    # Review of 7e3720f, P-1: the search again (a GET, not recorded), its rows painted
    # where the button was, Find still up and the keyboard in its box.
    "try-again": ([], [PANEL[1:], FIND[1:]], "find-box"),
}
# FCC keeps the queue since Group 70's review: a label goes in through its add.
LABEL_QUEUE = {"/api/print_queue/set_flag", "/api/state/queue", "/api/state/queue/add"}
LOOSE_SPOOLS = {"read_ok": True, "read_error": None, "count": 1, "places": [
    {"id": "A-ROOM", "name": "A Room", "type": "Room", "spools": [
        {"id": 8001, "display": "#8001 Some Brand PLA (Gold)", "color": "F9E352",
         "color_direction": "longitudinal", "remaining_weight": 912}]}]}


def _session(audit_id, rows, found, last=None, flagged=False, extras=0):
    """/api/audit_session's shape: `rows` expected, the first `found` found, and the Last
    found strip on row `last` (`flagged`: marked in this audit, so it shows undo that).
    `extras`: Extras found here, filed in another box."""
    expected = [_row(100 + n, str(n + 1), found=n < found) for n in range(rows)]
    rogue = [dict(_row(EXTRA + n, str(n + 1), found=True, rogue=True), location="LR-MDB-2",
                  where=f"LR-MDB-2 slot {n + 1}", at_done={"files": True}) for n in range(extras)]
    last_found = None
    if last is not None:
        last_found = dict(expected[last], label_read=True, flagged_here=flagged,
                          label_status=True if flagged else None)
    return dict(SESSION, audit_id=audit_id, expected=expected, rogue=rogue, trail=[], note="",
                stats={"total_expected": rows, "found": found, "missing": rows - found, "rogue": extras, "trail": 0},
                last_found=last_found)


class Sweep:
    """What this page hears from FCC. Every request that isn't a GET is answered here and
    recorded in `sent` ((path, the scan's text or None)), so nothing reaches dev but reads.
    Done answers the question (`asks`) or ends the audit; the answers keep the session in
    step, as the server's would."""

    def __init__(self, page):
        self.sent = []
        self.audit_id = None
        self.session = {"active": False, "audit_end": None}
        self.asks = False
        self.search_fails = False                       # Find's search answers success: false
        self.report = None                              # the park's answer carries it (park-report)
        self.logs = []                                  # Live Activity's lines (report-open)
        page.route("**/*", self._any)                   # first: the routes below win
        page.route("**/api/logs*", lambda route: self._json(route, self._payload()))
        page.route("**/api/dashboard_pulse*", lambda route: self._json(route, {"logs": self._payload()}))
        page.route("**/api/audit_session*", lambda route: self._json(route, self.session))
        page.route("**/api/identify_scan", self._scan)
        page.route("**/api/audit/found", self._found)
        page.route("**/api/audit/needs_label_undo", self._undo_that)
        page.route("**/api/audit/needs_label", self._tag)
        page.route("**/api/audit/park", self._park)
        page.route("**/api/loose_spools*", lambda route: self._json(route, LOOSE_SPOOLS))
        page.route("**/api/search*", self._search)
        page.route("**/api/audit/report*", self._report)
        page.route("**/api/state/queue/*", self._queue_change)

    def _queue_change(self, route):
        """A change to the print queue (FCC keeps it since Group 70's review): recorded,
        and answered as FCC answers, with the queue as it holds it (here, what was added)."""
        self._record(route)
        items = (route.request.post_data_json or {}).get("items") or []
        self._json(route, {"success": True, "queue": items, "rev": None})

    @staticmethod
    def _json(route, body):
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    def _payload(self):
        on = bool(self.session.get("active"))
        return {"logs": list(self.logs), "status": {"spoolman": True}, "audit_active": on,
                "audit_id": self.audit_id if on else None,
                "audit_location": "LR-MDB-1" if on else "", "audit_end": self.session.get("audit_end")}

    def _record(self, route, text=None):
        path = "/" + route.request.url.split("/", 3)[3].split("?")[0]
        self.sent.append((path, text))

    def _any(self, route):
        if route.request.method == "GET":
            route.fallback()
            return
        self._record(route)
        self._json(route, {"success": True, "status": "success"})

    def _end(self, why):
        end = {"id": self.audit_id, "why": why, "location": "LR-MDB-1"}
        self.session = {"active": False, "audit_end": end}
        return {"id": self.audit_id, "why": why}

    def _scan(self, route):
        text = (route.request.post_data_json or {}).get("text")
        self._record(route, text)
        answer = {"type": "command", "cmd": "audit_scan"}
        if text == "CMD:DONE":
            if self.asks:
                rows = self.session["expected"]
                answer = dict(_question(park=sum(1 for r in rows if not r["found"])), audit_id=self.audit_id)
            else:
                answer = dict(answer, audit_ended=self._end("done"))
        elif text == "CMD:CANCEL":
            answer = dict(answer, audit_ended=self._end("cancel"))
        elif text == "LEG:120":                         # a legacy label two spools share
            answer = LEGACY
        elif text.startswith("ID:") and self.session.get("active"):   # a Find pick: found, the last found
            self._turn(int(text[3:]), True)
        elif text == "CMD:NEEDLABEL" and self.session.get("last_found"):
            self.session = dict(self.session, last_found=dict(self.session["last_found"], flagged_here=True,
                                                              label_status=True))
            answer = dict(answer, said=f"#{self.session['last_found']['id']} needs a label: it is in the Backlog.")
        self._json(route, answer)

    def _turn(self, sid, found):
        """A spool found or taken back, as the routes turn the session: an Extra taken back
        leaves the Extras (and the strip, if it was there)."""
        rogue = self.session.get("rogue") or []
        if any(r["id"] == sid for r in rogue):
            if not found:
                rogue = [r for r in rogue if r["id"] != sid]
                last = self.session.get("last_found")
                self.session = dict(self.session, rogue=rogue, stats=dict(self.session["stats"], rogue=len(rogue)),
                                    last_found=None if last and last["id"] == sid else last)
            return
        if not any(r["id"] == sid for r in self.session.get("expected") or []):
            return                                      # off the list (the legacy picker's #134): as it was
        rows = [dict(r, found=found) if r["id"] == sid else r for r in self.session["expected"]]
        hit = next(r for r in rows if r["id"] == sid)
        n = sum(1 for r in rows if r["found"])
        last = self.session.get("last_found")
        if found:
            last = dict(hit, label_read=False, flagged_here=False)
        elif last and last["id"] == sid:                # taken back: nothing is selected, as the route leaves it
            last = None
        self.session = dict(self.session, expected=rows, last_found=last,
                            stats=dict(self.session["stats"], found=n, missing=len(rows) - n))

    def _found(self, route):
        self._record(route)
        body = route.request.post_data_json or {}
        self._turn(body.get("id"), bool(body.get("found")))
        self._json(route, {"success": True, "found": bool(body.get("found"))})

    def _search(self, route):
        """/api/search's answer on its real shape: every spool of the audit, newest first.
        `search_fails`: the strict search's answer when Spoolman didn't answer."""
        if self.search_fails:
            self._json(route, {"success": False, "msg": "Spoolman didn't answer (timed out)."})
            return
        rows = [search_row(r["id"], f"Red {r['id']}", "LR-MDB-1", r["slot"])
                for r in (self.session.get("expected") or [])]
        self._json(route, {"success": True, "results": sorted(rows, key=lambda r: -r["id"])})

    def _tag(self, route):
        """A found tile's 🏷️, as the route marks it: the row flagged here, the last found as it was."""
        self._record(route)
        sid = (route.request.post_data_json or {}).get("id")
        self.session = dict(self.session, expected=[dict(r, label_status=True, flagged_here=True) if r["id"] == sid else r
                                                    for r in self.session.get("expected") or []])
        self._json(route, {"success": True, "msg": f"#{sid} is marked: it needs a label."})

    def _undo_that(self, route):
        self._record(route)
        last = self.session.get("last_found")
        self.session = dict(self.session, last_found=dict(last, flagged_here=False, label_status=None))
        self._json(route, {"success": True, "msg": f"#{last['id']} is back as it was."})

    def _park(self, route):
        self._record(route)
        ids = (route.request.post_data_json or {}).get("ids") or []
        answer = {"success": True, "parked": ids, "stayed": [], "failed": [],
                  "msg": f"Parked {len(ids)} spools at Unknown. Undo Last Move puts them back.",
                  "audit_ended": self._end("done")}
        if self.report:
            answer["report"] = self.report
        self._json(route, answer)

    def _report(self, route):
        """GET /api/audit/report, as the route answers it: recorded, as a press's request."""
        self._record(route)
        self._json(route, {"success": True, "report": self.report})


# Puts the page back as a case found it: no panel, no question, no mode, no window.
RESET = r"""() => {
    // A legacy picker left up holds every scan off until it is answered: its own Cancel.
    const picker = document.getElementById('fcc-legacy-picker-cancel');
    if (picker) picker.click();
    window.closeAuditPanel();
    window.resetCommandModes();
    document.querySelectorAll('.modal.show').forEach((el) => {
        try { bootstrap.Modal.getOrCreateInstance(el).hide(); } catch (_) { /* noop */ } });
    document.querySelectorAll('.offcanvas.show').forEach((el) => {
        try { bootstrap.Offcanvas.getOrCreateInstance(el).hide(); } catch (_) { /* noop */ } });
    document.querySelectorAll('.modal-backdrop, .offcanvas-backdrop').forEach((b) => b.remove());
    document.querySelectorAll('[data-overlay-mount="1"]').forEach((el) => el.remove());
    state.activeModal = null;
    const list = document.getElementById('fcc-shortcuts-overlay');
    if (list && list.style.display === 'block') window.toggleShortcutsOverlay();
    document.querySelectorAll('#toast-container .toast-msg').forEach((t) => t.remove());
    const laid = document.getElementById('fcc-test-lay-close');
    if (laid) laid.remove();
    if (window.closeAuditReport) window.closeAuditReport();
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
}"""

# No audit, as after one this page ended itself (window.noteAuditEnded, quiet: no toast, no
# log line): a case about a report window starts from none, its fake server's session made
# inactive first, so the heartbeat noteAuditEnded asks for can't bring the audit back. RESET
# leaves the audit alone, and a cover case before such a case leaves its audit on: the
# heartbeat that later told the page it was gone wrote a log line the case counted as its own
# request, or came after the case's check of the audit ("an audit is on"; Feature-Buglist's
# 1366x640 item, red in every run of that board as one batch, found 2026-11-25).
NO_AUDIT = r"""() => {
    if (state.auditActive) window.noteAuditEnded({ id: state.auditId, why: 'cancel' }, { quiet: true });
}"""

# The audit this page believes in, its panel up: as a heartbeat that saw it start.
START = r"""([id]) => {
    state.auditActive = true;
    state.lastAuditState = true;
    state.auditId = id;
    state.auditLocation = 'LR-MDB-1';
    window.updateAuditVisuals();
}"""
# The same audit with its panel hidden (Hide), the AUDIT tile lit and the pill showing.
HIDDEN = r"""([id]) => {
    state.auditActive = true;
    state.lastAuditState = true;
    state.auditId = id;
    state.auditLocation = 'LR-MDB-1';
    window.updateAuditPill();
}"""

# The middle of what can be pressed of `sel` now: its box cut to the window and to the
# panel's scrolling body, then the point nearest that middle that hits it. null: none.
POINT = r"""(sel) => {
    const el = typeof sel === 'string' ? document.querySelector(sel) : sel;
    if (!el) return null;
    let r = el.getBoundingClientRect();
    let box = { left: Math.max(r.left, 0), top: Math.max(r.top, 0),
                right: Math.min(r.right, innerWidth), bottom: Math.min(r.bottom, innerHeight) };
    const body = el.closest('#fcc-audit-panel-body');
    if (body) {
        const b = body.getBoundingClientRect();
        box = { left: Math.max(box.left, b.left), top: Math.max(box.top, b.top),
                right: Math.min(box.right, b.right), bottom: Math.min(box.bottom, b.bottom) };
    }
    if (box.right - box.left < 2 || box.bottom - box.top < 2) return null;
    const cx = (box.left + box.right) / 2, cy = (box.top + box.bottom) / 2;
    const hits = (x, y) => { const e = document.elementFromPoint(x, y); return !!e && el.contains(e); };
    if (hits(cx, cy)) return [cx, cy];
    let best = null;
    for (let y = box.top + 2; y < box.bottom - 1; y += 4) {
        for (let x = box.left + 2; x < box.right - 1; x += 4) {
            if (!hits(x, y)) continue;
            const d = (x - cx) ** 2 + (y - cy) ** 2;
            if (!best || d < best[2]) best = [x, y, d];
        }
    }
    return best ? [best[0], best[1]] : null;
}"""

AFTER = r"""() => {
    const a = document.activeElement;
    const focus = !a || a === document.body ? 'BODY'
        : (a.classList.contains('fcc-apc-no') ? 'back' : (a.classList.contains('fcc-apc-yes') ? 'park'
        : (a.classList.contains('fcc-loose-row') ? 'loose-row'
        : (a.matches('[data-find-box]') ? 'find-box'
        : (a.dataset && a.dataset.auditTile ? 'tile:' + a.dataset.auditTile
        : (a.dataset && a.dataset.auditTag ? 'tag:' + a.dataset.auditTag
        : (a.classList.contains('fcc-audit-report-open') ? 'report-line' : (a.id || a.tagName))))))));
    const list = document.getElementById('fcc-shortcuts-overlay');
    return {
        overlays: Array.from(document.querySelectorAll('[data-overlay-mount="1"]')).map((e) => e.id),
        windows: Array.from(document.querySelectorAll('.modal.show, .offcanvas.show')).map((e) => e.id)
            .concat(document.querySelector('.swal2-container') ? ['swal'] : [])
            .concat(list && list.style.display === 'block' ? ['shortcut-list'] : []),
        modes: { drop: !!state.dropMode, eject: !!state.ejectMode },
        focus,
        audit: !!state.auditActive,
    };
}"""


# Every double-press window the page keeps (the shields, a tile's and the strip's own, the
# question's yes) reads Date.now(); the heartbeat's order and its staleness don't (the page
# clock is performance.now(), and the stale mark a timer). So a case starts past them as a
# person who waited would, with the page's Date.now() moved on instead of a sleep. Never
# inside a case: a double click's two presses are 120 ms apart in real time.
SKEW = r"""() => {
    if (window.__fccSkew !== undefined) return;
    const real = Date.now.bind(Date);
    window.__fccSkew = 0;
    Date.now = () => real() + window.__fccSkew;
}"""

# Every primary press as the page handled it, one record each, by the page's clock
# (performance.now()), on the window in the capture phase, ahead of the page's own listeners
# and out of their reach (Chromium fires a pointerdown on a disabled button too). FCC's shield
# listens there too (window.fccHearFirst), so `board` puts these on before the page's own code
# runs. `down`, when the page handled its pointerdown, and `made`, when the browser made it (its
# timeStamp); `up`, when the page handled its pointerup; `downDone` and `upDone`, when a task
# queued at each one's dispatch ran, once the page was done with it (the click comes with the
# pointerup).
# Each time is kept as it was taken, never added up: Chromium runs input ahead of other tasks,
# so the pointerdown's task can run after the pointerup and its click, and a sum counted the
# click's handling twice (the end check of Group 68, C5). Run again before each double click, so
# the list holds that double click's presses; the listeners go on once per document.
PRESSES = r"""() => {
    if (!window.__fccPresses) {
        const after = (rec, key) => {
            const channel = new MessageChannel();
            channel.port1.onmessage = () => {
                channel.port1.close();
                if (rec[key] === undefined) rec[key] = performance.now();
            };
            channel.port2.postMessage(0);
        };
        window.addEventListener('pointerdown', (e) => {
            if (!(e.isPrimary && e.button === 0)) return;
            const rec = {down: performance.now(), made: e.timeStamp};
            window.__fccPresses.push(rec);
            after(rec, 'downDone');
        }, true);
        window.addEventListener('pointerup', (e) => {
            const list = window.__fccPresses;
            const rec = list[list.length - 1];
            if (!(e.isPrimary && e.button === 0) || !rec || rec.up !== undefined) return;
            rec.up = performance.now();
            after(rec, 'upDone');
        }, true);
    }
    window.__fccPresses = [];
}"""
# The records, read once a task queued now has run, so the tasks queued at the presses have had
# their turn; one that still hasn't is read as running now (the page was busy at least so long).
PRESS_TIMES = r"""() => new Promise((resolve) => {
    const channel = new MessageChannel();
    channel.port1.onmessage = () => {
        channel.port1.close();
        const now = performance.now();
        resolve((window.__fccPresses || []).map((r) => ({
            down: r.down, made: r.made, up: r.up === undefined ? null : r.up,
            downDone: r.downDone === undefined ? now : r.downDone,
            upDone: r.up === undefined ? null : (r.upDone === undefined ? now : r.upDone)})));
    };
    channel.port2.postMessage(0);
})"""


def _ms(val):
    return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else None


def press_handling(first):
    """The page's own handling of a double click's first press, from its PRESSES record, in ms:
    (on_down, on_up, person). `on_down` runs from when the page handled the pointerdown to when
    its task ran, or to the pointerup if that came first (the pointerup can't be handled while
    the page is still on the pointerdown); `on_up` from the pointerup to its own task, the
    click's handling included: each counted once (C5). A person holds the first press down
    about PERSON_PRESS_MS, so their second press, made 120 ms or so after the first, reaches
    the page once it is free of both: `person` = max(on_down, PERSON_PRESS_MS) + on_up after
    the first. Work the page does between the presses that isn't these events' own (a timer,
    an answer, work the press queued for later) is no part of it (the end check of Group 68,
    C6)."""
    first = first if isinstance(first, dict) else {}
    down, up = _ms(first.get("down")), _ms(first.get("up"))
    down_done, up_done = _ms(first.get("downDone")), _ms(first.get("upDone"))
    if down is None:
        return 0.0, 0.0, float(PERSON_PRESS_MS)
    ends = [x for x in (down_done, up) if x is not None]
    on_down = max(0.0, min(ends) - down) if ends else 0.0
    on_up = max(0.0, up_done - up) if up is not None and up_done is not None else 0.0
    return on_down, on_up, max(on_down, float(PERSON_PRESS_MS)) + on_up


def judge_presses(presses):
    """What a staged double click's two presses (PRESSES records, as PRESS_TIMES reads them)
    were to the page: ("in time", "") when it handled the second inside its DOUBLE_PRESS_MS
    window (IN_WINDOW_MS, a few ms short of it for the clocks' rounding), else one of the three
    below. The staged second press is made only once the browser has the first press's answer,
    so it reaches the page no sooner than a person's would: inside the window, any shield that
    counts from the first press (or later) and is armed by then eats it, so the case's own checks
    judge it exactly, a press that gets through getting through a person's double click too (the
    check of the end check's fixes, P1: it was "in time" only under 650 ms, and a page with no
    shield whose first click took 505 to 600 ms skipped, its bug unseen). Past the window:
      - ("failed", words): its own handling of the first press would hold a person's second
        press past DOUBLE_PRESS_MS, so a person's double click reads as two presses there (the
        check of Group 68's review, L5: such a page was skipped as a slow run);
      - ("went on", note): the browser made the second press in a double click's time, and
        the page, busy between the presses with other work, handled it late: a person's
        double click at such a moment reaches the page the same way, so the case goes on, and
        its own checks judge what the second press did (the end check of Group 68, C6: such
        work failed the case, blamed on the first press);
      - ("skipped", words): the test made the second press too late itself (a slow run, or
        a first press whose own handling, short of failing, held the test's next step up:
        C4), so no real double click could be staged.
    ("unread", "") when there are fewer than two presses: the case's own checks judge it."""
    if not isinstance(presses, list) or len(presses) < 2:
        return "unread", ""
    first, second = presses[0], presses[1]
    a, b = _ms(first.get("down")), _ms(second.get("down"))
    if a is None or b is None:
        return "unread", ""
    apart = b - a
    if apart < IN_WINDOW_MS:
        return "in time", ""
    on_down, on_up, person = press_handling(first)
    own = on_down + on_up
    if person >= DOUBLE_PRESS_MS:
        return "failed", (
            f"the page saw the second press {apart:.0f} ms after the first, longer than a double click, "
            f"and its own handling of the first press took {own:.0f} ms ({on_down:.0f} ms over its "
            f"pointerdown, {on_up:.0f} ms over its pointerup and click): a person's second press waits "
            f"behind that and reaches the page about {person:.0f} ms after the first, past its "
            f"{DOUBLE_PRESS_MS} ms window, so it reads as a new press and goes through. Something the "
            f"first press does holds the page up (on a BUSY RUN, check the case again on its own; and a "
            f"shield the page arms in its click handler, as FCC's page shield is armed, counts its "
            f"{DOUBLE_PRESS_MS} ms from there, so a first click handled a little over 600 ms can read red "
            f"here while a person's second press is still eaten: the check of the end check's fixes, P2).")
    made_a, made_b = _ms(first.get("made")), _ms(second.get("made"))
    made_apart = made_b - made_a if made_a is not None and made_b is not None else apart
    if made_apart < SHIELD_S * 1000 - 100:
        return "went on", (
            f"the browser made the second press {made_apart:.0f} ms after the first, and the page "
            f"handled it {apart:.0f} ms after: the page was busy between them with work other than the "
            f"first press's own handling ({own:.0f} ms), such as a timer, an answer, work the press "
            f"queued for later, or the run's load. A person's double click at such a moment reaches the "
            f"page the same way, so the case goes on, and its own checks judge what the second press did.")
    return "skipped", (
        f"the page saw the second press {apart:.0f} ms after the first, longer than a double click: no "
        f"real double click could be staged (a slow run: the test made the second press "
        f"{made_apart:.0f} ms after the first, and the page's own handling of the first press, "
        f"{own:.0f} ms, would let a person's second press reach the page about {person:.0f} ms after "
        f"the first, inside its {DOUBLE_PRESS_MS} ms window, where only the page's own shield, if it "
        f"has one, eats it: a press the test makes this late can't show which)")


class Board:
    """One page at one window size."""

    def __init__(self, page: Page, server: Sweep, size):
        self.page, self.server, self.size = page, server, size
        self.pressed = 0.0
        self.cases = 0
        page.evaluate(SKEW)

    def settle(self):
        """Past the windows a press left open: the next press is a person's first."""
        self.page.evaluate("(ms) => { window.__fccSkew += ms; }", int(SHIELD_S * 1000))

    def double_click(self, xy):
        x, y = xy
        self.page.evaluate(PRESSES)
        self.page.mouse.move(x, y)
        self.page.mouse.down(click_count=1)
        self.page.mouse.up(click_count=1)
        self.page.wait_for_timeout(GAP_MS)
        self.page.mouse.down(click_count=2)
        self.page.mouse.up(click_count=2)
        self.pressed = time.monotonic()
        self._skip_unless_a_double_click()

    def _skip_unless_a_double_click(self):
        """How far apart the page handled the two presses just made, by its own clock, judged
        by `judge_presses`: under a double click's time the case goes on; past it, the case
        fails when the page's own handling of the first press would hold a person's second
        press past its window (L5), goes on with a note when the page was busy between the
        presses with other work (C6), and skips when the test itself made the second press
        too late (C4), each saying so."""
        came, words = judge_presses(self.page.evaluate(PRESS_TIMES))
        if came == "failed":
            pytest.fail(words, pytrace=False)
        if came == "skipped":
            self._put_away()
            pytest.skip(words)
        if came == "went on":
            print(f"note: {words}")

    def _put_away(self):
        """A second press made too late is a person's next press, and went through: what it opened (the
        title bar's 🛒 Queue lies under Hide and under the report window's Close at some sizes) comes up
        in two fades, past the next case's RESET, and that case was red for it (Group 73's run)."""
        self.page.wait_for_timeout(600)
        self.page.evaluate(RESET)
        self.page.wait_for_function("() => !document.querySelector('.modal.show, .offcanvas.show')")

    def double_click_over(self, xy, brought, what):
        """A double click whose first press brings `brought` (a selector) under the
        pointer: its second press waits for it to be there, as when an answer comes
        inside a person's double click, and stays a double click by the clock too.
        A page too slow to bring it in a double click's time can't stage one: the
        case skips, saying what it waited for (`what`, in words) and how long that
        took. Only a page that never brings it, in 5 s more, fails (Group 68.9)."""
        x, y = xy
        self.page.evaluate(PRESSES)
        self.page.mouse.move(x, y)
        start = time.monotonic()
        self.page.mouse.down(click_count=1)
        self.page.mouse.up(click_count=1)
        there = ("([x, y, sel]) => { const e = document.elementFromPoint(x, y);"
                 " return !!(e && e.closest(sel)); }")
        try:
            self.page.wait_for_function(there, arg=[x, y, brought], timeout=600)
        except PlaywrightTimeoutError:
            self.page.wait_for_function(there, arg=[x, y, brought], timeout=5000)
        took = time.monotonic() - start
        if took >= SHIELD_S - 0.1:
            presses = self.page.evaluate(PRESS_TIMES)
            on_down, on_up, person = press_handling(presses[0] if presses else {})
            own = on_down + on_up
            if person >= DOUBLE_PRESS_MS:       # the page's own work, never a slow run (L5)
                pytest.fail(f"the page took {took * 1000:.0f} ms to bring {what} under the pointer, longer than "
                            f"a double click, and its own handling of the first press took {own:.0f} ms of "
                            f"that: a person's second press waits behind it, reaches the page about "
                            f"{person:.0f} ms after the first, past its {DOUBLE_PRESS_MS} ms window, and reads "
                            f"as a new one. Something the first press does holds the page up (on a BUSY RUN, "
                            f"check the case again on its own).", pytrace=False)
            pytest.skip(f"the page took {took * 1000:.0f} ms to bring {what} under the pointer, longer than a "
                        f"double click: no real double click could be staged (its own handling of the first "
                        f"press took {own:.0f} ms of that; the rest was work it did later, such as waiting "
                        f"for an answer, or the run's load)")
        self.page.mouse.down(click_count=2)
        self.page.mouse.up(click_count=2)
        self.pressed = time.monotonic()
        self._skip_unless_a_double_click()     # staged in time by the test's clock, but the page's decides

    def click(self, xy):
        self.page.mouse.click(*xy)
        self.pressed = time.monotonic()

    def begin(self, rows, found, last=None, flagged=False, asks=False, extras=0):
        """A new audit of `rows` spools (and `extras` Extras), its panel up and drawn."""
        page, server = self.page, self.server
        self.settle()
        page.evaluate(RESET)
        self.cases += 1
        server.audit_id = f"boot-{self.cases}"
        server.asks = asks
        server.session = _session(server.audit_id, rows, found, last, flagged, extras)
        page.evaluate(START, [server.audit_id])
        page.wait_for_function("(n) => document.querySelectorAll('.fcc-audit-tile').length === n", arg=rows + extras)
        if last is not None:
            page.wait_for_selector("#fcc-audit-last-found")
        page.wait_for_timeout(120)              # the panel's QR codes draw two frames later

    def redraw(self, rows, found, last=None, flagged=False):
        self.server.session = _session(self.server.audit_id, rows, found, last, flagged)
        self.page.evaluate("window.refreshAuditSession()")
        want = "!!document.querySelector('#fcc-audit-last-found')" if last is not None \
            else "!document.querySelector('#fcc-audit-last-found')"
        self.page.wait_for_function(f"() => {want}")
        self.page.wait_for_timeout(120)


@pytest.fixture(scope="module", params=SIZES, ids=[f"{w}x{h}" for w, h in SIZES])
def board(request, browser, base_url, require_server):
    """The real dashboard at one window size, for every case at that size."""
    width, height = request.param
    context = browser.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    page.add_init_script(f"({PRESSES})()")
    page.set_default_timeout(15_000)
    server = Sweep(page)
    conftest.own_the_buffer(page, [])
    _dashboard(page, base_url)
    page.wait_for_function("() => state.lastAuditState === false", timeout=30_000)
    # Printer Status fills in from dev about two seconds after the page opens and pushes what
    # is under it down: a press aimed before that landed on one of its heads (2026-12-24).
    page.wait_for_function("() => !document.querySelector('#printer-status-widget.fcc-ps-loading')", timeout=30_000)
    try:
        yield Board(page, server, request.param)
    finally:
        # Closed first, so nothing the open page sends reaches dev once its routes
        # are off; then the routes off, which on a closed page only marks a handler
        # still running, so its error can't surface at the next test (Group 68.9).
        try:
            context.close()
        except Exception:
            pass
        try:
            page.unroute_all(behavior="ignoreErrors")
        except Exception:
            pass


def _scrolled_into_view(page, sel):
    """What can be pressed of `sel`, the body scrolled to its end first when nothing of it
    can (as a person would): an Extra's tile below the fold. Done, Cancel Audit and Needs a
    label sit in the dock under the list since Derek's 2026-11-03 look (sample 1b), in view
    with no scroll; they ended the body before."""
    if page.evaluate(POINT, sel) is None:
        page.evaluate("(b) => { const e = document.querySelector(b); e.scrollTop = e.scrollHeight; }", BODY)
        page.wait_for_timeout(60)
    return page.evaluate(POINT, sel)


def _tile_under_the_strip(board, rows):
    """The tile where Needs a label will land once a spool is found (finding 8: the sticky
    strip came up over the tiles), else the last tile on screen; and where to press it: on
    that spot. In the dock (sample 1b) it lands on no tile, but a first find moves the
    pressed tile to Found, slides the next one into its place and can grow the dock, so
    the last tile on screen is where the second press lands on something new."""
    page = board.page
    board.redraw(rows, 1, last=0)
    mark = page.evaluate(POINT, CONTROL_SEL["needs-a-label"])
    board.redraw(rows, 0)
    if mark:
        hit = page.evaluate("""([x, y]) => { const e = document.elementFromPoint(x, y);
            const t = e && e.closest('[data-audit-tile]'); return t ? t.dataset.auditTile : null; }""", mark)
        if hit:
            return hit, mark
    visible = page.evaluate("""() => Array.from(document.querySelectorAll('.fcc-audit-tile')).filter((t) => {
        const r = t.getBoundingClientRect(); const e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        return !!e && t.contains(e); }).map((t) => t.dataset.auditTile)""")
    sid = visible[-1]
    return sid, page.evaluate(POINT, f"[data-audit-tile='{sid}']")


def _deck_bands(board, rows):
    """Where the panel's buttons land on the deck's AUDIT tile when the panel comes up: the band
    of each that overlaps it, as {name: (x, y)}, with the panel hidden again."""
    page = board.page
    tile = page.evaluate("""() => { const r = document.querySelector('#btn-deck-audit').getBoundingClientRect();
        return { left: r.left, top: r.top, right: r.right, bottom: r.bottom }; }""")
    bands = page.evaluate("""([sels, tile]) => {
        const out = {};
        for (const sel of sels) {
            document.querySelectorAll(sel).forEach((b, i) => {
                const r = b.getBoundingClientRect();
                const left = Math.max(r.left, tile.left), right = Math.min(r.right, tile.right);
                const top = Math.max(r.top, tile.top), bottom = Math.min(r.bottom, tile.bottom);
                if (right - left < 4 || bottom - top < 4) return;
                const x = (left + right) / 2, y = (top + bottom) / 2;
                const e = document.elementFromPoint(x, y);
                if (!e || !b.contains(e)) return;               // under the strip or scrolled away
                out[b.id || ('tile:' + b.dataset.auditTile)] = [x, y];
            });
        }
        return out; }""", [PANEL_BUTTONS, tile])
    page.evaluate("window.closeAuditPanel()")
    page.wait_for_selector(PANEL, state="detached")
    return bands


# Cancel Audit laid over the deck's AUDIT tile, for a size where no button of the panel lands
# there when it comes up (the dock, sample 1b). Answers the tile's middle.
LAY_CANCEL_OVER_TILE = r"""() => { const r = document.querySelector('#btn-deck-audit').getBoundingClientRect();
    const st = document.createElement('style'); st.id = 'fcc-test-lay-cancel';
    st.textContent = `#fcc-audit-panel-cancel { position: fixed !important; margin: 0 !important; left: ${r.left}px !important;
        top: ${r.top}px !important; width: ${r.width}px !important; height: ${r.height}px !important; z-index: 5 !important; }`;
    document.head.appendChild(st);
    return [r.left + r.width / 2, r.top + r.height / 2]; }"""


# The report window's Close laid over a spot (x, y): wherever the window opens, its Close is
# what the second press of a double click there would press.
LAY_CLOSE_AT = r"""([x, y]) => { const st = document.createElement('style'); st.id = 'fcc-test-lay-close';
    st.textContent = `#fcc-audit-report-close { position: fixed !important; margin: 0 !important; left: ${x - 40}px !important;
        top: ${y - 16}px !important; width: 80px !important; height: 32px !important; z-index: 5 !important; }`;
    document.head.appendChild(st); }"""


def _after(board, expected_requests, overlays, focus, what):
    """The second press did nothing: one click's requests, overlays and keyboard."""
    page = board.page
    page.wait_for_function("() => !state.processing && !(state.scanQueue || []).length")
    page.wait_for_timeout(250)
    got = page.evaluate(AFTER)
    sent = [(p, t) if p == "/api/identify_scan" else (p, None) for p, t in board.server.sent]
    if expected_requests is None:               # the label queue's, and only its
        assert all(p in LABEL_QUEUE for p, _ in sent), f"{what}: requests {sent}"
    else:
        assert sent == expected_requests, f"{what}: requests {sent}"
    assert got["overlays"] == overlays, f"{what}: overlays {got['overlays']}"
    assert got["windows"] == [], f"{what}: a window opened: {got['windows']}"
    assert got["modes"] == {"drop": False, "eject": False}, f"{what}: a mode armed: {got['modes']}"
    assert got["focus"] == focus, f"{what}: the keyboard is on {got['focus']}"
    return got


@pytest.mark.parametrize("control", CONTROLS)
@pytest.mark.parametrize("rows", LENGTHS, ids=[f"{n}-spools" for n in LENGTHS])
def test_a_real_double_click_does_what_one_click_does(board, rows, control):
    page, server = board.page, board.server
    requests, overlays, focus = ONE_CLICK[control]
    what = f"{board.size[0]}x{board.size[1]}, {rows} spools, {control}"

    if control == "deck-tile":
        board.begin(rows, 1, last=0)
        bands = _deck_bands(board, rows)
        laid = not bands
        if laid:                                    # the dock: lay Cancel Audit over the tile
            bands = {"fcc-audit-panel-cancel, laid over the tile": page.evaluate(LAY_CANCEL_OVER_TILE)}
        try:
            for name, xy in bands.items():
                board.settle()
                page.evaluate(RESET)
                page.evaluate(HIDDEN, [server.audit_id])
                assert page.evaluate("(xy) => !!document.elementFromPoint(xy[0], xy[1]).closest('#btn-deck-audit')", xy)
                server.sent.clear()
                if laid:                            # the second press lands on Cancel Audit
                    board.double_click_over(xy, "#fcc-audit-panel-cancel", "Cancel Audit")
                else:
                    board.double_click(xy)
                page.wait_for_selector(PANEL)
                _after(board, requests, overlays, focus, f"{what} (where {name} lands)")
                assert page.evaluate("state.auditActive") is True, f"{what} (where {name} lands): the audit ended"
        finally:
            page.evaluate("() => { const st = document.getElementById('fcc-test-lay-cancel'); if (st) st.remove(); }")
        return

    if control in ("park-report", "report-open"):
        _the_report_window_double_clicked(board, rows, control, requests, overlays, focus, what)
        return
    if control == "report-close":
        _the_report_close_double_clicked(board, rows, requests, overlays, focus, what)
        return

    if control == "a-tile":
        board.begin(rows, 0)
        sid, xy = _tile_under_the_strip(board, rows)
        focus = f"tile:{sid}"
    elif control in ("done-asks", "back", "park"):
        board.begin(rows, min(2, rows - 1), last=0, asks=True)
        if control != "done-asks":
            done = _scrolled_into_view(page, CONTROL_SEL["done-asks"])
            assert done, f"{what}: Done can't be pressed"
            board.click(done)
            page.wait_for_selector(QUESTION + " .fcc-apc-no")
            board.pressed = time.monotonic()    # the yes takes no click for 700 ms from here
            page.wait_for_timeout(200)          # its QR codes, and the question settled
            board.settle()
        xy = page.evaluate(POINT, CONTROL_SEL[control]) if control != "done-asks" \
            else _scrolled_into_view(page, CONTROL_SEL[control])
    elif control == "done-ends":
        board.begin(rows, rows, last=rows - 1)
        xy = _scrolled_into_view(page, CONTROL_SEL[control])
    elif control == "undo-that":
        board.begin(rows, 1, last=0, flagged=True)
        xy = page.evaluate(POINT, CONTROL_SEL[control])
    elif control == "find-open":                    # A2: its first press opens Find over the panel
        board.begin(rows, 1, last=0)
        xy = page.evaluate(POINT, CONTROL_SEL[control])
    elif control == "an-extra-tile":                # A3: its first press takes it back
        board.begin(rows, 1, last=0, extras=2)
        xy = _scrolled_into_view(page, f"[data-audit-tile='{EXTRA}']")
    elif control == "a-tag":                        # P6: its first press marks the spool, and grows its tile
        board.begin(rows, 1, last=0)
        xy = _scrolled_into_view(page, CONTROL_SEL[control])
    elif control == "put-back":                     # P7: its first press empties the Last found box
        board.begin(rows, min(2, rows), last=0)
        xy = page.evaluate(POINT, CONTROL_SEL[control])
    else:                                       # cancel-audit, hide, needs-a-label
        board.begin(rows, 1, last=0)
        xy = _scrolled_into_view(page, CONTROL_SEL[control])
    assert xy, f"{what}: the control can't be pressed"

    server.sent.clear()
    board.double_click(xy)
    _after(board, requests, overlays, focus, what)
    ends = control in ("done-ends", "cancel-audit", "park")
    assert page.evaluate("state.auditActive") is (not ends), f"{what}: the audit is {'on' if not ends else 'over'}"


def _the_reports_line_drawn(board):
    """The report's line in Live Activity, with no audit on, as the page's own heartbeat leaves it.
    A beat sent before the line was there lands first; then the line is drawn from the beat's whole
    answer, so the next beat finds the same answer and leaves the list as it is. Drawn from a
    smaller answer, the next beat drew the list again at a moment of its own: the 📝 the keyboard
    goes back to was replaced (3 of 25 in a full run, 2026-11-05), and a press whose button was
    replaced under it opened nothing (1 of 25, 2026-12-24)."""
    from test_audit_report_window_58_js import LOG_ROW
    page, server = board.page, board.server
    server.session = {"active": False, "audit_end": None}
    server.logs = [LOG_ROW]
    page.evaluate(RESET)
    page.evaluate(NO_AUDIT)
    page.wait_for_function("() => !_pulseInflight && !_updateLogStateInflight")
    page.evaluate("(d) => window._renderLogsPayload(d, true)", server._payload())
    page.wait_for_selector(CONTROL_SEL["report-open"])
    page.evaluate("() => { const b = document.getElementById('live-logs'); b.scrollTop = 0; }")


def _the_report_window_double_clicked(board, rows, control, requests, overlays, focus, what):
    """Builder B, Q2: the report window comes up under the pointer of the press that asked for
    it, Done's Yes or the report line's button, with its Close laid over that spot; the
    second press, waited for until Close is there, reaches nothing: the window stays up and
    the keyboard on Close. RED with openAuditReport's _shieldPage() taken out (the second
    press closed the window)."""
    from test_audit_report_window_58_js import FULL
    page, server = board.page, board.server
    report = dict(FULL, groups=[dict(FULL["groups"][0], rows=FULL["groups"][0]["rows"] * max(1, rows // 2))]
                  + FULL["groups"][1:])
    server.report = report
    try:
        if control == "park-report":
            board.begin(rows, min(2, rows - 1), last=0, asks=True)
            done = _scrolled_into_view(page, CONTROL_SEL["done-asks"])
            assert done, f"{what}: Done can't be pressed"
            board.click(done)
            page.wait_for_selector(QUESTION + " .fcc-apc-no")
            board.pressed = time.monotonic()
            page.wait_for_timeout(200)          # its QR codes, and the question settled
            board.settle()                      # past the yes's arming
        else:
            board.settle()
            _the_reports_line_drawn(board)
        xy = page.evaluate(POINT, CONTROL_SEL[control])
        assert xy, f"{what}: the control can't be pressed"
        page.evaluate(LAY_CLOSE_AT, xy)
        server.sent.clear()
        board.double_click_over(xy, REPORT_CLOSE, "the report window's Close")
        _after(board, requests, overlays, focus, what)
        assert page.evaluate("state.auditActive") is False, f"{what}: an audit is on"
    finally:
        server.report = None
        server.logs = []
        page.evaluate("() => { const st = document.getElementById('fcc-test-lay-close'); if (st) st.remove();"
                      " if (window.closeAuditReport) window.closeAuditReport(); }")


# The deck's DROP tile laid under a spot (x, y), over the rest of the dashboard and under every
# overlay: its press arms drop mode, which _after reads.
LAY_DROP_AT = r"""([x, y]) => { const st = document.createElement('style'); st.id = 'fcc-test-lay-drop';
    st.textContent = `#btn-deck-drop { position: fixed !important; margin: 0 !important; left: ${x - 40}px !important;
        top: ${y - 16}px !important; width: 80px !important; height: 32px !important; z-index: 15 !important; }`;
    document.head.appendChild(st); }"""


def _the_report_close_double_clicked(board, rows, requests, overlays, focus, what):
    """Review 3, R3-1: the report window, opened from its line's 📝 Read the report, closes on
    Close's first click; the second press lands on what lies under Close on the dashboard,
    here the deck's DROP tile laid there, and must reach nothing: no drop mode, no window, the
    keyboard back on the 📝 button. RED on 539ce88: drop mode armed."""
    from test_audit_report_window_58_js import FULL
    page, server = board.page, board.server
    server.report = dict(FULL, groups=[dict(FULL["groups"][0], rows=FULL["groups"][0]["rows"] * max(1, rows // 2))]
                         + FULL["groups"][1:])
    try:
        board.settle()
        _the_reports_line_drawn(board)
        board.click(page.evaluate(POINT, CONTROL_SEL["report-open"]))
        page.wait_for_selector(REPORT_CLOSE)
        board.settle()                                  # past the shield its opening armed
        xy = page.evaluate(POINT, REPORT_CLOSE)
        assert xy, f"{what}: Close can't be pressed"
        page.evaluate(LAY_DROP_AT, xy)
        server.sent.clear()
        board.double_click(xy)
        page.wait_for_selector(REPORT, state="detached")
        _after(board, requests, overlays, focus, what)
        assert page.evaluate("state.auditActive") is False, f"{what}: an audit is on"
    finally:
        server.report = None
        server.logs = []
        page.evaluate("() => { const st = document.getElementById('fcc-test-lay-drop'); if (st) st.remove();"
                      " if (window.closeAuditReport) window.closeAuditReport(); window.resetCommandModes(); }")


def _cover_up(board, cover):
    """What `cover` belongs to, up over the panel as a person brings it up."""
    page = board.page
    if cover.startswith("loose"):
        board.click(page.evaluate(POINT, "#fcc-audit-panel-loose"))
        page.wait_for_selector(LOOSE_LIST + " .fcc-loose-row")
        board.pressed = time.monotonic()        # past the press that opened it
        board.settle()
    elif cover == "find-row":                       # A2: a pick closes it
        board.click(page.evaluate(POINT, "#fcc-audit-panel-find"))
        page.wait_for_selector(FIND_BOX)
        page.fill(FIND_BOX, str(PICKED))          # its number: its row comes first (the search finds them all)
        page.wait_for_selector(COVER_CONTROL[cover])
        board.pressed = time.monotonic()        # past the press that opened it
        board.settle()
    elif cover == "try-again":                      # P-1: a search that failed, Spoolman back
        board.server.search_fails = True
        board.click(page.evaluate(POINT, "#fcc-audit-panel-find"))
        page.wait_for_selector(FIND_BOX)
        page.fill(FIND_BOX, str(PICKED))
        page.wait_for_selector(COVER_CONTROL[cover])
        board.server.search_fails = False
        board.pressed = time.monotonic()
        board.settle()
    elif cover == "shortcut-close":
        page.focus("#fcc-audit-panel-done")     # where the keyboard was: it comes back there
        page.keyboard.press("?")
        page.wait_for_function("() => document.getElementById('fcc-shortcuts-overlay').style.display === 'block'")
    else:
        page.evaluate("() => window.processScan('LEG:120', 'barcode')")
        page.wait_for_selector(PICKER)
        page.wait_for_timeout(150)
        if cover != "picker-cancel":
            page.select_option("#fcc-legacy-picker-sel", "134")


@pytest.mark.parametrize("cover", COVERS)
@pytest.mark.parametrize("rows", COVER_LENGTHS, ids=[f"{n}-spools" for n in COVER_LENGTHS])
def test_a_real_double_click_on_what_sits_over_the_panel_presses_nothing_on_it(board, rows, cover):
    """Item 2f. RED before the re-review's fix: the 🧺 list's ✕ opened the list again, the ⌨️
    list's ✕ hid the panel, and at 1280 x 800 the picker's buttons found a spool nobody
    had touched. `try-again` (review of 7e3720f, P-1): Find's ↻ Try again, whose answer
    paints the rows under the pointer before the second press; RED on e7886e9, where
    that press picked the row (ID:<its spool>) and closed Find."""
    page, server = board.page, board.server
    requests, overlays, focus = COVER_CLICK[cover]
    what = f"{board.size[0]}x{board.size[1]}, {rows} spools, {cover}"
    board.begin(rows, 1, last=0)
    _cover_up(board, cover)
    xy = page.evaluate(POINT, COVER_CONTROL[cover])
    assert xy, f"{what}: the control can't be pressed"
    server.sent.clear()
    if cover == "try-again":
        board.double_click_over(xy, f"{FIND} .fcc-find-row", "Find's rows")
    else:
        board.double_click(xy)
    _after(board, requests, overlays, focus, what)
    if cover == "try-again":
        assert page.evaluate("(s) => document.querySelectorAll(s).length", f"{FIND} .fcc-find-row") == rows, what
    assert page.evaluate("state.auditActive") is True, f"{what}: the audit ended"
    assert page.evaluate("() => document.querySelectorAll('.fcc-audit-tile').length") == rows
