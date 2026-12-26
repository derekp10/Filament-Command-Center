"""The agent review of Group 70e (2026-12-25), FCC's half: who has a label printer (label_jobs.py), the
address its set-up is told (routes_label_jobs.py), and what ⚙️ Settings and the 🛒 Queue window say of its
helper (inv_label_print.js). Each case was red on dev `095612c3`.

The page's cases run over FCC's real routes (tests/label_board.py): every one of these sentences read well
over answers a test had made up. The PC's half is tests/test_review_70e_pc.py.

Hermetic: no Spoolman, no network, no helper; the browser's page is its own.
"""
from __future__ import annotations

import json

import pytest

import label_jobs
from conftest import contrast_offenders
from label_board import board, client, clock, make, put, queue, records, word  # noqa: F401
from print_queue_page_harness import LPS, STATE, open_queue

OFF = "no Brother label printer is on and plugged into this PC by USB"


def _add(client, name="Computer room"):  # noqa: F811
    return client.post("/api/label_printers", json={"name": name}).get_json()["printer"]


def _row(client, pid):  # noqa: F811
    return next(p for p in client.get("/api/label_printers").get_json()["printers"] if p["id"] == pid)


def _claim(client, pid, pc, **more):  # noqa: F811
    return client.post(f"/api/label_printers/{pid}/claim", json={"pc": pc, **more})


def _ask(client, token, path="hello", **body):  # noqa: F811
    return client.post(f"/api/label_jobs/{path}", json=body, headers={"Authorization": f"Bearer {token}"})


def _set_up(client, pid, pc="STUDY-PC", **more):  # noqa: F811
    """The set-up takes the printer for this PC and its helper asks for the first time: its token."""
    token = _claim(client, pid, pc, sure=True).get_json()["printer"]["token"]
    _ask(client, token, **{"pc": pc, "files": "aaa", "printer_says": "", **more})
    return token


# --- who has the printer ------------------------------------------------------------------------------

def test_fcc_keeps_why_no_helper_has_asked_with_the_printers_token(client, clock):  # noqa: F811
    """One word in FCC's list, kept across a restart: the page can then tell a printer nobody set up, one
    being set up, and one whose helper FCC now refuses from one whose PC is off."""
    pid = _add(client)["id"]
    row = lambda: _row(client, pid)     # noqa: E731
    assert row()["waits"] == "added"
    clock["t"] += 100
    token = _claim(client, pid, "STUDY-PC").get_json()["printer"]["token"]
    assert (row()["waits"], row()["token_at"]) == ("set_up", clock["t"])
    label_jobs.load()
    assert row()["waits"] == "set_up", "a restart of FCC finishes no set-up"
    _ask(client, token, pc="STUDY-PC", files="aaa", printer_says="")
    assert row()["waits"] == ""
    label_jobs.load()
    assert row()["waits"] == "", "nor starts one again"
    token = client.post(f"/api/label_printers/{pid}/new_token").get_json()["printer"]["token"]
    assert row()["waits"] == "new_token" and row()["pc"] == "STUDY-PC"
    _ask(client, token, "next", pc="STUDY-PC", files="aaa")
    assert row()["waits"] == ""
    _ask(client, token, "goodbye", pc="STUDY-PC")
    assert row()["waits"] == "removed" and row()["pc"] == ""


def test_a_look_says_whose_the_token_is_and_changes_nothing(client, clock):  # noqa: F811
    """The set-up asks FCC whose helper it found, and a check by hand asks whether FCC knows its token. Each
    counted as the helper itself: Settings said "Its helper is running" for a minute, with none there."""
    pid = _add(client)["id"]
    token = _claim(client, pid, "STUDY-PC").get_json()["printer"]["token"]
    before = _row(client, pid)
    clock["t"] += 5
    said = _ask(client, token, look=True, printer_says="it is off or unplugged", pc="DEN-PC", files="bbb")
    assert said.status_code == 200 and said.get_json()["printer"] == {"id": pid, "name": "Computer room"}
    assert said.get_json()["waiting"] == 0 and _row(client, pid) == before and before["seen_at"] is None
    said = _ask(client, token, look=True, printer_says="", printer_status="80204230" + "00" * 28).get_json()
    assert "printer_ok" in said and "printer_says" in said, "the check by hand reads FCC's words for its printer's status"
    assert _row(client, pid) == before
    assert _ask(client, "x" * 24, look=True).get_json()["error"] == "bad_token"
    _ask(client, token, printer_says="", pc="STUDY-PC", files="aaa")
    assert _row(client, pid)["seen_at"] == clock["t"], "the helper's own word still counts"


