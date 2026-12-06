"""The slicer's "Used filament compensation" (2026-12-04): the 2% check compares like
with like. Offline.

PrusaSlicer 2.9.7 added a printer setting, Used filament compensation
(`used_filament_compensation`): "Multiplier applied to the filament consumption
statistics (length, volume, weight and cost) written into the G-code and shown in the
UI. ... The extrusion moves themselves are not affected." It writes the setting into
every file, as 1 when the printer profile leaves it unset. Prusa's printer profiles set
it from their 2.5.14 bundle on: 0.95 on most current Prusa printers (the XL, MK4 / MK4S,
MK3.5 / MK3.9, Core One and Core One L, their MMU3 versions too), 0.955 on the Core One
INDX (8T and 4T); the MK3S keeps 1, and so do Derek's own printer presets, which don't
hold the setting (all 16 on 2026-12-05, his INDX ones included). Derek's PC took that
bundle with PrusaSlicer 2.9.7 on 2026-11-02 (~17:00 local). A file from one of Prusa's
profiles has a footer that is the slicer's count times the factor, while FCC's walk
counts the moves: every XL print sliced from Prusa's own profile since walked 5.3% over
its footer, and the 2% check (Group 56.2 for a cancel, 65.2 (a) for a finished print)
named its heads each time ("FCC's G-code walk of '/usb/BOW~7671.BGC' came to 9.82g
against the slicer's 9.33g for XL-3 (+5.3%)", prod, 2026-12-04 00:16).

No charge was wrong: a completion charges the footer, and a cancel charges the footer's
grams times the walk's own fraction, where the factor cancels out. measure_filament_usage
now scales its whole-file figure by the file's factor (read from its config block,
`prusalink_api._filament_compensation`), which bgcode_decode appends from a .bgcode's
Slicer-Metadata block when the walk would read a factor other than 1 from it for some
tool (a list, read tool by tool, too), so the walk lands on the footer again, and a real
misread still speaks, saying the figure was scaled (but not for a head the walk saw
nothing of: 0.00g is scaled by nothing). One charge moves: a tool whose whole-file walk
gives it nothing (a file whose moves don't match its footer) is charged in the footer's
units, the factor included. The fix's review (2026-12-05) also found a cancel at some
whole percents cut away from that percent's first marker: test_cancel_cut_at_first_marker.py.

The fixtures are real slices of two 5 mm cubes on T0 and T1, PrusaSlicer 2.9.7 with
Prusa's 2.5.16 bundle: "Original Prusa XL - 5T Input Shaper 0.4 nozzle" (plain and
binary, 0.95) and "Prusa CORE One INDX 8T 0.25 nozzle" (binary, at its 0.955 and at 1).
Their inputs and how to slice them again: the git-ignored
.captures/xlis-compensation-2026-12-04/ and .captures/indx-compensation-2026-12-05/.

Red on 072fee6b (origin/dev): 37 of the 48 cases. The eleven green there: the pins (the
tag scan of both XL fixtures, and the unchanged cancel charge of the plain fixture and of
the made-up file; the binary fixture's is red there, its decoder dropping the setting),
and what was already so: a file at 1 decoded as before (four cases) and the INDX one's
completion quiet, the fallback at 1, and the unreadable cancel's lines. Red on 79f4b272
(the fix before its review): 8 of the 15 cases the review added (a factor of 1 appended,
and the lines' words for a head the walk saw nothing of and for factors that differ).
The independent check after it (2026-12-05 evening) added five. The three where the
setting is a list are red on 072fee6b (its decoder dropped the setting) and on e261fbe3
to 48f39498 (they read a list as one number), and green on 2d5639c9 and 79f4b272, whose
decoder appended any value; the two lists of 1 are red on those two and green
everywhere else (nothing appended, as before).
"""
from __future__ import annotations

import os
import struct
from unittest.mock import patch

import pytest

import app as app_module  # noqa: F401  (registers the routes the deduct imports)
import bgcode_decode
import cancel_fetch_store
import cancel_review_store
import print_deduct
import print_deduct_ledger
import print_file_watch
import prusalink_api
from test_deduct_accuracy_56 import (  # noqa: F401  (logs: a fixture)
    _XL_PM, _cancel_usage, _footer, _gap_lines, logs)

