"""The wizard works a weight out from the net weight its Save will go by (Group 73's review of
the help: the line said so, and the code didn't). With an existing filament picked that is the
filament's own, which no box of the form shows: a part-used spool of a 1000 g filament weighed
at 400 g was recorded as a full 400 g spool, and a reading in Scale Gross worked nothing out.
On the whole page offline (whole_page_harness.py); each fails on the code before.
"""
from __future__ import annotations

import json

import pytest

from help_windows_73 import ANSWERS, POSTED, VENDOR
from whole_page_harness import whole_page

FILS = [{"id": 12, "name": "Galaxy Black", "material": "PLA", "vendor": VENDOR, "color_hex": "111111", "weight": 1000, "extra": {}},
        {"id": 42, "name": "Jet Black", "material": "PETG", "vendor": VENDOR, "color_hex": "000000", "weight": 750, "extra": {}},
        {"id": 43, "name": "Plain", "material": "PLA", "vendor": VENDOR, "color_hex": "eeeeee", "weight": None, "extra": {}}]
SPOOL = {"id": 57, "location": "SHELF-1", "archived": False, "initial_weight": None, "used_weight": 0,
         "remaining_weight": 1000, "spool_weight": None, "extra": {}, "filament": FILS[0]}


@pytest.fixture
def pg(isolated_page):
    page = whole_page(isolated_page, {
        **ANSWERS, **POSTED, "/api/filaments": {"success": True, "filaments": FILS},
        "/api/filament_details": FILS[0], "/api/spool_details": SPOOL,
        "/api/create_inventory_wizard": {"success": True, "created_spools": [58], "filament_id": 12}})
    page.set_default_timeout(8_000)
    return page


def pick(page, fid):
    """Existing Filament, the list's own pick."""
    page.evaluate("() => { window.openWizardModal(); }")
    page.locator("#btn-type-existing").click()
    page.locator(f"#wiz-existing-results option[value='{fid}']").wait_for(state="attached")
    page.locator("#wiz-existing-results").select_option(str(fid))
    weights(page)


def weights(page):
    page.evaluate("() => { document.getElementById('wiz-spool-weight-panel').classList.add('show');"
                  " document.getElementById('wiz-spool-weight-panel').style.display = 'block'; }")


def typed(page, box, text):
    page.locator(box).click()
    page.locator(box).press("Control+a")
    page.keyboard.type(text)


def val(page, box):
    return page.locator(box).input_value()


def weigh(page, reading):
    """⚖️ Weigh from scale…: Gross, `reading`, Save Update."""
    page.evaluate("() => { window.wizardOpenWeightEntry(); }")
    page.locator("#fcc-weight-entry-overlay").wait_for()
    modes = page.locator("#fcc-weight-entry-overlay [data-mode]").evaluate_all("(n) => n.filter((x) => x.offsetWidth).map((x) => x.dataset.mode)")
    box = page.locator("#fcc-weight-entry-overlay input.fcc-weight-box").first
    box.click()
    page.keyboard.type(reading, delay=120)      # a person's pace: a fast Enter is a scan's
    page.keyboard.press("Enter")
    page.locator("#fcc-weight-entry-overlay").wait_for(state="detached")
    return modes


def test_a_part_used_spool_of_an_existing_filament_keeps_what_was_used(pg):
    pick(pg, 12)
    typed(pg, "#wiz-spool-empty_weight", "245")
    modes = weigh(pg, "645")
    assert (val(pg, "#wiz-spool-used"), val(pg, "#wiz-spool-remaining")) == ("600", "400")
    assert val(pg, "#wiz-spool-initial_weight") == ""      # the filament's own 1000 g stays its total
    assert set(modes) == {"gross", "net", "additive", "set_used"}


def test_the_scale_box_reads_the_picked_filaments_net_weight(pg):
    pick(pg, 42)
    typed(pg, "#wiz-spool-empty_weight", "200")
    typed(pg, "#wiz-spool-scale", "450")
    assert (val(pg, "#wiz-spool-used"), val(pg, "#wiz-spool-remaining")) == ("500", "250")


@pytest.mark.parametrize("box,text,other,says", [
    ("#wiz-spool-remaining", "400", "#wiz-spool-used", "600"),
    ("#wiz-spool-used", "300", "#wiz-spool-remaining", "700"),
])
def test_what_is_left_and_what_was_used_follow_each_other(pg, box, text, other, says):
    pick(pg, 12)
    typed(pg, box, text)
    assert val(pg, other) == says


def test_a_form_left_behind_isnt_the_picked_filaments(pg):
    """New Manual Form's Net Weight, typed by the person, stays in its box after the switch."""
    pg.evaluate("() => { window.openWizardModal(); }")
    pg.locator("#btn-type-manual").click()
    pg.evaluate("() => { const w = document.getElementById('wiz-fil-weight'); w.value = '2000'; w.dispatchEvent(new Event('input', { bubbles: true })); }")
    pg.locator("#btn-type-existing").click()
    pg.locator("#wiz-existing-results option[value='42']").wait_for(state="attached")
    pg.locator("#wiz-existing-results").select_option("42")
    weights(pg)
    typed(pg, "#wiz-spool-remaining", "250")
    assert val(pg, "#wiz-spool-used") == "500"


@pytest.mark.parametrize("opener", ["window.openNewSpoolFromFilamentWizard(12)", "window.openCloneWizard(57)"])
def test_new_spool_and_clone_know_their_filament_with_no_list_read(pg, opener):
    pg.fcc_answers["/api/filaments"] = {"success": False}
    pg.evaluate("() => { %s; }" % opener)
    pg.wait_for_function("() => document.getElementById('wiz-status-msg').innerText.includes('pre-filled')")
    weights(pg)
    typed(pg, "#wiz-spool-remaining", "400")
    assert val(pg, "#wiz-spool-used") == "600"


