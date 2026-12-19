"""An independent QR reader for the codes FCC draws (Group 70b; not a test module).

Written from the QR spec (ISO/IEC 18004, model 2) apart from the encoder
(inventory-hub/qr_encode.py): its tables are written out here by hand, not computed as
the encoder computes them, so a code that reads here was drawn to the spec, not just
to the encoder's own idea of it. It grew from the research reader that checked the
test strip's codes (2026-12-14), now for versions 1 to 10.

`read_grid(grid)` reads a module grid (grid[row][col], True for dark) and answers a
dict: {ok, text, version, level, mask, segments, problems}. Before it trusts the text
it checks: the three finder patterns, their separators and both timing patterns, the
dark module, both copies of the format information (BCH-checked, and equal), every
alignment pattern, both copies of the version information (version 7 and up), the
Reed-Solomon syndromes of every block, and that the bit stream parses to its segments
plus a valid terminator and padding.

`grid_from_picture(img, x0, y0, module_dots, n)` reads the modules out of a 1-bit
picture, checking each module is one solid colour; `quiet_zone(img, ...)` measures the
white around a code.
"""
from __future__ import annotations

# ---- GF(256), QR's field (x^8 + x^4 + x^3 + x^2 + 1) ----
EXP = [0] * 512
LOG = [0] * 256
_v = 1
for _i in range(255):
    EXP[_i] = _v
    LOG[_v] = _i
    _v <<= 1
    if _v & 0x100:
        _v ^= 0x11D
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def gf_mul(a, b):
    if a == 0 or b == 0:
        return 0
    return EXP[LOG[a] + LOG[b]]


def syndromes(codewords, n_ec):
    """S_i = c(alpha^i), i = 0..n_ec-1, with the first codeword the highest power."""
    out = []
    for i in range(n_ec):
        s = 0
        for c in codewords:
            s = gf_mul(s, EXP[i]) ^ c
        out.append(s)
    return out


# ---- the tables, written out (ISO/IEC 18004 table 9): versions 1 to 10 ----
# (version, level) -> list of blocks as (total codewords, data codewords)
BLOCKS = {
    (1, 'L'): [(26, 19)], (1, 'M'): [(26, 16)], (1, 'Q'): [(26, 13)], (1, 'H'): [(26, 9)],
    (2, 'L'): [(44, 34)], (2, 'M'): [(44, 28)], (2, 'Q'): [(44, 22)], (2, 'H'): [(44, 16)],
    (3, 'L'): [(70, 55)], (3, 'M'): [(70, 44)], (3, 'Q'): [(35, 17)] * 2, (3, 'H'): [(35, 13)] * 2,
    (4, 'L'): [(100, 80)], (4, 'M'): [(50, 32)] * 2, (4, 'Q'): [(50, 24)] * 2, (4, 'H'): [(25, 9)] * 4,
    (5, 'L'): [(134, 108)], (5, 'M'): [(67, 43)] * 2,
    (5, 'Q'): [(33, 15)] * 2 + [(34, 16)] * 2, (5, 'H'): [(33, 11)] * 2 + [(34, 12)] * 2,
    (6, 'L'): [(86, 68)] * 2, (6, 'M'): [(43, 27)] * 4, (6, 'Q'): [(43, 19)] * 4, (6, 'H'): [(43, 15)] * 4,
    (7, 'L'): [(98, 78)] * 2, (7, 'M'): [(49, 31)] * 4,
    (7, 'Q'): [(32, 14)] * 2 + [(33, 15)] * 4, (7, 'H'): [(39, 13)] * 4 + [(40, 14)],
    (8, 'L'): [(121, 97)] * 2, (8, 'M'): [(60, 38)] * 2 + [(61, 39)] * 2,
    (8, 'Q'): [(40, 18)] * 4 + [(41, 19)] * 2, (8, 'H'): [(40, 14)] * 4 + [(41, 15)] * 2,
    (9, 'L'): [(146, 116)] * 2, (9, 'M'): [(58, 36)] * 3 + [(59, 37)] * 2,
    (9, 'Q'): [(36, 16)] * 4 + [(37, 17)] * 4, (9, 'H'): [(36, 12)] * 4 + [(37, 13)] * 4,
    (10, 'L'): [(86, 68)] * 2 + [(87, 69)] * 2, (10, 'M'): [(69, 43)] * 4 + [(70, 44)],
    (10, 'Q'): [(43, 19)] * 6 + [(44, 20)] * 2, (10, 'H'): [(43, 15)] * 6 + [(44, 16)] * 2,
}
ALIGN_CENTRES = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34],
                 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}
