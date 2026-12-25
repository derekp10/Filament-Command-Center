"""A cancel at a whole percent is cut where that percent begins (2026-12-05). Offline.

While its M73 data is current (Prusa-Firmware-Buddy: 5 minutes of print time after its
last M73, 10 on the XL), the printer reports a print's progress as the M73 P value it
ran last, whatever the file's format, so a print cancelled at 14% is somewhere between
its first `M73 P14` and its first `M73 P15`. (After that it reports its position in the
file, and in Stealth mode its M73 Q value, which FCC doesn't tell apart yet: the 🟠 on
the printer's progress in Feature-Buglist.md, found by the 2026-12-05 check.) FCC cuts
a cancelled print at the first marker of the percent it reached
(bgcode_decode.progress_to_decoded_fraction), and charges what the print had surely
pushed out by then. What moved that cut:

- `p * 100` isn't always the whole percent: 0.07 * 100 is 7.000000000000001, and
  0.29 * 100 is 28.999999999999996. Over it (7, 14, 28, 55 and 56), the interpolation
  ran past every marker of that percent (PrusaSlicer writes one each time the minutes
  left change) and cut at its LAST one. Where the percent has two markers or more, a
  cancel there was charged up to 1.8% of the print more than at its first marker
  (0.73% on average over the 272 such cuts in 71 of the 79 .bgcode files on hand,
  measured by the 2026-12-05 check; 3.37 g at most, on a 346 g print), and nothing
  where it has one. Under it (29, 57 and 58, on some files) the cut fell a byte or two
  before the first marker.
- A fraction handed over as byte / length can come back a hair under that byte
  (3940 / 30815 * 30815 = 3939.9999999999995), and measure_filament_usage's floor cut
  a byte short, at a different few percents in each file. So did pushed_before's
  (whether a cancel inside an MMU print's first load pushed anything out, which words
  its line uses), with the same floor of its own. On every real file the line just
  before a marker is blank, so the slips under a percent never changed a charge.
- A plain .gcode (the independent check's S1, older): it was cut at progress x its
  bytes, never through its markers, which charged up to a third of the print too much
  (0.2 g of the plain fixture's 0.6 g at 12%; 13% of a real XL 5-tool slice at 64%),
  and too little early on. It goes through its own markers now
  (bgcode_decode.m73_markers); one with fewer than two keeps the byte fraction. The
  byte cut was right only for a position percent, which FCC doesn't tell apart yet.
- An M73 in a comment was read as a marker; only a command is one now.

All of them round first now (to the millionth; the two cuts through one helper,
prusalink_api._cut_byte), and every percent with a marker is cut at its first one. The
2026-06-12 scale check (51% and 76%) was made at two percents no slip touched. Found by
the review of the Used filament compensation fix (its appended setting changed the
decoded length, and so which cuts slipped), and by the independent check after it.

Red on e261fbe3: the first four cases, and
test_a_plain_gcode_cancel_is_cut_at_its_first_marker and
test_an_m73_in_a_comment_is_no_marker, which are red on every commit before 5ce5bb5a
(before 48f39498 the plain case by an AttributeError: there is no _cut_byte yet). On
79f4b272 and 072fee6b (origin/dev) the same six, the INDX case by its missing fixture
(copied in, it is red for its own reason). On e4034e47,
test_pushed_before_cuts_where_the_charge_does and those two; on 48f39498, those two.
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


_XLIS_PLAIN = os.path.join(_HERE, "fixtures", "xlis_two_cubes.gcode")


def _first_markers(text):
    """{percent: the byte its first `M73 P` command starts at}: command lines only."""
    out, pos = {}, 0
    for line in text.encode("utf-8").splitlines(keepends=True):
        m = re.match(rb"M73 P(\d+)\b", line)
        if m:
            out.setdefault(int(m.group(1)), pos)
        pos += len(line)
    return out


def test_a_plain_gcode_cancel_is_cut_at_its_first_marker(logs):
    """A plain .gcode (the 2026-12-05 review's S1, older than this fix): the printer
    reports the M73 percent it ran last whatever the file's format (while its M73 data
    is current), but a plain file was cut at progress x its bytes. On this real XL slice
    (0.60 g) a cancel at 30% was charged 0.458 g where its first M73 P30 gives 0.261 g,
    and from 55% on the whole print. A plain file is placed through its own markers now,
    as a .bgcode is, and so are the card's figures (`remap`) and a recorded swap's cut
    (`fractions`)."""
    with open(_XLIS_PLAIN, "rb") as fh:
        raw = fh.read()
    text = raw.decode("utf-8")
    length = len(raw)
    first = _first_markers(text)
    assert len(first) > 40
    with patch.object(prusalink_api, "_download_file_bytes", return_value=raw):
        got = prusalink_api.fetch_cancel_gcode("1.2.3.4", "k", "/usb/CUBE.GCO", 0.3,
                                               extra_fractions=[0.3, 0.6])

    def cut(p):
        return prusalink_api._cut_byte(got["remap"](p), length)

    assert {k: cut(k / 100) for k in first if 0 < k < 100} == {k: b for k, b in first.items() if 0 < k < 100}
    assert got["fraction"] == got["remap"](0.3) == got["fractions"][0]
    assert prusalink_api._cut_byte(got["fractions"][1], length) == first[60]
    usage, terminal = _cancel_of_file(raw, 0.30)
    want = prusalink_api.measure_filament_usage(text, [(first[30] + 0.5) / length])["partials"][0]
    assert terminal is None and usage == want
    assert sum(want.values()) == pytest.approx(0.261, abs=0.001)


@pytest.mark.parametrize("marker", ["", "M73 P0 R5\n"], ids=["no-marker", "one-marker"])
def test_a_plain_gcode_with_fewer_than_two_markers_keeps_its_byte_fraction(marker):
    """A print file with no M73 is reported by how far into the file the printer has
    read (the Buddy firmware's fallback), and one marker places nothing: such a plain
    file keeps the byte fraction it always had."""
    body = "M83\nT0\n" + marker + "G1 X1 E1\n" * 50 + _footer([50], [50])
    with patch.object(prusalink_api, "_download_file_bytes", return_value=body.encode()):
        got = prusalink_api.fetch_cancel_gcode("1.2.3.4", "k", "/usb/CUBE.GCO", 0.37)
    assert got["fraction"] == 0.37 and got["remap"](0.5) == 0.5


def test_an_m73_in_a_comment_is_no_marker():
    """Only a command the printer runs is a marker (2026-12-05 review): a plain file's
    config block keeps the profile's custom G-code as comments, and an M73 there, or
    after a line's ';', was read as a marker. One at the end of the file became the last
    marker, where every later percent is clamped."""
    text = ("M83\nT0\nM73 P0 R2\nG1 X1 E1\n; M73 P40 R1\nG1 X2 E1 ; M73 P41\nM73 P50 R1\n"
            "G1 X3 E1\nN7 M73 P100 R0 ; done\n; end_gcode = M73 P100 R0\\nM84\n")
    decoded = bgcode_decode.decode_bgcode(_bgcode(text, 3, 3))
    assert [p for p, _b in decoded["m73"]] == [0, 50, 100]
    assert decoded["m73"] == bgcode_decode.m73_markers(text)
