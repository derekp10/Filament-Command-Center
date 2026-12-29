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
