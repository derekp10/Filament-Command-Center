"""Group 66.10 review (A1 / A2): a Prusament total correction's keep is said by what FCC's
last weighing of the spool really was, and Edit Spool tells the server whether its reading
was a scale reading.

The server starts on keeping the grams left only after a scale reading whose grams left
still stand (routes_scan._pm_keep_basis, "scale"), and says why it chose in `keep.basis`:
"typed" (its weight was last edited by hand: Set Used, or a reading saved with its empty
weight skipped), "moved" (its grams left changed after it was weighed, in a way FCC can't
place) or "none". The page said "Chosen because FCC has no weighing of it on record." for
a keep of the used grams with no stamp, and nothing for one with a stamp that wasn't a
scale reading, which read as if a weighing had been passed over. Edit Spool's Weigh from
Scale sent `used_based_on: {mode: "reading"}` for Set Used and for a skipped empty weight
alike, so FCC stamped a typed figure as a scale reading.

The words under node (run_js, the real inv_core.js); the wizard's flag in Group 54.5's
harness (the real inv_wizard.js in `isolated_page`). Both run under --offline. Base proof:
on 923015db 10 of the 13 cases fail; the 3 guards pass (they hold what stays: the scale
words, from this FCC and an older one, and no why for a keep made only because the other
can't be).

The check of the review's fixes, its round 3 (v1-N1): a scale reading over the spool's total,
which the window saves as full, has its own words ("capped"), and Edit Spool's Save says what
the scale read (`used_based_on.read`) so FCC's stamp keeps it. Those cases fail on 4d868f6d
but for the guards.
"""
from __future__ import annotations

import copy
import json
import re

import pytest

from test_core1_return_ejectall_js import NODE, run_js
from test_wizard_label_status_58_5 import _save
from test_wizard_native_clear_54_5 import EDIT, _open_edit_used, wiz  # noqa: F401  (the fixture)

needs_node = pytest.mark.skipif(NODE is None, reason="node is not on PATH")

KEEP = {"default": "used", "weighed": None, "basis": "none",
        "used": {"used": 300.0, "left": 765.0, "blocked": None},
        "left": {"used": 365.0, "left": 700.0, "blocked": None}}
STAMP = {"at": 1763600000, "how": "the Quick-Weigh", "scale": True, "left": 700.0}


def _words(tmp_path, keep):
    res = run_js(tmp_path, ["inv_core.js"], f"""
const keep = {json.dumps(keep)};
return {{ out: (typeof window.fccPrusaKeepWords === 'function')
    ? window.fccPrusaKeepWords(keep, (g) => String(g) + ' g') : null }};
""")
    assert res["unhandled"] == []
    assert res["out"] is not None
    return res["out"]


def _keep(**over):
    keep = copy.deepcopy(KEEP)
    keep.update(over)
    return keep


DATE = r"\([^()]+\)"   # the stamp's day, as the browser writes it


@needs_node
def test_a_typed_weight_says_it_was_edited_by_hand(tmp_path):
    out = _words(tmp_path, _keep(basis="typed", weighed=dict(STAMP, scale=False, left=None)))
    assert out["pick"] == "used"
    assert re.fullmatch(r"Chosen because its weight was last edited by hand, on the Quick-Weigh "
                        + DATE + r", not read off a scale\.", out["why"]), out


@needs_node
def test_a_typed_weight_with_no_day_says_where(tmp_path):
    out = _words(tmp_path, _keep(basis="typed", weighed={"how": "Edit Spool", "scale": False}))
    assert out["why"] == "Chosen because its weight was last edited by hand, on Edit Spool, not read off a scale.", out


@needs_node
def test_grams_left_changed_since_the_weighing_says_so(tmp_path):
    out = _words(tmp_path, _keep(basis="moved", weighed=STAMP))
    assert re.fullmatch(r"Chosen because its grams left changed after it was weighed on the Quick-Weigh "
                        + DATE + r", in a way FCC can't place\.", out["why"]), out


@pytest.mark.parametrize("basis", ["none", None], ids=["none", "an older FCC's answer"])
@needs_node
def test_no_scale_reading_on_record(tmp_path, basis):
    keep = _keep(weighed=None)
    if basis is None:
        keep.pop("basis")
    assert _words(tmp_path, keep)["why"] == "Chosen because FCC has no scale reading of it on record."


