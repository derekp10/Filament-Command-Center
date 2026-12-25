"""The labels FCC draws, as the label printer's own raster commands (Group 70b.5).

label_render.py draws each label as the PT-P710BT prints it; this turns those pictures
into the printer's own command stream, so a go-between needs neither Windows nor
Brother's driver: a Pi or the NAS with the printer on its USB, writing to
/dev/usb/lp0, or the helper on a PC writing to the printer's USB device. The printer
also answers a status request ("no tape", "cover open"), which `status_words` puts
in words. Nothing here talks to a printer: it builds bytes and reads bytes.

The commands are Brother's own, from its "Software Developer's Manual, Raster Command
Reference PT-E550W/P750W/P710BT", version 1.02 (2014; a private copy in the research
folder, which Brother's terms keep out of the public repo):

  - a job: 100 NULs (invalidate), ESC @ (initialize), ESC i a 01 (raster mode);
  - each label (a page): ESC i z (print information: 24 mm tape, its raster line
    count, first page or not), ESC i M 40 (auto cut), ESC i K (08: no chain printing,
    so the last label is fed and cut; 40: high resolution, 360 dpi along the tape; the
    closing page alone leaves 08 out, so it stays in the printer),
    ESC i d (the margin before and after the print area: 2 mm, 28 dots at 360 dpi),
    M 02 (TIFF compression), then one raster line per dot along the print area:
    G n1 n2 and the line's 16 bytes PackBits-compressed, or Z for a blank line;
  - FF between labels, Control-Z after the last (print, feed and cut).

A job comes in pieces, one per label (`job_pages`): the first opens the job, each ends
with its print command. A go-between sends one, then waits for the printer to say it
printed it ("printing completed") and is waiting to receive again (a phase change)
before it sends the next: the manual's "buffered printing normal flow for USB
connection" (its section 5.4), which FCC's labels take, being compressed. Written all at
once, a job of four labels printed all four on 2026-12-17, but the helper heard the
printer say only two had: it read what the printer said only once the whole job was
written.

A helper that prints copies one at a time (Group 70b.7) takes the job apart instead: the
opening (`opening`), each label's page without its print command (`page_bodies`), and a
closing page (`closing_page`). It picks each label's print command as it sends it, FF when
another label follows, Control-Z after the last, so a job FCC stops part-way (a person's
Cancel, or copies taken off the queue while it prints) never leaves a label sent as "more
to come" hanging in the printer: the closing page, a short blank page ended with Control-Z
and sent in chain printing, carries that label past the cutter, which cuts it off, and
stays in the printer as the next print's blank start. Brother's page byte in the print
information says only "first page" or "another page", so a page's end can be chosen late.
The manual gives the least page as 60 dots at 360 dpi with 2 mm margins and says the
printer feeds at least about 24.5 mm out whatever is sent, because of where its cutter is:
the printer stretches the closing page to that, in chain printing too, which is just what
carries the label before it to the cutter (test prints, 2026-12-19). Fed and cut (no chain
printing), the closing page came out as a blank piece of its own, one more for each
stopped job (2026-12-18).

Which pin is which, and which end of a label comes first: a label goes out as Brother's own
driver and P-touch Editor send it, its left end first (as read) and the top of its text on
pin 127, the most significant bit of a line's first byte (the driver's bytes for a marked
picture, printed to a file on 2026-12-24; the pins as two projects tested on a PT-P710BT name
them, Brother's own figures disagreeing). Turned half round (its right end first, the top on
pin 0: FCC's way until that day) a label reads the same, but it sits otherwise on its piece
of tape: asked for 2 mm at both ends, this printer leaves about 3 mm at the end that comes out
first and about 1.4 mm at the other (ten labels measured from Derek's photos, four of them
printed by Brother's software), so the wider white was on the right, after the words (Derek,
2026-12-24: "theres a tiny bit of space on the right sides"). Now it is on the left, before
the code, where a scanner wants it. A mix-up on one axis only would print the label mirrored.
`decode` reads a stream back into pictures, as the printer lays its dots, and the
tests hold every label to it.

No routes; nothing starts at import. Python 3.11 (FCC's containers).
"""
import struct

