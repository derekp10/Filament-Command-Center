"""FCC's messages in plain words (.claude/rules/log-toasts-and-reads.md): what a page says when FCC
never answered, or answered with an error page. "Return — network error" said it had failed; it may
have landed, so the words say that the page can't tell, and where to look. Offline.
"""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

from test_loose_spools_58_4_js import BODY, OVERLAY, _answer, _wait_state, loose  # noqa: F401
from test_place_ids_escaped_71_js import (ASK, BOX, BOX2, FEED2, GRID, HEAD, HEAD2, HEAD_ROW, PRINTER, SLOT, SPOOL,
                                          _open_grid, qs)  # noqa: F401
from whole_page_harness import whole_page

LOST = "FCC didn't answer"
PAGE = "FCC's answer couldn't be read"
NO_ANSWER = pytest.mark.parametrize("how, said", [("lost", LOST), ("page", PAGE)], ids=["no-answer", "an-error-page"])

# A path's writes (or all it is asked for, with `every`) get no answer, or a proxy's error page.
BREAK = """([path, how, every]) => {
    const real = window.fetch;
    window.fetch = (url, opts) => {
        const hit = String(url).startsWith(path) && (every || (opts && opts.method && opts.method !== 'GET'));
        if (!hit) return real(url, opts);
        const n = real(url, opts);          // counted as sent
        n.catch && n.catch(() => {});
        if (how === 'lost') return Promise.reject(new TypeError('Failed to fetch'));
        const html = '<html><body>502 Bad Gateway</body></html>';
        return Promise.resolve({ ok: false, status: 502, text: () => Promise.resolve(html),
                                 json: () => Promise.resolve(html).then(JSON.parse) });
    };
    if (window.fetchT) window.fetchT = (u, o) => window.fetch(u, o);
}"""


def _breaks(page, path, how, every=False):
    page.evaluate(BREAK, [path, how, every])


def _says(page, words):
    """One toast and one log line, these words, and nothing that calls it failed."""
    page.wait_for_function("() => window.__logs.length > 0")
    got = page.evaluate("""() => ({ toasts: Array.from(document.querySelectorAll('#toast-container .toast-msg')).map((t) => t._fccSaid),
                                    logs: window.__logs.map((m) => window.__asLog(m)) })""")
    assert [t[:3] for t in got["toasts"]] == [[f"⚠️ {words}", "error", 7000]], got
    assert [line["text"] for line in got["logs"]] == [f"⚠️ {words}"] and got["logs"][0]["made"] == [], got


def _reads(page, path):
    return page.evaluate("(p) => window.__sent.filter((s) => s.url.startsWith(p) && s.method === 'GET').length", path)


# ---- the Quick-Swap grid ----------------------------------------------------------------------------------

@NO_ANSWER
def test_a_load_with_no_answer_says_the_page_cant_tell_and_reads_the_grid_again(qs, how, said):  # noqa: F811
    _open_grid(qs, loc=PRINTER, slots=FEED2, contents={BOX: []})
    qs.evaluate("""([head, box, slot, label]) => { const b = document.createElement('button');
        Object.assign(b.dataset, { toolhead: head, box, slot, spoolId: '57', spoolLabel: label });
        window.quickSwapTap(b); }""", [HEAD, BOX, SLOT, SPOOL])
    qs.wait_for_selector(ASK)
    _breaks(qs, "/api/quickswap", how)
    before = _reads(qs, "/api/get_contents")
    qs.locator("#fcc-quickswap-yes").click()
    _says(qs, f"{said}, so the page can't tell whether {BOX} slot {SLOT} was loaded into {HEAD}. "
              "The grid shows what FCC has: look before you press it again.")
    qs.wait_for_function("(n) => window.__sent.filter((s) => s.url.startsWith('/api/get_contents')).length > n", arg=before)


@NO_ANSWER
def test_a_deposit_with_no_answer_says_so_and_reads_the_grid_again(qs, how, said):  # noqa: F811
    _open_grid(qs, loc=PRINTER, slots=FEED2, contents={BOX: []}, buffered=True)
    _breaks(qs, "/api/identify_scan", how)
    before = _reads(qs, "/api/get_contents")
    qs.locator(f"{GRID} .fcc-qs-slot").click()
    qs.wait_for_selector(ASK)
    qs.locator("#fcc-quickswap-yes").click()
    _says(qs, f"{said}, so the page can't tell whether the spool went into {BOX} slot {SLOT}. "
              "The grid shows what FCC has: look before you press it again.")
    qs.wait_for_function("(n) => window.__sent.filter((s) => s.url.startsWith('/api/get_contents')).length > n", arg=before)


