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