import label_render  # type: ignore

# --- commands (Brother's manual, chapter 4) -----------------------------------------

INVALIDATE = b"\x00" * 100
INITIALIZE = b"\x1b\x40"
RASTER_MODE = b"\x1b\x69\x61\x01"
# The printer's own words of each label printed, switched on at each job (the review of
# Group 70b): a go-between counts each label by them, and the switch lasts until the
# printer is turned off, so a program that switched them off would leave every job of the
# helper's unsure after its first label. The order of a stream checked on this printer.
NOTIFY_ON = b"\x1b\x69\x21\x00"
STATUS_REQUEST = b"\x1b\x69\x53"
COMPRESSION_TIFF = b"\x4d\x02"
ZERO_LINE = b"\x5a"
NEXT_PAGE = b"\x0c"
LAST_PAGE = b"\x1a"

PINS = 128                   # the print head's pins: one raster line is 16 bytes
LINE_BYTES = PINS // 8
TAPE_MM = 24                 # FCC's labels are drawn for 24 mm tape
MARGIN_DOTS = label_render.FEED   # 2 mm at 360 dpi, the manual's least margin in high resolution
MAX_LINES = 14172            # 1000 mm at 360 dpi, the manual's longest page in high resolution

# ESC i z's valid flags: the tape's width is checked (another width is an error the
# printer reports), the printer recovers by itself after an error it can.
_INFO_WIDTH = 0x04
_INFO_RECOVER = 0x80
# ESC i M: auto cut (each label cut off). ESC i K: no chain printing (the last label is
# fed out and cut, not held for the next job; the closing page alone is sent without it);
# high resolution (360 dpi along the tape).
_MODE_AUTO_CUT = 0x40
_ADV_NO_CHAIN = 0x08
_ADV_HIGH_RES = 0x40


class Unprintable(ValueError):
    """A picture the printer can't take: words a person reads."""


# --- PackBits (TIFF compression, the manual's "M 02") --------------------------------

def packbits(data):
    """`data` (bytes) compressed by PackBits: a run of 2 to 128 equal bytes is (257 - n)
    and the byte; up to 128 other bytes are (n - 1) and the bytes."""
    data = bytes(data)
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        run = 1
        while i + run < n and run < 128 and data[i + run] == data[i]:
            run += 1
        if run >= 2:
            out.append(257 - run)
            out.append(data[i])
            i += run
            continue
        start = i
        i += 1
        while i < n and i - start < 128:
            if i + 1 < n and data[i] == data[i + 1]:
                break
            i += 1
        out.append(i - start - 1)
        out += data[start:i]
    return bytes(out)


def unpackbits(data):
    """PackBits undone (for `decode` and the tests)."""
    data = bytes(data)
    out = bytearray()
    i = 0
    while i < len(data):
        h = data[i]
        i += 1
        if h < 128:
            out += data[i:i + h + 1]
            i += h + 1
        elif h > 128:
            out += bytes([data[i]]) * (257 - h)
            i += 1
        # 128 is a no-op in PackBits
    return bytes(out)


def _packed_line(line):
    """A raster line's 16 bytes as the G command carries them in TIFF mode. The manual: when
    PackBits makes more than 16 bytes of them, the line is sent as all different, one
    literal run of 17 bytes."""
    packed = packbits(line)
    if len(packed) > LINE_BYTES:
        packed = bytes([LINE_BYTES - 1]) + bytes(line)
    return packed


# --- a label's lines ---------------------------------------------------------------

def _line_bytes(canvas, x):
    """Column `x` of a label's print area as the 16 bytes of its raster line: row y (0 at
    the top of upright text) is pin 127 - y, pin 0 the least significant bit of the last
    byte (the docstring above says why)."""
    bits = canvas.bits
    w = canvas.w
    v = 0
    for y in range(min(canvas.h, PINS)):
        if bits[y * w + x]:
            v |= 1 << (PINS - 1 - y)
    return v.to_bytes(LINE_BYTES, "big")


