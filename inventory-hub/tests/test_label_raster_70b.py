"""Group 70b.5: the labels FCC draws, as the printer's own raster commands (label_raster.py).

Brother's Raster Command Reference for the PT-E550W/P750W/P710BT (v1.02) is the source of
every command: a job is invalidate, initialize and raster mode; each label a page (print
information for 24 mm tape with its line count, auto cut, no chain printing and high
resolution, a 2 mm margin, TIFF compression), one raster line per dot along its print area,
PackBits-compressed or Z when blank; FF between labels and Control-Z after the last. Which pin
is which and which end comes first are pinned here as Brother's own driver sends a label (since
2026-12-24; the module's docstring says why): its left end first, row 0 of a picture (the top of
upright text) on pin 127, the most significant bit of a line's first byte.

Every kind of label FCC draws is encoded and read back (`decode`, the printer's own layout)
to its exact dots. Offline: no printer, no Spoolman, no browser. Nothing is sent anywhere.
"""
from __future__ import annotations

import os
import random
import struct
import sys

import pytest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, HUB)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import label_raster as LR  # noqa: E402
import label_render  # noqa: E402
from test_label_render_70b import SAMPLES  # noqa: E402


def _rows(label):
    cv = label.canvas
    return [[cv.bits[y * cv.w + x] for x in range(cv.w)] for y in range(cv.h)]


# --- PackBits ------------------------------------------------------------------------

def test_packbits_matches_brothers_worked_example():
    """The manual's example: 20 x 00h is ED 00, 22 22 is FF 22, then 6 bytes as they are."""
    data = bytes(20) + b"\x22\x22" + bytes.fromhex("23BABFA2222B")
    assert LR.packbits(data).hex(" ").upper() == "ED 00 FF 22 05 23 BA BF A2 22 2B"


def test_packbits_round_trips_and_a_line_never_takes_more_than_17_bytes():
    rnd = random.Random(70)
    lines = [bytes(16), b"\xff" * 16, bytes(range(16)), b"\x00\xff" * 8, b"\xaa\xaa\x01" * 5 + b"\x02"]
    lines += [bytes(rnd.choice([0, 0, 0, 255, rnd.randrange(256)]) for _ in range(16)) for _ in range(2000)]
    for line in lines:
        assert LR.unpackbits(LR.packbits(line)) == line
        packed = LR._packed_line(line)
        assert LR.unpackbits(packed) == line
        assert len(packed) <= 17, line.hex()
    # A line PackBits would make longer than 16 bytes goes as one literal run (the manual).
    worst = b"\x01\x01\x02\x03\x03\x04\x05\x05\x06\x07\x07\x08\x09\x09\x0a\x0b"
    assert len(LR.packbits(worst)) > 16
    assert LR._packed_line(worst) == b"\x0f" + worst


# --- a job ----------------------------------------------------------------------------

@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_every_kind_of_label_reads_back_to_its_own_dots(name):
    kind, row, look = SAMPLES[name]
    label = label_render.draw(kind, row, look)
    stream = LR.job_bytes([label])
    assert stream.startswith(OPENING)
    assert stream.endswith(b"\x1a")
    (page,) = LR.decode(stream)
    assert page["rows"] == _rows(label)
    # Print information: recover and width valid, 24 mm, its line count, the first page.
    assert page["info"] == (0x84, 0, 24, 0, label.canvas.w, 0, 0)
    assert page["margin"] == 28 and label.margin == 28
    assert label.length == label.canvas.w + 2 * 28        # the tape it takes is its preview's
    assert page["high_res"] and page["auto_cut"] and page["no_chain"] and page["last"]


def test_several_labels_are_one_job_each_its_own_page():
    labels = [label_render.draw(*SAMPLES[n]) for n in ("r_spool", "r_swatch", "copy_location", "copy_slot")]
    stream = LR.job_bytes(labels)
    assert stream.count(b"\x1b\x40") == 1                   # one initialize: one job, one lead-in
    pages = LR.decode(stream)
    assert [p["rows"] for p in pages] == [_rows(l) for l in labels]
    assert [p["info"][5] for p in pages] == [0, 1, 1, 1]   # the first page, then the others
    assert [p["last"] for p in pages] == [False, False, False, True]
    assert stream.count(b"\x0c") >= 3                      # FF between pages (a 0Ch may sit in data too)