REMAINDER_BITS = {1: 0, 2: 7, 3: 7, 4: 7, 5: 7, 6: 7, 7: 0, 8: 0, 9: 0, 10: 0}
LEVEL_OF_BITS = {1: 'L', 0: 'M', 3: 'Q', 2: 'H'}
ALNUM = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"


def bch_format(data5):
    rem = data5
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data5 << 10) | (rem & 0x3FF)) ^ 0x5412


def bch_version(version):
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
    return (version << 12) | (rem & 0xFFF)


def mask_bit(mask, r, c):
    if mask == 0: return (r + c) % 2 == 0
    if mask == 1: return r % 2 == 0
    if mask == 2: return c % 3 == 0
    if mask == 3: return (r + c) % 3 == 0
    if mask == 4: return (r // 2 + c // 3) % 2 == 0
    if mask == 5: return (r * c) % 2 + (r * c) % 3 == 0
    if mask == 6: return ((r * c) % 2 + (r * c) % 3) % 2 == 0
    if mask == 7: return ((r + c) % 2 + (r * c) % 3) % 2 == 0
    raise ValueError(mask)


def grid_from_picture(img, x0, y0, m, n, problems):
    """Module (r, c) is dark when its dots are black (a mode '1' picture: 0 is black).
    Every dot of a module must agree."""
    px = img.load()
    grid = []
    for r in range(n):
        row = []
        for c in range(n):
            vals = set()
            for dy in range(m):
                for dx in range(m):
                    vals.add(px[x0 + c * m + dx, y0 + r * m + dy] == 0)
            if len(vals) != 1:
                problems.append(f"module ({r},{c}) is not one solid colour")
            row.append(vals.pop() if len(vals) == 1 else True)
        grid.append(row)
    return grid


def quiet_zone(img, x0, y0, size_dots):
    """The white around a code inside the picture, in dots: {left, right, above, below}
    as (dots, 'ink' or 'edge'), up to the first ink or the picture's edge."""
    px = img.load()
    w, h = img.size

    def white_run(dx, dy, sx, sy):
        k = 0
        while True:
            xs = [sx + dx * (k + 1) + t * (0 if dx else 1) for t in range(size_dots if dy else 1)]
            ys = [sy + dy * (k + 1) + t * (0 if dy else 1) for t in range(size_dots if dx else 1)]
            pts = [(x, y) for x in xs for y in ys]
            if not pts or any(not (0 <= x < w and 0 <= y < h) for x, y in pts):
                return k, 'edge'
            if any(px[x, y] == 0 for x, y in pts):
                return k, 'ink'
            k += 1

    return {'left': white_run(-1, 0, x0, y0), 'right': white_run(1, 0, x0 + size_dots - 1, y0),
            'above': white_run(0, -1, x0, y0), 'below': white_run(0, 1, x0, y0 + size_dots - 1)}


def function_map(n, version):
    fn = [[False] * n for _ in range(n)]

    def mark(r, c):
        if 0 <= r < n and 0 <= c < n:
            fn[r][c] = True

    for (fr, fc) in ((0, 0), (0, n - 7), (n - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                mark(fr + r, fc + c)                  # finder + separator
    for i in range(n):
        mark(6, i)
        mark(i, 6)                                    # timing
    cs = ALIGN_CENTRES[version]
    for ar in cs:
        for ac in cs:
            if (ar, ac) in ((6, 6), (6, cs[-1]), (cs[-1], 6)):
                continue
            for r in range(-2, 3):
                for c in range(-2, 3):
                    mark(ar + r, ac + c)
    for i in range(9):
        mark(8, i)
        mark(i, 8)                                    # format, top-left
    for i in range(8):
        mark(8, n - 1 - i)                            # format, top-right
        mark(n - 1 - i, 8)                            # format, bottom-left (and the dark module)
    if version >= 7:
        for i in range(6):
            for j in range(3):
                mark(i, n - 11 + j)                   # version, top-right
                mark(n - 11 + j, i)                   # version, bottom-left
    return fn


def check_patterns(g, n, version, problems):
    def finder(fr, fc, name):
        for r in range(7):
            for c in range(7):
                ring = max(abs(r - 3), abs(c - 3))
                want = ring != 2  # dark except the ring at distance 2
                if g[fr + r][fc + c] != want:
                    problems.append(f"{name} finder pattern wrong at ({fr + r},{fc + c})")
                    return
    finder(0, 0, 'top-left')
    finder(0, n - 7, 'top-right')
    finder(n - 7, 0, 'bottom-left')
    for i in range(8):  # separators (light)
        for (r, c) in ((7, i), (i, 7), (7, n - 1 - i), (i, n - 8), (n - 8, i), (n - 1 - i, 7)):
            if g[r][c]:
                problems.append(f"separator not light at ({r},{c})")
    for i in range(8, n - 8):
        want = i % 2 == 0
        if g[6][i] != want:
            problems.append(f"horizontal timing wrong at column {i}")
        if g[i][6] != want:
            problems.append(f"vertical timing wrong at row {i}")
    if not g[n - 8][8]:
        problems.append("the dark module is light")
    cs = ALIGN_CENTRES[version]
    for ar in cs:
        for ac in cs:
            if (ar, ac) in ((6, 6), (6, cs[-1]), (cs[-1], 6)):
                continue
            for r in range(-2, 3):
                for c in range(-2, 3):
                    want = max(abs(r), abs(c)) != 1
                    if g[ar + r][ac + c] != want:
                        problems.append(f"alignment pattern at ({ar},{ac}) wrong at ({ar + r},{ac + c})")


def check_version_info(g, n, version, problems):
    """Both 18-bit copies of the version information (version 7 and up): bit i at
    (row i // 3, column n - 11 + i % 3) and at its mirror."""
    want = bch_version(version)
    for name, pos in (('top-right', [(i // 3, n - 11 + i % 3) for i in range(18)]),
                      ('bottom-left', [(n - 11 + i % 3, i // 3) for i in range(18)])):
        raw = 0
        for i, (r, c) in enumerate(pos):
            if g[r][c]:
                raw |= 1 << i
        if raw != want:
            problems.append(f"the {name} version information reads {raw:018b}, not version {version}'s {want:018b}")


def read_format(g, n, problems):
    def bits_from(positions):
        v = 0
        for i, (r, c) in enumerate(positions):
            if g[r][c]:
                v |= 1 << i
        return v

    # Bit i of the 15 (bit 0 the least significant) at these (row, col) places.
    copy1 = [(i, 8) for i in range(6)] + [(7, 8), (8, 8), (8, 7)] + [(8, 14 - i) for i in range(9, 15)]
    copy2 = [(8, n - 1 - i) for i in range(8)] + [(n - 15 + i, 8) for i in range(8, 15)]
    found = []
    for name, pos in (('first', copy1), ('second', copy2)):
        raw = bits_from(pos)
        match = [d for d in range(32) if bch_format(d) == raw]
        if not match:
            problems.append(f"the {name} copy of the format information fails its BCH check ({raw:015b})")
        found.append(match[0] if match else None)
    if found[0] is not None and found[1] is not None and found[0] != found[1]:
        problems.append(f"the two format copies disagree ({found[0]:05b} vs {found[1]:05b})")
    d = found[0] if found[0] is not None else found[1]
    if d is None:
        return None, None
    return LEVEL_OF_BITS[d >> 3], d & 7


def read_codewords(g, n, fn, mask):
    bits = []
    right = n - 1
    while right >= 1:
        if right == 6:
            right = 5
        upward = ((right + 1) & 2) == 0
        for vert in range(n):
            r = n - 1 - vert if upward else vert
            for j in range(2):
                c = right - j
                if not fn[r][c]:
                    bit = g[r][c] ^ mask_bit(mask, r, c)
                    bits.append(1 if bit else 0)
        right -= 2
    words = []
    for i in range(0, len(bits) // 8 * 8, 8):
        v = 0
        for b in bits[i:i + 8]:
            v = (v << 1) | b
        words.append(v)
    return words, len(bits) % 8


def deinterleave(words, blocks):
    n_blocks = len(blocks)
    data_lens = [d for _t, d in blocks]
    ec_len = blocks[0][0] - blocks[0][1]
    data = [[] for _ in range(n_blocks)]
    ec = [[] for _ in range(n_blocks)]
    k = 0
    for i in range(max(data_lens)):
        for b in range(n_blocks):
            if i < data_lens[b]:
                data[b].append(words[k])
                k += 1
    for i in range(ec_len):
        for b in range(n_blocks):
            ec[b].append(words[k])
            k += 1
    return data, ec


def parse(data_bytes, version, problems):
    bits = []
    for v in data_bytes:
        bits.extend((v >> (7 - i)) & 1 for i in range(8))
    pos = 0

    def take(k):
        nonlocal pos
        v = 0
        for b in bits[pos:pos + k]:
            v = (v << 1) | b
        if pos + k > len(bits):
            raise ValueError("ran off the end of the data")
        pos += k
        return v

    text = ''
    segments = []
    while pos + 4 <= len(bits):
        mode = take(4)
        if mode == 0:
            break
        if mode == 0b0010:  # alphanumeric
            count = take(9 if version <= 9 else 11)
            seg = ''
            for _ in range(count // 2):
                v = take(11)
                seg += ALNUM[v // 45] + ALNUM[v % 45]
            if count % 2:
                seg += ALNUM[take(6)]
            segments.append(('alphanumeric', seg))
            text += seg
        elif mode == 0b0100:  # byte
            count = take(8 if version <= 9 else 16)
            seg = bytes(take(8) for _ in range(count)).decode('utf-8', 'replace')
            segments.append(('byte', seg))
            text += seg
        elif mode == 0b0001:  # numeric
            count = take(10 if version <= 9 else 12)
            seg = ''
            left = count
            while left >= 3:
                seg += f"{take(10):03d}"
                left -= 3
            if left == 2:
                seg += f"{take(7):02d}"
            elif left == 1:
                seg += f"{take(4):01d}"
            segments.append(('numeric', seg))
            text += seg
        else:
            problems.append(f"an unexpected mode indicator {mode:04b}")
            break
    # padding: after the terminator, zero bits to a byte boundary, then 0xEC 0x11 ...
    rest_start = (pos + 7) // 8
    if any(bits[pos:rest_start * 8]):
        problems.append("the bits after the terminator, up to the byte boundary, aren't zero")
    pads = data_bytes[rest_start:]
    for i, v in enumerate(pads):
        if v != (0xEC if i % 2 == 0 else 0x11):
            problems.append(f"pad byte {i} is {v:#04x}, not the spec's alternating 0xEC 0x11")
            break
    return text, segments


def read_grid(g):
    """Read a module grid (g[row][col], True for dark): see the module's docstring."""
    problems = []
    n = len(g)
    version = (n - 17) // 4
    if n < 21 or 17 + 4 * version != n or version not in ALIGN_CENTRES or any(len(row) != n for row in g):
        return {'ok': False, 'problems': [f"{n} modules across is no version this reader knows"]}
    check_patterns(g, n, version, problems)
    if version >= 7:
        check_version_info(g, n, version, problems)
    level, mask = read_format(g, n, problems)
    if level is None:
        return {'ok': False, 'problems': problems, 'version': version}
    fn = function_map(n, version)
    words, remainder_bits = read_codewords(g, n, fn, mask)
    blocks = BLOCKS[(version, level)]
    want_words = sum(t for t, _d in blocks)
    if len(words) != want_words:
        problems.append(f"read {len(words)} codewords, the version and level hold {want_words}")
        return {'ok': False, 'problems': problems, 'version': version, 'level': level}
    if remainder_bits != REMAINDER_BITS[version]:
        problems.append(f"{remainder_bits} remainder bits, version {version} has {REMAINDER_BITS[version]}")
    data, ec = deinterleave(words, blocks)
    for b in range(len(blocks)):
        s = syndromes(data[b] + ec[b], len(ec[b]))
        if any(s):
            problems.append(f"block {b + 1}'s Reed-Solomon check fails (syndromes not all zero)")
    data_bytes = [v for blk in data for v in blk]
    try:
        text, segments = parse(data_bytes, version, problems)
    except ValueError as e:
        problems.append(f"the data couldn't be parsed: {e}")
        text, segments = None, []
    return {'ok': not problems, 'text': text, 'version': version, 'level': level, 'mask': mask,
            'segments': segments, 'problems': problems}