def page_lines(label):
    """A label's raster lines, in the order they go to the printer (its left end first),
    each a G command with its PackBits data, or Z for a blank line."""
    canvas = label.canvas
    if canvas.h != PINS:
        raise Unprintable(f"A label for this printer is {PINS} dots across, not {canvas.h}.")
    out = []
    for x in range(canvas.w):
        line = _line_bytes(canvas, x)
        if not any(line):
            out.append(ZERO_LINE)
            continue
        packed = _packed_line(line)
        out.append(b"\x47" + struct.pack("<H", len(packed)) + packed)
    return out


def _head_bytes(lines, first, chain=False):
    """A page's commands before its raster lines: the print information (24 mm tape, its
    line count, first page or another), auto cut, no chain printing (with `chain`, chain
    printing: nothing is fed or cut after the page when it is the job's last, the closing
    page's way) and high resolution, the 2 mm margin and TIFF compression. Nothing in it
    says whether the page is the job's last: its print command (FF or Control-Z) does."""
    info = struct.pack("<BBBBIBB", _INFO_RECOVER | _INFO_WIDTH, 0, TAPE_MM, 0, lines, 0 if first else 1, 0)
    return (b"\x1b\x69\x7a" + info
            + b"\x1b\x69\x4d" + bytes([_MODE_AUTO_CUT])
            + b"\x1b\x69\x4b" + bytes([(0 if chain else _ADV_NO_CHAIN) | _ADV_HIGH_RES])
            + b"\x1b\x69\x64" + struct.pack("<H", MARGIN_DOTS)
            + COMPRESSION_TIFF)


def _page_head(label, first):
    """The commands before a label's lines."""
    lines = label.canvas.w
    if not 1 <= lines <= MAX_LINES:
        raise Unprintable(f"A label is 1 to {MAX_LINES} dots long here, not {lines}.")
    if label.margin != MARGIN_DOTS or label.length != lines + 2 * MARGIN_DOTS:
        # The printer adds the same margin before and after the print area: a label drawn
        # with another layout would come out a different length from its preview.
        raise Unprintable(f"This label's print area doesn't sit {MARGIN_DOTS} dots in from each end, "
                          f"so the printer can't print it as its preview shows it.")
    return _head_bytes(lines, first)


def opening():
    """What opens a print job: invalidate, initialize, raster mode, the printer's status
    words on. Sent once, in front of the job's first page."""
    return INVALIDATE + INITIALIZE + RASTER_MODE + NOTIFY_ON


def page_bodies(labels):
    """Each label's page (label_render.Label, in order) WITHOUT its print command: its
    head and raster lines. The first carries the first-page mark, so it goes first, right
    after `opening()`. A helper that prints copies one at a time adds each page's print
    command as it sends it: FF (`NEXT_PAGE`) when another page follows, Control-Z
    (`LAST_PAGE`) after the last. `opening()` + each body + its end are `job_pages`."""
    labels = list(labels)
    if not labels:
        raise Unprintable("A print job needs a label.")
    bodies = []
    for i, label in enumerate(labels):
        out = bytearray(_page_head(label, i == 0))
        for line in page_lines(label):
            out += line
        bodies.append(bytes(out))
    return bodies


# The closing page's raster lines: Brother's least page is 60 dots at 360 dpi, 4 lines with
# its two 28-dot margins, and 16 keeps clear of its edge. The printer stretches a page that
# short to its least feed, about 24.5 mm, the distance from its print head to its cutter, so
# printing it carries the label before it to the cutter, which cuts it off, and the page
# itself is just the next print's usual blank start (test prints, 2026-12-19: a 26 mm page
# worked too, and the next print's blank start came out about 2 mm longer than usual).
CLOSE_LINES = 16


