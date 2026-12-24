"""The print queue window's real page over FCC's REAL routes, with a pretend label helper.

A test imports what it needs, the fixtures included:

    from label_board import board, client, clock, put, queue, read, records, report, take  # noqa: F401

- `board`: the page (print_queue_page_harness's `server_page_html()` and FCC's real modules in
  `isolated_page`, so it runs under --offline), whose fetch reaches FCC's routes through Flask's
  test client, in this process. `board.page`, `board.client`, `board.printer` (one label printer,
  "Computer room"), `board.clock` ({"t": seconds}: FCC's clock for print jobs) and
  `board.records` (`rows`, the locations; `spools`; `cfg`, FCC's settings). A spool filed
  somewhere: `file_spool(board, 57, "SHELF-1-S1")`.
- `put` queues a label in FCC's print queue; `read` has the page read the queue, the places and
  the print jobs, as its own polls do.
- `make`, `hello`, `take`, `word`, `report` are what a print and its printer's helper do: a job
  made, the helper saying it is there, taking the job, its word as it prints, and how the job
  ended. Each but `hello` moves FCC's clock on by a second, so a job always ends after what came
  before it.
- `place_open`, `place_press`, `place_step`, `place_n`, `place_foot`, `place_notice`: a place's
  window (`PLACE`), its label pictures drawn by FCC's real preview routes.

Written for the review of Group 70d (2026-12-24), from its reviewers' own probes.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

import app as app_module
import config_loader
import label_jobs
import locations_db
import print_queue_store
import spoolman_api
import state
from print_queue_page_harness import (GLOBAL_CSS, MODAL_STAND_IN, MODULES, PREVIEW, QUEUE_MODULES, SERVER_FETCH,
                                      flask_server, server_page_html)

ROWS = [
    {"LocationID": "ROOM-1", "Name": "Room", "Type": "Room", "parent_id": None},
    {"LocationID": "SHELF-1", "Name": "Shelf", "Type": "Shelf", "parent_id": "ROOM-1"},
    {"LocationID": "SHELF-1-S1", "Name": "Top", "Type": "Section", "parent_id": "SHELF-1"},
    {"LocationID": "SHELF-1-S2", "Name": "Middle", "Type": "Section", "parent_id": "SHELF-1"},
    {"LocationID": "SHELF-1-S3", "Name": "Bottom", "Type": "Section", "parent_id": "SHELF-1"},
]


PLACE = "#fcc-place-labels"


def _filament(fid):
    return {"id": fid, "name": "Galaxy Black", "material": "PLA", "color_hex": "3d3e3d",
            "vendor": {"id": 4, "name": "Northwind"}, "extra": {}}


@pytest.fixture
def client():
    return app_module.app.test_client()


@pytest.fixture(autouse=True)
def queue(monkeypatch, tmp_path):
    """FCC's print queue, empty, in this test's own folder."""
    path = tmp_path / "data" / "print_queue.json"
    monkeypatch.setattr(print_queue_store, "_STORE_PATH", str(path))
    monkeypatch.setattr(print_queue_store, "_KEPT", False)
    monkeypatch.setattr(print_queue_store, "_UNREADABLE", None)
    monkeypatch.setattr(print_queue_store, "_REV", 0)
    monkeypatch.setattr(print_queue_store, "_SAID", set())
    monkeypatch.setattr(state, "GLOBAL_QUEUE", [])
    print_queue_store.load()
    return path


@pytest.fixture(autouse=True)
def records(monkeypatch, tmp_path):
    """The locations, Spoolman's spools (1 to 300) and FCC's settings, all made up."""
    rows = [dict(r) for r in ROWS]
    cfg = {"print_settings": {"csv_path": str(tmp_path / "labels.csv")}}
    monkeypatch.setattr(locations_db, "load_locations_list", lambda: [dict(r) for r in rows])
    monkeypatch.setattr(locations_db, "last_read_failed", lambda: False)
    monkeypatch.setattr(config_loader, "load_config", lambda: cfg)
    spools = [{"id": i, "remaining_weight": 500, "filament": _filament(12)} for i in range(1, 301)]
    monkeypatch.setattr(spoolman_api, "read_spool_list", lambda allow_archived=False: (spools, None))
    monkeypatch.setattr(spoolman_api, "read_filament_list", lambda: ([_filament(i) for i in range(1, 301)], None))
    monkeypatch.setattr(spoolman_api, "get_spool", lambda sid: next((s for s in spools if s["id"] == int(sid)), None))
    monkeypatch.setattr(spoolman_api, "get_spool_answer", lambda sid: (
        next((s for s in spools if s["id"] == int(sid)), {"message": "No spool"}), True))
    monkeypatch.setattr(spoolman_api, "get_filament_answer", lambda fid: (_filament(int(fid)), True))
    return SimpleNamespace(rows=rows, cfg=cfg, spools=spools)


@pytest.fixture
def clock(monkeypatch):
    now = {"t": 1800000000.0}
    monkeypatch.setattr(label_jobs, "_now", lambda: now["t"])
    return now


@pytest.fixture
def board(isolated_page, client, queue, records, clock, monkeypatch):
    monkeypatch.setattr(config_loader, "_write_merged_config",
                        lambda changes: (records.cfg.update(changes), (True, None))[1])
    page = isolated_page
    page.set_default_timeout(15_000)
    page.expose_function("__fccServer", flask_server(client))
    page.route("**/api/labels/preview.png*", lambda route: _picture(client, route))
    page.set_content(server_page_html())
    # The page has no address of its own (about:blank), so its pictures get one.
    page.evaluate("() => { const b = document.createElement('base'); b.href = 'http://fcc.test/'; document.head.prepend(b); }")
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    # The print jobs' own routes, Export, Settings' printers and a place's contents reach FCC too.
    fetch = SERVER_FETCH.replace(r"label_jobs(\?|$)", r"label_jobs|print_batch_csv|label_printers|get_contents")
    assert fetch != SERVER_FETCH
    page.evaluate(fetch)
    for name in QUEUE_MODULES:
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("() => { window.showToast = (msg, type, ms) => window.__toasts.push({ msg, type, ms }); "
                  "window.fccLabelFollowMs = 40; }")
    page.evaluate(MODAL_STAND_IN)
    made = client.post("/api/label_printers", json={"name": "Computer room"})
    assert made.status_code == 200, made.get_json()
    return SimpleNamespace(page=page, client=client, printer=made.get_json()["printer"], clock=clock, records=records)


def _picture(client, route):
    url = urlsplit(route.request.url)
    r = client.get(f"{url.path}?{url.query}")
    route.fulfill(status=r.status_code, content_type=r.mimetype, body=r.data)


# --- what a person's page does ------------------------------------------------------------------

def put(key, copies=1, **more):
    """A label in FCC's print queue: put("spool:57", 3), put("location:SHELF-1", mode="set")."""
    kind, _, rid = key.partition(":")
    item = dict({"id": int(rid) if rid.isdigit() else rid, "type": kind,
                 "display": ("#" + rid) if kind != "location" else rid}, **more)
    if copies > 1:
        item["copies"] = copies
    print_queue_store.add([item])