def test_a_filament_with_no_net_weight_records_what_is_on_the_spool(pg):
    """As before (31.1): nothing says how much a full one holds."""
    pick(pg, 43)
    typed(pg, "#wiz-spool-empty_weight", "245")
    assert set(weigh(pg, "645")) == {"gross", "net"}
    assert (val(pg, "#wiz-spool-initial_weight"), val(pg, "#wiz-spool-used")) == ("400", "0")


def test_the_weigh_window_names_the_picked_filament(pg):
    pick(pg, 42)
    pg.evaluate("() => { window.wizardOpenWeightEntry(); }")
    said = pg.locator("#fcc-weight-entry-overlay").inner_text()
    assert "Acme - PETG - Jet Black" in said and "New Spool" not in said


def test_a_pick_whose_record_came_late_counts_from_its_net_weight(pg):
    """New Spool, another filament from 🔍 Advanced Search, its record and the list both unread: the
    read after that filled in its empty weight and not its net weight."""
    new_spool(pg, 12)
    reads = []
    pg.fcc_answers["/api/filaments"] = {"success": False}
    pg.evaluate("() => { wizardState.existingFilaments = []; wizardState.allFilaments = []; }")
    pg.fcc_answers["/api/filaments/42"] = lambda _m, path: (reads.append(path), (
        {"success": True, "data": {**FILS[1], "spool_weight": 180}} if len(reads) > 1 else {"success": False}))[1]
    pg.evaluate("""() => { const real = window.SearchEngine.open; window.SearchEngine.open = (p) => { window.__pick = p.callback; };
        window.wizardOpenGlobalSearch(); window.SearchEngine.open = real; window.__pick(42, 'filament'); }""")
    pg.wait_for_function("() => document.getElementById('wiz-spool-empty_weight').value === '180'")
    assert figures(pg) == ("0", "750", "")
    typed(pg, "#wiz-spool-remaining", "250")
    assert figures(pg) == ("500", "250", "")


def test_what_create_sends(pg):
    pick(pg, 12)
    typed(pg, "#wiz-spool-empty_weight", "245")
    weigh(pg, "645")
    pg.locator("#btn-wiz-submit").click()
    pg.wait_for_function("() => true")
    for _ in range(40):
        sent = [json.loads(b) for _m, p, b in pg.fcc_posts if p.startswith("/api/create_inventory_wizard")]
        if sent:
            break
        pg.wait_for_timeout(50)
    spool = sent[0]["spool_data"]
    assert (spool["used_weight"], spool.get("initial_weight")) == (600, None)


@pytest.mark.parametrize("first,used,left", [
    ([("#wiz-spool-remaining", "400")], "600", "400"),
    ([("#wiz-spool-used", "300")], "300", "700"),
    ([("#wiz-spool-empty_weight", "200"), ("#wiz-spool-scale", "450")], "750", "250"),
])
def test_a_weight_typed_before_the_pick_counts_once_the_filament_is_known(pg, first, used, left):
    """Total Used stayed at 0 beside a Remaining of 400, and Create recorded a full spool."""
    pg.evaluate("() => { window.openWizardModal(); }")
    pg.locator("#btn-type-existing").click()
    pg.locator("#wiz-existing-results option[value='12']").wait_for(state="attached")
    weights(pg)
    for box, text in first:
        typed(pg, box, text)
    pg.locator("#wiz-existing-results").select_option("12")
    assert (val(pg, "#wiz-spool-used"), val(pg, "#wiz-spool-remaining")) == (used, left)


def test_another_filament_picked_counts_from_its_own_net_weight(pg):
    pick(pg, 12)
    typed(pg, "#wiz-spool-remaining", "400")
    pg.locator("#wiz-existing-results").select_option("42")       # 750 g
    assert (val(pg, "#wiz-spool-used"), val(pg, "#wiz-spool-remaining")) == ("350", "400")


def test_a_pick_alone_works_nothing_out(pg):
    pick(pg, 12)
    assert (val(pg, "#wiz-spool-used"), val(pg, "#wiz-spool-remaining")) == ("0", "")


# --- The box the person gave stands, whatever net weight counts next -----------------------------

def new_spool(page, fid):
    page.fcc_answers["/api/filament_details"] = next(f for f in FILS if f["id"] == fid)
    page.evaluate(f"() => {{ window.openNewSpoolFromFilamentWizard({fid}); }}")
    page.wait_for_function("() => document.getElementById('wiz-status-msg').innerText.includes('pre-filled')")
    weights(page)


def repick(page, fid):
    """Another filament, from the list."""
    page.evaluate("() => { window.wizardSearchExisting(); }")
    page.locator(f"#wiz-existing-results option[value='{fid}']").wait_for(state="attached")
    page.locator("#wiz-existing-results").select_option(str(fid))


def figures(page):
    """Total Used, Remaining, Spool Net Wt."""
    return val(page, "#wiz-spool-used"), val(page, "#wiz-spool-remaining"), val(page, "#wiz-spool-initial_weight")


def test_a_new_spool_moved_to_another_filament_is_still_full(pg):
    """New Spool filled Remaining in (750 of a 750 g filament); another filament picked took it
    for typed: 250 g used of a spool nobody had printed with."""
    new_spool(pg, 42)
    assert figures(pg) == ("0", "750", "")
    repick(pg, 12)
    assert figures(pg) == ("0", "1000", "")
    repick(pg, 43)                                              # no net weight known: nothing says what is left
    assert figures(pg) == ("0", "", "")


