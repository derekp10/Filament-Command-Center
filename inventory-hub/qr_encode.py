"""FCC's own QR code encoder, for the labels it draws (Group 70b.2).

QR model 2 (ISO/IEC 18004), versions 1 to 10, the alphanumeric mode (every FCC label:
"ID:57", "FIL:12", "LOC:SHELF-1", "LOC:SHELF-1:SLOT:3" upper case) and the byte mode
(UTF-8, for a place id with lower case or other characters), every error-correction
level, and the standard choice of mask (the lowest penalty, the lowest mask on a tie),
which is P-touch's own: the research encoder this grew from drew the code on Derek's
#232 label module for module (2026-12-14). Pure Python, no library: FCC adds none for
this (a QR library was not taken on, 2026-12-16).

`encode(text)` answers (matrix, info): matrix[y][x] is True for a dark module, info
{version, level, mode, mask, size}. The code is the smallest version that holds the
text at the level asked (H, the highest, for every FCC label); a text no version up to
`max_version` holds raises TooLong.

tests/qr_reader.py reads codes back by its own tables, written from the spec apart from
this file, and checks every pattern, both format copies, the version information, the
Reed-Solomon check of every block and the text (tests/test_qr_encode_70b.py).
"""
from __future__ import annotations

# ---- GF(256), the field QR codes use (x^8 + x^4 + x^3 + x^2 + 1) ----
_EXP = [0] * 512
_LOG = [0] * 256
_v = 1
for _i in range(255):
    _EXP[_i] = _v
    _LOG[_v] = _i
    _v <<= 1
    if _v & 0x100:
        _v ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gmul(a, b):
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _rs_ec(data, n):
    """The n Reed-Solomon error-correction codewords of one block's data."""
    gen = [1]
    for i in range(n):
        new = [0] * (len(gen) + 1)
        for j, c in enumerate(gen):
            new[j] ^= c
            new[j + 1] ^= _gmul(c, _EXP[i])
        gen = new
    rem = [0] * n
    for b in data:
        f = b ^ rem[0]
        rem = rem[1:] + [0]
        for j in range(n):
            rem[j] ^= _gmul(gen[j + 1], f)
    return rem


ALNUM = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"
LEVELS = ("L", "M", "Q", "H")
_FORMAT_LEVEL = {"L": 1, "M": 0, "Q": 3, "H": 2}
MAX_VERSION = 10
# Per version 1..10 (index 0 is version 1): the codewords the symbol holds, and for each
# level the error-correction codewords per block and the number of blocks.
_TOTAL = (26, 44, 70, 100, 134, 172, 196, 242, 292, 346)
_EC_PER_BLOCK = {
    "L": (7, 10, 15, 20, 26, 18, 20, 24, 30, 18),
    "M": (10, 16, 26, 18, 24, 16, 18, 22, 22, 26),
    "Q": (13, 22, 18, 26, 18, 24, 18, 22, 20, 24),
    "H": (17, 28, 22, 16, 22, 28, 26, 26, 24, 28),
}
_BLOCKS = {
    "L": (1, 1, 1, 1, 1, 2, 2, 2, 2, 4),
    "M": (1, 1, 1, 2, 2, 4, 4, 4, 5, 5),
    "Q": (1, 1, 2, 2, 4, 4, 6, 6, 8, 8),
    "H": (1, 1, 2, 4, 4, 4, 5, 6, 8, 8),
}


class TooLong(ValueError):
    """The text doesn't fit in a QR code of the largest version allowed."""


def block_sizes(version, level):
    """[(total codewords, data codewords)] of each block, the short blocks first."""
    total = _TOTAL[version - 1]
    n = _BLOCKS[level][version - 1]
    ec = _EC_PER_BLOCK[level][version - 1]
    short = total // n
    n_long = total % n
    return [(short, short - ec)] * (n - n_long) + [(short + 1, short + 1 - ec)] * n_long


def data_capacity(version, level):
    return sum(d for _t, d in block_sizes(version, level))


def _count_bits(mode, version):
    if mode == "alphanumeric":
        return 9 if version <= 9 else 11
    return 8 if version <= 9 else 16


def _segment_bits(text, version):
    """The mode, count and data bits of the one segment that holds the text."""
    bits = []

    def put(v, n):
        bits.extend((v >> i) & 1 for i in range(n - 1, -1, -1))

    if all(c in ALNUM for c in text):
        put(0b0010, 4)
        put(len(text), _count_bits("alphanumeric", version))
        for i in range(0, len(text) - 1, 2):
            put(ALNUM.index(text[i]) * 45 + ALNUM.index(text[i + 1]), 11)
        if len(text) % 2:
            put(ALNUM.index(text[-1]), 6)
        return bits, "alphanumeric"
    data = text.encode("utf-8")
    if len(data) >= 1 << _count_bits("byte", version):
        return None, "byte"
    put(0b0100, 4)
    put(len(data), _count_bits("byte", version))
    for b in data:
        put(b, 8)
    return bits, "byte"


def _data_codewords(bits, cap):
    """Terminator, padding to a byte, then the spec's alternating pad bytes."""
    bits = list(bits)
    bits += [0] * min(4, cap * 8 - len(bits))
    bits += [0] * ((8 - len(bits) % 8) % 8)
    out = []
    for i in range(0, len(bits), 8):
        v = 0
        for b in bits[i:i + 8]:
            v = (v << 1) | b
        out.append(v)
    k = 0
    while len(out) < cap:
        out.append((0xEC, 0x11)[k % 2])
        k += 1
    return out