def file_spool(board, sid, place, **extra):
    """Spool #sid filed at `place` (Spoolman's own `location`), with `extra` fields."""
    spool = next(s for s in board.records.spools if s["id"] == sid)
    spool.update(location=place, archived=False, extra=dict(spool.get("extra") or {}, **extra))


def queued():
    """{key: copies} of FCC's print queue."""
    return {print_queue_store.key_of(i): print_queue_store.copies_of(i) for i in state.GLOBAL_QUEUE}


def read(page):
    """The page reads FCC's queue, the places' views and the print jobs, as its polls do."""
    page.evaluate("() => { loadQueue(); }")
    page.wait_for_function("(want) => JSON.stringify(window.labelQueue.map((i) => (i.type || 'spool') + ':' + i.id)) === want",
                           arg=json.dumps(list(queued()), separators=(",", ":")))
    page.evaluate("() => window.readLabelSets()")
    page.evaluate("() => window.readLabelJobs()")


def rows(page):
    """[[key, its mark, ticked (None: no tick), ↻ Print again there]] of the rows, as drawn."""
    return page.evaluate("""() => Array.from(document.querySelectorAll('#queue-list-items [data-queue-key]')).map((r) => {
        const t = r.querySelector('[data-pq-tick]'); const m = r.querySelector('.fcc-queue-mark');
        return [r.dataset.queueKey, m ? m.textContent : '', t ? t.checked : null, !!r.querySelector('[data-pq-again]')]; })""")


def jobs_drawn(page):
    """[[state, its line, its buttons' words]] of the print jobs at the window's top."""
    return page.evaluate("""() => Array.from(document.querySelectorAll('#queue-label-jobs [data-lj-id]')).map((r) => [
        r.dataset.ljState, r.querySelector('.fcc-lj-main').innerText.trim(),
        Array.from(r.querySelectorAll('[data-lj-act]')).map((b) => b.textContent)])""")


def toasts(page):
    return [(t["msg"], t["type"]) for t in page.evaluate("window.__toasts")]


