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
    # Printer Status and a card on a place's window ask the same, with no grid on the screen.
    _says(qs, f"{said}, so the page can't tell whether {BOX} slot {SLOT} was loaded into {HEAD}. "
              f"Look at what {HEAD} holds before you press it again.")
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
def test_a_return_with_no_answer_says_where_to_look(qs, how, said):  # noqa: F811
    _open_grid(qs, loc=dict(HEAD_ROW, LocationID=HEAD2), slots=FEED2, contents={BOX: []})
    qs.evaluate("""([head, box, slot]) => { window.__answers['/api/quickswap/return'] = { action: 'return_plan', spool: 57,
        toolhead: head, active_toolhead: head, box, slot, needs_choice: false };
        window.returnToolheadToSlot(); }""", [HEAD2, BOX, SLOT])
    qs.wait_for_selector(ASK)
    _breaks(qs, "/api/quickswap/return", how)
    qs.locator("#fcc-quickswap-yes").click()
    _says(qs, f"{said}, so the page can't tell whether the spool on {HEAD2} was returned. "
              f"Look at what {HEAD2} holds before you press it again.")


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


# A path's writes answered with this body, or all it is asked for.
SAYS = """([path, status, body]) => { const real = window.fetch;
    window.fetch = (url, opts) => (String(url).startsWith(path)
        ? Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body), text: () => Promise.resolve(JSON.stringify(body)) })
        : real(url, opts));
    if (window.fetchT) window.fetchT = (u, o) => window.fetch(u, o); }"""


def _said(page):
    """The words of every toast on the page."""
    return page.evaluate("() => Array.from(document.querySelectorAll('#toast-container .toast-msg')).map((t) => t._fccSaid[0])")


def test_a_refused_list_entry_is_named_once(dash):
    """RED: "Acme Silk" wasn't added to the list: “Acme Silk” wasn't added to Slicer Profile: …"""
    page = dash
    page.evaluate("() => { wizardState.extraFields = { filament: [{ key: 'slicer_profile', name: 'Slicer Profile',"
                  " field_type: 'choice', choices: ['Acme PLA'] }], spool: [] }; }")
    page.evaluate("() => { window.wizardPromptNewChoice('fil', 'slicer_profile'); }")
    page.locator("#fcc-wiz-newchoice-input").fill("Acme Silk")
    words = "“Acme Silk” wasn't added to Slicer Profile: Spoolman refused it: database is locked"
    page.evaluate(SAYS, ["/api/external/fields/add_choice", 200, {"success": False, "msg": words}])
    page.locator("#fcc-wiz-newchoice-confirm").click()
    page.wait_for_timeout(750)
    page.locator("#fcc-wiz-addnew-confirm").click()
    page.wait_for_selector("#toast-container .toast-msg")
    assert _said(page) == [words]



@pytest.mark.parametrize("how, want", [
    ("lost", f"{LOST}, so the page can't tell whether the tag \"Silky\" is on Spoolman's list now. "
             "Nothing else was saved. Take its chip away, or Save again."),
    ("refused", "“Silky” wasn't added to Filament Attributes: FCC couldn't reach Spoolman. "
                "Nothing was saved: take its chip away, or Save again."),
    # Spoolman's list of fields unread: its words name no tag.
    ("unnamed", "The tag \"Silky\" wasn't added: Spoolman's field list answered HTTP 503, so no choice was added. "
                "Nothing was saved: take its chip away, or Save again.")])
def test_a_new_tag_that_didnt_go_in_stops_the_save_and_is_named_once(dash, how, want):
    """RED: Couldn't add the tag "Silky" to Spoolman's list (“Silky” wasn't added to Filament Attributes: …), so …"""
    page = dash
    if how == "lost":
        _breaks(page, "/api/external/fields/add_choice", how)
    else:
        page.evaluate(SAYS, ["/api/external/fields/add_choice", 200, {"success": False, "msg": want.split(" Nothing")[0].removeprefix('The tag "Silky" wasn\'t added: ')}])
    ok = page.evaluate("""async () => {
        wizardState.extraFields = { filament: [{ key: 'filament_attributes', name: 'Filament Attributes', choices: ['Matte'] }], spool: [] };
        const box = document.getElementById('chip-container-fil-filament_attributes') || Object.assign(document.createElement('div'),
            { id: 'chip-container-fil-filament_attributes' });
        document.body.append(box);
        box.innerHTML = '<span class="dynamic-chip" data-selected="true" data-new="1" data-value="Silky">Silky</span>';
        return window.wizardCommitSuggestedChoices({ extra: { filament_attributes: ['Matte', 'Silky'] } }); }""")
    assert ok is False and page.evaluate("() => document.getElementById('wiz-status-msg').innerText") == want
    assert _said(page) == [f"❌ {want}"]