def test_a_list_from_before_says_nothing_of_it(client):  # noqa: F811
    """Prod's own list, the day this lands: its printer has printed for days."""
    p = _add(client)
    kept = json.load(open(label_jobs._PRINTERS_PATH, encoding="utf-8"))
    kept["printers"] = [{k: q[k] for k in ("id", "name", "token", "made_at", "token_at")} for q in kept["printers"]]
    json.dump(kept, open(label_jobs._PRINTERS_PATH, "w", encoding="utf-8"))
    label_jobs.load()
    assert _row(client, p["id"])["waits"] == ""


def test_only_the_asks_that_say_which_helper_it_is_change_that(client, clock):  # noqa: F811
    """A helper's words about a job say neither its PC nor its files: they made "FCC has a newer helper" go at
    each print's first word, and come back after it."""
    pid = _add(client)["id"]
    token = _set_up(client, pid, files="older")
    put("spool:57")
    label_jobs.make_jobs(pid, ["spool:57"])
    job = label_jobs.take_next(label_jobs.printer_for_token(token), {"commands": True, "helper": 2})
    r = _ask(client, token, f"{job['id']}/progress", attempt=1, printed=0, of=1)
    assert r.status_code == 200, r.get_json()
    assert (_row(client, pid)["files"], _row(client, pid)["pc"]) == ("older", "STUDY-PC")
    _ask(client, token, f"{job['id']}/report", attempt=1, printed=True)
    assert _row(client, pid)["files"] == "older"
    _ask(client, token, pc="STUDY-PC", printer_says="")
    assert _row(client, pid)["files"] == "", "an ask that says its PC and no files is a copy put there by hand"


def test_a_copy_put_there_by_hand_is_known_as_one_after_a_restart(client):  # noqa: F811
    pid = _add(client)["id"]
    token = client.post(f"/api/label_printers/{pid}/new_token").get_json()["printer"]["token"]
    _ask(client, token, pc="STUDY-PC", printer_says="")
    assert _row(client, pid)["by_hand"] is True
    label_jobs.load()
    assert _row(client, pid)["by_hand"] is True
    token = _claim(client, pid, "STUDY-PC").get_json()["printer"]["token"]
    assert _row(client, pid)["by_hand"] is False, "the set-up puts a helper of its own there"
    _ask(client, token, printer_says="")
    assert _row(client, pid)["by_hand"] is False, "a helper from before this group says neither"


def test_a_helper_that_names_no_pc_is_asked_about_before_its_printer_is_taken(client, clock):  # noqa: F811
    """A helper from before this group doesn't say where it runs. The line pasted on the wrong PC took its
    printer without a word."""
    p = _add(client)
    _ask(client, p["token"], "next", commands=True, helper=2)
    clock["t"] += 5
    r = _claim(client, p["id"], "ANOTHER-PC")
    assert (r.status_code, r.get_json()["error"]) == (409, "elsewhere")
    assert r.get_json()["msg"] == ("The Computer room printer has a helper already, an older one that doesn't say which PC it "
                                   "is on. If you set it up here, that helper no longer prints for it.")
    assert _row(client, p["id"])["token"] == p["token"], "nothing changed"
    # The set-up that found it running on its own PC says so, and asks nobody.
    assert _claim(client, p["id"], "ANOTHER-PC", sure=True).status_code == 200


def test_an_unnamed_helper_that_is_quiet_asks_nothing(client, clock):  # noqa: F811
    p = _add(client)
    _ask(client, p["token"], "next", commands=True, helper=2)
    clock["t"] += label_jobs.HEARD_LATELY_S + 1
    assert _claim(client, p["id"], "ANOTHER-PC").status_code == 200


def _printing(client, pid, token, **more):  # noqa: F811
    put("spool:57")
    label_jobs.make_jobs(pid, ["spool:57"])
    job = label_jobs.take_next(label_jobs.printer_for_token(token), {"commands": True, "helper": 2, **more})
    return job["id"]