def test_a_used_weight_typed_stands_for_another_filament(pg):
    pick(pg, 12)
    typed(pg, "#wiz-spool-used", "300")
    assert figures(pg) == ("300", "700", "")
    repick(pg, 42)
    assert figures(pg) == ("300", "450", "")


@pytest.mark.parametrize("cleared", [False, True], ids=["in the box", "emptied since"])
def test_a_scale_reading_stands_for_another_filament(pg, cleared):
    pick(pg, 42)
    typed(pg, "#wiz-spool-empty_weight", "200")
    typed(pg, "#wiz-spool-scale", "450")
    assert figures(pg) == ("500", "250", "")
    if cleared:
        pg.locator("#wiz-spool-scale").press("Control+a")
        pg.locator("#wiz-spool-scale").press("Delete")
    repick(pg, 12)
    assert figures(pg) == ("750", "250", "")


def test_what_the_weigh_window_read_stands_for_another_filament(pg):
    pick(pg, 12)
    typed(pg, "#wiz-spool-empty_weight", "245")
    weigh(pg, "645")
    repick(pg, 42)
    assert figures(pg) == ("350", "400", "")


def test_a_spool_weighed_before_its_filament_is_picked_isnt_a_full_one(pg):
    """With no net weight known the weigh window makes what it read the spool's total. The pick
    left it: a full 400 g spool of a 1000 g filament."""
    pg.evaluate("() => { window.openWizardModal(); }")
    pg.locator("#btn-type-existing").click()
    pg.locator("#wiz-existing-results option[value='12']").wait_for(state="attached")
    weights(pg)
    typed(pg, "#wiz-spool-empty_weight", "245")
    weigh(pg, "645")
    assert figures(pg) == ("0", "400", "400")
    pg.locator("#wiz-existing-results").select_option("43")     # it knows no net weight either
    assert figures(pg) == ("0", "400", "400")
    pg.locator("#wiz-existing-results").select_option("12")
    assert figures(pg) == ("600", "400", "")


@pytest.mark.parametrize("box,first,after", [
    ("#wiz-spool-initial_weight", ("600", "400"), ("350", "400", "750")),
    ("#wiz-fil-weight", ("600", "400"), ("350", "400", "")),
], ids=["Spool Net Wt", "New Manual Form's Net Weight"])
def test_a_net_weight_typed_last_counts_too(pg, box, first, after):
    """Remaining first, then the net weight: Total Used kept what the net weight before gave."""
    if box == "#wiz-fil-weight":
        pg.evaluate("() => { window.openWizardModal(); }")
        pg.locator("#btn-type-manual").click()
        weights(pg)
    else:
        pick(pg, 12)
    typed(pg, "#wiz-spool-remaining", "400")
    assert figures(pg)[:2] == first
    typed(pg, box, "750")
    assert figures(pg) == after


def test_a_manual_form_with_no_net_weight_yet_counts_once_it_has_one(pg):
    pg.evaluate("() => { window.openWizardModal(); }")
    pg.locator("#btn-type-manual").click()
    weights(pg)
    pg.locator("#wiz-fil-weight").fill("")
    typed(pg, "#wiz-spool-remaining", "400")
    assert figures(pg) == ("0", "400", "")
    typed(pg, "#wiz-fil-weight", "1000")
    assert figures(pg) == ("600", "400", "")


def test_remaining_follows_a_smaller_spool(pg):
    """A new spool of a 1000 g filament that holds 750: it read 1000 g left beside net 750."""
    new_spool(pg, 12)
    typed(pg, "#wiz-spool-initial_weight", "750")
    assert figures(pg) == ("0", "750", "750")


def test_a_reading_over_the_total_stands_when_the_total_is_put_right(pg):
    """Edit Spool: the scale read 1050 g on a 1000 g spool, so nothing was used, and FCC keeps
    what it read. The total typed after it, 1100: 50 g used, still a reading of the scale."""
    pg.evaluate("() => { window.openEditWizard(57); }")
    pg.wait_for_function("() => wizardState.mode === 'edit_spool' && wizardState.totalShown != null"
                         " && document.getElementById('wiz-spool-remaining').value === '1000'")
    weights(pg)
    typed(pg, "#wiz-spool-empty_weight", "245")
    weigh(pg, "1295")
    assert figures(pg) == ("0", "1000", "")
    typed(pg, "#wiz-spool-initial_weight", "1100")
    assert figures(pg) == ("50", "1050", "1100")
    assert pg.evaluate("() => ({ shown: wizardState.usedRead.shown, scale: wizardState.usedRead.scale })") == {
        "shown": "50", "scale": True}


# --- Only a changed number is a figure ------------------------------------------------------------

def edit_spool(page):
    """Edit Spool of #57: 100 g used of 1000, an empty spool of 200 g."""
    page.fcc_answers["/api/spool_details"] = {**SPOOL, "initial_weight": 1000, "used_weight": 100,
                                              "remaining_weight": 900, "spool_weight": 200}
    page.evaluate("() => { window.openEditWizard(57); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool' && wizardState.totalShown != null"
                           " && document.getElementById('wiz-spool-remaining').value === '900'")
    weights(page)


def test_a_scale_reading_stays_when_tab_goes_on(pg):
    """The next box is Add Printed Wt: the Tab's release there worked out its empty box, so Total
    Used and Remaining went back to what they were, and Scale Gross was blank."""
    edit_spool(pg)
    typed(pg, "#wiz-spool-scale", "700")
    assert figures(pg) == ("500", "500", "1000")
    stops = []
    for _ in range(3):
        pg.keyboard.press("Tab")
        stops.append(pg.evaluate("() => document.activeElement.id"))
        assert (figures(pg), val(pg, "#wiz-spool-scale")) == (("500", "500", "1000"), "700"), stops
    assert stops == ["wiz-spool-recent-usage", "wiz-spool-remaining", "wiz-spool-used"]