@pytest.mark.parametrize("closed", [False, True], ids=["still-open", "closed-meanwhile"])
def test_temperatures_with_no_answer_name_no_button_thats_gone(dash, closed):
    """RED: "Press it again: it sends them again.", with the window and its button closed."""
    page = dash
    page.evaluate("""() => { window.promptPrusamentMatched({ spool_id: 57, filament_id: 12, filament_name: 'Galaxy Black', filled: [],
        conflicts: [{ field: 'settings_bed_temp', label: 'Bed temp', native: true, current: 60, scanned: 80 }], spool_weight: null }); }""")
    page.wait_for_selector("#pm-update-temps")
    page.evaluate("""() => { const real = window.fetch; window.__let = null;
        window.fetch = (u, o) => (u === '/api/update_filament'
            ? new Promise((_, no) => { window.__let = () => no(new TypeError('Failed to fetch')); }) : real(u, o)); }""")
    page.wait_for_timeout(750)      # a double click's second press is let go
    page.click("#pm-update-temps")
    page.wait_for_function("() => window.__let")
    if closed:
        page.keyboard.press("Escape")
        page.wait_for_selector("#fcc-prusament-matched-overlay", state="detached")
    page.evaluate("() => window.__let()")
    page.wait_for_selector("#toast-container .toast-msg")
    assert _said(page) == [f"{LOST}, so the page can't tell whether the temperatures were changed. "
                           + ("Open the filament to see." if closed else "Press it again: it sends them again.")]


ACME = {"id": 7, "name": "Gold", "material": "PLA", "spool_weight": None,
        "vendor": {"id": 3, "name": "Acme", "empty_spool_weight": None}}


def test_a_brands_default_whose_answer_was_lost_isnt_called_refused(dash):
    """RED: "Saved on the filament, but not as Acme's default: FCC couldn't tell whether manufacturer
    #3's changes saved: … Save again to send them again.", with nothing left on the screen to save."""
    page = dash
    page.evaluate(SAYS, ["/api/filament_details", 200, ACME])
    page.evaluate(SAYS, ["/api/update_filament", 200, {"success": True}])
    page.evaluate(SAYS, ["/api/vendors/3", 502, {"success": False, "may_have_saved": True, "msg":
                  "FCC couldn't tell whether manufacturer #3's changes saved: Spoolman didn't answer in time. "
                  "Save again to send them again."}])
    page.evaluate("() => { window.showArchiveEmptyWeightPrompt(57, 7); }")
    page.locator("#fcc-archive-empty-wt").fill("200")
    page.locator("#fcc-archive-propagate").check()
    page.wait_for_timeout(750)      # a double click's second press is let go
    page.locator("#fcc-archive-save").click()
    page.wait_for_selector("#toast-container .toast-msg")
    assert _said(page) == ["Saved on the filament. FCC can't tell whether it is Acme's default now too: "
                           "open the manufacturer (✏️) to see."]


@pytest.mark.parametrize("done", [None, "✅ #57 → BOX-1"], ids=["the-window", "the-refill-question"])
def test_a_move_into_a_box_that_loads_its_toolhead_names_the_toolhead(dash, done):
    """RED: "✅ #57 → BOX-1", while FCC had loaded HEAD-1 from it."""
    page = dash
    page.evaluate(SAYS, ["/api/manage_contents", 200, {"status": "success", "auto_deployed_to": "HEAD-1"}])
    page.evaluate("""(done) => { const locs = [{ LocationID: 'BOX-1', Name: 'Box', Type: 'Dryer Box', 'Max Spools': '1' }];
        window.fccForceMove(57, 'BOX-1', locs, Object.assign({ fromCard: true }, done ? { doneToast: done } : {})); }""", done)
    page.wait_for_selector("#toast-container .toast-msg")
    assert _said(page) == ["✅ #57 → BOX-1 → HEAD-1"]


@pytest.mark.parametrize("opens, path, what", [("openSpoolDetails(57)", "/api/spool_details", "spool #57"),
                                               ("openFilamentDetails(7)", "/api/filament_details", "filament #7")], ids=["spool", "filament"])
@pytest.mark.parametrize("nothing", [False, True], ids=["no-answer", "an-empty-answer"])
def test_a_window_that_cant_read_its_spool_says_so_in_words(dash, opens, path, what, nothing):
    """RED: "Err: Failed to fetch", "Connection/Data Error", "Details Data Missing!"."""
    if nothing:
        dash.evaluate(SAYS, [path, 200, {}])
    else:
        _breaks(dash, path, "lost", every=True)
    dash.evaluate(f"() => {{ {opens}; }}")
    dash.wait_for_selector("#toast-container .toast-msg")
    assert _said(dash) == [f"Couldn't read {what}. Try again in a moment."]