@NO_ANSWER
def test_a_return_whose_plan_never_came_returned_nothing(qs, how, said):  # noqa: F811
    """Only its plan is asked for first: with none, nothing was sent that could have landed."""
    _open_grid(qs, loc=dict(HEAD_ROW, LocationID=HEAD2), slots=FEED2, contents={BOX: []})
    _breaks(qs, "/api/quickswap/return", how)
    qs.evaluate("() => { window.returnToolheadToSlot(); }")
    _says(qs, f"{said}, so nothing was returned. Try again in a moment.")


@NO_ANSWER
@pytest.mark.parametrize("bound", [True, False], ids=["unlink", "link"])
def test_a_slot_linked_or_unlinked_with_no_answer(qs, how, said, bound):  # noqa: F811
    _open_grid(qs, loc=PRINTER, slots=FEED2, contents={BOX: []})
    qs.evaluate("""([a, slot, head]) => { window.__answers['/api/dryer_boxes/slots'] =
        { slots: [{ box: a, box_name: 'Another', slot, target: head }] };
        window.openBindSlotPicker(); }""", [BOX2, "1", HEAD2 if bound else None])
    qs.wait_for_selector("#fcc-bind-picker-list .fcc-bind-picker-item")
    qs.locator("#fcc-bind-picker-toolhead-select").select_option(index=0)
    _breaks(qs, "/api/dryer_box/", how)
    if bound:
        qs.locator(".fcc-bind-picker-item button").first.click()
        words = f"{BOX2} slot 1 was unlinked"
    else:
        qs.locator(".fcc-bind-picker-item").first.click()
        words = f"{BOX2} slot 1 feeds {HEAD} now"
    _says(qs, f"{said}, so the page can't tell whether {words}. Open the list again to see.")


# ---- the whole page -----------------------------------------------------------------------------------------

LOCS = [{"LocationID": "SHELF-1", "Name": "Shelf", "Type": "Shelf", "Max Spools": "4"},
        {"LocationID": "HEAD-1", "Name": "Left head", "Type": "Tool Head", "Max Spools": "1"}]


@pytest.fixture
def dash(isolated_page):
    p = whole_page(isolated_page, {"/api/locations": LOCS, "/api/get_contents": []})
    p.set_default_timeout(8000)
    p.evaluate("""(locs) => { state.allLocations = locs; state.locationsLoaded = true;
        window.__logs = []; window.logClientEvent = (m) => window.__logs.push(m); }""", LOCS)
    return p


def _logged(page):
    """The Activity Log lines sent, as the page draws them (they are HTML)."""
    return page.evaluate("""() => window.__logs.map((m) => { const d = document.createElement('div');
        d.innerHTML = m; return d.textContent; })""")


@NO_ANSWER
def test_an_assign_with_no_answer_says_the_page_cant_tell(dash, how, said):
    page = dash
    """RED before: "❌ Assign to SHELF-1 failed: Failed to fetch — check the Activity Log"."""
    page.evaluate("""() => { state.heldSpools = [{ id: 57, display: '#57 Acme PLA (Gold)', color: 'c8a000' }]; }""")
    _breaks(page, "/api/smart_move", how)
    page.evaluate("() => { performContextAssign('SHELF-1', null); }")
    want = (f"⚠️ {said}, so the page can't tell whether the move to SHELF-1 went through. "
            "Check the Activity Log before you try again.")
    expect(page.locator("#toast-container .toast-msg", has_text=want)).to_have_count(1)
    assert _logged(page) == [want]
    assert page.evaluate("() => state.heldSpools.map((s) => s.id)") == [57]      # it stays in the buffer


@NO_ANSWER
def test_a_spool_filed_from_a_place_with_no_answer_says_the_page_cant_tell(dash, how, said):
    page = dash
    """RED before: "❌ #57 → SHELF-1 failed: Failed to fetch — check the Activity Log"."""
    _breaks(page, "/api/manage_contents", how)
    page.evaluate("() => { doAssign('SHELF-1', 57, null); }")
    want = (f"⚠️ {said}, so the page can't tell whether #57 was moved to SHELF-1. "
            "Check the Activity Log before you try again.")
    expect(page.locator("#toast-container .toast-msg", has_text=want)).to_have_count(1)
    assert _logged(page) == [want]


