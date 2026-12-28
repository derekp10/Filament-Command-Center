"""Group 72: the 🛑 review card as the page draws it: each spool it speaks of with its swatch,
number and name (Derek, 2026-12-27: "we really should include the name and the swatch color as
well instead of just only referencing the spool id"), why FCC still asks after an answered
change, and a spool FCC couldn't read when it charged the print.

The cards are FCC's own: whole prints on the rig of test_print_change_deduct_72.py (the server's
half is test_card_spool_names_72.py), drawn by the real inv_core.js and cancel_review.js under
node, and in Chromium with no network where only a browser can say (nothing covered or cut).
"""
from __future__ import annotations

import json
import re

import pytest

import cancel_review_store
import print_deduct
import print_monitor
from print_queue_page_harness import BOOTSTRAP_STAND_IN, GLOBAL_CSS
from test_cancel_review_sets_js import SCENARIO, _contrast, _colour, _tree
from test_card_spool_names_72 import confirm, unread  # noqa: F401
from test_core1_return_ejectall_js import pytestmark, run_js  # noqa: F401  (skip without node)
from test_print_change_deduct_72 import INDX, JOB, _finish, _isolated, p, ran_out, swapped  # noqa: F401
from test_print_change_look_72_js import STUBS
from test_slow_scan_confirms_js import MODULES

WHITE, SNOW, RED = "#42 Acme PETG (White)", "#229 Acme PETG (Snow White)", "#300 Acme PETG (Red)"
HEX = {WHITE: "ffffff", SNOW: "fffafa", RED: "ff0000"}


@pytest.fixture(autouse=True)
def _colors(p):
    """Each spool of the rig its own color, so a swatch says whose it is."""
    for sid, who in ((42, WHITE), (229, SNOW), (300, RED)):
        p.spool(sid)["filament"]["color_hex"] = HEX[who]


def empty_heads(p):
    """The card of a cancelled print whose heads held no spool."""
    p.tick("PRINTING", 0.10)
    for sid in (42, 243, 231):
        p.put(sid, "")
    p.tick("STOPPED", 0.42)
    return p.card


def draw(tmp_path, card):
    res = run_js(tmp_path, ["inv_core.js", "cancel_review.js"],
                 SCENARIO.replace("__PENDING__", json.dumps([card])))
    assert res["unhandled"] == [], res["unhandled"]
    (drawn,) = _tree(res["html"]).all("fcc-cr-card")
    return drawn


def spools_in(node):
    """The spools a part of the card names, each checked to have its own color's swatch."""
    out = []
    for ref in node.all("fcc-spool-ref"):
        (swatch,) = [n for n in ref.walk() if "border-radius:50%" in (n.attrs.get("style") or "")]
        rgb = ",".join(str(b) for b in bytes.fromhex(HEX[ref.text()]))
        assert f"rgba({rgb}," in swatch.attrs["style"].replace(" ", ""), (ref.text(), swatch.attrs["style"])
        out.append(ref.text())
    return out


def one(card, cls):
    (node,) = card.all(cls)
    return node


def row(card, sid):
    (node,) = [r for r in card.all("fcc-cr-row") if r.attrs["data-sid"] == str(sid)]
    return node


def options(node):
    return [o.text() for o in node.walk() if o.tag == "option"]


# --------------------------------------------------------------------------- #
# The names                                                                   #
# --------------------------------------------------------------------------- #

@pytest.fixture
def another_at_the_end(swapped):
    """#42 came off for #229, as answered, and #300 is on the head when the print ends."""
    swapped.put(229, "CR-CT-2-R1")
    swapped.put(300, "RCOI-5")
    return _finish(swapped).card


def test_a_card_says_first_why_fcc_still_asks(another_at_the_end, tmp_path):
    card = draw(tmp_path, another_at_the_end)
    why = one(card, "fcc-cr-still-asks")
    assert why.text() == ("You answered at a change during this print, but FCC still asks: "
                          f"{RED} was on RCOI-5 when the print ended, and you had named {SNOW}.")
    assert spools_in(why) == [RED, SNOW]
    assert why.parent.text().startswith(why.text()), "it opens the banner"
    assert _contrast(_colour(why), "#221d12") >= 4.5