_HERE = os.path.dirname(os.path.abspath(__file__))
_PLAIN = os.path.join(_HERE, "fixtures", "xlis_two_cubes.gcode")
_BINARY = os.path.join(_HERE, "fixtures", "xlis_two_cubes.bgcode")
# The same two cubes on Prusa's own Core One INDX 8T profile (0.955), and the same slice
# with the factor at 1, which is what Derek's own printer presets write.
_INDX = os.path.join(_HERE, "fixtures", "indx_two_cubes.bgcode")
_INDX_COMP1 = os.path.join(_HERE, "fixtures", "indx_two_cubes_comp1.bgcode")
_FILE = "/usb/BOW~7671.BGC"


@pytest.fixture(autouse=True)
def _fresh(tmp_path, monkeypatch):
    print_file_watch.forget()
    monkeypatch.setattr(cancel_review_store, "_STORE_PATH", str(tmp_path / "pending.json"))
    monkeypatch.setattr(cancel_fetch_store, "_STORE_PATH", str(tmp_path / "fetches.json"))
    monkeypatch.setattr(print_deduct_ledger, "_LEDGER_PATH", str(tmp_path / "ledger.json"))
    yield
    print_file_watch.forget()


def _text(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    if bgcode_decode.is_bgcode(raw):
        return bgcode_decode.decode_bgcode(raw)["gcode"]
    return raw.decode("utf-8")


def _config(comp, crlf=False):
    """A config block as PrusaSlicer ends a plain .gcode with it (keys in its order)."""
    block = ("; prusaslicer_config = begin\n"
             "; nozzle_diameter = 0.4,0.4,0.4,0.4,0.4\n"
             "; single_extruder_multi_material = 0\n"
             f"; used_filament_compensation = {comp}\n"
             "; wipe_tower = 1\n"
             "; prusaslicer_config = end\n")
    return block.replace("\n", "\r\n") if crlf else block


def _completion(gcode, pm=_XL_PM):
    with patch.object(print_deduct.locations_db, "get_active_printer_map", return_value=pm), \
         patch.object(prusalink_api, "fetch_cancel_gcode",
                      side_effect=lambda ip, key, fn, f: {"gcode": gcode, "fraction": f}):
        return print_deduct._compute_cancel_usage("XL", _FILE, "J-1", 1.0, "1.2.3.4", "k",
                                                  use_footer=True)


# T0 walks 100 mm, T1 200 mm; their footers are given by each case.
_BODY = "M83\nT0\nG1 X10 E100\nT1\nG1 X20 E200\n"


# --------------------------------------------------------------------------- #
# Real slices                                                                  #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("path", [_PLAIN, _BINARY], ids=["plain", "binary"])
def test_a_real_xl_slice_walks_to_its_footer_once_its_compensation_is_read(path):
    """Both files walked to the footer / 0.95 (84.0865 mm against 79.88, 128.6278 against
    122.20); scaled by the factor their own settings hold, they land on it."""
    measured = prusalink_api.measure_filament_usage(_text(path), [])
    assert measured["footer"] == {0: 0.24, 1: 0.36}
    for tool in (0, 1):
        assert measured["whole"][tool] == pytest.approx(measured["footer"][tool], rel=1e-3), measured
    assert measured["compensation"] == {0: 0.95, 1: 0.95}


@pytest.mark.parametrize("path", [_PLAIN, _BINARY], ids=["plain", "binary"])
def test_a_real_xl_slices_completion_says_nothing(path, logs, monkeypatch):
    """The fixture's heads are under the 0.1 g floor, so the floor is taken away: what
    keeps them quiet is the comparison itself (on the base, +5.3% on both heads)."""
    monkeypatch.setattr(print_deduct, "_PARSE_GAP_MIN_G", 0.0)
    text = _text(path)
    usage, terminal = _completion(text)
    assert terminal is None and usage == {0: 0.24, 1: 0.36}      # the footer's, as ever
    assert _gap_lines(logs) == []


@pytest.mark.parametrize("path", [_PLAIN, _BINARY], ids=["plain", "binary"])
def test_pin_the_real_slices_hold_no_tag_fcc_doesnt_know(path):
    """Pin (green on the base too): the 2.9.7 XL files, and the settings line the
    decoder appends, give the tag scan nothing to say."""
    assert print_file_watch.find_tags(_text(path)) == {"unknown": [], "bare": []}


# --------------------------------------------------------------------------- #
# A real Core One INDX pair: Prusa's 0.955, and the same slice at 1           #
# --------------------------------------------------------------------------- #

def test_a_real_indx_slice_walks_to_its_footer_once_its_compensation_is_read():
    """Prusa's own INDX 8T profile writes 0.955: the walk came to the footer / 0.955
    (+4.7%), as on a print from Prusa's INDX profile."""
    measured = prusalink_api.measure_filament_usage(_text(_INDX), [])
    assert measured["footer"] == {0: 0.15, 1: 0.13}
    for tool in (0, 1):
        assert measured["whole"][tool] == pytest.approx(measured["footer"][tool], rel=1e-3), measured
    assert measured["compensation"] == {0: 0.955, 1: 0.955}


def test_a_real_indx_slice_at_1_decodes_exactly_as_before():
    """The factor at 1, what Derek's own printer presets write (they don't hold the
    setting, and PrusaSlicer 2.9.7 fills in 1): the decoder appends nothing, so the file
    reads as every file did before 2.9.7."""
    text = _text(_INDX_COMP1)
    assert "prusaslicer_config" not in text
    assert text.endswith("; filament used [g] = 0.16, 0.14, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00\n")
    measured = prusalink_api.measure_filament_usage(text, [])
    assert measured["footer"] == {0: 0.16, 1: 0.14} and measured["compensation"] == {}
    for tool in (0, 1):
        assert measured["whole"][tool] == pytest.approx(measured["footer"][tool], rel=1e-3), measured


def test_pin_the_indx_pair_holds_the_same_moves():
    """Pin: the two files differ only in their footers and the 0.955 file's setting, so
    whatever differs in their charges comes from the footer."""
    scaled, plain = _text(_INDX), _text(_INDX_COMP1)
    footer = "\n; filament used [mm] ="
    assert scaled[:scaled.index(footer)] == plain[:plain.index(footer)]
    assert scaled.endswith("; prusaslicer_config = begin\n; used_filament_compensation = 0.955\n"
                           "; prusaslicer_config = end\n")


@pytest.mark.parametrize("path, footer", [(_INDX, {0: 0.15, 1: 0.13}), (_INDX_COMP1, {0: 0.16, 1: 0.14})],
                         ids=["0.955", "1"])
def test_a_real_indx_slices_completion_says_nothing(path, footer, logs, monkeypatch):
    monkeypatch.setattr(print_deduct, "_PARSE_GAP_MIN_G", 0.0)
    usage, terminal = _completion(_text(path))
    assert terminal is None and usage == footer
    assert _gap_lines(logs) == []


def test_pin_the_compensation_changes_no_cancel_charge_of_a_real_indx_file():
    """The 0.955 file, and the same text with the factor written as 1.000 (the same
    length, so each cut lands on the same byte), are charged the same at every whole
    percent, cut where the printer's progress puts it."""
    with open(_INDX, "rb") as fh:
        decoded = bgcode_decode.decode_bgcode(fh.read())
    text = decoded["gcode"]
    plain = text.replace("used_filament_compensation = 0.955", "used_filament_compensation = 1.000")
    assert plain != text and len(plain) == len(text)
    assert prusalink_api._filament_compensation(plain, [0, 1]) == {}
    cuts = [bgcode_decode.progress_to_decoded_fraction(decoded, k / 100) for k in range(1, 100)]
    assert (prusalink_api.measure_filament_usage(text, cuts)["partials"]
            == prusalink_api.measure_filament_usage(plain, cuts)["partials"])


# --------------------------------------------------------------------------- #
# The 2% check                                                                 #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("comp, footer", [("0.95", [95, 190]), ("0.955", [95.5, 191])],
                         ids=["xl-0.95", "indx-0.955"])
