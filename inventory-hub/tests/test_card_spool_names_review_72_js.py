"""Group 72's second review: the parts of the review card whose spools' names no test missed
when they were taken out on purpose. The rig, the drawing and the helpers are
test_print_change_deduct_72.py's and test_card_spool_names_72_js.py's.
"""
from __future__ import annotations

import pytest

from print_queue_page_harness import BOOTSTRAP_STAND_IN, GLOBAL_CSS
from test_card_spool_names_72 import unread  # noqa: F401
from test_card_spool_names_72_js import (  # noqa: F401
    FORMS, HEX, RED, SNOW, WHITE, _colors, another_at_the_end, draw, one, options, pytestmark, row, spools_in)
from test_print_change_deduct_72 import INDX, _finish, _isolated, p, ran_out, swapped  # noqa: F401
from test_print_change_look_72_js import STUBS
from test_slow_scan_confirms_js import MODULES

BLACK = "#243 Acme PETG (Black)"


@pytest.fixture(autouse=True)
def _black(p, monkeypatch):
    monkeypatch.setitem(HEX, BLACK, "000088")
    p.spool(243)["filament"]["color_hex"] = "000088"


# --------------------------------------------------------------------------- #
# The notes                                                                   #
# --------------------------------------------------------------------------- #

def test_a_rows_note_names_its_spools(ran_out, tmp_path):
    """RCOI-7's spool was swapped after the print ended, while its file downloaded."""
    p = ran_out
    p.load(229)
    p.at("13:09").tick("PRINTING", 0.42)
    p.during = lambda: (p.put(243, "CR-CT-2-R1"), p.put(300, "RCOI-7"))
    note = one(row(draw(tmp_path, _finish(p).card), 243), "fcc-cr-row-note")
    assert note.text() == f"ℹ️ {RED} is on RCOI-7 now; {BLACK} was on it when the print ended."
    assert spools_in(note) == [RED, BLACK]


def test_a_held_lines_note_names_its_spool(ran_out, tmp_path):
    """RCOI-7 was empty when the print ended."""
    p = ran_out
    p.load(229)
    p.at("13:09").tick("PRINTING", 0.42)
    p.put(243, "CR-CT-2-R1")
    note = one(one(draw(tmp_path, _finish(p).card), "fcc-cr-unline"), "fcc-cr-line-note")
    assert note.text() == f"No spool was loaded on RCOI-7 when the print ended; {BLACK} was on it when the print started."
    assert spools_in(note) == [BLACK]
    assert any("1px solid rgba(255,255,255,0.5)" in (n.attrs.get("style") or "") for n in note.walk()), \
        "a dark spool's swatch has a light edge on the dark card"


def test_a_one_head_prints_card_names_its_spools(swapped, tmp_path):
    """Its only head is held: the card with no rows."""
    p = swapped
    p.usage, p.figures = {4: 84.28}, {0.42: {4: 30.08}}
    p.put(229, "CR-CT-2-R1")
    p.put(300, "RCOI-5")
    card = draw(tmp_path, _finish(p).card)
    assert card.attrs["data-kind"] == "no_spool"
    assert spools_in(one(card, "fcc-cr-still-asks")) == [RED, SNOW]
    assert spools_in(one(card, "fcc-cr-line-note")) == [WHITE, SNOW, RED]
    assert [options(line)[0] for line in card.all("fcc-cr-setline")] == [f"this spool: {w}" for w in (WHITE, SNOW, RED)]


def test_a_one_head_prints_single_line_names_its_spool(p, tmp_path):
    """Its head was empty when it was cancelled."""
    p.usage, p.figures = {4: 84.28}, {0.70: {4: 60.0}}
    p.tick("PRINTING", 0.10)
    p.put(42, "CR-CT-2-R1")
    p.at("14:00").tick("PRINTING", 0.70).tick("STOPPED", 0.70)
    line = one(draw(tmp_path, p.card), "fcc-cr-pickline")
    assert spools_in(one(line, "fcc-cr-line-note")) == [WHITE]
    assert f"{WHITE} — on RCOI-5 when the print started" in options(line)


# --------------------------------------------------------------------------- #
# The banner of an uncharged-grams card                                       #
# --------------------------------------------------------------------------- #

def _unsure(p):
    p.tick("PRINTING", 0.10)
    p.during = lambda: p.spool(42).update(used_weight=970.0)        # on Spoolman's own page
    return _finish(p).rest