def test_a_set_up_says_how_long_a_silent_helper_holds_its_printer(client, clock):  # noqa: F811
    """The label printer's PC lost power part-way, and another PC is set up: "is printing now … once it's done"
    for up to ten minutes, though nothing prints and nothing will be done."""
    pid = _add(client)["id"]
    token = _set_up(client, pid)
    _printing(client, pid, token)
    r = _claim(client, pid, "DEN-PC", sure=True)
    assert r.get_json()["msg"] == ("The Computer room printer is printing now (#57), so nothing was changed. Set this PC up once "
                                   "it's done.")
    clock["t"] += 4 * 60
    r = _claim(client, pid, "DEN-PC", sure=True)
    assert (r.status_code, r.get_json()["error"]) == (409, "printing")
    assert r.get_json()["msg"] == ("The helper of the Computer room printer took #57 to print and hasn't said a word for 4 minutes, so "
                                   "nothing was changed. If its PC is off, set this PC up in 6 minutes: FCC lets go of the print then.")
    clock["t"] += 6 * 60 + 1
    assert _claim(client, pid, "DEN-PC", sure=True).status_code == 200
    assert label_jobs.jobs()[0]["state"] == "unsure", "and asks whether it printed"


def test_a_print_windows_holds_says_what_ends_it(client, clock):  # noqa: F811
    pid = _add(client)["id"]
    token = _set_up(client, pid)
    jid = _printing(client, pid, token, commands=False)
    _ask(client, token, f"{jid}/progress", attempt=1, printed=0, of=1, held="the printer is off")
    r = _claim(client, pid, "DEN-PC", sure=True)
    assert r.get_json()["msg"] == ("Windows is holding a print for the Computer room printer (#57), so nothing was changed. Cancel it in "
                                   "FCC's print queue window, then set this PC up.")


def test_a_helper_taken_off_its_pc_leaves_no_print_going(client, clock):  # noqa: F811
    """Ended by force and removed, its print went on being "printing now" for ten minutes, in Settings' way."""
    pid = _add(client)["id"]
    token = _set_up(client, pid)
    _printing(client, pid, token)
    assert _ask(client, token, "goodbye", pc="STUDY-PC").status_code == 200
    job = label_jobs.jobs()[0]
    assert (job["state"], job["words"]) == ("unsure", "Its helper was taken off its PC while it had the job, so FCC can't hear whether "
                                                      "it printed.")
    assert _claim(client, pid, "DEN-PC").status_code == 200


# --- the address its set-up is told --------------------------------------------------------------------

@pytest.mark.parametrize("host,headers,want", [
    ("192.168.1.20:8000", {}, "http://192.168.1.20:8000"),
    ("127.0.0.1:8000", {}, "http://127.0.0.1:8000"),            # nginx with a bare proxy_pass
    ("fcc.home.example", {"X-Forwarded-Proto": "https"}, "https://fcc.home.example"),
    ("fcc.home.example", {"X-Forwarded-Proto": "https, http"}, "https://fcc.home.example"),     # two proxies, each adding theirs
    ("fcc.home.example:443", {"X-Forwarded-Proto": "https"}, "https://fcc.home.example"),       # one that names the port a browser leaves out
    ("nas:80", {}, "http://nas"),
    ("nas:443", {}, "http://nas:443"),
])
def test_the_page_hears_which_address_the_set_up_is_told(client, host, headers, want):  # noqa: F811
    _add(client)
    h = {"Host": host, **headers}
    assert client.get("/api/label_printers", headers=h).get_json()["address"] == want
    assert f"-Fcc '{want}' " in client.get("/label-helper/computer-room", headers=h).get_data(as_text=True)


# --- what Settings and the print queue window say --------------------------------------------------------

def settings(board):  # noqa: F811
    """⚙️ Settings' card on the board's page, read again every 60 ms. The page has no address of its own, so
    it is told FCC's as the board's client asks it."""
    page = board.page
    page.evaluate("""() => { window.fccLabelWatchMs = 60; window.fccPageAddress = window.fccPageAddress || 'http://localhost';
        document.querySelector('#configModal .modal-body').insertAdjacentHTML('beforeend', '<div id="config-label-printers"></div>');
        window.renderLabelPrinters(); }""")
    page.wait_for_selector(LPS + " .fcc-lps-add")
    return page


def said(page, words):
    """The card's state line once it holds `words`."""
    page.wait_for_function("(w) => { const s = document.querySelector('#config-label-printers [data-lps-state]'); "
                           "return s && s.textContent.includes(w); }", arg=words)
    return page.locator(LPS + " [data-lps-state]").inner_text()