def test_a_compensated_finished_print_says_nothing_and_without_the_setting_it_still_speaks(
        comp, footer, logs):
    usage, terminal = _completion(_BODY + _footer(footer, footer) + _config(comp))
    assert terminal is None and usage == {0: footer[0], 1: footer[1]}
    assert _gap_lines(logs) == []
    # The same moves and footer with no such setting: a walk over its footer, said.
    _completion(_BODY + _footer(footer, footer))
    lines = [m for m, a in _gap_lines(logs)]
    assert len(lines) == 1 and "for XL-1 (+" in lines[0] and "for XL-2 (+" in lines[0], lines
    assert "compensation" not in lines[0], lines


def test_a_compensated_file_fcc_misreads_still_speaks_and_says_the_figure_was_scaled(logs):
    """T0 walks 110 mm: times 0.95, 104.5 against the footer's 95 (+10%). T1 lands."""
    g = "M83\nT0\nG1 X10 E110\nT1\nG1 X20 E200\n" + _footer([95, 190], [95, 190]) + _config("0.95")
    usage, terminal = _completion(g)
    assert terminal is None and usage == {0: 95.0, 1: 190.0}
    assert [(m, a[0]) for m, a in _gap_lines(logs)] == [(
        "⚠️ XL: FCC's G-code walk of '/usb/BOW~7671.BGC', times the file's Used filament compensation "
        "(0.95), came to 104.50g against the slicer's 95.00g for XL-1 (+10.0%). This finished print "
        "was charged the slicer's figures, so its charge stands, but FCC reads this file differently "
        "from the slicer: a cancelled print like it would be charged wrong.", "WARNING")]