def _interleave(data, version, level):
    """Split the data codewords into blocks, add each block's error correction, and
    interleave: the data codewords by index across the blocks, then the EC codewords."""
    blocks, k = [], 0
    for total, n_data in block_sizes(version, level):
        part = data[k:k + n_data]
        k += n_data
        blocks.append((part, _rs_ec(part, total - n_data)))
    out = []
    for i in range(max(len(d) for d, _e in blocks)):
        for d, _e in blocks:
            if i < len(d):
                out.append(d[i])
    for i in range(len(blocks[0][1])):
        for _d, e in blocks:
            out.append(e[i])
    return out


def _format_bits(level, mask):
    data5 = _FORMAT_LEVEL[level] << 3 | mask
    rem = data5
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return (data5 << 10 | (rem & 0x3FF)) ^ 0x5412


def _version_bits(version):
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
    return version << 12 | (rem & 0xFFF)


def alignment_centres(version):
    if version == 1:
        return []
    n_align = version // 7 + 2
    step = (version * 8 + n_align * 3 + 5) // (n_align * 4 - 4) * 2
    size = 17 + 4 * version
    return list(reversed([size - 7 - i * step for i in range(n_align - 1)] + [6]))


def _remainder_bits(version):
    return 0 if version == 1 or version >= 7 else 7


_MASKS = (
    lambda x, y: (x + y) % 2 == 0,
    lambda x, y: y % 2 == 0,
    lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
)


def _penalty(M, size):
    s = 0
    lines = [M[y] for y in range(size)] + [[M[y][x] for y in range(size)] for x in range(size)]
    for ln in lines:
        run = 1
        for k in range(1, size):
            if ln[k] == ln[k - 1]:
                run += 1
            else:
                s += (run - 2) if run >= 5 else 0
                run = 1
        s += (run - 2) if run >= 5 else 0
        st = "".join("1" if c else "0" for c in ln)
        for pat in ("10111010000", "00001011101"):
            s += 40 * sum(1 for k in range(len(st)) if st.startswith(pat, k))
    for y in range(size - 1):
        for x in range(size - 1):
            if M[y][x] == M[y][x + 1] == M[y + 1][x] == M[y + 1][x + 1]:
                s += 3
    dark = sum(sum(r) for r in M)
    return s + 10 * (abs(dark * 20 - size * size * 10) // (size * size))


def choose_version(text, level="H", max_version=MAX_VERSION):
    """(version, bits, mode) of the smallest version that holds the text at this level."""
    if level not in LEVELS:
        raise ValueError(f"no such error-correction level: {level!r}")
    if not isinstance(text, str) or not text:
        raise ValueError("a QR code needs some text")
    for version in range(1, max_version + 1):
        bits, mode = _segment_bits(text, version)
        if bits is not None and len(bits) <= data_capacity(version, level) * 8:
            return version, bits, mode
    raise TooLong(f"{text!r} doesn't fit in a QR code up to version {max_version} at level {level}")


def encode(text, level="H", max_version=MAX_VERSION):
    """The QR code of the text: (matrix, info). matrix[y][x] is True for a dark module."""
    version, bits, mode = choose_version(text, level, max_version)
    data = _data_codewords(bits, data_capacity(version, level))
    codewords = _interleave(data, version, level)
    size = 17 + 4 * version
    M = [[False] * size for _ in range(size)]
    F = [[False] * size for _ in range(size)]

    def setf(x, y, dark):
        M[y][x], F[y][x] = dark, True

    for i in range(size):                                   # timing patterns
        setf(6, i, i % 2 == 0)
        setf(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):   # finders and their separators
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                xx, yy = cx + dx, cy + dy
                if 0 <= xx < size and 0 <= yy < size:
                    setf(xx, yy, max(abs(dx), abs(dy)) not in (2, 4))
    centres = alignment_centres(version)
    for ay in centres:
        for ax in centres:
            if (ax, ay) in ((6, 6), (6, centres[-1]), (centres[-1], 6)):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    setf(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)
    if version >= 7:
        vbits = _version_bits(version)
        for i in range(18):
            dark = (vbits >> i) & 1 == 1
            a, b = size - 11 + i % 3, i // 3
            setf(a, b, dark)
            setf(b, a, dark)

    def draw_format(mask):
        fb = _format_bits(level, mask)

        def g(i):
            return (fb >> i) & 1 == 1

        for i in range(6):
            setf(8, i, g(i))
        setf(8, 7, g(6))
        setf(8, 8, g(7))
        setf(7, 8, g(8))
        for i in range(9, 15):
            setf(14 - i, 8, g(i))
        for i in range(8):
            setf(size - 1 - i, 8, g(i))
        for i in range(8, 15):
            setf(8, size - 15 + i, g(i))
        setf(8, size - 8, True)                             # the dark module

    draw_format(0)                                          # reserves the format areas
    allbits = [(c >> i) & 1 for c in codewords for i in range(7, -1, -1)]
    allbits += [0] * _remainder_bits(version)
    i, right = 0, size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                xx = right - j
                yy = size - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not F[yy][xx] and i < len(allbits):
                    M[yy][xx] = allbits[i] == 1
                    i += 1
        right -= 2

    def apply(mk):
        test = _MASKS[mk]
        for y in range(size):
            for x in range(size):
                if not F[y][x] and test(x, y):
                    M[y][x] = not M[y][x]

    scores = []
    for mk in range(8):
        apply(mk)
        draw_format(mk)
        scores.append((_penalty(M, size), mk))
        apply(mk)
    mask = min(scores)[1]
    apply(mask)
    draw_format(mask)
    return M, {"version": version, "level": level, "mode": mode, "mask": mask, "size": size}