def closing_page():
    """A short blank page ended with Control-Z and sent in chain printing: what ends a job
    early after a label sent with FF, "more to come". The printer stretches it to its least
    feed, which carries that label to the cutter, which cuts it off, and nothing is fed or
    cut after it, so the blank page stays in the printer and comes out ahead of the next
    print as its blank start, no longer than the usual one. Sent feeding and cutting (no
    chain printing), it came out as a blank piece of its own besides the next print's blank
    start: one more for each stopped job (2026-12-18). Never a job's first page (its page
    byte says "another page"), and never sent after an error (the printer has cleared what
    it held)."""
    return _head_bytes(CLOSE_LINES, False, chain=True) + ZERO_LINE * CLOSE_LINES + LAST_PAGE


def job_pages(labels):
    """A print job of these labels (label_render.Label, in order) as the printer's own
    commands, one piece per label: the first opens the job (invalidate, initialize,
    raster mode, the printer's status words on), and each ends with its print command, FF, or Control-Z after the last
    (fed out and cut). Each label is cut off. Joined, the pieces are `job_bytes`."""
    bodies = page_bodies(labels)
    return [(opening() if i == 0 else b"") + body + (LAST_PAGE if i == len(bodies) - 1 else NEXT_PAGE)
            for i, body in enumerate(bodies)]


def job_bytes(labels):
    """The whole print job at once: `job_pages` joined."""
    return b"".join(job_pages(labels))


def status_request():
    """What asks the printer for its status (32 bytes back): invalidate, initialize, ESC i S."""
    return INVALIDATE + INITIALIZE + STATUS_REQUEST


# --- reading a stream back (the tests, and a check before anything is sent) ------------

def decode(stream, strict=False):
    """The pages a command stream prints: [{lines, info, margin, high_res, auto_cut,
    no_chain, last, blank, rows}], `rows` being the label's print area as the printer lays
    it out (rows[y][x], 1 black; x 0 at the label's left as read, y 0 at its top), `blank`
    true for a page with no black dot (a closing page). Raises ValueError for bytes the
    printer wouldn't read as this encoder writes them. With `strict`, a stream must also
    be a whole job: a page with no print command at its end, or a job that never ended
    with Control-Z (a label left "more to come" in the printer), is a ValueError too;
    without it, such a page is left out, as a printer would print nothing of it."""
    b = bytes(stream)
    i = 0
    while i < len(b) and b[i] == 0:
        i += 1
    if b[i:i + 2] != INITIALIZE:
        raise ValueError("no initialize after the invalidate")
    i += 2
    if b[i:i + 4] != RASTER_MODE:
        raise ValueError("not switched to raster mode")
    i += 4
    if b[i:i + 4] == NOTIFY_ON:
        i += 4
    pages, page = [], None
    tiff = False
    closed = False

    def _in_page(what):
        if page is None:
            raise ValueError(f"{what} outside a page (before any print information)")
        return page

    while i < len(b):
        if b[i:i + 3] == b"\x1b\x69\x7a":
            n = struct.unpack("<BBBBIBB", b[i + 3:i + 13])
            page = {"info": n, "lines_said": n[4], "lines": [], "margin": None,
                    "auto_cut": False, "no_chain": False, "high_res": False}
            i += 13
        elif b[i:i + 3] == b"\x1b\x69\x4d":
            _in_page("the cut mode")["auto_cut"] = bool(b[i + 3] & _MODE_AUTO_CUT)
            i += 4
        elif b[i:i + 3] == b"\x1b\x69\x4b":
            pg = _in_page("the advanced mode")
            pg["no_chain"] = bool(b[i + 3] & _ADV_NO_CHAIN)
            pg["high_res"] = bool(b[i + 3] & _ADV_HIGH_RES)
            i += 4
        elif b[i:i + 3] == b"\x1b\x69\x64":
            _in_page("the margin")["margin"] = struct.unpack("<H", b[i + 3:i + 5])[0]
            i += 5
        elif b[i:i + 2] == COMPRESSION_TIFF:
            tiff = True
            i += 2
        elif b[i] == 0x47:
            k = struct.unpack("<H", b[i + 1:i + 3])[0]
            data = b[i + 3:i + 3 + k]
            line = unpackbits(data) if tiff else data
            if len(line) != LINE_BYTES:
                raise ValueError(f"a raster line of {len(line)} bytes")
            _in_page("a raster line")["lines"].append(line)
            i += 3 + k
        elif b[i] == 0x5A:
            if not tiff:
                raise ValueError("a Z line outside TIFF mode")
            _in_page("a blank raster line")["lines"].append(bytes(LINE_BYTES))
            i += 1
        elif b[i] in (0x0C, 0x1A):
            _in_page("a print command")["last"] = b[i] == 0x1A
            pages.append(page)
            page = None
            i += 1
            if b[i - 1] == 0x1A:
                closed = True
                break
        else:
            raise ValueError(f"an unknown byte {b[i]:#04x} at {i}")
    if i != len(b):
        raise ValueError("bytes after the job's end")
    if strict and page is not None:
        raise ValueError("a page with no print command at its end")
    if strict and not closed:
        raise ValueError("the job never ended with Control-Z: its last label stays in the printer, uncut")
    for p in pages:
        if len(p["lines"]) != p["lines_said"]:
            raise ValueError("a page's line count isn't the one its print information said")
        # The first line is the label's left end, the top of its text on pin 127.
        cols = [int.from_bytes(c, "big") for c in p["lines"]]
        p["rows"] = [[(c >> (PINS - 1 - y)) & 1 for c in cols] for y in range(PINS)]
        p["blank"] = not any(any(c) for c in p["lines"])
    return pages