def test_a_cancels_line_says_the_figure_was_scaled_too(logs):
    g = "M83\nT0\nG1 X10 E110\nT1\nG1 X20 E200\n" + _footer([95, 190], [95, 190]) + _config("0.95")
    usage, terminal = _cancel_usage(g, 1.0, _XL_PM, filename=_FILE)
    assert terminal is None and usage == {0: 95.0, 1: 190.0}
    assert [m for m, a in _gap_lines(logs)] == [
        "⚠️ XL XL-1: FCC's G-code walk of '/usb/BOW~7671.BGC', times the file's Used filament "
        "compensation (0.95), came to 104.50g for this head against the slicer's 95.00g (+10.0%). The "
        "cancel charge is scaled to the slicer's figure, but a gap over 2% means FCC may be misreading "
        "this file."]


def test_a_cancel_whose_moves_fcc_cant_read_names_no_factor(logs):
    """0.00g is scaled by nothing, so a line for a head the walk saw nothing of names no
    factor (2026-12-05 review)."""
    g = "M83\nT0\nG1 X1\n" + _footer([95, 190], [95, 190]) + _config("0.95")
    usage, terminal = _cancel_usage(g, 0.5, _XL_PM, filename=_FILE)
    assert usage is None and terminal["reason"] == "unreadable_moves"
    assert [m for m, a in _gap_lines(logs)] == [
        "⚠️ XL XL-1: FCC's G-code walk of '/usb/BOW~7671.BGC' came to 0.00g for this head against the "
        "slicer's 95.00g (-100.0%). Nothing was charged from this file: FCC can't read its moves.",
        "⚠️ XL XL-2: FCC's G-code walk of '/usb/BOW~7671.BGC' came to 0.00g for this head against the "
        "slicer's 190.00g (-100.0%). Nothing was charged from this file: FCC can't read its moves."]


def test_a_finished_prints_line_names_no_factor_for_a_head_the_walk_saw_nothing_of(logs):
    """T0 lands on its footer (100 mm times 0.95); T1 walks to nothing."""
    g = "M83\nT0\nG1 X10 E100\n" + _footer([95, 190], [95, 190]) + _config("0.95")
    usage, terminal = _completion(g)
    assert terminal is None and usage == {0: 95.0, 1: 190.0}
    assert [m for m, a in _gap_lines(logs)] == [
        "⚠️ XL: FCC's G-code walk of '/usb/BOW~7671.BGC' came to 0.00g against the slicer's 190.00g "
        "for XL-2 (-100.0%). This finished print was charged the slicer's figures, so its charge stands, "
        "but FCC reads this file differently from the slicer: a cancelled print like it would charge "
        "XL-2 nothing."]