def test_a_tab_over_remaining_makes_it_no_figure_of_the_persons(pg):
    """New Spool filled Remaining in; a key that only passed it made it the box the person gave,
    and a bigger filament picked after that made 250 g used of it."""
    new_spool(pg, 42)
    pg.locator("#wiz-spool-scale").focus()
    pg.keyboard.press("Tab")
    assert pg.evaluate("() => document.activeElement.id") == "wiz-spool-remaining"
    repick(pg, 12)
    assert figures(pg) == ("0", "1000", "")


@pytest.mark.parametrize("box,text,after", [
    ("#wiz-spool-remaining", "400", ("600", "400", "1000")),
    ("#wiz-spool-used", "300", ("300", "700", "1000")),
    ("#wiz-spool-scale", "450", ("750", "250", "1000")),
    ("#wiz-spool-recent-usage", "50", ("150", "850", "1000")),
], ids=["Remaining", "Total Used", "Scale Gross", "Add Printed Wt"])
def test_a_weight_put_in_with_no_key_counts_too(pg, box, text, after):
    """A paste, or a press on the box's own arrows: the other boxes stayed as they were."""
    edit_spool(pg)
    pg.locator(box).fill(text)
    assert figures(pg) == after


# --- A reading that can't be worked out yet, and every other way the filament changes --------------

BARE = {"id": 36, "name": "Bare", "extra": {}}                          # a brand with no empty weight
MORE = [{"id": 50, "name": "Bare 750", "material": "PLA", "vendor": BARE, "color_hex": "eeeeee", "weight": 750, "extra": {}},
        {"id": 51, "name": "Bare 1000", "material": "PLA", "vendor": BARE, "color_hex": "eeeeee", "weight": 1000, "extra": {}},
        {"id": 60, "name": "Heavy spool", "material": "PLA", "vendor": VENDOR, "color_hex": "eeeeee", "weight": 1000,
         "spool_weight": 245, "extra": {}}]


@pytest.fixture
def more(pg):
    pg.fcc_answers["/api/filaments"] = {"success": True, "filaments": FILS + MORE}
    return pg


def bare_new_spool(page):
    page.fcc_answers["/api/filament_details"] = MORE[0]
    page.evaluate("() => { window.openNewSpoolFromFilamentWizard(50); }")
    page.wait_for_function("() => document.getElementById('wiz-status-msg').innerText.includes('pre-filled')")
    weights(page)


def test_a_reading_with_no_empty_weight_makes_nothing_the_persons(more):
    """Typed in Scale Gross, then taken out again: FCC had asked for the empty weight, and had worked
    nothing out. The Remaining New Spool had filled in counted as given all the same: 250 g used."""
    bare_new_spool(more)
    typed(more, "#wiz-spool-scale", "950")
    assert "empty weight first" in more.locator("#wiz-spool-scale-note").inner_text()
    assert figures(more) == ("0", "750", "")
    more.locator("#wiz-spool-scale").press("Control+a")
    more.locator("#wiz-spool-scale").press("Delete")
    repick(more, 51)
    assert figures(more) == ("0", "1000", "")


def test_a_reading_waits_for_its_empty_weight(more):
    """Another net weight typed meanwhile: the other boxes follow it, and the reading stays."""
    bare_new_spool(more)
    typed(more, "#wiz-spool-scale", "950")
    typed(more, "#wiz-spool-initial_weight", "1000")
    assert (figures(more), val(more, "#wiz-spool-scale")) == (("0", "1000", "1000"), "950")
    typed(more, "#wiz-spool-empty_weight", "245")
    assert figures(more) == ("295", "705", "1000")


def test_edit_spool_keeps_its_used_weight_under_a_reading_taken_back(more):
    """The same in Edit Spool: a total typed after it rewrote the record's used weight."""
    more.fcc_answers["/api/spool_details"] = {**SPOOL, "initial_weight": 1000, "used_weight": 100, "remaining_weight": 900,
                                              "filament": MORE[1]}
    more.evaluate("() => { window.openEditWizard(57); }")
    more.wait_for_function("() => wizardState.mode === 'edit_spool' && wizardState.totalShown != null"
                           " && document.getElementById('wiz-spool-remaining').value === '900'")
    weights(more)
    typed(more, "#wiz-spool-scale", "950")
    more.locator("#wiz-spool-scale").press("Control+a")
    more.locator("#wiz-spool-scale").press("Delete")
    typed(more, "#wiz-spool-initial_weight", "1100")
    assert figures(more) == ("100", "1000", "1100")


def test_a_switch_of_the_filaments_kind_counts_again(more):
    """Existing Filament's 750 g, then New Manual Form's 1000, and back: each counts from its own."""
    pick(more, 42)
    typed(more, "#wiz-spool-remaining", "250")
    assert figures(more) == ("500", "250", "")
    more.locator("#btn-type-manual").click()
    assert (val(more, "#wiz-fil-weight"), figures(more)) == ("1000", ("750", "250", ""))
    typed(more, "#wiz-spool-remaining", "400")
    more.locator("#btn-type-existing").click()
    assert figures(more) == ("350", "400", "")