def _notice(page):
    return page.evaluate("() => { const n = document.querySelector('#config-label-printers [data-lps-notice]'); "
                         "return n && !n.hidden ? n.textContent : ''; }")


def _steps(page):
    return page.locator(LPS + " .fcc-lps-step").count()


def _reads(page, n=3):
    """`n` more reads of the card's, whatever they answer."""
    had = page.evaluate("() => window.__req.filter((r) => r.u === '/api/label_printers').length")
    page.wait_for_function("(n) => window.__req.filter((r) => r.u === '/api/label_printers').length >= n", arg=had + n)
    page.wait_for_timeout(50)


def _queue_line(board):  # noqa: F811
    put("spool:57")
    open_queue(board.page)
    board.page.evaluate("() => window.readLabelJobs()")
    board.page.wait_for_function("(s) => document.querySelector(s) && document.querySelector(s).textContent.trim()", arg=STATE)
    return board.page.inner_text(STATE)


def test_a_helper_quiet_for_half_a_minute_isnt_said_to_have_asked_just_now(board):  # noqa: F811
    """"last asked FCC for work just now, so it may not be running", in Settings and beside the print queue, while a
    set-up on another PC heard that it "is running there now"."""
    pid = board.printer["id"]
    _set_up(board.client, pid, "DEN-PC")
    page = settings(board)
    for ago, says in ((29, "✓ Its helper is running on DEN-PC, and the label printer is on."),
                      (2, "⚠️ Its helper on DEN-PC hasn't asked FCC for work for half a minute, so it may not be running: open the Start menu "
                          "there and type FCC label helper. The labels wait for it."),
                      (30, "⚠️ Its helper on DEN-PC last asked FCC for work 1 min ago, so it may not be running: open the Start menu there and "
                           "type FCC label helper. The labels wait for it.")):
        board.clock["t"] += ago
        assert said(page, says) == says
        refused = _claim(board.client, pid, "STUDY-PC").get_json()
        assert refused["error"] == "elsewhere" and ("its helper is running there now" in refused["msg"]) == says.startswith("✓")


def test_a_pc_reads_as_being_set_up_until_its_helper_asks(board):  # noqa: F811
    """The set-up takes the printer first, then ends the older helper and builds and starts its own: "STUDY-PC is
    set up: … helper runs there now." was said right then, and for good when the set-up stopped after it."""
    page = settings(board)
    assert said(page, "Not set up yet") and _steps(page) == 3
    token = _claim(board.client, board.printer["id"], "STUDY-PC").get_json()["printer"]["token"]
    assert said(page, "STUDY-PC") == "⏳ STUDY-PC is being set up…"
    assert _notice(page) == "" and _steps(page) == 0
    board.clock["t"] += 130
    assert said(page, "hasn't finished") == ("⚠️ The set-up on STUDY-PC hasn't finished. If its window is closed, set that PC up again:")
    assert _notice(page) == "" and _steps(page) == 3
    assert contrast_offenders(page.locator(LPS)) == []
    _ask(board.client, token, pc="STUDY-PC", files="aaa", printer_says="")
    assert said(page, "running") == "✓ Its helper is running on STUDY-PC, and the label printer is on."
    assert _notice(page) == "STUDY-PC is set up: the Computer room printer's helper runs there now." and _steps(page) == 0


def test_the_print_queue_window_says_it_too(board):  # noqa: F811
    assert _queue_line(board) == "No PC is set up for it yet: ⚙️ Settings, 🏷️ Label Printers says how. The labels wait until one is."
    _claim(board.client, board.printer["id"], "STUDY-PC")
    board.page.evaluate("() => window.readLabelJobs()")
    board.page.wait_for_function("(s) => document.querySelector(s).textContent.includes('being set up')", arg=STATE)
    assert board.page.inner_text(STATE) == "STUDY-PC is being set up for it, so the labels wait for its helper to start."
    board.clock["t"] += 130
    board.page.evaluate("() => window.readLabelJobs()")
    board.page.wait_for_function("(s) => document.querySelector(s).textContent.includes('finished')", arg=STATE)
    assert board.page.inner_text(STATE) == ("The set-up on STUDY-PC hasn't finished. If its window is closed, set that PC up again, from "
                                            "⚙️ Settings, 🏷️ Label Printers. The labels wait for it.")