def test_heads_whose_factors_differ_are_named_with_theirs(logs):
    """PrusaSlicer writes one number, but the reader takes a list tool by tool: "0.95,1"
    scales T0's figure and not T1's, and the line says which."""
    g = "M83\nT0\nG1 X10 E110\nT1\nG1 X20 E220\n" + _footer([95, 200], [95, 200]) + _config("0.95,1")
    usage, terminal = _completion(g)
    assert terminal is None and usage == {0: 95.0, 1: 200.0}
    assert [m for m, a in _gap_lines(logs)] == [
        "⚠️ XL: FCC's G-code walk of '/usb/BOW~7671.BGC', times the file's Used filament compensation "
        "(0.95 for XL-1 and 1 for XL-2), came to 104.50g against the slicer's 95.00g for XL-1 (+10.0%) "
        "and 220.00g against 200.00g for XL-2 (+10.0%). This finished print was charged the slicer's "
        "figures, so its charge stands, but FCC reads this file differently from the slicer: a "
        "cancelled print like it would be charged wrong."]


@pytest.mark.parametrize("comp, want", [("1", 20.0), ("0.95", 19.0)], ids=["1", "0.95"])
def test_a_tool_the_whole_walk_gives_nothing_is_charged_in_the_footers_units(comp, want, logs):
    """The walk's one fallback: a tool whose whole-file walk gives it nothing is charged
    mm times the footer's g/mm, times the factor, as the footer is. The review's file: an
    MMU print whose footer names only T1, its first moves made before any T; a cut before
    its 'T0' folds them onto T1, which the whole walk, having seen T0, gives nothing."""
    mmu = ("; prusaslicer_config = begin\n; extra_loading_move = 0\n; nozzle_diameter = 0.4,0.4\n"
           "; parking_pos_retraction = 0\n; single_extruder_multi_material = 1\n"
           f"; used_filament_compensation = {comp}\n; wipe_tower = 1\n; prusaslicer_config = end\n")
    g = "M83\nG1 X1 E10\nG1 X2 E10\nT0\nG1 X3 E10\n" + _footer([0, 50], [0, 50]) + mmu
    cut = (len("M83\nG1 X1 E10\nG1 X2 E10\n") + 1) / len(g.encode())
    assert prusalink_api.measure_filament_usage(g, [cut])["partials"] == [{1: want}]
    usage, terminal = _cancel_usage(g, cut, _XL_PM, filename=_FILE)
    assert terminal is None and usage == {1: want}


@pytest.mark.parametrize("path", [_PLAIN, _BINARY, None], ids=["real-plain", "real-binary", "made-up"])
def test_pin_the_compensation_changes_no_cancel_charge(path, logs):
    """Pin (green on the base too, but for the binary fixture, whose decoded text had no
    setting to rewrite there): a cut's charge is the footer's grams times the walk's own
    fraction, so the same file with the factor written as 1.00 (the same length, so every
    cut lands on the same byte) is charged exactly the same at every cut."""
    text = _text(path) if path else _BODY + _footer([95, 190], [95, 190]) + _config("0.95")
    plain = text.replace("used_filament_compensation = 0.95", "used_filament_compensation = 1.00")
    assert plain != text and len(plain) == len(text)
    cuts = [0.05, 0.2, 0.35, 0.5, 0.65, 0.8, 0.95, 1.0]
    assert (prusalink_api.measure_filament_usage(text, cuts)["partials"]
            == prusalink_api.measure_filament_usage(plain, cuts)["partials"])
    for f in (0.3, 0.6, 1.0):
        assert _cancel_usage(text, f, _XL_PM) == _cancel_usage(plain, f, _XL_PM)


# --------------------------------------------------------------------------- #
# The .bgcode decoder carries the setting over                                 #
# --------------------------------------------------------------------------- #

def _block(btype, payload, enc=0):
    return struct.pack("<HHI", btype, 0, len(payload)) + struct.pack("<H", enc) + payload