def test_an_imported_net_weight_counts_too(more):
    """Import Database fills Net Weight in itself, after a Remaining was typed."""
    more.evaluate("() => { window.openWizardModal(); }")
    more.locator("#btn-type-manual").click()
    weights(more)
    typed(more, "#wiz-spool-remaining", "400")
    assert figures(more) == ("600", "400", "")
    more.evaluate("() => { window.applyFilamentFieldsFromTemplate({ manufacturer: 'Other', material: 'PLA', name: 'Sky', weight: 500, extra: {} }); }")
    assert (val(more, "#wiz-fil-weight"), figures(more)) == ("500", ("100", "400", ""))


@pytest.mark.parametrize("fid,reading,used,left", [(60, "645", "600", "400"), (12, "645", "555", "445")],
                         ids=["the filament's own", "its brand's"])
def test_a_reading_counts_from_the_picked_filaments_empty_weight(more, fid, reading, used, left):
    """Never the hidden New Manual Form's: with 150 left in that, 505 g used of 1000 for 600."""
    more.evaluate("() => { window.openWizardModal(); }")
    more.locator("#btn-type-manual").click()
    typed(more, "#wiz-fil-empty_weight", "150")
    more.locator("#btn-type-existing").click()
    more.locator(f"#wiz-existing-results option[value='{fid}']").wait_for(state="attached")
    more.locator("#wiz-existing-results").select_option(str(fid))
    weights(more)
    assert val(more, "#wiz-spool-empty_weight") == ""
    typed(more, "#wiz-spool-scale", reading)
    assert figures(more) == (used, left, "")


def test_the_weigh_window_leaves_the_filaments_empty_weight_the_filaments(more):
    """It opens with the picked filament's, and Save makes the spool none of its own."""
    pick(more, 60)
    more.evaluate("() => { window.wizardOpenWeightEntry(); }")
    assert "245" in more.locator("#fcc-weight-entry-overlay").inner_text()
    more.keyboard.press("Escape")
    weigh(more, "645")
    assert (figures(more), val(more, "#wiz-spool-empty_weight")) == (("600", "400", ""), "")


# --- Saved, emptied, or more than the spool can hold ------------------------------------------------

def save_edit(page):
    """Save in Edit Spool: the spool's weights that went out, once another Save may."""
    page.fcc_answers["/api/edit_spool_wizard"] = {"success": True}
    n = len(page.fcc_posts)
    page.locator("#btn-wiz-submit").click()
    for _ in range(100):
        sent = [json.loads(b) for _m, p, b in page.fcc_posts[n:] if p.startswith("/api/edit_spool_wizard")]
        if sent:
            break
        page.wait_for_timeout(50)
    page.wait_for_function("() => document.getElementById('wiz-status-msg').innerText === ''")     # its own 3 s
    assert len(sent) == 1
    return {k: v for k, v in sent[0]["spool_data"].items() if k in ("used_weight", "initial_weight", "spool_weight")}


def test_an_emptied_total_leaves_the_spools_own(pg):
    """Save leaves an emptied Spool Net Wt out, and the spool keeps its 1000 g: the used grams had
    gone over to its filament's 750, and 695 g were left of the 445 weighed."""
    pg.fcc_answers["/api/spool_details"] = {**SPOOL, "initial_weight": 1000, "used_weight": 100, "remaining_weight": 900,
                                            "spool_weight": 200, "filament": FILS[1]}
    pg.evaluate("() => { window.openEditWizard(57); }")
    pg.wait_for_function("() => wizardState.mode === 'edit_spool' && wizardState.totalShown != null"
                         " && document.getElementById('wiz-spool-remaining').value === '900'")
    weights(pg)
    typed(pg, "#wiz-spool-remaining", "445")
    assert figures(pg) == ("555", "445", "1000")
    pg.locator("#wiz-spool-initial_weight").press("Control+a")
    pg.locator("#wiz-spool-initial_weight").press("Delete")
    assert figures(pg) == ("555", "445", "")
    assert save_edit(pg) == {"used_weight": 555}


def test_a_total_typed_after_a_save_uses_no_grams(pg):
    """The scale read 1095 g on a 1000 g spool, saved as full; its total put right after that made
    100 g used of it."""
    edit_spool(pg)
    weigh(pg, "1295")
    assert figures(pg) == ("0", "1000", "1000")
    assert save_edit(pg) == {"used_weight": 0}
    typed(pg, "#wiz-spool-initial_weight", "1100")
    assert figures(pg) == ("0", "1100", "1100")
    assert save_edit(pg) == {"initial_weight": 1100}


@pytest.mark.parametrize("how", ["Weigh from scale", "Scale Gross"])
def test_a_total_typed_after_a_save_keeps_what_a_print_charged(pg, how):
    """Weighed and saved; a print then charged 200 g behind the window. A total typed in it sent the
    used grams of the weighing again, over the charge."""
    edit_spool(pg)
    if how == "Scale Gross":
        typed(pg, "#wiz-spool-scale", "645")
    else:
        weigh(pg, "645")
    assert figures(pg) == ("555", "445", "1000")
    assert save_edit(pg) == {"used_weight": 555}
    assert val(pg, "#wiz-spool-scale") == ""
    typed(pg, "#wiz-spool-initial_weight", "1100")
    assert figures(pg) == ("555", "545", "1100")
    assert save_edit(pg) == {"initial_weight": 1100}


def test_add_printed_adds_to_what_was_just_saved(pg):
    """It added to the grams the window had opened with: 150 used, of a spool just weighed at 500."""
    edit_spool(pg)
    typed(pg, "#wiz-spool-scale", "700")
    assert save_edit(pg) == {"used_weight": 500}
    typed(pg, "#wiz-spool-recent-usage", "50")
    assert figures(pg) == ("550", "450", "1000")