def test_a_card_with_no_answered_change_says_no_such_thing(p, tmp_path):
    p.at("13:06").tick("ATTENTION", 0.42)
    p.load(229)                                  # and nobody answers
    p.at("13:09").tick("PRINTING", 0.42)
    card = draw(tmp_path, _finish(p).card)
    assert not card.all("fcc-cr-still-asks") and "FCC still asks" not in card.text()


def test_a_print_nobody_was_asked_about_never_says_you_answered(another_at_the_end, tmp_path):
    """Its spool was weighed while it printed (print_monitor._swaps_at_end)."""
    why = one(draw(tmp_path, dict(another_at_the_end, asks_unanswered=True)), "fcc-cr-still-asks")
    assert why.text() == f"FCC asks because {RED} was on RCOI-5 when the print ended, and you had named {SNOW}."


def test_a_heads_spools_are_named_in_its_note_its_boxes_and_its_lists(another_at_the_end, tmp_path):
    card = draw(tmp_path, another_at_the_end)
    note = one(card, "fcc-cr-line-note")
    assert note.text().startswith(f"RCOI-5's spool was swapped during the print ({WHITE} to {SNOW} at ~42%), but {RED} ")
    assert spools_in(note) == [WHITE, SNOW, RED]
    for line, who in zip(card.all("fcc-cr-setline"), (WHITE, SNOW, RED), strict=True):
        assert options(line)[0] == f"this spool: {who}"
        assert one(line, "fcc-cr-pgrams").attrs["aria-label"] == f"Grams from spool {who}"
    offered = options(row(card, 243))
    assert offered[0] == "this spool: #243 Acme PETG (Black)"
    assert f"{RED} — on RCOI-5 when the print ended" in offered
    assert f"{WHITE} — on RCOI-5 when the print started" in offered
    assert f"{SNOW} — on RCOI-5 during the print" in offered


def test_a_weighed_rows_note_names_its_spool(ran_out, tmp_path):
    p = ran_out
    p.swap(229)
    p.at("13:21").weigh(42, 7.7)
    p.at("14:00").tick("PRINTING", 0.70).tick("STOPPED", 0.70)
    card = draw(tmp_path, p.card)
    note = one(row(card, 42), "fcc-cr-weighed")
    assert f"{WHITE} left RCOI-5 at a swap (at 13:06) and was weighed on Quick-Weigh at 13:21" in note.text()
    # The print went on for another 39 minutes: its heading said "Weighed after this print ended".
    assert note.text().strip().startswith("⚠️ Weighed after it came off its toolhead: 0 g filled in"), note.text()
    assert spools_in(note) == [WHITE] and not row(card, 229).all("fcc-cr-weighed")
    assert not card.all("fcc-cr-still-asks"), "a cancelled print always gets its card"


def test_a_weighed_spool_that_never_left_is_not_said_to_have(p, tmp_path):
    """FCC had it wrong, #229 was on it all along, and it went on the scale at that stop. Its row
    said "Weighed while off its head ... #229 left RCOI-5 at a swap"."""
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.at("13:07").swap(229, answer="out_of_date")
    p.at("13:08").weigh(229, 959.92)
    p.at("13:09").tick("PRINTING", 0.42).at("14:00").tick("PRINTING", 0.70).tick("STOPPED", 0.70)
    note = one(row(draw(tmp_path, p.card), 229), "fcc-cr-weighed").text()
    assert "Weighed during this print: only what it printed after that is filled in" in note
    assert f"{SNOW} was weighed on Quick-Weigh at 13:08, during this print" in note
    assert "left RCOI-5" not in note and "off its head" not in note, note


def _changed_later(p, what, sid=229, stood=None):
    """FCC had it wrong, #229 was on RCOI-5 all along, and `sid`'s weight changed as the print went on."""
    p.tick("PRINTING", 0.10).at("13:06").tick("PAUSED", 0.42)
    p.at("13:07").swap(229, answer="out_of_date")
    if stood:
        p.at("13:08").weigh(229, stood)
    p.at("13:09").tick("PRINTING", 0.42).at("13:40").tick("PRINTING", 0.70)
    p.at("13:41")
    if what == "weighed":
        p.weigh(sid, 832.0)
    else:
        p.spool(sid)["used_weight"] = 168.0
    return _finish(p.at("13:42").tick("PRINTING", 0.70))


