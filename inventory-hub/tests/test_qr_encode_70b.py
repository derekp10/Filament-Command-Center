"""Group 70b.2: FCC's own QR encoder (qr_encode.py), read back by tests/qr_reader.py.

FCC draws the QR codes on the labels it prints, with no QR library (none was taken on,
2026-12-16). The encoder grew from the research one whose code for "ID:232" matched
the code P-touch printed on Derek's #232 label module for module; it now makes
versions 1 to 10, in the alphanumeric mode (every FCC label's text) and the byte mode,
at every level. The reader was written from the spec apart from the encoder, with its
own hand-written tables, and checks every pattern, both format copies, the version
information, every block's Reed-Solomon check and the text.

Offline: no Spoolman, no browser, no picture.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import qr_encode  # noqa: E402
import qr_reader  # noqa: E402

# The code P-touch printed on Derek's #232 label (version 1-H, mask 2), as the research
# encoder drew it and matched it to his label (2026-12-14): one row a line, 1 is dark.
ID_232 = [
    "111111101010101111111",
    "100000101001001000001",
    "101110101100101011101",
    "101110100010001011101",
    "101110100111001011101",
    "100000101100101000001",
    "111111101010101111111",
    "000000001111000000000",
    "001110101100011100111",
    "111101010001101001011",
    "111011100100011101010",
    "100111000011001001111",
    "010000110111101101000",
    "000000001101011101011",
    "111111100100110010100",
    "100000100011000110111",
    "101110101101011010000",
    "101110101010010100100",
    "101110101001101100000",
    "100000100110000101101",
    "111111100111101100100",
]


def _rows(matrix):
    return ["".join("1" if v else "0" for v in row) for row in matrix]


def test_the_code_on_derek_s_232_label_is_drawn_module_for_module():
    matrix, info = qr_encode.encode("ID:232")
    assert info == {"version": 1, "level": "H", "mode": "alphanumeric", "mask": 2, "size": 21}
    assert _rows(matrix) == ID_232


def test_the_spec_s_own_vectors():
    # The "HELLO WORLD" 1-M example: its data and error-correction codewords.
    bits, mode = qr_encode._segment_bits("HELLO WORLD", 1)
    data = qr_encode._data_codewords(bits, 16)
    assert mode == "alphanumeric"
    assert data == [32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17]
    assert qr_encode._rs_ec(data, 10) == [196, 35, 39, 119, 235, 215, 231, 226, 93, 23]
    # The format information for mask 0 at each level, and the version information
    # of versions 7 to 10, as ISO/IEC 18004 lists them.
    want = {"L": "111011111000100", "M": "101010000010010", "Q": "011010101011111", "H": "001011010001001"}
    for level, s in want.items():
        assert format(qr_encode._format_bits(level, 0), "015b") == s, level
    assert {v: qr_encode._version_bits(v) for v in (7, 8, 9, 10)} == {
        7: 0x07C94, 8: 0x085BC, 9: 0x09A99, 10: 0x0A4D3}


def test_its_tables_agree_with_the_readers_hand_written_ones():
    for version in range(1, 11):
        assert qr_encode.alignment_centres(version) == qr_reader.ALIGN_CENTRES[version], version
        for level in "LMQH":
            assert qr_encode.block_sizes(version, level) == qr_reader.BLOCKS[(version, level)], (version, level)


def _longest(level, version, mode):
    """The longest text of this mode that still fits this version at this level."""
    source = ("LOC:" + qr_encode.ALNUM * 10) if mode == "alphanumeric" else ("loc:" + "abcdefghij" * 40)
    n = 1
    while True:
        try:
            found, _bits, _mode = qr_encode.choose_version(source[:n + 1], level)
        except qr_encode.TooLong:
            break
        if found > version:
            break
        n += 1
    return source[:n]


@pytest.mark.parametrize("level", list("LMQH"))
@pytest.mark.parametrize("mode", ["alphanumeric", "byte"])
def test_every_version_reads_back_at_its_fullest(level, mode):
    for version in range(1, 11):
        text = _longest(level, version, mode)
        matrix, info = qr_encode.encode(text, level)
        assert (info["version"], info["level"], info["mode"]) == (version, level, mode)
        read = qr_reader.read_grid(matrix)
        assert read["ok"], (version, read["problems"][:5])
        assert (read["text"], read["version"], read["level"], read["mask"]) == (text, version, level, info["mask"])


def test_fcc_s_label_texts_read_back():
    for text in ("ID:1", "ID:57", "ID:12345", "FIL:174", "LOC:SHELF-1", "LOC:LR-MDB-1:SLOT:3",
                 "LOC:CR-WLN-R1-SC1:SLOT:12", "LOC:Shelf-1", "LOC:Café-2"):
        matrix, info = qr_encode.encode(text)
        read = qr_reader.read_grid(matrix)
        assert read["ok"] and read["text"] == text and read["level"] == "H", (text, read["problems"][:5])
        assert info["mode"] == ("alphanumeric" if text == text.upper() and "é" not in text else "byte"), text


def test_the_smallest_version_that_holds_the_text_is_taken():
    # Level H: version 1 holds 10 alphanumeric characters or 7 bytes.
    assert qr_encode.encode("ID:1234567")[1]["version"] == 1
    assert qr_encode.encode("ID:12345678")[1]["version"] == 2
    assert qr_encode.encode("id:1234")[1]["version"] == 1
    assert qr_encode.encode("id:12345")[1]["version"] == 2
    # A slot label of dev's longest place id needs version 3.
    assert qr_encode.encode("LOC:CR-WLN-R1-SC1:SLOT:3")[1]["version"] == 3


def test_a_text_too_long_or_empty_or_a_level_it_doesnt_know_is_refused():
    with pytest.raises(qr_encode.TooLong):
        qr_encode.encode("A" * 175)                      # version 10-H holds 174
    assert qr_encode.encode("A" * 174)[1]["version"] == 10
    with pytest.raises(qr_encode.TooLong):
        qr_encode.encode("ID:" + "7" * 20, max_version=1)
    for bad in ("", None, 57):
        with pytest.raises(ValueError):
            qr_encode.encode(bad)
    with pytest.raises(ValueError):
        qr_encode.encode("ID:57", level="X")


def test_the_reader_finds_a_broken_code():
    """The reader is what the label tests trust, so it must fail a code that is wrong."""
    matrix, _info = qr_encode.encode("ID:57")
    broken = [list(row) for row in matrix]
    broken[12][12] = not broken[12][12]                  # one data module flipped
    read = qr_reader.read_grid(broken)
    assert not read["ok"] and any("Reed-Solomon" in p for p in read["problems"])
    broken = [list(row) for row in matrix]
    broken[0][0] = False                                 # a finder pattern
    assert not qr_reader.read_grid(broken)["ok"]
    matrix, _info = qr_encode.encode("A" * 100)          # version 7
    broken = [list(row) for row in matrix]
    n = len(broken)
    broken[0][n - 11] = not broken[0][n - 11]            # its version information
    read = qr_reader.read_grid(broken)
    assert not read["ok"] and any("version information" in p for p in read["problems"])