# Invalidate, initialize, raster mode, and the printer's own status words switched on (the
# review of Group 70b: the switch lasts until the printer is turned off, and a go-between
# counts each label by those words).
OPENING = b"\x00" * 100 + b"\x1b\x40\x1b\x69\x61\x01\x1b\x69\x21\x00"


def test_a_job_switches_the_printers_status_words_on():
    label = label_render.draw(*SAMPLES["r_spool"])
    first = LR.job_pages([label, label])[0]
    assert first.startswith(OPENING)
    assert first.count(b"\x1b\x69\x21\x00") == 1


def test_a_job_comes_in_one_piece_per_label_for_a_go_between_to_send_one_at_a_time():
    """Brother's manual (5.4, buffered printing over USB): a page's commands, then the
    printer's word that it printed it and is waiting to receive again, then the next page.
    So a job comes in pieces, one per label: the first opens the job, each ends with its
    print command, and joined they are the whole job (2026-12-17: written all at once, a
    job of four printed all four, and the helper heard the printer say only two had)."""
    labels = [label_render.draw(*SAMPLES[n]) for n in ("r_spool", "r_swatch", "copy_location", "copy_slot")]
    pieces = LR.job_pages(labels)
    assert len(pieces) == 4
    assert b"".join(pieces) == LR.job_bytes(labels)
    assert pieces[0].startswith(OPENING)
    assert all(not p.startswith(b"\x00") for p in pieces[1:]), "only the first opens the job"
    for i, (piece, label) in enumerate(zip(pieces, labels)):
        own = piece[len(OPENING):] if i == 0 else piece
        assert own.startswith(b"\x1b\x69\x7a"), "each piece is one page: its print information first"
        assert piece.endswith(b"\x1a" if i == 3 else b"\x0c")
        (page,) = LR.decode(piece if i == 0 else OPENING + piece)
        assert page["rows"] == _rows(label)
        assert page["info"][5] == (0 if i == 0 else 1)     # the first page, then the others
        assert page["last"] == (i == 3)
    (one,) = LR.job_pages(labels[:1])
    assert one == LR.job_bytes(labels[:1]) and one.endswith(b"\x1a")
    with pytest.raises(LR.Unprintable, match="A print job needs a label"):
        LR.job_pages([])


def _dot_label(points, w=40):
    """A label whose print area holds only these dots (x along, y across)."""
    cv = label_render._Canvas(w)
    for x, y in points:
        cv.dot(x, y)
    return label_render.Label("spool", "r", cv, w + 56, 28, None, [], set(), "")


def _raw_lines(stream):
    """The raster lines as sent, in order (Z as 16 zero bytes)."""
    (page,) = LR.decode(stream)
    return page["lines"]


def test_the_top_left_dot_is_pin_127_of_the_first_line_sent():
    """The label's left end goes first, row 0 (the top of upright text) on pin 127, the most
    significant bit of a line's first byte. Until 2026-12-24 its right end went first, which
    reads the same but put the printer's wider margin on the label's right (Derek: "theres a
    tiny bit of space on the right sides")."""
    lines = _raw_lines(LR.job_bytes([_dot_label([(0, 0)])]))
    assert lines[0] == b"\x80" + bytes(15)
    assert all(line == bytes(16) for line in lines[1:])


def test_the_bottom_right_dot_is_pin_0_of_the_last_line_sent():
    lines = _raw_lines(LR.job_bytes([_dot_label([(39, 127)])]))
    assert lines[-1] == bytes(15) + b"\x01"
    assert all(line == bytes(16) for line in lines[:-1])