def _bgcode(slicer_meta, body=_BODY):
    header = b"GCDE" + struct.pack("<I", 1) + struct.pack("<H", 0)
    print_meta = b"filament used [mm] = 95, 190\nfilament used [g] = 95, 190\n"
    return header + _block(2, slicer_meta) + _block(4, print_meta) + _block(1, body.encode())


_XL_META = (b"nozzle_diameter=0.4,0.4,0.4,0.4,0.4\nsingle_extruder_multi_material=0\n"
            b"used_filament_compensation=0.95\nwipe_tower=1\n")
_MMU_META = (b"extra_loading_move=-52\nnozzle_diameter=0.4,0.4,0.4\nparking_pos_retraction=84\n"
             b"single_extruder_multi_material=1\nused_filament_compensation=0.95\nwipe_tower=1\n")


def test_decode_appends_a_compensation_other_than_1_for_any_print():
    g = bgcode_decode.decode_bgcode(_bgcode(_XL_META))["gcode"]
    assert g == (_BODY + "\n; filament used [mm] = 95, 190\n; filament used [g] = 95, 190\n"
                 "; prusaslicer_config = begin\n; used_filament_compensation = 0.95\n"
                 "; prusaslicer_config = end\n")
    assert prusalink_api._mmu_rule(g) is None                    # no MMU print for it
    measured = prusalink_api.measure_filament_usage(g, [])
    assert measured["whole"] == {0: pytest.approx(95.0), 1: pytest.approx(190.0)}
    assert measured["compensation"] == {0: 0.95, 1: 0.95}


def test_decode_puts_an_mmu_prints_compensation_after_its_settings():
    g = bgcode_decode.decode_bgcode(_bgcode(_MMU_META))["gcode"]
    assert g.endswith(
        "; prusaslicer_config = begin\n"
        "; single_extruder_multi_material = 1\n; wipe_tower = 1\n; parking_pos_retraction = 84\n"
        "; extra_loading_move = -52\n; nozzle_diameter = 0.4,0.4,0.4\n"
        "; used_filament_compensation = 0.95\n"
        "; prusaslicer_config = end\n"), g[-400:]
    assert prusalink_api._mmu_rule(g) == (84.0, -52.0)
    assert prusalink_api._filament_compensation(g, [0, 1]) == {0: 0.95, 1: 0.95}


def test_decode_reads_the_compensation_from_a_crlf_block():
    g = bgcode_decode.decode_bgcode(_bgcode(_XL_META.replace(b"\n", b"\r\n")))["gcode"]
    assert g.endswith("; used_filament_compensation = 0.95\n; prusaslicer_config = end\n"), g[-200:]
    assert prusalink_api._filament_compensation(g, [0, 1]) == {0: 0.95, 1: 0.95}


@pytest.mark.parametrize("value", [b"1", b"1.0", b"1.000", b"abc", b"1,1", b"abc,1"],
                         ids=["1", "1.0", "1.000", "not-a-number", "a-list-of-1", "a-list-of-1-and-a-word"])
def test_decode_appends_nothing_for_a_factor_of_1(value):
    """PrusaSlicer 2.9.7 writes the setting into every file, as 1 when the profile leaves
    it unset (Derek's own printer presets all do), and a value that isn't a number gives
    the walk no factor either: such a file decodes exactly as before 2.9.7, and an MMU
    print's block holds its own settings only (2026-12-05 review)."""
    setting = b"used_filament_compensation=0.95"
    g = bgcode_decode.decode_bgcode(_bgcode(_XL_META.replace(setting, setting[:-4] + value)))["gcode"]
    assert g == _BODY + "\n; filament used [mm] = 95, 190\n; filament used [g] = 95, 190\n"
    g = bgcode_decode.decode_bgcode(_bgcode(_MMU_META.replace(setting, setting[:-4] + value)))["gcode"]
    assert g.endswith(
        "; prusaslicer_config = begin\n"
        "; single_extruder_multi_material = 1\n; wipe_tower = 1\n; parking_pos_retraction = 84\n"
        "; extra_loading_move = -52\n; nozzle_diameter = 0.4,0.4,0.4\n"
        "; prusaslicer_config = end\n"), g[-400:]