# --- the printer's status (the manual's section 4, "Status information") ------------------

_ERRORS_1 = ((0x01, "There is no tape in the printer."),
             (0x04, "The printer's cutter is jammed."),
             (0x08, "The printer's battery is low."),
             (0x40, "The printer's power adapter is the wrong one."))
_ERRORS_2 = ((0x01, "The tape needs changing: it is used up, or isn't a kind this printer takes."),
             (0x10, "The printer's cover is open."),
             (0x20, "The printer is too hot: let it cool down."))
_MEDIA = {0x00: "no tape", 0x01: "laminated tape", 0x03: "non-laminated tape", 0x11: "heat-shrink tube",
          0x17: "heat-shrink tube", 0xFF: "a tape this printer can't use"}


def read_status(reply):
    """The printer's 32-byte status as a dict: {ok, words, width_mm, media, kind}. `ok` is
    False when it can't print FCC's labels now; `words` say why, for a person."""
    r = bytes(reply)
    if len(r) != 32 or r[0] != 0x80 or r[1] != 0x20 or r[2] != 0x42:
        raise ValueError("not a Brother printer's 32-byte status")
    words = [w for bit, w in _ERRORS_1 if r[8] & bit] + [w for bit, w in _ERRORS_2 if r[9] & bit]
    width = r[10]
    media = _MEDIA.get(r[11], "an unknown tape")
    kind = {0x00: "reply", 0x01: "printed", 0x02: "error", 0x04: "off", 0x05: "notice", 0x06: "phase"}.get(r[18], "other")
    if not words and r[11] == 0x00:
        words.append("There is no tape in the printer.")
    if not words and width and width != TAPE_MM:
        words.append(f"The printer holds {width} mm tape: FCC's labels need {TAPE_MM} mm tape.")
    if r[11] in (0x11, 0x17) and not words:
        words.append(f"The printer holds {media}: FCC's labels need {TAPE_MM} mm tape.")
    if r[11] == 0xFF and not words:
        # The printer's own word for a cassette it can't use (the review of Group 70b: it
        # read as ready, and a job went to it).
        words.append(f"The printer holds a tape it can't use: FCC's labels need {TAPE_MM} mm laminated "
                     f"or non-laminated tape.")
    return {"ok": not words, "words": " ".join(words), "width_mm": width, "media": media, "kind": kind}