def test_a_label_goes_out_as_brothers_own_driver_sends_it():
    """A 632 x 128 picture with a block at its top left corner (60 dots along, 32 across),
    printed to a file through Brother's Windows driver on 2026-12-24: 632 lines, the block on
    the first 60, each of them ffffffff and 12 zero bytes. FCC's lines for that picture are the
    same, so its labels sit on the tape as P-touch's do."""
    label = _dot_label([(x, y) for x in range(60) for y in range(32)], w=632)
    lines = _raw_lines(LR.job_bytes([label]))
    assert len(lines) == 632
    assert {line.hex() for line in lines[:60]} == {"ffffffff" + "00" * 12}
    assert not any(any(line) for line in lines[60:])


def test_a_blank_line_is_a_z_and_a_drawn_one_a_g():
    stream = LR.job_bytes([_dot_label([(5, 64)], w=8)])
    body = stream[stream.index(b"\x4d\x02") + 2:-1]
    # Columns 0 to 4 blank; column 5 drawn, its row 64 on pin 63; 6 and 7 blank.
    line = (1 << 63).to_bytes(16, "big")
    packed = LR._packed_line(line)
    assert body == b"\x5a" * 5 + b"\x47" + struct.pack("<H", len(packed)) + packed + b"\x5a\x5a"


def test_a_picture_the_printer_cant_take_is_refused_in_words():
    with pytest.raises(LR.Unprintable, match="A print job needs a label"):
        LR.job_bytes([])
    odd = label_render.Label("spool", "r", label_render._Canvas(40), 40 + 20, 10, None, [], set(), "")
    with pytest.raises(LR.Unprintable, match="doesn't sit 28 dots in from each end"):
        LR.job_bytes([odd])
    narrow = label_render.Label("spool", "r", label_render._Canvas(40, h=64), 96, 28, None, [], set(), "")
    with pytest.raises(LR.Unprintable, match="128 dots across"):
        LR.job_bytes([narrow])


def test_decode_refuses_what_the_printer_wouldnt_read_this_way():
    good = LR.job_bytes([_dot_label([(1, 1)])])
    with pytest.raises(ValueError):
        LR.decode(good[:100] + good[102:])                  # no initialize
    with pytest.raises(ValueError):
        LR.decode(good + b"\x00")                           # bytes after the end


# --- one copy at a time (Group 70b.7) ----------------------------------------------------

def test_a_job_taken_apart_is_the_same_bytes_as_the_whole_job():
    """A helper that prints copies one at a time gets the opening, each label's page with no
    print command, and the closing page, and ends each page as FCC's answers say: written
    with FF between and Control-Z after the last, they are today's job, byte for byte."""
    labels = [label_render.draw(*SAMPLES[n]) for n in ("r_spool", "r_swatch", "copy_location", "copy_slot")]
    bodies = LR.page_bodies(labels)
    assert len(bodies) == 4 and not any(b.endswith((b"\x0c", b"\x1a")) for b in bodies)
    assert LR.opening() == OPENING
    ends = [LR.NEXT_PAGE] * 3 + [LR.LAST_PAGE]
    pieces = [(LR.opening() if i == 0 else b"") + body + end for i, (body, end) in enumerate(zip(bodies, ends))]
    assert pieces == LR.job_pages(labels)
    assert b"".join(pieces) == LR.job_bytes(labels)
    with pytest.raises(LR.Unprintable, match="A print job needs a label"):
        LR.page_bodies([])


def test_the_closing_page_is_a_short_blank_page_in_chain_printing_that_ends_the_job():
    """The printer stretches it to its least feed, about 24.5 mm, which carries the label
    before it to the cutter, which cuts it off, and nothing is fed or cut after it (chain
    printing), so it stays in the printer as the next print's blank start (test prints,
    2026-12-19). Fed and cut (no chain printing), it came out as a blank piece of its own,
    one more for each stopped job (2026-12-18)."""
    (page,) = LR.decode(OPENING + LR.closing_page(), strict=True)
    assert page["blank"] and page["last"] and len(page["lines"]) == LR.CLOSE_LINES == 16
    assert page["info"][5] == 1, "never the job's first page: it follows a label"
    assert page["auto_cut"] and page["high_res"] and page["margin"] == LR.MARGIN_DOTS
    assert not page["no_chain"], "chain printing: nothing is fed or cut after it, so it stays in the printer"
    assert LR.CLOSE_LINES + 2 * LR.MARGIN_DOTS >= 60, "Brother's least page is 60 dots with its margins"