@pytest.mark.parametrize("what", ["weighed", "typed"])
def test_a_card_for_a_spool_only_weighed_never_says_one_was_changed(p, tmp_path, what):
    """The card was headed "spool changed mid-print", and told of a run-out and a replacement."""
    card = draw(tmp_path, _changed_later(p, what, stood=959.92 if what == "typed" else None).card)
    asks = one(card, "fcc-cr-still-asks")
    why = (f"{SNOW} was weighed on Quick-Weigh at 13:41, while it was on RCOI-5" if what == "weighed" else
           f"{SNOW} changed weight while it was on RCOI-5, and FCC can't tell whether that counted this print")
    assert asks.text() == f"You answered at a change during this print, but FCC still asks: {why}."
    assert asks.parent.text() == asks.text() + (
        "The scale may have counted some of this print's grams already, so nothing is charged yet. Check the grams "
        "marked ⚠️ below, then Confirm. Or Discard.")
    assert f"⚖️ {INDX} — a spool's weight changed mid-print" in card.text()
    assert "spool changed" not in card.text() and "run-out" not in card.text(), card.text()


@pytest.mark.parametrize("what", ["weighed", "typed"])
def test_the_grams_of_one_weighed_while_it_printed_say_when(p, tmp_path, what):
    """They wait alone, and the uncharged-grams card said its spool "changed weight after this print
    ended", three times over."""
    black = "#243 Acme PETG (Black)"
    card = draw(tmp_path, _changed_later(p, what, sid=243).rest)
    assert one(card, "fcc-cr-short-title").text() == f"⚖️ {INDX} — 75.32g held: {black} changed weight during this print"
    assert one(card, "fcc-cr-short-banner").text() == (
        f"FCC held these grams instead of charging them: {black} changed weight while this print ran, and FCC can’t "
        "tell how much of it the scale counted. The grams filled in are all that it printed: change it to what was "
        "printed after that, or to 0 g if the scale counted all of it, then Apply. Or Discard.")
    note = one(card, "fcc-cr-weighed").text()
    assert note.startswith("⚠️ Its weight changed since this print began: check its grams first" + black), note
    assert note.endswith("charge only what it printed after that."), note
    assert "after this print" not in card.text() and "after the print" not in card.text(), card.text()


def test_the_uncharged_grams_card_names_the_spool_that_ran_out(p, tmp_path):
    card = draw(tmp_path, _finish(p.tick("PRINTING", 0.10)).rest)
    why = one(card, "fcc-cr-why")
    assert why.text() == f"{WHITE}'s record hit 0 g on RCOI-5 (archived)" and spools_in(why) == [WHITE]
    assert f"{WHITE} — on RCOI-5 when the print ended (ran out, archived)" in options(card)


def test_a_held_spools_card_names_it_in_its_title_its_words_and_its_line(swapped, tmp_path):
    p = swapped
    p.during = lambda: p.at("15:20").weigh(229, 930.0)
    card = draw(tmp_path, _finish(p).rest)
    assert one(card, "fcc-cr-short-title").text() == f"⚖️ {INDX} — 54.2g held: {SNOW} was weighed after this print"
    assert f"instead of charging them: {SNOW} was weighed on FCC" in one(card, "fcc-cr-short-banner").text()
    assert one(card, "fcc-cr-weighed").text().split("0 g filled in")[1].startswith(f"{SNOW} on RCOI-5 was weighed")
    for cls in ("fcc-cr-short-title", "fcc-cr-short-banner", "fcc-cr-weighed"):
        assert spools_in(one(card, cls)) == [SNOW], cls
    assert options(card)[0] == f"{SNOW} — on RCOI-5 when the print ended"


def test_a_spools_name_is_never_drawn_as_markup(another_at_the_end, tmp_path):
    another_at_the_end["spool_names"]["42"]["name"] = 'Acme <b>"PETG"</b> & co'
    card = draw(tmp_path, another_at_the_end)
    assert '#42 Acme <b>"PETG"</b> & co' in one(card, "fcc-cr-line-note").text()
    line = card.all("fcc-cr-setline")[0]
    assert options(line)[0] == 'this spool: #42 Acme <b>"PETG"</b> & co'
    assert one(line, "fcc-cr-pgrams").attrs["aria-label"] == 'Grams from spool #42 Acme <b>"PETG"</b> & co'
    assert not [n for n in one(card, "fcc-cr-line-note").walk() if n.tag == "b"]