def test_a_reading_over_the_net_weight_is_a_full_spool(pg):
    """1000 g on the scale of a 750 g filament, taken out again; then the right one, of 1000 g:
    250 g used, of a spool nobody had printed with."""
    new_spool(pg, 42)
    typed(pg, "#wiz-spool-scale", "1200")
    assert figures(pg) == ("0", "750", "")
    pg.locator("#wiz-spool-scale").press("Control+a")
    pg.locator("#wiz-spool-scale").press("Delete")
    repick(pg, 12)
    assert figures(pg) == ("0", "1000", "")


def test_a_reading_over_one_net_weight_and_under_the_next(pg):
    """800 g read of a 750 g filament; it is the 1000 g one's: 200 g used."""
    new_spool(pg, 42)
    weigh(pg, "1000")
    assert figures(pg) == ("0", "750", "")
    repick(pg, 12)
    assert figures(pg) == ("200", "800", "")
    typed(pg, "#wiz-spool-initial_weight", "700")
    assert figures(pg) == ("0", "700", "700")
    assert pg.evaluate("() => wizardState.usedRead.read") == 800, "Save says what the scale read"


@pytest.mark.parametrize("how", ["Weigh from scale", "Scale Gross"])
def test_a_gross_reading_follows_the_empty_weight(more, how):
    """645 g with a spool of 200; the filament picked next has a spool of 245: 400 g are left of it,
    not 445. And a third one typed in: 300 g."""
    new_spool(more, 42)
    if how == "Scale Gross":
        typed(more, "#wiz-spool-scale", "645")
    else:
        weigh(more, "645")
    assert figures(more) == ("305", "445", "")
    more.fcc_answers["/api/filament_details"] = MORE[2]
    repick(more, 60)
    assert val(more, "#wiz-spool-empty_weight") == "245"
    assert figures(more) == ("600", "400", "")
    typed(more, "#wiz-spool-empty_weight", "345")
    assert figures(more) == ("700", "300", "")


@pytest.mark.parametrize("box, text, used", [("#wiz-spool-remaining", "400", 612), ("#wiz-spool-used", "300", 300)],
                         ids=["what is left", "what was used"])
def test_a_total_its_qr_brings_keeps_what_was_given(pg, box, text, used):
    """A new spool whose Prusament QR says 1012 g: 400 g left was saved as 412."""
    pick(pg, 12)
    typed(pg, box, text)
    pg.evaluate("""() => { wizardState.spoolRows = [{ url: 'https://prusament.com/spool/1/a/', status: 'ok',
        override: { initial_weight: 1012, spool_weight: 193, extra: {} } }]; }""")
    pg.locator("#btn-wiz-submit").click()
    for _ in range(40):
        sent = [json.loads(b) for _m, p, b in pg.fcc_posts if p.startswith("/api/create_inventory_wizard")]
        if sent:
            break
        pg.wait_for_timeout(50)
    spool = {**sent[0]["spool_data"], **sent[0]["spool_overrides"][0]}
    assert (spool["initial_weight"], spool["used_weight"]) == (1012, used)


# --- What a fresh reader found: a QR's own weights, what a Save settles, and weights Save can't use ----

QR = "https://prusament.com/spool/17705/5b1a183b26/"
NOTHING = [{"id": 80, "name": "Nothing known", "material": "PLA", "vendor": BARE, "color_hex": "eeeeee", "weight": None, "extra": {}},
           {"id": 81, "name": "No net weight", "material": "PLA", "vendor": BARE, "color_hex": "eeeeee", "weight": None,
            "spool_weight": 200, "extra": {}}]


def rows(page, *own):
    """The new spools' QR rows, each checked, with the weights its page gave (none: a row left blank)."""
    page.evaluate("""([url, own]) => { wizardState.spoolRows = own.map((o) => (o ? { url, status: 'ok', override: { ...o, extra: {} } }
        : { url: '', status: 'idle', override: null })); }""", [QR, list(own)])


def create(page):
    """Create: each new spool's weights as they went out, or None when nothing did."""
    n = len(page.fcc_posts)
    page.locator("#btn-wiz-submit").click()
    for _ in range(20):
        sent = [json.loads(b) for _m, p, b in page.fcc_posts[n:] if p.startswith("/api/create_inventory_wizard")]
        if sent:
            shared = sent[0]["spool_data"]
            return [{k: v for k, v in {**shared, **o}.items() if k in ("used_weight", "initial_weight", "spool_weight")}
                    for o in sent[0].get("spool_overrides") or [{}]]
        page.wait_for_timeout(50)
    return None


def said(page):
    return page.locator("#wiz-status-msg").inner_text()


def empty(page, box):
    page.locator(box).press("Control+a")
    page.locator(box).press("Delete")


@pytest.mark.parametrize("how", ["Weigh from scale", "Scale Gross"])
@pytest.mark.parametrize("reading,used", [("1205", 0), ("593", 612)], ids=["full", "part used"])
def test_a_spool_weighed_counts_from_its_qrs_own_weights(pg, how, reading, used):
    """1012 g on a 193 g spool, by its QR; the filament says 1000 g on 200. The full one, 1205 g on the
    scale, was saved with 12 g used, and the part-used one counted the filament's empty weight."""
    pick(pg, 12)
    rows(pg, {"initial_weight": 1012, "spool_weight": 193})
    if how == "Scale Gross":
        typed(pg, "#wiz-spool-scale", reading)
    else:
        weigh(pg, reading)
    assert create(pg) == [{"used_weight": used, "initial_weight": 1012, "spool_weight": 193}]