def posted(page, path="/api/label_jobs"):
    """The bodies the page posted to `path`."""
    return [r["body"] for r in page.evaluate("window.__req") if r["u"] == path and r["method"] == "POST"]


def drawings(page):
    """How many times the page asked FCC to draw labels."""
    return sum(1 for r in page.evaluate("window.__req") if r["u"].startswith("/api/labels/preview?"))


def preview_walk(page):
    """[[its ID, ×N ('' when FCC doesn't say), the hint under it, dimmed]] of each label of the
    picked row, first to last, through the preview's ›."""
    out = []
    while True:
        out.append(page.evaluate("""(s) => { const p = document.querySelector(s);
            const t = (x) => { const e = p.querySelector(x); return e ? e.textContent.trim() : ''; };
            return [t('.fcc-pq-cap-id'), t('.fcc-pq-cap-n'), Array.from(p.querySelectorAll('.fcc-pq-pv-hint')).pop().textContent,
                    !!p.querySelector('.fcc-pq-pic-zero')]; }""", PREVIEW))
        nxt = page.locator(PREVIEW + ' [data-pq-step="1"]')
        if not nxt.count() or nxt.get_attribute("aria-disabled") == "true":
            return out
        nxt.click()


# --- a place's window -------------------------------------------------------------------------

def place_open(page, lid="SHELF-1"):
    """🖨️ Print labels… in the location window, on the place `lid`; its labels drawn."""
    page.evaluate("(l) => { document.getElementById('manage-loc-id').value = l; }", lid)
    page.click("#manage-print-labels")
    page.wait_for_function("(s) => !!document.querySelector(s + ' [data-pl-main]')", arg=PLACE)


def place_press(page, sel):
    page.click(f"{PLACE} {sel}")


def place_step(page, key, step=1):
    place_press(page, f'[data-pl-step="{step}"][data-pl-key="{key}"]')


def place_n(page, key):
    """The count under a label's picture ("×1"), or None while it isn't drawn."""
    return page.evaluate("""([s, k]) => {
        const b = Array.from(document.querySelectorAll(s + ' [data-pl-step="1"]')).find((x) => x.getAttribute('data-pl-key') === k);
        return b ? b.closest('figure').querySelector('.fcc-pl-n').textContent : null; }""", [PLACE, key])


def place_foot(page):
    return page.inner_text(f"{PLACE} .fcc-pl-total")


def place_notice(page):
    """The words on its line, '' while it says nothing."""
    return page.evaluate("(s) => { const n = document.querySelector(s + ' [data-pl-notice]'); return !n || n.hidden ? '' : n.textContent; }", PLACE)


def place_closed(page):
    page.wait_for_function("(s) => !document.querySelector(s)", arg=PLACE)


# --- what a printer's helper does ----------------------------------------------------------------

def _auth(board):
    return {"Authorization": "Bearer " + board.printer["token"]}


def make(board, *keys):
    """A print job of these queued labels, made elsewhere."""
    board.clock["t"] += 1
    r = board.client.post("/api/label_jobs", json={"printer": board.printer["id"], "keys": list(keys)})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["jobs"]


def hello(board, says=""):
    """The helper says it is there (`says`: why its printer isn't ready)."""
    r = board.client.post("/api/label_jobs/hello", json={"printer_says": says}, headers=_auth(board))
    assert r.status_code == 200, r.get_json()


def take(board, commands=True, helper=2):
    """The helper takes the oldest waiting job. `commands`: it prints with the printer's own
    commands, else through Windows; `helper=None`: one from before labels printed one at a time."""
    board.clock["t"] += 1
    body = {"commands": commands}
    if helper is not None:
        body["helper"] = helper
    r = board.client.post("/api/label_jobs/next", json=body, headers=_auth(board))
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def word(board, job, pages, printing, of):
    """The helper's word while it prints: the pictures out, and the one printing."""
    board.clock["t"] += 1
    r = board.client.post(f"/api/label_jobs/{job['id']}/progress", headers=_auth(board), json={
        "attempt": job["attempt"], "printed": len(pages) + (printing is not None), "of": of, "held": "",
        "pages": pages, "printing": printing})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def report(board, job, printed, **more):
    """How the job ended, as its helper says it: printed True, False (`words` why) or None (it can't tell)."""
    board.clock["t"] += 1
    r = board.client.post(f"/api/label_jobs/{job['id']}/report", headers=_auth(board),
                          json=dict({"attempt": job["attempt"], "printed": printed}, **more))
    assert r.status_code == 200, r.get_json()
    return r.get_json()["job"]