def test_a_card_from_before_reads_as_it_did(another_at_the_end, tmp_path):
    """It names no spool: its words keep the numbers, and its rows say what they have."""
    for k in ("spool_names", "asks_because"):
        del another_at_the_end[k]
    card = draw(tmp_path, another_at_the_end)
    assert one(card, "fcc-cr-line-note").text() == another_at_the_end["unresolved_notes"]["4"]
    assert not card.all("fcc-spool-ref") and not card.all("fcc-cr-still-asks")
    offered = options(row(card, 243))
    assert offered[0] == "this spool: #243 Acme PETG (Black)" and "#300 — on RCOI-5 when the print ended" in offered


# Bootstrap's own boxes, as the page has them.
FORMS = """*{box-sizing:border-box} body{line-height:1.5}
.form-select,.form-control{display:block;width:100%;font:inherit;border:1px solid #888;padding:.25rem .5rem}
.form-select{padding-right:2.25rem}
.input-group{position:relative;display:flex;flex-wrap:wrap;align-items:stretch;width:100%}
.input-group>.form-control{flex:1 1 auto;width:1%;min-width:0}
.input-group-text{display:flex;align-items:center;padding:.25rem .5rem;border:1px solid #888}"""


def show(page, card, w, text):
    """`card` in the real page's window, `w` wide, at `text` times the usual text size."""
    page.set_viewport_size({"width": w, "height": 1300})
    page.set_content(f"<!doctype html><html style='font-size:{16 * text}px'><head><meta charset='utf-8'><style>"
                     f"{BOOTSTRAP_STAND_IN}{FORMS}</style></head><body><div id='toast-container'></div></body></html>")
    page.add_style_tag(content=GLOBAL_CSS.read_text(encoding="utf-8"))
    page.add_script_tag(content=STUBS)
    for name in ("overlay_mount.js", "inv_core.js", "cancel_review.js"):
        page.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    page.evaluate("(card) => { window.__answers['/api/cancel_deduct/pending'] = { pending: [card] };"
                  " window.openCancelReview(); }", card)
    page.wait_for_selector(".fcc-cr-card")


@pytest.mark.parametrize("w,text", [(1600, 1), (1600, 1.35), (390, 1), (390, 1.35)])
def test_no_box_covers_a_name_or_cuts_it(isolated_page, another_at_the_end, w, text):
    """A phone's grams box lay over the spool's name, and "charge to" had no room for one."""
    show(isolated_page, another_at_the_end, w, text)
    seen = isolated_page.evaluate("""() => {
        const card = document.querySelector('.fcc-cr-card').getBoundingClientRect(), out = { over: [], past: [], cut: [], rows: 0 };
        document.querySelectorAll('.fcc-cr-row, .fcc-cr-setline').forEach((row) => {
            out.rows += 1;
            const box = row.querySelector('.input-group').getBoundingClientRect();
            const name = document.createRange(); name.selectNodeContents(row.firstElementChild);
            for (const r of name.getClientRects()) {
                if (r.right > box.left + 1 && r.left < box.right - 1 && r.bottom > box.top + 1 && r.top < box.bottom - 1) out.over.push(row.dataset.sid);
            }
            const pick = row.querySelector('.fcc-cr-pick'), css = getComputedStyle(pick), pen = document.createElement('canvas').getContext('2d');
            pen.font = css.font;
            const room = pick.clientWidth - parseFloat(css.paddingLeft) - parseFloat(css.paddingRight);
            if (pen.measureText(pick.selectedOptions[0].textContent).width > room) out.cut.push(pick.selectedOptions[0].textContent);
        });
        document.querySelectorAll('.fcc-cr-card *').forEach((e) => {
            if (e.getClientRects().length && e.getBoundingClientRect().right > card.right + 1) out.past.push(e.className || e.tagName);
        });
        return out; }""")
    assert (seen["rows"], seen["over"], seen["past"]) == (5, [], []), seen
    assert w == 390 or seen["cut"] == [], seen["cut"]