def test_a_new_token_says_whose_helper_still_has_the_old_one(board):  # noqa: F811
    """"… hasn't asked FCC for work since FCC started: open the Start menu there", of a helper that asks every few
    seconds and is refused."""
    old = _set_up(board.client, board.printer["id"])
    page = settings(board)
    said(page, "running on STUDY-PC")
    board.client.post(f"/api/label_printers/{board.printer['id']}/new_token")
    assert _ask(board.client, old, pc="STUDY-PC", files="aaa").status_code == 403
    assert said(page, "new token") == ("⚠️ It has a new token, and the helper on STUDY-PC still has the old one, so it prints nothing. "
                                       "Set that PC up again:")
    assert _steps(page) == 3
    assert _queue_line(board) == ("It has a new token, and the helper on STUDY-PC still has the old one, so FCC gives it no labels: set that "
                                  "PC up again, from ⚙️ Settings, 🏷️ Label Printers.")


def test_once_its_pc_is_off_it_no_longer_says_the_printer_isnt_ready(board):  # noqa: F811
    """The label printer off, then its PC: hours later every screen still asked to turn the printer on."""
    token = _set_up(board.client, board.printer["id"], printer_says=OFF)
    page = settings(board)
    assert said(page, "isn't ready") == f"⚠️ Its helper on STUDY-PC says the printer isn't ready: {OFF}. The labels wait until it is."
    board.clock["t"] += 9 * 3600
    quiet = ("Its helper on STUDY-PC last asked FCC for work 9 h ago, so it may not be running: open the Start menu there and type FCC "
             "label helper. The labels wait for it.")
    assert said(page, "9 h ago") == "⚠️ " + quiet
    assert _queue_line(board) == quiet
    _ask(board.client, token, pc="STUDY-PC", files="aaa", printer_says=OFF)
    assert "isn't ready" in said(page, "isn't ready")


def test_an_older_helper_is_no_new_printer_after_fcc_restarts(board):  # noqa: F811
    """The day FCC is updated with the label printer's PC asleep: "Not set up yet" for a printer that has printed
    for days, then "That PC is set up", though nobody set anything up."""
    token = board.printer["token"]
    _ask(board.client, token, printer_says="")
    page = settings(board)
    said(page, "running")
    label_jobs._SEEN.clear(), label_jobs._HELPER_SAYS.clear(), label_jobs._HELPER_FILES.clear()
    label_jobs.load()
    assert said(page, "since FCC started") == (
        "⚠️ Its helper hasn't asked FCC for work since FCC started: start it on the PC this printer is plugged into, or set that PC up in "
        "⚙️ Settings, 🏷️ Label Printers. The labels wait for it.")
    assert _steps(page) == 0
    _ask(board.client, token, printer_says="")
    said(page, "running")
    assert _notice(page) == ""


def test_while_fcc_doesnt_answer_the_card_says_it_may_be_out_of_date(board):  # noqa: F811
    """It stayed green however long FCC was gone, and a part opened then dated the old reading as new."""
    _set_up(board.client, board.printer["id"])
    page = settings(board)
    said(page, "running")
    stale = page.locator(LPS + " [data-lps-stale]")
    line = page.locator(LPS + " [data-lps-state]")
    green = line.evaluate("(l) => getComputedStyle(l).color")
    assert not stale.is_visible()
    page.evaluate("""() => { window.__up = window.fetch; window.fetch = (u, o) => { window.__req.push({ u: String(u), method: 'GET', body: null });
        return Promise.reject(new TypeError('down')); }; }""")
    stale.wait_for(state="visible")
    assert stale.inner_text() == "FCC didn't answer just now, so this may be out of date."
    assert line.evaluate("(l) => getComputedStyle(l).color") != green
    assert contrast_offenders(page.locator(LPS)) == []
    page.click(LPS + " [data-lps-act='hand']")
    assert stale.is_visible() and line.evaluate("(l) => getComputedStyle(l).color") != green
    page.evaluate("() => { window.fetch = window.__up; }")
    stale.wait_for(state="hidden")
    assert line.evaluate("(l) => getComputedStyle(l).color") == green
    assert page.locator(LPS + " [data-lps-hand]").count() == 1