@pytest.mark.parametrize("basis", ["scale", None], ids=["scale (guard)", "an older FCC's answer (guard)"])
@needs_node
def test_a_scale_reading_starts_on_the_grams_left(tmp_path, basis):
    """Guard for both: the words of a keep-left after a scale reading stay as they were."""
    keep = _keep(default="left", weighed=STAMP, basis=basis)
    if basis is None:
        keep.pop("basis")
    out = _words(tmp_path, keep)
    assert out["pick"] == "left"
    assert re.fullmatch(r"Chosen because it was weighed on the Quick-Weigh " + DATE
                        + r", so its grams left came from the scale\.", out["why"]), out


@needs_node
def test_a_keep_made_only_because_the_other_cant_be_says_no_why(tmp_path):
    """Guard: the greyed-out keep says its own reason, so the one left gives none."""
    blocked = "Its record has only 0.5 g left on it, too little to keep."
    out = _words(tmp_path, _keep(basis="scale", weighed=STAMP,
                                 left={"used": None, "left": 0.5, "blocked": blocked}))
    assert out["pick"] == "used" and out["why"] == "", out
    out = _words(tmp_path, _keep(default="left", basis="none",
                                 used={"used": 300.0, "left": None, "blocked": "Keeping it leaves nothing."}))
    assert out["pick"] == "left" and out["why"] == "", out


# --- Edit Spool's Weigh from Scale says whether its reading was a scale reading ---------

def _weigh(page, payload):
    """The wizard's Weigh from Scale, its window stood in for, answered with `payload`."""
    page.evaluate("""() => { window.WeightEntry = { openModal: (o) => { window.__weOpts = o; } };
                             window.wizardOpenWeightEntry(); }""")
    page.evaluate("(p) => window.__weOpts.onSubmit(p)", payload)


READING = {"used_weight": 130.0, "remaining": 870.0, "empty_spool_weight": 196.0,
           "derived_initial": None, "typed_tare": None, "tare_skipped": False}


@pytest.mark.parametrize("mode,skipped,scale", [
    ("gross", False, True),
    ("net", False, True),
    ("set_used", False, False),
    ("net", True, False),      # a Gross reading whose empty weight was skipped is saved as Net
], ids=["gross", "net", "set used", "empty weight skipped"])
def test_the_save_says_whether_the_reading_was_a_scale_reading(wiz, mode, skipped, scale):  # noqa: F811
    _open_edit_used(wiz, 100.37)
    _weigh(wiz, dict(READING, mode=mode, tare_skipped=skipped))
    body = _save(wiz, EDIT)
    assert body["spool_data"]["used_weight"] == 130, body
    assert body.get("used_based_on") == {"mode": "reading", "scale": scale}, body.get("used_based_on")


def test_a_reading_of_a_spool_with_no_net_says_it_was_a_scale_reading(wiz):  # noqa: F811
    """The window's unknown-net path records what is on the spool as its whole."""
    _open_edit_used(wiz, 100.37)
    _weigh(wiz, dict(READING, mode="gross", used_weight=0.0, remaining=870.0, derived_initial=870.0))
    body = _save(wiz, EDIT)
    assert body["spool_data"]["used_weight"] == 0, body
    assert body.get("used_based_on") == {"mode": "reading", "scale": True}, body.get("used_based_on")


# --- The check of the review's fixes, its round 3 (v1-N1): a reading over the total --------

@needs_node
def test_a_reading_over_the_total_says_so(tmp_path):
    """RED on 4d868f6d: no words."""
    out = _words(tmp_path, _keep(basis="capped", weighed=dict(STAMP, left=1000.0, read=1012.0)))
    assert out["pick"] == "used"
    assert re.fullmatch(r"Chosen because the scale read more than its total when it was weighed on the "
                        r"Quick-Weigh " + DATE + r", so FCC could only record it as full\.", out["why"]), out


OVER = dict(READING, used_weight=0.0, remaining=1000.0, capped="low")


