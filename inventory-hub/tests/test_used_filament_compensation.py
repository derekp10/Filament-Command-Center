"""The slicer's "Used filament compensation" (2026-12-04): the 2% check compares like
with like. Offline.

PrusaSlicer 2.9.7 added a printer setting, Used filament compensation
(`used_filament_compensation`): "Multiplier applied to the filament consumption
statistics (length, volume, weight and cost) written into the G-code and shown in the
UI. ... The extrusion moves themselves are not affected." Prusa's profile bundle 2.5.14
on sets it to 0.95 on the XL (and the MK4 and the Core One HF0.4 printers) and to 0.955
on the Core One INDX 8T (his INDX's profile); Derek's PC took that bundle with
PrusaSlicer 2.9.7 on 2026-11-02 (~17:00 local). So the footer is the slicer's count times 0.95, while FCC's walk counts the
moves: every XL print sliced since walked 5.3% over its footer, and the 2% check (Group
56.2 for a cancel, 65.2 (a) for a finished print) named its heads each time ("FCC's
G-code walk of '/usb/BOW~7671.BGC' came to 9.82g against the slicer's 9.33g for XL-3
(+5.3%)", prod, 2026-12-04 00:16).

No charge was wrong, and none changes here: a completion charges the footer, and a
cancel charges the footer's grams times the walk's own fraction, where the factor
cancels out. measure_filament_usage now scales its whole-file figure by the file's
factor (read from its config block, `prusalink_api._filament_compensation`), which
bgcode_decode appends from a .bgcode's Slicer-Metadata block for every print that has
it, so the walk lands on the footer again, and a real misread still speaks, saying the
figure was scaled.

The two fixtures are real slices of two 5 mm cubes on T0 and T1, PrusaSlicer 2.9.7 with
Prusa's 2.5.16 bundle, "Original Prusa XL - 5T Input Shaper 0.4 nozzle" (their inputs
and how to slice them again: the git-ignored .captures/xlis-compensation-2026-12-04/).

Red on 072fee6b (origin/dev): 29 of the 33 cases. The four green there are pins: the
tag scan of both fixtures, and the unchanged cancel charge of the plain fixture and of
the made-up file (the binary fixture's is red there, its decoder dropping the setting).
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


def test_decode_appends_the_compensation_for_any_print_that_has_it():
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