def _unseen(p):
    p.at("13:30").tick("PRINTING", 0.60)
    p.state = None
    for clock in ("13:40", "13:41", "13:42", "13:43"):
        p.at(clock).tick()
    p.at("14:30").weigh(42, 30.0)
    p.at("15:00")
    p.state, p.progress = "FINISHED", 1.0
    p.tick()
    return p.tick().rest


def _held_and_none(p):
    p.tick("PRINTING", 0.10)
    p.put(243, "CR-CT-2-R1")                                        # RCOI-7 is empty at the end
    p.during = lambda: p.at("15:20").weigh(42, 7.7)
    return _finish(p).rest


def _two_refused(p):
    p.tick("PRINTING", 0.10)
    for sid in (42, 243):
        p.sm.script("PATCH", f"/api/v1/spool/{sid}", (500, {"message": "nope"}))
    p.spool(42)["used_weight"] = 100.0
    return _finish(p).rest


@pytest.mark.parametrize("steps,words,named", [
    (_unsure, f"{WHITE} changed weight after this print ended, and FCC can't tell", [WHITE]),
    (_unseen, f"{WHITE} was weighed on FCC while FCC couldn’t see this print", [WHITE]),
    (_held_and_none, f"on {WHITE} is held, not charged: it was weighed after this print ended", [WHITE]),
    (_two_refused, f"picked for {WHITE} and {BLACK} couldn't be confirmed as written", [WHITE, BLACK]),
], ids=["a change FCC can't place", "weighed unseen", "held beside no spool", "two refused writes"])
def test_its_banner_names_each_spool(p, tmp_path, steps, words, named):
    said = one(draw(tmp_path, steps(p)), "fcc-cr-short-banner")
    assert words in said.text() and spools_in(said) == named, said.text()


# --------------------------------------------------------------------------- #
# Outside text, and a card from before                                        #
# --------------------------------------------------------------------------- #

def test_an_offered_spools_name_is_never_drawn_as_markup(another_at_the_end, tmp_path):
    another_at_the_end["spool_names"]["300"]["name"] = 'Acme</option><b>"PETG"</b> & co'
    offered = options(row(draw(tmp_path, another_at_the_end), 243))
    assert '#300 Acme</option><b>"PETG"</b> & co — on RCOI-5 when the print ended' in offered


def test_a_card_from_before_keeps_its_own_names_and_no_markup(another_at_the_end, tmp_path):
    """It has no list of names: a held spool's box says the name its line has."""
    for k in ("spool_names", "asks_because"):
        del another_at_the_end[k]
    another_at_the_end["unresolved_notes"]["4"] += " <b>Snow</b> & co"
    card = draw(tmp_path, another_at_the_end)
    assert [options(line)[0] for line in card.all("fcc-cr-setline")] == [f"this spool: {w}" for w in (WHITE, SNOW, RED)]
    note = one(card, "fcc-cr-line-note")
    assert note.text().endswith(" <b>Snow</b> & co") and not [n for n in note.walk() if n.tag == "b"]


# --------------------------------------------------------------------------- #
# In a browser                                                                #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("text", [1, 1.35])
def test_the_box_for_another_spool_stays_on_a_phones_card(isolated_page, another_at_the_end, text):
    """"Another spool by #ID…" opens a box beside its list."""
    page = isolated_page
    page.set_viewport_size({"width": 390, "height": 1300})
    page.set_content(f"<!doctype html><html style='font-size:{16 * text}px'><head><meta charset='utf-8'><style>"
                     f"{BOOTSTRAP_STAND_IN}{FORMS}</style></head><body><div id='toast-container'></div></body></html>")
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    page.add_script_tag(content=STUBS)
    for name in ("overlay_mount.js", "inv_core.js", "cancel_review.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("(card) => { window.__answers['/api/cancel_deduct/pending'] = { pending: [card] };"
                  " window.openCancelReview(); }", another_at_the_end)
    page.wait_for_selector(".fcc-cr-card")
    page.evaluate("document.querySelectorAll('.fcc-cr-pick').forEach((s) => {"
                  " s.value = 'other'; s.dispatchEvent(new Event('change', { bubbles: true })); })")
    boxes = page.evaluate("""() => {
        const card = document.querySelector('.fcc-cr-card').getBoundingClientRect();
        return [...document.querySelectorAll('.fcc-cr-pick, .fcc-cr-other')].filter((e) => e.getClientRects().length)
            .map((e) => [e.className.split(' ')[0], Math.round(card.right - e.getBoundingClientRect().right), Math.round(e.getBoundingClientRect().width)]); }""")
    assert len(boxes) == 10 and all(gap >= 0 and wide >= 90 for _cls, gap, wide in boxes), boxes