@pytest.mark.parametrize("mode,value", [("gross", 1208.0), ("net", 1012.0)], ids=["gross", "net"])
def test_a_reading_over_the_total_tells_the_save_what_the_scale_read(wiz, mode, value):  # noqa: F811
    """1012 g on the scale (1208 g gross less its 196 g empty weight), more than the spool's
    total, so the window saves it as full (nothing used); the Save says what the scale read,
    which FCC's stamp keeps. RED on 4d868f6d: it said nothing of it."""
    _open_edit_used(wiz, 100.37)
    _weigh(wiz, dict(OVER, mode=mode, value=value))
    body = _save(wiz, EDIT)
    assert body["spool_data"]["used_weight"] == 0, body
    assert body.get("used_based_on") == {"mode": "reading", "scale": True, "read": 1012.0}, body.get("used_based_on")


@pytest.mark.parametrize("payload", [
    dict(READING, mode="gross", value=150.0, used_weight=1000.0, remaining=0.0, capped="high"),
    dict(OVER, mode="set_used", value=-5.0),
    dict(OVER, mode="net", value=1012.0, tare_skipped=True),
    dict(READING, mode="gross", value=1066.0),
], ids=["under an empty spool", "set used", "empty weight skipped", "within the total"])
def test_a_reading_its_total_didnt_cap_says_nothing_of_it(wiz, payload):  # noqa: F811
    """Guard."""
    _open_edit_used(wiz, 100.37)
    _weigh(wiz, payload)
    body = _save(wiz, EDIT)
    assert "read" not in (body.get("used_based_on") or {}), body.get("used_based_on")


# --- Picture walk (Derek, 2026-12-06, walk 1): the pick's own line (`said`) ------------------
# "Only FCC's pick (Recommended)": the screens show the keep FCC picked as one plain line
# saying what it keeps and why, and "Change how…" shows the two keeps above. RED on <base>:
# the helper had no `said`.

PICK = "Keeps its 300 g used, so 765 g left"


@pytest.mark.parametrize("basis,stamp,because", [
    ("none", None, "FCC has no scale reading of it on record"),
    (None, None, "FCC has no scale reading of it on record"),
    ("typed", dict(STAMP, scale=False, left=None), "its weight was last edited by hand, not read off a scale"),
    ("moved", STAMP, "its grams left changed after it was weighed, in a way FCC can't place"),
    ("capped", dict(STAMP, left=1000.0, read=1012.0),
     "the scale read more than its total, so FCC could only record it as full"),
], ids=["none", "an older FCC's answer", "typed", "moved", "capped"])
@needs_node
def test_a_kept_used_weight_says_what_it_keeps_and_why(tmp_path, basis, stamp, because):
    keep = _keep(weighed=stamp, basis=basis)
    if basis is None:
        keep.pop("basis")
    out = _words(tmp_path, keep)
    assert out.get("said") == f"{PICK} ({because}).", out


@needs_node
def test_kept_grams_left_say_the_scale_and_its_day(tmp_path):
    out = _words(tmp_path, _keep(default="left", basis="scale", weighed=STAMP))
    assert re.fullmatch(r"Keeps its 700 g left, so 365 g used \(weighed on the scale, [^()]+\)\.",
                        out.get("said") or ""), out
    out = _words(tmp_path, _keep(default="left", basis="scale", weighed={"how": "the Quick-Weigh"}))
    assert out.get("said") == "Keeps its 700 g left, so 365 g used (weighed on the scale).", out


@needs_node
def test_a_pick_the_other_keep_cant_make_says_the_others_reason(tmp_path):
    blocked = "Its record has only 0.5 g left on it, too little to keep."
    out = _words(tmp_path, _keep(basis="scale", weighed=STAMP,
                                 left={"used": None, "left": 0.5, "blocked": blocked}))
    assert out.get("said") == f"{PICK}. {blocked}", out
    out = _words(tmp_path, _keep(default="left", basis="none",
                                 used={"used": 300.0, "left": None, "blocked": "Keeping it leaves nothing."}))
    assert out.get("said") == "Keeps its 700 g left, so 365 g used. Keeping it leaves nothing.", out


@needs_node
def test_a_pick_that_cant_be_made_says_nothing_so_both_keeps_show(tmp_path):
    out = _words(tmp_path, _keep(used={"used": 300.0, "left": None, "blocked": "Keeping it leaves nothing."}))
    assert out.get("said") == "", out
    assert "said" in out