@NO_ANSWER
def test_a_new_list_entry_with_no_answer_isnt_called_failed(dash, how, said):
    """RED before: "Add failed: Failed to fetch"."""
    page = dash
    page.evaluate("() => { wizardState.extraFields = { filament: [{ key: 'slicer_profile', name: 'Slicer Profile',"
                  " field_type: 'choice', choices: ['Acme PLA'] }], spool: [] }; }")
    page.evaluate("() => { window.wizardPromptNewChoice('fil', 'slicer_profile'); }")
    box = page.locator("#fcc-wiz-newchoice-input")
    box.fill("Acme Silk")
    _breaks(page, "/api/external/fields/add_choice", how)
    page.locator("#fcc-wiz-newchoice-confirm").click()
    page.wait_for_timeout(750)
    page.locator("#fcc-wiz-addnew-confirm").click()
    want = (f"{said}, so the page can't tell whether \"Acme Silk\" was added to the list. "
            "Press it again: FCC adds it only once.")
    expect(page.locator("#toast-container .toast-msg", has_text=want)).to_have_count(1)


@NO_ANSWER
def test_a_slot_picker_with_no_answer_says_so(dash, how, said):
    """RED before: "The slot picker couldn't load (Failed to fetch)"."""
    page = dash
    _breaks(page, "/api/placement_options", how, every=True)
    page.evaluate("() => { window.openSlotPicker({ location: 'BOX-1', spool: 57, onPick: () => {} }); }")
    expect(page.locator("body")).to_contain_text(f"⚠️ {said}, so the slot picker couldn't load. Retry, or cancel.")
    assert _logged(page) == [f"⚠️ Slot picker for BOX-1 didn't load: {said}"]


# ---- Loose spools: a place FCC knows that has no Type --------------------------------------------------------

def _place(pid, type_, listed, spools=1):
    return {"id": pid, "name": "", "type": type_, "badge_color": "#444", "badge_ink": "#fff", "listed": listed,
            "spools": [{"id": 50 + i, "display": f"#{50 + i} Acme PLA (Gold)", "color": "c8a000", "remaining": 500,
                        "color_direction": "longitudinal"} for i in range(spools)]}


def test_a_listed_place_with_no_type_isnt_called_not_in_locations(loose):  # noqa: F811
    """RED before: both read "not in Locations"."""
    p, open_list = loose
    open_list(_answer({"read_ok": True, "read_error": None, "count": 2, "places": [_place("SHELF-1", "", True), _place("OLD SHELF", "", False)]}))
    _wait_state(p, "ready")
    assert p.locator(OVERLAY + " .fcc-loose-tag").all_inner_texts() == ["no Type", "not in Locations"]


def test_its_own_list_of_places_unread_isnt_spoolman_not_answering(loose):  # noqa: F811
    """RED before: "Spoolman didn't answer" for FCC's own file."""
    p, open_list = loose
    open_list(_answer({"read_ok": False, "count": 0, "places": [], "unread": "places", "read_error": "FCC couldn't read its list of places (boom)"}))
    _wait_state(p, "error")
    text = p.locator(BODY).inner_text()
    assert text.startswith("⚠️ FCC couldn't read its list of places\nWithout it FCC can't tell which spools are loose"), text


# ---- the words themselves -----------------------------------------------------------------------------------

# Words of FCC's inside that a message held: none may come back into a line a person reads.
INSIDE = ["scan CMD:", "or CMD:C", "DB Update Failed", "Invalid attribute", "6-digit hex", "Value clamped", "(clamped to", "empty_tare",
          "used_weight.'", "Diff helper", "schema migration is", "— network error", "(network)",
          "via override'", "Command not allowed", "live toolhead'", "in a toolhead slot'", "own descendant (", "Force Unassigned"]


def test_no_message_talks_like_a_developer_again():
    from pathlib import Path
    hub = Path(__file__).resolve().parents[1]
    found = []
    for f in [*hub.glob("*.py"), *(hub / "static" / "js" / "modules").glob("*.js")]:
        for n, line in enumerate(f.read_text(encoding="utf-8").split("\n"), 1):
            if re.match(r"\s*(#|//|\*|/\*)", line):
                continue
            found += [f"{f.name}:{n}: {w}" for w in INSIDE if w in line.split("  // ")[0].split("  # ")[0]]
    assert found == [], "\n".join(found)
