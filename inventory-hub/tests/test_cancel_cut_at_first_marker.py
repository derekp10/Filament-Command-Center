"""A cancel at a whole percent is cut where that percent begins (2026-12-05). Offline.

The printer reports a print's progress as the M73 P value it ran last, so a print
cancelled at 14% is somewhere between its first `M73 P14` and its first `M73 P15`.
FCC cuts a cancelled .bgcode print at the first marker of the percent it reached
(bgcode_decode.progress_to_decoded_fraction), and charges what the print had surely
pushed out by then. Two floating-point slips moved that cut:

- `p * 100` isn't always the whole percent: 0.07 * 100 is 7.000000000000001, and
  0.29 * 100 is 28.999999999999996. Over it (7, 14, 28, 55 and 56), the interpolation
  ran past every marker of that percent (PrusaSlicer writes one each time the minutes
  left change) and cut at its LAST one, near the end of that percent's stretch; under it
  (29, 57 and 58), one byte before the first one. On 14 of Derek's real print files (the
  INDX, Core One and XL prints in the git-ignored .captures), a cancel at those five
  percents was charged about 1% of the print more than at any other percent (0.7% to
  1.8%; 2.59 g on a 147 g print); the slip under the percent lost a line.
- A fraction handed over as byte / length can come back a hair under that byte
  (3940 / 30815 * 30815 = 3939.9999999999995), and measure_filament_usage's floor cut
  one line short. So did pushed_before's (whether a cancel inside an MMU print's first
  load pushed anything out, which words its line uses), with the same floor of its own.

All three round first now (to the millionth; the two cuts through one helper,
prusalink_api._cut_byte), and every whole percent is cut at its first
marker, as 94 of them always were. The 2026-06-12 scale check (51% and 76%) was made at
two such percents. Found by the review of the Used filament compensation fix (its
appended setting changed the decoded length, and so which cuts slipped).

Red on 79f4b272 and on 072fee6b (origin/dev): all four cases; the fourth, pushed_before's
cut, on e4034e47 too.
"""
from __future__ import annotations

import os
import re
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
from test_deduct_accuracy_56 import _XL_PM, _footer, logs  # noqa: F401  (logs: a fixture)

_HERE = os.path.dirname(os.path.abspath(__file__))
_INDX = os.path.join(_HERE, "fixtures", "indx_two_cubes.bgcode")


@pytest.fixture(autouse=True)
def _fresh(tmp_path, monkeypatch):
    print_file_watch.forget()
    monkeypatch.setattr(cancel_review_store, "_STORE_PATH", str(tmp_path / "pending.json"))
    monkeypatch.setattr(cancel_fetch_store, "_STORE_PATH", str(tmp_path / "fetches.json"))
    monkeypatch.setattr(print_deduct_ledger, "_LEDGER_PATH", str(tmp_path / "ledger.json"))
    yield
    print_file_watch.forget()


def _block(btype, payload):
    return struct.pack("<HHI", btype, 0, len(payload)) + struct.pack("<H", 0) + payload


def _bgcode(body, mm, g):
    """A .bgcode as PrusaSlicer lays one out: its settings, its print metadata (the
    footer), then its G-code; no compression, so the test needs no encoder."""
    header = b"GCDE" + struct.pack("<I", 1) + struct.pack("<H", 0)
    slicer = b"nozzle_diameter=0.4,0.4\nused_filament_compensation=1\n"
    footer = f"filament used [mm] = {mm}\nfilament used [g] = {g}\n".encode()
    return header + _block(2, slicer) + _block(4, footer) + _block(1, body.encode())


def _cancel_of_file(raw, progress):
    """A cancel at `progress` (the printer's percent / 100) of the print file `raw`, as
    FCC handles a real one: decoded and placed by fetch_cancel_gcode, then charged. Only
    the download is stood in for."""
    with patch.object(print_deduct.locations_db, "get_active_printer_map", return_value=_XL_PM), \
         patch.object(prusalink_api, "_download_file_bytes", return_value=raw):
        return print_deduct._compute_cancel_usage("XL", "/usb/CUBE.BGC", "J-1", progress,
                                                  "1.2.3.4", "k")


def test_every_whole_percent_is_cut_at_its_first_marker(logs):
    """Each percent has two markers, as a print with the minutes left changing has, and a
    1 mm line before each: a cancel at k% has pushed out the 2k lines before P k, and
    the one just before its first marker, 2k + 1 mm."""
    lines = ["M83", "T0"]
    for k in range(101):
        lines += ["G1 X1 E1", f"M73 P{k} R{200 - 2 * k}", "G1 X2 E1", f"M73 P{k} R{199 - 2 * k}"]
    raw = _bgcode("\n".join(lines) + "\n", 202, 202)
    wrong = {}
    for k in range(1, 100):
        usage, terminal = _cancel_of_file(raw, k / 100)
        assert terminal is None
        if usage != {0: pytest.approx(2 * k + 1)}:
            wrong[k] = usage
    assert wrong == {}


def test_a_fraction_of_byte_over_length_cuts_at_that_byte():
    """measure_filament_usage's own floor: a fraction B / L that comes back a hair under
    B still counts the line that ends at B."""
    head = "M83\nT0\n" + "G1 X1 E1\n" * 40
    edge = len(head.encode())
    for pad in range(1, 5000):
        text = head + "G1 X2 E1\n" + _footer([41], [41]) + ";" + "x" * pad + "\n"
        length = len(text.encode())
        if (edge / length) * length < edge:
            break
    else:
        pytest.fail("no file length puts B / L * L under B")
    assert prusalink_api.measure_filament_usage(text, [edge / length])["partials"] == [{0: 40.0}]


def test_pushed_before_cuts_where_the_charge_does():
    """pushed_before's own floor (2026-12-05, the same slip): a fraction B / L that comes
    back a hair under B left out the line that ends at B, so a cancel whose only push
    before its cut is that line read as one that pushed nothing out, while
    measure_filament_usage counts it. Both cut through prusalink_api._cut_byte now."""
    head = "M83\nT0\n" + "G1 X1 Y1\n" * 40 + "G1 X1 E1\n"
    edge = len(head.encode())
    for pad in range(1, 5000):
        text = head + "G1 X2 E1\n" + _footer([2], [2]) + ";" + "x" * pad + "\n"
        length = len(text.encode())
        if (edge / length) * length < edge:
            break
    else:
        pytest.fail("no file length puts B / L * L under B")
    assert prusalink_api.measure_filament_usage(text, [edge / length])["partials"] == [{0: 1.0}]
    assert prusalink_api.pushed_before(text, edge / length) is True
    assert prusalink_api.pushed_before(text, (edge - 1) / length) is False


def test_a_real_indx_cancel_at_14_percent_is_cut_at_its_first_p14(logs):
    """The real Core One INDX slice has two `M73 P14` markers, 1,980 bytes apart: a
    cancel at 14% is charged what the print pushed out up to the first, and the second
    would have charged more."""
    with open(_INDX, "rb") as fh:
        raw = fh.read()
    text = bgcode_decode.decode_bgcode(raw)["gcode"]
    data = text.encode()
    starts = [m.start() for m in re.finditer(rb"(?m)^M73 P14\b", data)]
    assert len(starts) == 2 and starts[1] - starts[0] == 1980

    def charge_up_to(byte):
        return prusalink_api.measure_filament_usage(text, [(byte + 0.5) / len(data)])["partials"][0]

    first, second = charge_up_to(starts[0]), charge_up_to(starts[1])
    assert first != second
    usage, terminal = _cancel_of_file(raw, 0.14)
    assert terminal is None and usage == first