def test_a_qr_with_no_total_still_gives_its_empty_weight(pg):
    """Its page left the net weight out: the filament's 1000 g counts, on the spool's own 193."""
    pick(pg, 12)
    rows(pg, {"spool_weight": 193}, None)
    typed(pg, "#wiz-spool-scale", "593")
    assert create(pg) == [{"used_weight": 600, "spool_weight": 193}, {"used_weight": 607}]     # the other row has no QR


def test_a_save_that_left_total_used_out_keeps_the_records_figure(pg):
    """100.37 g used, which the box shows as 100.4. A comment saved, then 50 g printed: added to
    100.4 it was refused, the record saying otherwise."""
    pg.fcc_answers["/api/spool_details"] = {**SPOOL, "initial_weight": 1000, "used_weight": 100.37,
                                            "remaining_weight": 899.63, "spool_weight": 200}
    pg.evaluate("() => { window.openEditWizard(57); }")
    pg.wait_for_function("() => wizardState.mode === 'edit_spool' && document.getElementById('wiz-spool-used').value === '100.4'")
    weights(pg)
    pg.evaluate("() => { const c = document.getElementById('wiz-spool-comment'); c.value = 'checked'; c.dispatchEvent(new Event('input', { bubbles: true })); }")
    assert save_edit(pg) == {}
    typed(pg, "#wiz-spool-recent-usage", "50")
    n = len(pg.fcc_posts)
    save_edit(pg)
    sent = [json.loads(b) for _m, p, b in pg.fcc_posts[n:] if p.startswith("/api/edit_spool_wizard")][0]
    assert sent["used_based_on"] == {"mode": "additive", "used": 100.37}


def test_a_total_used_saved_empty_is_none_used(pg):
    """Save sends an emptied Total Used as 0: + Add Printed Wt adds to that, not to the 100 before."""
    edit_spool(pg)
    empty(pg, "#wiz-spool-used")
    assert save_edit(pg) == {"used_weight": 0}
    typed(pg, "#wiz-spool-recent-usage", "50")
    assert figures(pg)[0] == "50"


def test_grams_added_once_are_spent_though_the_filament_was_refused(pg):
    """The spool's part landed: its + Add Printed Wt goes with it. It stayed, and put right to 60
    it was added again, to the 150 just saved."""
    edit_spool(pg)
    typed(pg, "#wiz-spool-recent-usage", "50")
    assert figures(pg)[0] == "150"
    pg.fcc_answers["/api/edit_spool_wizard"] = {"success": False, "spool_saved": True, "msg": "The filament was refused."}
    pg.locator("#btn-wiz-submit").click()
    pg.wait_for_function("() => document.getElementById('wiz-status-msg').innerText.includes('refused')")
    assert (val(pg, "#wiz-spool-recent-usage"), figures(pg)[0]) == ("", "150")


def test_an_emptied_total_stays_the_spools_own_after_a_save(pg):
    """Save left it out, so the spool still holds 750 g when full; the next reading counted from its
    filament's 1000: 800 g used of 750."""
    pg.fcc_answers["/api/spool_details"] = {**SPOOL, "initial_weight": 750, "used_weight": 100, "remaining_weight": 650, "spool_weight": 200}
    pg.evaluate("() => { window.openEditWizard(57); }")
    pg.wait_for_function("() => wizardState.mode === 'edit_spool' && document.getElementById('wiz-spool-remaining').value === '650'")
    weights(pg)
    empty(pg, "#wiz-spool-initial_weight")
    pg.evaluate("() => { const c = document.getElementById('wiz-spool-comment'); c.value = 'checked'; c.dispatchEvent(new Event('input', { bubbles: true })); }")
    assert save_edit(pg) == {}
    typed(pg, "#wiz-spool-scale", "400")
    assert figures(pg) == ("550", "200", "")


@pytest.fixture
def nothing(pg):
    pg.fcc_answers["/api/filaments"] = {"success": True, "filaments": FILS + MORE + NOTHING}
    return pg


def weigh_with_empty(page, reading, tare):
    """Weigh from scale with no empty weight known: it asks for it."""
    page.evaluate("() => { window.wizardOpenWeightEntry(); }")
    page.locator("#fcc-weight-entry-overlay input.fcc-weight-box").first.click()
    page.keyboard.type(reading, delay=120)
    page.keyboard.press("Enter")
    page.wait_for_timeout(250)
    page.keyboard.type(tare, delay=120)
    page.wait_for_timeout(800)                  # its Save waits out a double click
    page.keyboard.press("Enter")
    page.locator("#fcc-weight-entry-overlay").wait_for(state="detached")


@pytest.mark.parametrize("how", ["put right", "another filament's"])
def test_a_total_the_scale_gave_follows_the_empty_weight(nothing, how):
    """No net weight is known, so what the scale read is the spool's total: 645 g on a spool said to be
    245. The empty spool is 200: the total stayed at 400 g, for 445."""
    pick(nothing, 80)
    weigh_with_empty(nothing, "645", "245")
    assert figures(nothing) == ("0", "400", "400")
    if how == "put right":
        typed(nothing, "#wiz-spool-empty_weight", "200")
    else:
        empty(nothing, "#wiz-spool-empty_weight")
        repick(nothing, 81)
    assert figures(nothing) == ("0", "445", "445")
    # Typed by the person, it is theirs: the reading counts against it.
    typed(nothing, "#wiz-spool-initial_weight", "500")
    typed(nothing, "#wiz-spool-empty_weight", "245")
    assert figures(nothing) == ("100", "400", "500")