def test_a_job_stopped_after_a_label_ends_with_that_label_and_the_closing_page():
    labels = [label_render.draw(*SAMPLES[n]) for n in ("r_spool", "r_swatch", "r_spool")]
    bodies = LR.page_bodies(labels)
    for k in range(1, 3):
        stream = LR.opening() + b"".join(b + LR.NEXT_PAGE for b in bodies[:k]) + LR.closing_page()
        pages = LR.decode(b"\x00" * 100 + stream, strict=True)
        assert len(pages) == k + 1 and pages[-1]["blank"] and pages[-1]["last"]
        assert [p["rows"] for p in pages[:k]] == [_rows(l) for l in labels[:k]]
        assert not any(p["last"] for p in pages[:k]), "each label went as more to come"
        assert all(p["no_chain"] for p in pages[:k]) and not pages[-1]["no_chain"], \
            "only the closing page stays in the printer"


def test_a_strict_decode_refuses_a_job_left_open():
    label = label_render.draw(*SAMPLES["r_spool"])
    (body,) = LR.page_bodies([label])
    left_open = b"\x00" * 100 + LR.opening() + body + LR.NEXT_PAGE
    assert len(LR.decode(left_open)) == 1, "read loosely, the page is there"
    with pytest.raises(ValueError, match="never ended with Control-Z"):
        LR.decode(left_open, strict=True)
    with pytest.raises(ValueError, match="no print command at its end"):
        LR.decode(b"\x00" * 100 + LR.opening() + body, strict=True)


def test_decode_says_a_command_came_outside_a_page_in_words():
    """A mode, a raster line or a print command before any print information is a
    ValueError, as every other byte the printer wouldn't read this way (it was a TypeError
    from inside the reader)."""
    for stray in (b"\x1b\x69\x4d\x40", b"\x1b\x69\x4b\x08", b"\x1b\x69\x64\x1c\x00", b"\x5a", b"\x0c"):
        with pytest.raises(ValueError, match="outside a page"):
            LR.decode(OPENING + b"\x4d\x02" + stray)


# --- the printer's status ------------------------------------------------------------------

def _status(err1=0, err2=0, width=24, media=0x01, kind=0x00):
    r = bytearray(32)
    r[0:4] = b"\x80\x20\x42\x30"
    r[8], r[9], r[10], r[11], r[18] = err1, err2, width, media, kind
    return bytes(r)


def test_a_ready_printer_with_24_mm_tape_says_nothing_wrong():
    s = LR.read_status(_status())
    assert s == {"ok": True, "words": "", "width_mm": 24, "media": "laminated tape", "kind": "reply"}


@pytest.mark.parametrize("reply,words", [
    (_status(err1=0x01, width=0, media=0x00), "There is no tape in the printer."),
    (_status(err2=0x10), "The printer's cover is open."),
    (_status(err1=0x04), "The printer's cutter is jammed."),
    (_status(err2=0x20), "The printer is too hot: let it cool down."),
    (_status(width=12), "The printer holds 12 mm tape: FCC's labels need 24 mm tape."),
    (_status(width=0, media=0x00), "There is no tape in the printer."),
    (_status(media=0x11), "The printer holds heat-shrink tube: FCC's labels need 24 mm tape."),
    (_status(media=0xFF), "The printer holds a tape it can't use: FCC's labels need 24 mm laminated or "
                          "non-laminated tape."),
    (_status(err1=0x01, err2=0x10, width=0, media=0x00),
     "There is no tape in the printer. The printer's cover is open."),
])
def test_what_stops_a_print_is_said_in_words(reply, words):
    s = LR.read_status(reply)
    assert s["ok"] is False
    assert s["words"] == words


def test_a_reply_that_isnt_a_brother_status_is_refused():
    with pytest.raises(ValueError):
        LR.read_status(b"\x00" * 32)
    with pytest.raises(ValueError):
        LR.read_status(_status()[:31])


def test_the_status_request_is_invalidate_initialize_and_esc_i_s():
    assert LR.status_request() == b"\x00" * 100 + b"\x1b\x40\x1b\x69\x53"