def test_a_reading_drawn_again_is_as_old_as_it_was(board):  # noqa: F811
    _set_up(board.client, board.printer["id"])
    page = settings(board)
    said(page, "running")
    # No read answers from here on, and the one on its way has landed (the page reads one at a time): one that landed
    # an hour later would be a fresh reading.
    page.evaluate("""() => { window.__held = 0;
        window.fetch = (u) => { if (String(u) === '/api/label_printers') window.__held += 1; return new Promise(() => {}); }; }""")
    page.wait_for_function("() => window.__held > 0")
    page.evaluate("() => { const real = performance.now.bind(performance); performance.now = () => real() + 3600 * 1000; }")
    page.click(LPS + " [data-lps-act='hand']")
    assert said(page, "ago").startswith("⚠️ Its helper on STUDY-PC last asked FCC for work 60 min ago")


def test_a_print_never_takes_the_newer_helper_line_away(board):  # noqa: F811
    token = _set_up(board.client, board.printer["id"], files="older")
    board.printer["token"] = token
    page = settings(board)
    newer = page.locator(LPS + " .fcc-lps-printer").get_by_text("FCC has a newer helper")
    newer.wait_for()
    page.evaluate("() => { document.querySelector('#config-label-printers [data-lps-id]').__same = true; }")
    put("spool:57", 2)
    make(board, "spool:57")
    r = _ask(board.client, token, "next", pc="STUDY-PC", files="older", commands=True, helper=2).get_json()
    word(board, r["job"], [], 0, 2)
    _reads(page)
    assert newer.is_visible()
    assert page.evaluate("() => document.querySelector('#config-label-printers [data-lps-id]').__same === true"), "and nothing was drawn again"


def test_a_helper_put_there_by_hand_is_said_as_one(board):  # noqa: F811
    """It isn't in the Start menu, and its menu has no Remove it from this PC."""
    _ask(board.client, board.printer["token"], pc="STUDY-PC", printer_says="")
    page = settings(board)
    said(page, "running on STUDY-PC")
    board.clock["t"] += 2 * 3600
    assert said(page, "2 h ago") == (
        "⚠️ Its helper on STUDY-PC last asked FCC for work 2 h ago, so it may not be running: start it there, with FCC label helper.cmd in "
        "its folder. The labels wait for it.")
    page.evaluate("() => { window.settingsDangerConfirm = (o) => { window.__asked = o; return Promise.resolve(false); }; }")
    page.click(LPS + " [data-lps-act='remove']")
    assert page.evaluate("() => window.__asked.lines").pop() == (
        "Then turn its helper on STUDY-PC off too: right-click its label icon by the clock, take off Start when I log in, quit it, and "
        "delete its folder.")


def test_the_button_that_sets_a_pc_up_again_says_so(board):  # noqa: F811
    """Everything says "set this PC up again", and the button read "Set up another PC…"."""
    _ask(board.client, board.printer["token"], printer_says="")
    page = settings(board)
    said(page, "running")
    row = page.locator(LPS + " .fcc-lps-printer")
    assert "It is an older helper, which runs in a window of its own. Press Set up its PC… for the one with an icon by the clock." in \
        row.inner_text()
    assert row.locator("[data-lps-act='move']").inner_text() == "Set up its PC…"
    page.click(LPS + " [data-lps-act='move']")
    assert _steps(page) == 3 and "On the Windows PC it is plugged into now:" in row.inner_text()


def test_a_proxy_that_hides_fccs_address_is_said_in_place_of_the_steps(board):  # noqa: F811
    """The line in Settings was right, and the text it fetched sent the PC to 127.0.0.1."""
    page = board.page
    page.evaluate("""() => { const f = window.fetch; window.fetch = async (u, o) => { const r = await f(u, o);
        if (String(u) !== '/api/label_printers') return r; const d = await r.json(); d.address = 'http://127.0.0.1:8000';
        return { ok: true, status: 200, headers: r.headers, json: async () => d }; }; window.fccPageAddress = 'https://fcc.home.example'; }""")
    settings(board)
    row = page.locator(LPS + " .fcc-lps-printer")
    assert _steps(page) == 0
    assert ("This page is https://fcc.home.example, but the proxy in front of FCC tells it http://127.0.0.1:8000, so the set-up would look for "
            "FCC there. Have the proxy pass on the Host and X-Forwarded-Proto headers as they came, or use Manual set-up… below.") in \
        " ".join(row.inner_text().split())
    assert contrast_offenders(page.locator(LPS)) == []