@pytest.mark.parametrize("value, want", [
    (b"0.95,0.95,0.95,0.95,0.95", {0: 0.95, 1: 0.95}),
    (b"1,0.95,1,1,1", {1: 0.95}),
    (b"0.95,abc", {0: 0.95}),
], ids=["a-list", "one-tool-of-a-list", "a-list-with-a-word"])
def test_decode_appends_a_list_the_walk_would_read(value, want):
    """The walk reads a list tool by tool (prusalink_api._filament_compensation), so the
    decoder appends the setting whenever the walk would read a factor other than 1 from
    it. It read the value as one number, and a list gave the walk nothing, so the 2%
    check would have named the heads (2026-12-05 review; every file on hand writes one
    value, so a list is only what the reader allows)."""
    setting = b"used_filament_compensation=0.95"
    g = bgcode_decode.decode_bgcode(_bgcode(_XL_META.replace(setting, setting[:-4] + value)))["gcode"]
    assert g.endswith(f"; used_filament_compensation = {value.decode()}\n"
                      "; prusaslicer_config = end\n"), g[-200:]
    assert prusalink_api._filament_compensation(g, [0, 1]) == want


# --------------------------------------------------------------------------- #
# How the setting is read                                                      #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("value, tools, want", [
    ("0.95", [0, 1], {0: 0.95, 1: 0.95}),             # one value is every tool's
    ("0.955", [0, 1, 2, 3], {0: 0.955, 1: 0.955, 2: 0.955, 3: 0.955}),
    ("1", [0, 1], {}),                                 # 2.9.7's default: no factor
    ("1.00", [0, 1], {}),
    ("0.95,0.9", [0, 1], {0: 0.95, 1: 0.9}),          # a list, tool by tool
    ("0.95, 1", [0, 1], {0: 0.95}),
    ("0.95,0.9", [0, 1, 2], {0: 0.95, 1: 0.9}),       # a tool past the list: none
    ("0.95,abc", [0, 1], {0: 0.95}),
    ("1.05", [0], {0: 1.05}),                          # a printer that over-extrudes
    ("abc", [0, 1], {}),
    ("", [0, 1], {}),
    ("0", [0, 1], {}),
    ("-0.95", [0, 1], {}),
    ("nan", [0, 1], {}),
    ("inf", [0, 1], {}),
    ("1e400", [0, 1], {}),
])
def test_how_the_setting_is_read(value, tools, want):
    text = _BODY + _footer([95, 190], [95, 190]) + _config(value)
    assert prusalink_api._filament_compensation(text, tools) == want
    assert prusalink_api._filament_compensation(text.replace("\n", "\r\n"), tools) == want


def test_the_setting_is_read_only_from_the_config_block():
    footer = _footer([95, 190], [95, 190])
    # A line of the body is no setting: no config block at all.
    body_line = _BODY + "; used_filament_compensation = 0.5\n" + footer
    assert prusalink_api._filament_compensation(body_line, [0, 1]) == {}
    # Nor with a block after it that doesn't hold the setting.
    no_line = _config("0.95").replace("; used_filament_compensation = 0.95\n", "")
    assert prusalink_api._filament_compensation(body_line + no_line, [0, 1]) == {}
    # The words inside another setting's value (a start G-code keeps its lines on one
    # line, written as \n) are no setting either; the block's own line is read.
    held = "; start_gcode = M17\\n; used_filament_compensation = 0.5\\nG28\n"
    with_start = _config("0.95").replace("; wipe_tower = 1\n", held + "; wipe_tower = 1\n")
    assert prusalink_api._filament_compensation(footer + with_start, [0, 1]) == {0: 0.95, 1: 0.95}
    only_held = with_start.replace("; used_filament_compensation = 0.95\n", "")
    assert prusalink_api._filament_compensation(footer + only_held, [0, 1]) == {}
    # A file without the setting walks as it always did: whole unscaled, no factor.
    measured = prusalink_api.measure_filament_usage(_BODY + footer, [])
    assert measured["whole"] == {0: 100.0, 1: 200.0} and measured["compensation"] == {}