@pytest.mark.parametrize("how, said", [("lost", f"{LOST}. Search again in a moment."), ("page", f"{PAGE}. Search again in a moment."),
                                       ("refused", "Amazon asked for a check that FCC can't pass. Try again later.")])
def test_a_filament_search_on_the_web_that_failed_says_why(dash, how, said):
    """RED: "Error: Failed to fetch", and "Error: " before FCC's own words."""
    page = dash
    if how == "refused":
        page.evaluate(SAYS, ["/api/external/search", 200, {"success": False, "msg": said}])
    else:
        _breaks(page, "/api/external/search", how, every=True)
    page.evaluate("""() => { document.getElementById('editfil-external-query').value = 'Acme PLA';
        window.editfilExternalSearch(); }""")
    page.wait_for_function("(w) => document.getElementById('editfil-external-status').innerText === w", arg=said)


@pytest.mark.parametrize("nothing", [False, True], ids=["no-answer", "an-empty-answer"])
@pytest.mark.parametrize("opens, path, what", [
    ("openCloneWizard(58)", "/api/spool_details", "Couldn't copy spool #58"),
    ("openNewSpoolFromFilamentWizard(7)", "/api/filament_details", "Couldn't read filament #7")], ids=["a-copy", "of-a-filament"])
def test_a_new_spool_whose_original_wasnt_read_says_which(dash, opens, path, what, nothing):
    """RED: "Failed to connect for clone.", "Failed to connect.", "Failed to fetch filament data."."""
    if nothing:
        dash.evaluate(SAYS, [path, 200, {}])
    else:
        _breaks(dash, path, "lost", every=True)
    dash.evaluate(f"() => {{ window.{opens}; }}")
    dash.wait_for_function("(w) => document.getElementById('wiz-status-msg').innerText === w", arg=f"{what}: close this window and try again.")


def test_a_multicolor_spool_is_drawn_in_its_colors_when_its_label_is_queued(dash):
    """The old label's picker: RED, one color for a multi-color filament (a gray one, where it has no other)."""
    page = dash
    page.evaluate("() => { window.addToQueue = () => true; }")
    page.evaluate("""() => { window.showLegacySpoolPicker({ legacy_id: '58', candidates: [
        { id: 57, display: '#57 Acme PLA (Rainbow)', color_hex: '', color: 'ff0000,00ff00,0000ff', color_direction: 'coaxial', remaining_weight: 500 },
        { id: 99, display: '#99 Acme PLA (Gold)', color_hex: 'c8a000', color: 'c8a000', color_direction: 'longitudinal', remaining_weight: 400 }] },
        { onSelect: () => {}, onAbort: () => {} }); }""")
    page.select_option("#fcc-legacy-picker-sel", "57")
    page.wait_for_timeout(750)      # a double click's second press is let go
    page.click("#fcc-legacy-picker-print")
    toast = page.locator("#toast-container .toast-msg")
    expect(toast).to_have_text("The label of #57 Acme PLA (Rainbow) is in the print queue")
    drawn = toast.locator("span[style*='border-radius']").first.get_attribute("style").lower().replace(" ", "")
    assert all(c in drawn for c in ("ff0000", "00ff00", "0000ff")) or all(
        c in drawn for c in ("rgb(255,0,0)", "rgb(0,255,0)", "rgb(0,0,255)")), drawn


def test_the_old_labels_picker_is_told_every_color(monkeypatch):
    import logic
    import spoolman_api
    spool = {"id": 57, "remaining_weight": 500.0, "location": "", "archived": False, "extra": {},
             "filament": {"id": 7, "name": "Rainbow", "material": "PLA", "color_hex": None, "multi_color_hexes": "ff0000,00ff00,0000ff",
                          "multi_color_direction": "coaxial", "vendor": {"id": 3, "name": "Acme"}, "extra": {}}}
    monkeypatch.setattr(spoolman_api, "find_spools_by_legacy_id", lambda legacy: [spool, dict(spool, id=99)])
    got = logic._resolve_legacy_spool_lookup("58")["candidates"][0]
    assert (got["color"].lower().replace("#", ""), got["color_direction"]) == ("ff0000,00ff00,0000ff", "coaxial"), got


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
          "via override'", "Command not allowed", "Frontend Error", "Failed to fetch clone", "Failed to fetch filament",
          "Failed to fetch spool", "Failed to connect", "Catch Exception", '"Err: ', "Data Missing!", "Connection/Data", "choice is required", "choice too long", "`Add failed", "`Error: ${", "live toolhead'", "in a toolhead slot'", "own descendant (", "Force Unassigned"]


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