def test_a_reading_follows_the_filaments_empty_weight_too(more):
    """Edit Spool, the spool's own Spool Weight emptied: the reading counts from the filament's box."""
    more.fcc_answers["/api/spool_details"] = {**SPOOL, "initial_weight": 1000, "used_weight": 0, "remaining_weight": 1000, "filament": MORE[2]}
    more.evaluate("() => { window.openEditWizard(57); }")
    more.wait_for_function("() => wizardState.mode === 'edit_spool' && document.getElementById('wiz-spool-empty_weight').value === '245'")
    weights(more)
    empty(more, "#wiz-spool-empty_weight")
    typed(more, "#wiz-spool-scale", "1100")
    assert figures(more) == ("145", "855", "1000")
    more.evaluate("() => { document.querySelectorAll('#step-2-filament .collapse').forEach((n) => n.classList.add('show')); }")
    typed(more, "#wiz-fil-empty_weight", "200")
    assert figures(more) == ("100", "900", "1000")


@pytest.mark.parametrize("was,after", [({"weight": None}, ("600", "400", "")), ({"weight": 750}, ("600", "400", ""))],
                         ids=["it had none", "another"])
def test_a_net_weight_a_scan_gave_the_picked_filament_counts(pg, was, after):
    """What a Prusament QR writes on the filament (what it lacked, or a value pressed Use Scanned): the
    spool's weights went on counting from the old one, or from none: a full spool, of 400 g left."""
    fil = {**FILS[0], **was}
    pg.fcc_answers["/api/filaments"] = {"success": True, "filaments": [fil]}
    pg.fcc_answers["/api/update_filament"] = {"success": True, "filament": FILS[0]}
    pick(pg, 12)
    typed(pg, "#wiz-spool-remaining", "400")
    pg.evaluate("() => { window.applyFilamentBackfillSilent(12, { weight: 1000 }); }")
    pg.wait_for_function("() => document.getElementById('wiz-spool-used').value === '600'", timeout=3_000)
    assert figures(pg) == after
    assert create(pg) == [{"used_weight": 600}]


def test_what_is_left_isnt_saved_with_no_net_weight(pg):
    """Nothing says what a full one holds: Create made a full spool, unsaid. It says what it needs, its
    box has the keyboard, and the words go once it is filled."""
    pick(pg, 43)
    typed(pg, "#wiz-spool-remaining", "400")
    assert create(pg) is None
    assert "what this spool held when full" in said(pg) and "Spool Net Wt" in said(pg)
    assert pg.evaluate("() => document.activeElement.id") == "wiz-spool-initial_weight"
    pg.keyboard.type("1000", delay=120)
    pg.wait_for_function("() => document.getElementById('wiz-status-msg').innerText === ''")
    assert create(pg) == [{"used_weight": 600, "initial_weight": 1000}]


def test_nor_with_a_filament_fcc_couldnt_read(pg):
    """🔍 Advanced Search's pick, its details unread: Total Used was still the filament's before it."""
    pick(pg, 12)
    typed(pg, "#wiz-spool-remaining", "400")
    pg.fcc_answers["/api/filaments/"] = {"success": False}
    pg.evaluate("""() => { const real = window.SearchEngine.open; window.SearchEngine.open = (p) => { window.__pick = p.callback; };
        window.wizardOpenGlobalSearch(); window.SearchEngine.open = real; window.__pick(99, 'filament'); }""")
    pg.wait_for_function("() => document.getElementById('wiz-status-msg').innerText.includes('Picked filament #99')")
    assert create(pg) is None and "what this spool held when full" in said(pg)


def test_nor_a_reading_with_no_empty_weight(more):
    """The box says it waits for one; Create made a full spool all the same."""
    pick(more, 51)
    typed(more, "#wiz-spool-scale", "645")
    assert create(more) is None
    assert "empty spool's weight" in said(more) and "Spool Weight" in said(more)
    assert more.evaluate("() => document.activeElement.id") == "wiz-spool-empty_weight"
    more.keyboard.type("245", delay=120)
    more.wait_for_function("() => document.getElementById('wiz-status-msg').innerText === ''")
    assert create(more) == [{"used_weight": 600, "spool_weight": 245}]


def test_edit_spool_saves_no_weight_it_cant_work_out(more):
    """The same in Edit Spool: "Success!", and the reading was in no record."""
    more.fcc_answers["/api/spool_details"] = {**SPOOL, "initial_weight": 1000, "used_weight": 100, "remaining_weight": 900,
                                              "filament": MORE[1]}
    more.evaluate("() => { window.openEditWizard(57); }")
    more.wait_for_function("() => wizardState.mode === 'edit_spool' && document.getElementById('wiz-spool-remaining').value === '900'")
    weights(more)
    typed(more, "#wiz-spool-scale", "645")
    n = len(more.fcc_posts)
    more.locator("#btn-wiz-submit").click()
    more.wait_for_function("() => document.getElementById('wiz-status-msg').innerText.includes('empty spool')")
    assert not [p for _m, p, _b in more.fcc_posts[n:] if p.startswith("/api/edit_spool_wizard")]
    empty(more, "#wiz-spool-scale")                                      # taken back: there is nothing to wait for
    more.wait_for_function("() => document.getElementById('wiz-status-msg').innerText === ''")


def test_a_spool_whose_qr_brings_what_is_missing_is_saved(more):
    """Neither the filament nor its brand says how much it holds or what an empty spool weighs."""
    more.fcc_answers["/api/filaments"] = {"success": True, "filaments": FILS + MORE + NOTHING}
    pick(more, 80)
    rows(more, {"initial_weight": 1012, "spool_weight": 193})
    typed(more, "#wiz-spool-scale", "593")
    assert create(more) == [{"used_weight": 612, "initial_weight": 1012, "spool_weight": 193}]