@pytest.mark.parametrize("text", [1, 1.35])
@pytest.mark.parametrize("kind", ["uncharged", "no spool"])
def test_a_grams_box_shows_its_whole_figure(isolated_page, p, kind, text):
    """One was as wide in every text size, and the largest cut its last digit."""
    show(isolated_page, _finish(p.tick("PRINTING", 0.10)).rest if kind == "uncharged" else empty_heads(p), 1600, text)
    boxes = isolated_page.evaluate("""() => [...document.querySelectorAll('.fcc-cr-pgrams')]
        .map((e) => [e.value, e.scrollWidth - e.clientWidth])""")
    assert [value for value, _over in boxes] == (["46.48"] if kind == "uncharged" else ["84.28", "75.32", "21.9"])
    assert max(over for _value, over in boxes) <= 0, boxes


# --------------------------------------------------------------------------- #
# A spool FCC couldn't read when it charged the print                         #
# --------------------------------------------------------------------------- #

def test_a_spool_fcc_couldnt_read_is_never_said_to_be_without_a_spool(unread, tmp_path):
    card = draw(tmp_path, unread.rest)
    assert one(card, "fcc-cr-short-title").text() == f"⚖️ {INDX} — 30.08g not charged to {WHITE} yet"
    assert one(card, "fcc-cr-short-total").text() == "30.08g uncharged"
    said = one(card, "fcc-cr-short-banner")
    assert said.text() == (f"FCC couldn't read {WHITE} from Spoolman when it charged this print, so its 30.08g weren't "
                           "charged yet: Apply reads it again and charges them. Or Discard if you've already weighed it.")
    assert spools_in(said) == [WHITE]
    mine = row(card, 42)
    assert one(mine, "fcc-cr-unread").text() == "⚠️ couldn't be read"
    assert "none of these grams were written" in one(mine, "fcc-cr-unread").attrs["title"]
    assert "(RCOI-5)" in mine.text() and "capacity unknown" not in mine.text()
    assert "unconfirmed" not in mine.text()
    assert one(mine, "fcc-cr-grams").attrs["value"] == "30.08"


def test_its_grams_are_counted_apart_from_those_with_no_spool(unread, tmp_path):
    """The same card with another head's grams that went to no spool."""
    rest = dict(unread.rest, total_grams=35.08, unresolved_usage={"6": 5.0},
                shortfall_causes={"6": {"why": "no_spool", "toolhead": "RCOI-7"}})
    card = draw(tmp_path, rest)
    assert one(card, "fcc-cr-short-title").text() == (
        f"⚖️ {INDX} — 5g went to no spool; 30.08g not charged to {WHITE} yet")
    banner = one(card, "fcc-cr-short-banner").text()
    assert "but 5g went to no spool." in banner and "so its 30.08g weren't charged yet" in banner


def test_two_such_spools_are_named_together(unread, tmp_path):
    rest = unread.rest
    rest["spools"].append(dict(rest["spools"][0], sid=229, display=SNOW, grams=54.2))
    rest["total_grams"] = 84.28
    card = draw(tmp_path, rest)
    assert one(card, "fcc-cr-short-title").text() == f"⚖️ {INDX} — 84.28g not charged to {WHITE} and {SNOW} yet"
    assert (f"FCC couldn't read {WHITE} and {SNOW} from Spoolman when it charged this print, so their 84.28g weren't "
            "charged yet: Apply reads them again and charges them. Or Discard if you've already weighed them."
            ) == one(card, "fcc-cr-short-banner").text()


def test_one_weighed_since_is_drawn_as_held(unread, tmp_path):
    p = unread
    p.at("15:20").weigh(42, 7.7)
    p.at("15:30")
    assert confirm(f"{JOB}#shortfall", rev=0, updates={"42": 30.08})["held"]
    card = draw(tmp_path, p.rest)
    assert "30.08g held: " in one(card, "fcc-cr-short-title").text()
    assert row(card, 42).all("fcc-cr-weighed") and not card.all("fcc-cr-unread")
    assert "not charged to" not in one(card, "fcc-cr-short-title").text()


def test_one_whose_write_failed_since_is_a_write_to_try_again(unread, tmp_path):
    p = unread
    p.sm.script("PATCH", "/api/v1/spool/42", (500, {"message": "nope"}))
    assert confirm(f"{JOB}#shortfall", rev=0, updates={"42": 30.08})["errors"]
    card = draw(tmp_path, p.rest)
    assert one(card, "fcc-cr-short-title").text() == f"⚖️ {INDX} — 30.08g to retry on {WHITE}"
    assert spools_in(one(card, "fcc-cr-short-banner")) == [WHITE]
    assert not card.all("fcc-cr-unread") and "capacity unknown" not in row(card, 42).text()
