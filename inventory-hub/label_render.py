"""FCC's own label drawer (Group 70b.2).

Draws a label as the PT-P710BT prints it: a 1-bit picture 128 dots across the tape (180 dpi) and
360 dots an inch along it, the printer's high resolution, which Derek picked from the test strips
(2026-12-15: "high reads better"). Its letters are fitted to that grid by FreeType from the font's
own hinting (Liberation Sans, in fonts/, under the SIL OFL): the way Windows draws P-touch's
letters, which Pillow's own text drawing can't do (it hints on a square grid).

Two looks (Group 70b, D2 (c); Derek, 2026-12-15: "That way if I find a bug, or soemthing that
doesn't look right, I can fall back to the original version"):

  * 'r', the new look, layout R (Derek, 2026-12-15: "Um R, definitely R"), for spool and filament
    labels: the QR code as big as the tape takes (21 squares of 6 dots, 17.8 mm); the number big
    with the brand and the type beside it, the colour in the middle, the hex and the numbers at the
    bottom, the three groups spaced apart, rows told apart by weight (number, brand, type and the
    bottom numbers Bold; colour and hex Regular). Nothing under 13 dots tall (Derek, 2026-12-15:
    "13 is probably the smallest"), unless the words can't fit otherwise (`Label.cramped`).
  * 'copy', today's P-touch templates (spool, swatch, location, slot), drawn from their geometry
    (TEMPLATES, read from Derek's .lbx files on 2026-12-14): each value as large as fits its frame,
    as P-touch shrinks it. Location and slot labels have only this look until they get their own.

The words are a label CSV row (labels_csv's columns), so a label FCC draws says what P-touch's would
say. QR codes come from qr_encode (level H). Nothing here reads Spoolman or the disk but its fonts.

Pillow and freetype-py are imported only when a label is drawn: prod's app installs them only once
its Command is edited at the release that brings requirements.txt (Group 70b, D1), and FCC must
start without them. `available()` says whether they are there; `draw` raises `Unavailable`, in
words, when they aren't.
"""
import io
import math
import os
import threading

import qr_encode  # type: ignore

FONTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts')
FONT_FILES = {'R': 'LiberationSans-Regular.ttf', 'B': 'LiberationSans-Bold.ttf'}

BAND = 128            # dots across the tape the printer prints (180 dpi): 18.06 mm of 24 mm tape
TAPE_ROWS = 170       # the whole 24 mm tape at 180 dpi; the band sits in its middle
DPI_ALONG = 360
DPI_ACROSS = 180
FEED = 28             # 2 mm at 360 dpi: the driver's margin at each end of a label
R_LENGTH = 688        # a layout R label: today's spool label, 48.54 mm, to the dot
FLOOR = 13            # the smallest letters Derek reads at arm's length (second test strip)

KINDS = ('spool', 'filament', 'location', 'slot')
LOOKS = ('r', 'copy')
R_KINDS = ('spool', 'filament')

_LOCK = threading.RLock()        # FreeType faces are shared, and not safe across threads
_LIBS = []
_FACES = {}


class Unavailable(Exception):
    """FCC can't draw labels here: a library or a font is missing. `words` says which."""

    def __init__(self, words):
        Exception.__init__(self, words)
        self.words = words


class DoesNotFit(Exception):
    """A label's words don't fit it even at the smallest size. `words` says which label."""

    def __init__(self, words):
        Exception.__init__(self, words)
        self.words = words


def _libs():
    if not _LIBS:
        try:
            import freetype  # type: ignore
        except Exception:
            raise Unavailable("FCC can't draw labels yet: its text library (freetype-py) isn't "
                              "installed. FCC's requirements.txt lists it.")
        try:
            from PIL import Image  # type: ignore
        except Exception:
            raise Unavailable("FCC can't draw labels yet: its picture library (Pillow) isn't "
                              "installed. FCC's requirements.txt lists it.")
        _LIBS.extend([freetype, Image])
    return _LIBS[0], _LIBS[1]


def available():
    """(True, '') when labels can be drawn here, else (False, why in words)."""
    try:
        with _LOCK:
            _libs()
            for weight in FONT_FILES:
                _face(weight)
        return True, ''
    except Unavailable as e:
        return False, e.words


def look_for(kind, look):
    """The look a label of this kind is drawn in: location and slot labels have only the copy."""
    if look == 'r' and kind not in R_KINDS:
        return 'copy'
    return look if look in LOOKS else 'r'


# --------------------------------------------------------------------------- the page

class _Canvas:
    """A 1-bit page: `w` dots along the tape (360 dpi) by `h` across (180 dpi); 1 is black."""

    def __init__(self, w, h=BAND):
        self.w, self.h = w, h
        self.bits = bytearray(w * h)

    def dot(self, x, y):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.bits[y * self.w + x] = 1

    def box(self, x0, y0, x1, y1):
        """Every dot from (x0, y0) to (x1, y1), both included."""
        x0, x1 = max(0, x0), min(self.w - 1, x1)
        for y in range(max(0, y0), min(self.h - 1, y1) + 1):
            row = y * self.w
            for x in range(x0, x1 + 1):
                self.bits[row + x] = 1

    def black(self, x, y):
        return bool(self.bits[y * self.w + x])

    def image(self):
        """A Pillow image, mode '1' (white 1, black 0)."""
        _, Image = _libs()
        grey = bytes(self.bits).translate(_TO_GREY)
        return Image.frombytes('L', (self.w, self.h), grey).point(lambda v: 255 if v >= 128 else 0, '1')


_TO_GREY = bytes([255, 0] + [0] * 254)


# --------------------------------------------------------------------------- letters on the printer's grid

class _Face:
    """One font drawn as the printer's page draws it: FreeType fits each letter to the real grid,
    360 dots an inch along the tape (x) and 180 across (y), from the font's own hinting; each dot
    black or white. `px` is the em in 180-dpi rows."""

    def __init__(self, path):
        freetype, _ = _libs()
        self.face = freetype.Face(path)
        self.px = None
        self.cache = {}

    def has(self, ch):
        return self.face.get_char_index(ch) != 0

    def glyph(self, ch, px):
        key = (ch, px)
        g = self.cache.get(key)
        if g is None:
            freetype, _ = _libs()
            if self.px != px:
                self.face.set_char_size(0, int(round(px * 64)), 144, 72)   # x ppem 2px, y ppem px
                self.px = px
            self.face.load_char(ch, freetype.FT_LOAD_RENDER | freetype.FT_LOAD_TARGET_MONO)
            gl = self.face.glyph
            bm = gl.bitmap
            buf = bytes(bm.buffer)
            mono = bm.pixel_mode == freetype.FT_PIXEL_MODE_MONO
            dots = []
            for r in range(bm.rows):
                for c in range(bm.width):
                    if mono:
                        on = buf[r * bm.pitch + (c >> 3)] & (0x80 >> (c & 7))
                    else:
                        on = buf[r * bm.pitch + c] >= 128
                    if on:
                        dots.append((gl.bitmap_left + c, r - gl.bitmap_top))
            g = (gl.advance.x, tuple(dots), gl.bitmap_top, bm.rows - gl.bitmap_top)
            self.cache[key] = g
        return g

    def width(self, text, px):
        """Its advance, in 360-dpi dots."""
        return sum(self.glyph(ch, px)[0] for ch in text) / 64.0

    def draw(self, cv, x, base, text, px):
        pen = 0
        for ch in text:
            adv, dots, _, _ = self.glyph(ch, px)
            ox = x + int(round(pen / 64.0))
            for dx, dy in dots:
                cv.dot(ox + dx, base + dy)
            pen += adv

    def cap(self, px):
        return self.glyph('H', px)[2]

    def ink_top(self, text, px):
        """How many rows over its baseline the text's ink reaches (an accent on a capital
        reaches over the cap height)."""
        return max([self.glyph(ch, px)[2] for ch in text] or [0])

    def desc(self, px):
        return max(self.glyph(c, px)[3] for c in 'gpy(')


def _face(weight):
    f = _FACES.get(weight)
    if f is None:
        path = os.path.join(FONTS_DIR, FONT_FILES[weight])
        if not os.path.isfile(path):
            raise Unavailable("FCC can't draw labels: its label font %s is missing from its fonts "
                              "folder. Installing FCC's files again puts it back." % FONT_FILES[weight])
        f = _FACES[weight] = _Face(path)
    return f


def _words(value, missing):
    """A row's value as one line of words: spaces made one, and a character the font doesn't
    have drawn as '?' (each noted in `missing`)."""
    text = ' '.join(str(value if value is not None else '').split())
    face = _face('R')
    out = []
    for ch in text:
        if face.has(ch):
            out.append(ch)
        else:
            missing.add(ch)
            out.append('?')
    return ''.join(out)


# --------------------------------------------------------------------------- fitting words (layout R)

GAP, GAP_G = 4, 7       # rows between the lines of one group; between two groups


class _Fitter:
    def __init__(self, face, hard=False):
        self.ft = face
        self.hard = hard      # a word wider than its line is broken (the last resort)

    def _pieces(self, word, px, w):
        out, cur = [], ''
        for ch in word:
            if cur and self.ft.width(cur + ch, px) > w:
                out.append(cur)
                cur = ch
            else:
                cur += ch
        out.append(cur)
        return out

    def greedy(self, words, px, w):
        out, cur = [], []
        for wd in words:
            if self.ft.width(wd, px) > w:
                if not self.hard:
                    return None
                pieces = self._pieces(wd, px, w)
                if cur:
                    out.append(' '.join(cur))
                out.extend(pieces[:-1])
                cur = [pieces[-1]]
                continue
            if cur and self.ft.width(' '.join(cur + [wd]), px) > w:
                out.append(' '.join(cur))
                cur = [wd]
            else:
                cur.append(wd)
        out.append(' '.join(cur))
        return out

    def options(self, text, px, w, lines):
        got = []
        if self.ft.width(text, px) <= w:
            got.append(([text], False))
        k = text.find(' (')
        if k > 0 and lines >= 2:
            head, tail = text[:k], text[k + 1:]
            if self.ft.width(head, px) <= w and self.ft.width(tail, px) <= w:
                got.append(([head, tail], False))
        gr = self.greedy(text.split(' '), px, w)
        if gr and len(gr) <= lines:
            inside = k > 0 and len(gr) > 1 and not any(ln.startswith('(') for ln in gr[1:])
            got.append((gr, inside))
        return got

    def fit(self, text, max_px, min_px, w, lines):
        """The biggest size from max_px down to min_px whose lines fit `w`, at most `lines` of
        them, a break inside brackets or a second line costing a little: (px, lines) or None."""
        best = None
        for px in range(max_px, min_px - 1, -1):
            for ls, inside in self.options(text, px, w, lines):
                score = px - 3 * (len(ls) - 1) - (2 if inside else 0)
                if best is None or score > best[0]:
                    best = (score, px, ls)
        return (best[1], best[2]) if best else None

    def block_height(self, px, n):
        pitch = round(px * 1.1)
        return self.ft.cap(px) + (n - 1) * pitch + self.ft.desc(px), pitch


def _ink_desc(ft, text, px):
    """How many rows a line's own letters reach below its baseline (0 for a line with no y, g, p
    or the like)."""
    return max([0] + [ft.glyph(ch, px)[3] for ch in text])


def _beside_pitch(ft, px, first):
    """Baseline to baseline for a brand on two lines beside the number: tight, but clear of the
    first line's descenders."""
    return ft.cap(px) + _ink_desc(ft, first, px) + max(3, round(px * 0.25))


def _lay_items(items, w, room, gaps):
    """The biggest sizes that fit `room` rows: each line its own fitter and range, the biggest
    one made smaller until the whole fits. ([(px, lines)], [heights]) or None."""
    caps = [it['max'] for it in items]
    while True:
        laid = []
        for it, mx in zip(items, caps):
            got = it['fit'].fit(it['text'], mx, it['min'], w, it['lines'])
            if got is None:
                return None
            laid.append(got)
        hs = [it['fit'].block_height(px, len(ls))[0] for it, (px, ls) in zip(items, laid)]
        if sum(hs) + sum(gaps) <= room:
            return laid, hs
        cands = [i for i, (px, _ls) in enumerate(laid) if px > items[i]['min']]
        if not cands:
            return None
        i = max(cands, key=lambda k: laid[k][0])
        caps[i] = laid[i][0] - 1


# Where an FCC label's code stands: at the print area's edge, the printer's 2 mm margin (its
# smallest: Brother's raster reference, 2.3.3) the white before it, and WORDS_AFTER squares of
# white between it and the words. The QR standard asks for 4 squares of white; Derek's cheaper
# scanner read this spacing through his Drybox, and "the tighter labels read better to me"
# (2026-12-16): it gives the words 2.3 mm more than 4 squares before and 3 after did.
WORDS_AFTER = 2


def _qr_r(cv, text):
    """The code at the label's left, as big as the tape takes (6-dot squares for every FCC label
    text that fits a 21-square code), at the print area's edge (WORDS_AFTER above).
    Returns (its record, where the words may start)."""
    M, info = qr_encode.encode(text, 'H')
    n = len(M)
    m = min(6, BAND // n)
    x0 = 0
    y0 = (BAND - n * m) // 2
    for r, row in enumerate(M):
        for c, dark in enumerate(row):
            if dark:
                x = x0 + c * 2 * m
                cv.box(x, y0 + r * m, x + 2 * m - 1, y0 + r * m + m - 1)
    rec = dict(text=text, version=info['version'], level=info['level'], squares=n,
               along=2 * m, across=m, x=x0, y=y0)
    return rec, x0 + n * 2 * m + WORDS_AFTER * 2 * m


# The hex is bold, as the line under it (Derek, 2026-12-16, after the first real print: "I'd almost
# be tempted to change the size/format of the hex to match the RGB as it seems a little small")
R_WEIGHTS = dict(number='B', brand='B', color='R', type='B', hex='B', info='B')
ARRANGEMENTS = dict(bt='the brand and the type beside the number',
                    b1='the brand beside the number, the type under it',
                    b2='the brand on two lines beside the number, the type under it',
                    under='the brand and the type under the number')

# Then the words grow into the rows the tape still has (Derek, 2026-12-17, D6 (b): "I want as much
# of that space used to make the words as legible as possible"; "Large and legible is always
# prefered, on every item"). Each line grows by the same share of its size here, the line with the
# smallest share first (the first of R_ORDER on a tie), one dot at a time, until no line can: a
# line its width stops keeps its size, and the rows go to the others. No line is ever smaller than
# the plan above makes it, and the arrangement stays the plan's. A line breaks onto one more line
# only when that leaves it bigger after the fitter's own price of a line (3 dots, 2 more for a
# break inside brackets), so a colour that fills its line becomes two only when it gains 4 dots.
# The number stays the biggest line and the colour the biggest under it: the colour grows to 3/4
# of the number at most (R_UNDER_NUMBER) and the number to twice the colour (R_OVER_COLOR, as the
# plan has them), and the brand, the type, the hex and the numbers at the bottom to 85% of the
# colour (R_UNDER_COLOR; the plan has them at 70% to 85%), so the lines keep looking like what
# they are; a line the plan made bigger stays as big (and the number twice the colour keeps a
# brand over a type beside it from drifting apart: a bigger number alone pulled them 20 rows
# apart). A line with no words doesn't grow.
R_BASE = dict(number=40, brand=17, type=16, color=20, hex=14, info=14)
R_UNDER_NUMBER = 0.75
R_OVER_COLOR = 2.0
R_UNDER_COLOR = 0.85
R_ORDER = ('color', 'number', 'brand', 'type', 'hex', 'info')
R_MAX_LINES = dict(brand=1, type=2, color=3, hex=1, info=1)


def _r_texts(kind, row, missing):
    """What a layout R label says, from its label CSV row."""
    hexv = _words(row.get('Hex'), missing).lstrip('#').upper()
    t = dict(brand=_words(row.get('Brand'), missing), color=_words(row.get('Color'), missing),
             type=_words(row.get('Type'), missing), hex=('#' + hexv) if hexv else '')
    sid = _words(row.get('ID'), missing)
    if kind == 'spool':
        t['number'] = '#' + sid
        fil = _words(row.get('filament_id'), missing)
        ven = _words(row.get('filament_vendor_id'), missing)
        parts = (['FIL ' + fil] if fil else []) + (['VEN ' + ven] if ven else [])
        t['info'] = '  '.join(parts)
    else:
        # A swatch's number reads #67, as a spool label's does (Derek, 2026-12-16, (b): "I perfer
        # the same look consistancy"); its R, G and B line tells it from a spool label ("The RGB
        # values are the give away"), and its code still reads FIL:67.
        t['number'] = '#' + sid
        rgb = [_words(row.get(c), missing) for c in ('Red', 'Green', 'Blue')]
        t['info'] = '  '.join('%s %s' % (k, v) for k, v in zip('RGB', rgb)) if all(rgb) else ''
    return t


def _layout_r(kind, row, floor, hard, missing, grow=True):
    """One layout R label's print area, or None when its words don't fit at `floor`. Its words
    are planned at the sizes below, then grown into the rows left (R_BASE above); `grow=False`
    keeps the plan's sizes (the tests compare the two)."""
    F = {role: _Fitter(_face(wt), hard) for role, wt in R_WEIGHTS.items()}
    cv = _Canvas(R_LENGTH - 2 * FEED)
    qr, tx = _qr_r(cv, str(row.get('QR_Code') or ''))
    tw = cv.w - 2 - tx
    t = _r_texts(kind, row, missing)
    num = t['number']
    nft = F['number'].ft

    def item(role, mx, lines):
        return dict(role=role, text=t[role], max=mx, min=floor, lines=lines, fit=F[role])

    color = item('color', 20, 3)
    typ = item('type', 16, 2)
    bottom = [it for it in (item('hex', 14, 1), item('info', 14, 1)) if it['text']]

    def lower(type_below, brand_below=None):
        top_items = ([brand_below] if brand_below else []) + ([typ] if type_below else [])
        items = top_items + [color] + bottom
        groups = [0] * len(top_items) + [1] + [2] * len(bottom)   # top, middle, bottom
        first = GAP if groups[0] == 0 else GAP_G
        gaps = [GAP if groups[i] == groups[i + 1] else GAP_G for i in range(len(items) - 1)]
        return items, first, gaps

    def beside_try(npx, bmin, mode):
        nw = int(math.ceil(nft.width(num, npx)))
        hn = nft.cap(npx)
        side = tw - nw - 14
        bf, tf = F['brand'], F['type']
        if mode == 'bt':                     # the brand over the type, beside the number
            b = bf.fit(t['brand'], 17, bmin, side, 1)
            ty = tf.fit(t['type'], 16, floor, side, 1)
            if not (b and ty) or (bf.ft.cap(b[0]) + _ink_desc(bf.ft, b[1][0], b[0]) + GAP
                                  + tf.ft.cap(ty[0]) > hn):
                return None
            return (nw, hn, [('top', 'brand', b), ('base', 'type', ty)], False,
                    _ink_desc(tf.ft, ty[1][0], ty[0]))
        if mode == 'b1':                     # the brand alone beside the number, the type below
            b = bf.fit(t['brand'], 17, bmin, side, 1)
            if not b or bf.ft.cap(b[0]) > hn:
                return None
            return nw, hn, [('base', 'brand', b)], True, _ink_desc(bf.ft, b[1][0], b[0])
        if ' ' not in t['brand'].strip():    # 'b2': the brand on two lines beside the number
            return None
        for bpx in range(17, bmin - 1, -1):
            cand = bf.fit(t['brand'], bpx, bpx, side, 2)
            if cand and len(cand[1]) == 2:
                pitch = _beside_pitch(bf.ft, bpx, cand[1][0])
                if bf.ft.cap(bpx) + pitch <= hn:
                    return (nw, hn, [('two', 'brand', cand, pitch)], True,
                            _ink_desc(bf.ft, cand[1][1], bpx))
        return None

    def attempt(npx, bmin, mode):
        if mode == 'under':                  # the brand on a line of its own under the number
            nw = int(math.ceil(nft.width(num, npx)))
            hn = nft.cap(npx)
            beside, type_below, below = [], True, 0
            items, first, gaps = lower(True, item('brand', 17, 1))
        else:
            got = beside_try(npx, bmin, mode)
            if not got:
                return None
            nw, hn, beside, type_below, below = got
            items, first, gaps = lower(type_below)
        first_group = first == GAP_G
        if below:                            # the line on the number's baseline reaches below it:
            first = max(first, below + GAP)  # GAP rows from its lowest letter, as between lines
        if nw > tw:
            return None
        res = _lay_items(items, tw, BAND - 2 - hn - first, gaps)
        if not res:
            return None
        return dict(npx=npx, nw=nw, hn=hn, beside=beside, items=items, first=first, gaps=gaps,
                    laid=res[0], hs=res[1], mode=mode, first_group=first_group)

    plan = None
    for npx in range(40, 29, -1):            # the research look first: the type beside the number
        plan = attempt(npx, 15, 'bt')
        if plan:
            break
    if plan is None:
        for bmin in (15, floor):
            for npx in range(40, 29, -1):
                for mode in ('bt', 'b1', 'b2'):
                    plan = attempt(npx, bmin, mode)
                    if plan:
                        break
                if plan:
                    break
            if plan:
                break
    if plan is None:                         # a brand too long to stand beside the number
        for npx in range(40, 25, -1):
            plan = attempt(npx, floor, 'under')
            if plan:
                break
    if plan is None:
        return None

    def lines_at(role, px, w, most, exactly=None):
        """How `role`'s words take width `w` at exactly `px`, the fitter's best way: (lines, its
        size less the fitter's price of its lines) or None."""
        best = None
        for ls, inside in F[role].options(t[role], px, w, most):
            if exactly and len(ls) != exactly:
                continue
            worth = px - 3 * (len(ls) - 1) - (2 if inside else 0)
            if best is None or worth > best[1]:
                best = (ls, worth)
        return best

    def realise(mode, size):
        """The plan of `mode` with every line at exactly its size in `size`, as attempt() lays
        it: (plan, None), or (None, 'stop') when a line's width or the rows don't fit (a bigger
        line never fits better), or (None, 'wait') when a line beside the number is taller than
        it (a bigger number may make room)."""
        npx = size['number']
        nw = int(math.ceil(nft.width(num, npx)))
        hn = nft.cap(npx)
        if nw > tw:
            return None, 'stop'
        side = tw - nw - 14
        bf, tf = F['brand'].ft, F['type'].ft
        worth = {'number': npx}
        beside, below, top_roles = [], 0, []
        if mode == 'bt':
            b = lines_at('brand', size['brand'], side, 1)
            ty = lines_at('type', size['type'], side, 1)
            if not (b and ty):
                return None, 'stop'
            if (bf.cap(size['brand']) + _ink_desc(bf, b[0][0], size['brand']) + GAP
                    + tf.cap(size['type']) > hn):
                return None, 'wait'
            beside = [('top', 'brand', (size['brand'], b[0])), ('base', 'type', (size['type'], ty[0]))]
            worth['brand'], worth['type'] = b[1], ty[1]
            below = _ink_desc(tf, ty[0][0], size['type'])
        elif mode == 'b1':
            b = lines_at('brand', size['brand'], side, 1)
            if not b:
                return None, 'stop'
            if bf.cap(size['brand']) > hn:
                return None, 'wait'
            beside = [('base', 'brand', (size['brand'], b[0]))]
            worth['brand'] = b[1]
            below = _ink_desc(bf, b[0][0], size['brand'])
        elif mode == 'b2':
            b = lines_at('brand', size['brand'], side, 2, exactly=2)
            if not b:
                return None, 'stop'
            pitch = _beside_pitch(bf, size['brand'], b[0][0])
            if bf.cap(size['brand']) + pitch > hn:
                return None, 'wait'
            beside = [('two', 'brand', (size['brand'], b[0]), pitch)]
            worth['brand'] = b[1]
            below = _ink_desc(bf, b[0][1], size['brand'])
        else:
            top_roles.append('brand')
        if mode != 'bt':
            top_roles.append('type')
        roles = top_roles + ['color'] + [r for r in ('hex', 'info') if t[r]]
        groups = [0] * len(top_roles) + [1] + [2] * (len(roles) - len(top_roles) - 1)
        first = GAP if groups[0] == 0 else GAP_G
        first_group = first == GAP_G
        if below:
            first = max(first, below + GAP)
        gaps = [GAP if groups[i] == groups[i + 1] else GAP_G for i in range(len(roles) - 1)]
        items, laid, hs = [], [], []
        for role in roles:
            got = lines_at(role, size[role], tw, R_MAX_LINES[role])
            if not got:
                return None, 'stop'
            worth[role] = got[1]
            items.append(dict(role=role, text=t[role], fit=F[role]))
            laid.append((size[role], got[0]))
            hs.append(F[role].block_height(size[role], len(got[0]))[0])
        if hn + first + sum(hs) + sum(gaps) > BAND - 2:
            return None, 'stop'
        return dict(npx=npx, nw=nw, hn=hn, beside=beside, items=items, first=first, gaps=gaps,
                    laid=laid, hs=hs, mode=mode, first_group=first_group, worth=worth), None

    if grow:
        size = {'number': plan['npx']}
        for b in plan['beside']:
            size[b[1]] = b[2][0]
        for itm, (px, _ls) in zip(plan['items'], plan['laid']):
            size[itm['role']] = px
        cur = realise(plan['mode'], size)[0]
        colour = bool(t['color'].strip())
        done = {r for r in size if r != 'number' and not t[r].strip()}
        waiting = set()                      # held by another line, until a line grows
        while cur:
            live = [r for r in size if r not in done and r not in waiting]
            if not live:
                break
            role = min(live, key=lambda r: (cur['worth'][r] / float(R_BASE[r]), R_ORDER.index(r)))
            if role == 'number':
                most = int(size['color'] * R_OVER_COLOR) if colour else None
            elif role == 'color':
                most = int(size['number'] * R_UNDER_NUMBER)
            else:
                most = int((size['color'] if colour else size['number']) * R_UNDER_COLOR)
            step, held = None, False
            for px in range(size[role] + 1, size[role] + 8):
                if most is not None and px > most:
                    held = True
                    break
                got, why = realise(plan['mode'], dict(size, **{role: px}))
                if got is None:              # 'stop': bigger only takes more width or rows
                    held = why == 'wait'
                    break
                if got['worth'][role] > cur['worth'][role]:
                    step = px, got
                    break
            if step:
                size[role], cur = step
                waiting.clear()
            elif held:
                waiting.add(role)
            else:
                done.add(role)
        if cur:
            plan = cur

    npx, nw, hn = plan['npx'], plan['nw'], plan['hn']
    gaps = list(plan['gaps'])
    first = plan['first']
    left = (BAND - 2) - (hn + first + sum(plan['hs']) + sum(gaps))
    if left > 0:                             # the spare rows spread between the groups
        idx = [i for i, g in enumerate(gaps) if g == GAP_G] + (['first'] if plan['first_group'] else [])
        if idx:
            per = min(6, left // (len(idx) + 1))
            for i in idx:
                if i == 'first':
                    first += per
                else:
                    gaps[i] += per
            left -= per * len(idx)
    top = 1 + max(0, left) // 2
    nft.draw(cv, tx, top + hn, num, npx)
    sizes = [('number', npx, 1)]
    sx = tx + nw + 14
    for b in plan['beside']:
        kind_, role, (px, ls) = b[0], b[1], b[2]
        f = F[role].ft
        if kind_ == 'top':
            # Its ink never above the label's first row (the review of Group 70b: a brand's
            # accented capital, ÉLÉGOO, lost its accents off the tape's edge).
            f.draw(cv, sx, max(top + f.cap(px), f.ink_top(ls[0], px)), ls[0], px)
        elif kind_ == 'base':
            f.draw(cv, sx, top + hn, ls[0], px)
        else:
            f.draw(cv, sx, top + hn - b[3], ls[0], px)
            f.draw(cv, sx, top + hn, ls[1], px)
        sizes.append((role, px, len(ls)))
    y = top + hn + first
    for k, (itm, (px, ls)) in enumerate(zip(plan['items'], plan['laid'])):
        f = itm['fit']
        bh, pitch = f.block_height(px, len(ls))
        base = y + f.ft.cap(px)
        for j, line in enumerate(ls):
            f.ft.draw(cv, tx, base + j * pitch, line, px)
        y += bh + (gaps[k] if k < len(gaps) else 0)
        sizes.append((itm['role'], px, len(ls)))
    return cv, qr, sizes, ARRANGEMENTS[plan['mode']]


# --------------------------------------------------------------------------- today's templates (the copy)

# Today's P-touch templates (Derek's .lbx files, read 2026-12-14), in points: the label's length
# along the tape; its print area (x along, y across, width, height); and its objects, each where
# P-touch puts it: the QR ('qr', x, y, cell: version auto, level H, a 2-cell margin inside its
# box), each table ('table', x, y, grid along, grid across: 0.5 pt lines inside the frame) and each
# text ('text', x, y, width, height, CSV column or (fixed words,), weight, wraps, align L/C/R).
TEMPLATES = {
    'spool': dict(
        length=137.6, area=(5.6, 8.4, 126.4, 51.2),
        objects=[
            ('qr', 5.6, 8, 2),
            ('table', 57.4, 50.5, [0, 16.6, 35.8, 54.8, 73.1], [0, 8.4]),
            ('text', 59.1, 52.2, 13.9, 5.7, ('FIL',), 'B', True, 'C'),
            ('text', 75.7, 52.2, 16.5, 5.7, 'filament_id', 'B', True, 'C'),
            ('text', 113.9, 52.2, 15.6, 5.7, 'filament_vendor_id', 'B', True, 'C'),
            ('text', 94.9, 52.2, 16.3, 5.7, ('VENID',), 'B', True, 'C'),
            ('table', 57.4, 39.4, [0, 16.7, 42.4], [0, 10.4]),
            ('text', 59.1, 41.1, 14, 7.7, ('Hex:',), 'B', True, 'L'),
            ('text', 75.8, 41.1, 23, 7.7, 'Hex', 'B', True, 'L'),
            ('table', 57.4, 8.4, [0, 16.6, 73.1], [0, 10.5]),
            ('text', 59.1, 10.1, 13.9, 7.8, ('Brand:',), 'B', True, 'L'),
            ('text', 75.7, 10.1, 53.8, 7.8, 'Brand', 'B', True, 'L'),
            ('table', 57.4, 30.4, [0, 16.6, 73.1], [0, 8.3]),
            ('text', 59.1, 32.1, 13.9, 5.6, ('Type:',), 'B', True, 'L'),
            ('text', 75.7, 32.1, 53.8, 5.6, 'Type', 'B', True, 'L'),
            ('table', 57.4, 19.6, [0, 16.6, 73.1], [0, 10.1]),
            ('text', 59.1, 21.3, 13.9, 7.4, ('Color:',), 'B', True, 'L'),
            ('text', 75.7, 21.3, 53.8, 7.4, 'Color', 'B', True, 'L'),
            ('table', 100.5, 39.4, [0, 8.7, 30], [0, 10.4]),
            ('text', 102.2, 41.1, 6, 7.7, ('ID',), 'B', False, 'L'),
            ('text', 110.9, 41.1, 18.6, 7.7, 'ID', 'B', False, 'C'),
        ]),
    'filament': dict(
        length=137.6, area=(5.6, 8.4, 126.4, 51.2),
        objects=[
            ('qr', 5.6, 8, 2),
            ('table', 57.4, 50.5, [0, 16.6, 35.8, 54.8, 73.1], [0, 8.4]),
            ('text', 59.1, 52.2, 13.9, 5.7, ('RGB:',), 'B', True, 'C'),
            ('text', 75.7, 52.2, 16.5, 5.7, 'Red', 'B', True, 'C'),
            ('text', 113.9, 52.2, 15.6, 5.7, 'Blue', 'B', True, 'C'),
            ('text', 94.9, 52.2, 16.3, 5.7, 'Green', 'B', True, 'C'),
            ('table', 57.4, 39.4, [0, 16.7, 42.4], [0, 10.4]),
            ('text', 59.1, 41.1, 14, 7.7, ('Hex:',), 'B', True, 'L'),
            ('text', 75.8, 41.1, 23, 7.7, 'Hex', 'B', True, 'L'),
            ('table', 57.4, 8.4, [0, 16.6, 73.1], [0, 10.5]),
            ('text', 59.1, 10.1, 13.9, 7.8, ('Brand:',), 'B', True, 'L'),
            ('text', 75.7, 10.1, 53.8, 7.8, 'Brand', 'B', True, 'L'),
            ('table', 57.4, 30.4, [0, 16.6, 73.1], [0, 8.3]),
            ('text', 59.1, 32.1, 13.9, 5.6, ('Type:',), 'B', True, 'L'),
            ('text', 75.7, 32.1, 53.8, 5.6, 'Type', 'B', True, 'L'),
            ('table', 57.4, 19.6, [0, 16.6, 73.1], [0, 10.1]),
            ('text', 59.1, 21.3, 13.9, 7.4, ('Color:',), 'B', True, 'L'),
            ('text', 75.7, 21.3, 53.8, 7.4, 'Color', 'B', True, 'L'),
            ('table', 100.5, 39.4, [0, 8.7, 30], [0, 10.4]),
            ('text', 102.2, 41.1, 6, 7.7, ('ID',), 'B', False, 'L'),
            ('text', 110.9, 41.1, 18.6, 7.7, 'ID', 'B', False, 'C'),
        ]),
    'location': dict(
        length=171.2, area=(5.6, 8.4, 160, 51.2),
        objects=[
            ('qr', 5.6, 8.4, 1.6),
            ('table', 54.8, 8.4, [0, 110.5], [0, 25.3, 49.7]),
            ('text', 56.5, 10.1, 107.8, 22.6, 'LocationID', 'R', True, 'C'),
            ('text', 56.5, 35.4, 107.8, 21.7, 'Cleaned_Name', 'R', True, 'C'),
        ]),
    'slot': dict(
        length=171.2, area=(5.6, 8.4, 160, 51.2),
        objects=[
            ('qr', 5.6, 8.4, 1.6),
            ('table', 54.8, 8.4, [0, 110.5], [0, 25.3, 49.7]),
            ('text', 56.5, 10.1, 107.8, 22.6, 'Slot', 'R', True, 'C'),
            ('text', 56.5, 35.4, 107.8, 21.7, 'Cleaned_Name', 'R', True, 'C'),
        ]),
}

LINE = 1.151          # Arial's line spacing in em (ascent + descent + gap): P-touch fits lines by it,
                      # and Liberation Sans has Arial's metrics
ASC = 0.906 + (1.151 - 1.118) / 2    # Arial's ascent, its glyph box centred in the line
PT_ALONG = DPI_ALONG / 72.0          # 5 dots a point along the tape
PT_ACROSS = DPI_ACROSS / 72.0        # 2.5 rows a point across it


def _wrap(face, text, px, width):
    lines, cur = [], ''
    for word in text.split(' '):
        if face.width(word, px) > width:
            return None
        trial = (cur + ' ' + word) if cur else word
        if cur and face.width(trial, px) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    lines.append(cur)
    return lines


COPY_FLOOR_PT = 3.4  # P-touch's smallest size: its text shrinks no further


def _fit_copy(face, text, fw, fh, wraps):
    """P-touch's shrink: the largest em (in rows, 0.1 pt steps) whose lines fit the frame, each
    line LINE em tall, wrapping at spaces where the template wraps. Answers (em, lines, fitted):
    `fitted` is False when no size fits, and the words are drawn at the smallest em past their
    frame."""
    em = math.floor(fh / LINE * 4) / 4.0
    while em >= 1:
        lines = _wrap(face, text, em, fw) if wraps else [text]
        if lines and len(lines) * LINE * em <= fh + 1e-6 and all(face.width(ln, em) <= fw for ln in lines):
            return em, lines, True
        em -= 0.25
    return 1.0, [text], False


# Location and slot labels draw their code as big as the tape takes, centred across it, where the
# new look puts its code (WORDS_AFTER), the table and its words narrowed to keep the label's
# length (Derek, 2026-12-16: "the QR seems a little small, we should make it as big as we can, so
# a scanner can read it easily"; the length fits the clips of his wall spool mounts). The spool
# and swatch copies stay today's labels, the new look's fallback.
BIG_CODE_KINDS = ('location', 'slot')


def _big_code(text):
    """A code as big as the tape takes: (matrix, info, a square's dots across and along, where
    it starts along the print area and across it, where the words may start along it)."""
    M, info = qr_encode.encode(text, 'H')
    n = len(M)
    mc = min(6, BAND // n)
    ma = 2 * mc
    x0 = 0
    y0 = (BAND - n * mc) // 2
    return M, info, mc, ma, x0, y0, x0 + n * ma + WORDS_AFTER * ma


def _beside_code(objects, left_pt):
    """The template's tables and the words in them, started at `left_pt` with their right ends
    kept, when the code reaches past the first table's left edge."""
    tx = min(o[1] for o in objects if o[0] == 'table')
    if left_pt <= tx:
        return objects
    out = []
    for o in objects:
        if o[0] == 'table':
            _, x, y, gx, gy = o
            nx = left_pt + (x - tx)
            k = (x + gx[-1] - nx) / float(gx[-1])
            out.append(('table', nx, y, [v * k for v in gx], gy))
        elif o[0] == 'text' and o[1] >= tx:
            _, x, y, w, h, what, weight, wraps, align = o
            nx = left_pt + (x - tx)
            out.append(('text', nx, y, x + w - nx, h, what, weight, wraps, align))
        else:
            out.append(o)
    return out


def _layout_copy(kind, row, missing):
    tpl = TEMPLATES[kind]
    ax, ay, aw, ah = tpl['area']
    W, H = int(round(aw * PT_ALONG)), BAND
    cv = _Canvas(W, H)
    sizes = []
    small, over = [], []      # fields under P-touch's smallest size; fields past their frame
    objects = tpl['objects']
    big = None
    if kind in BIG_CODE_KINDS:
        big = _big_code(str(row.get('QR_Code') or ''))
        objects = _beside_code(objects, ax + big[6] / PT_ALONG)

    def X(pt):                     # along: 360 dpi
        return (pt - ax) * PT_ALONG

    def Y(pt):                     # across: 180 dpi
        return (pt - ay) * PT_ACROSS

    for o in objects:
        if o[0] != 'text':
            continue
        _, x, y, w, h, what, weight, wraps, align = o
        if isinstance(what, tuple):
            text = what[0]
        else:
            text = _words(row.get(what), missing)
        if not text:
            continue
        face = _face(weight)
        fx, fy, fw, fh = X(x), Y(y), w * PT_ALONG, h * PT_ACROSS
        em, lines, fitted = _fit_copy(face, text, fw, fh, wraps)
        name = what if isinstance(what, str) else what[0]
        if not fitted:
            over.append(name)
        elif em / PT_ACROSS < COPY_FLOOR_PT - 1e-9:
            small.append(name)
        top = fy + (fh - len(lines) * LINE * em) / 2.0
        for j, line in enumerate(lines):
            base = int(round(top + ASC * em + j * LINE * em))
            lw = face.width(line, em)
            lx = fx if align == 'L' else (fx + fw - lw if align == 'R' else fx + (fw - lw) / 2.0)
            face.draw(cv, int(round(lx)), base, line, em)
        sizes.append((what if isinstance(what, str) else what[0], round(em / PT_ACROSS, 1), len(lines)))

    def dots(a0, a1, n):
        """The dots whose middles fall in [a0, a1), at least one, inside 0..n-1."""
        got = [k for k in range(math.floor(a0), math.ceil(a1) + 1) if a0 <= k + 0.5 < a1]
        if not got:
            got = [min(max(round(a0), 0), n - 1)]
        return [k for k in got if 0 <= k < n]

    for o in objects:
        if o[0] != 'table':
            continue
        # P-touch draws a table along its grid, each 0.5 pt line right of and below its grid
        # line, inside the frame (its INSIDEFRAME pen)
        _, x, y, gx, gy = o
        p = 0.5
        gx = [x + v for v in gx]
        gy = [y + v for v in gy]
        for lx in gx:
            rows = dots(Y(gy[0]), Y(gy[-1] + p), H)
            for c in dots(X(lx), X(lx + p), W):
                cv.box(c, rows[0], c, rows[-1])
        for ly in gy:
            cols = dots(X(gx[0]), X(gx[-1] + p), W)
            for r in dots(Y(ly), Y(ly + p), H):
                cv.box(cols[0], r, cols[-1], r)

    qr = None
    for o in objects:
        if o[0] != 'qr':
            continue
        _, x, y, c = o
        text = str(row.get('QR_Code') or '')
        if big:                              # a location or slot label: as big as the tape takes
            M, info, mc, ma, sx, sy = big[:6]
            n = len(M)
        else:
            M, info = qr_encode.encode(text, 'H')
            n = len(M)
            sx, sy = int(round(X(x + 2 * c))), int(round(Y(y + 2 * c)))
            ma, mc = int(round(c * PT_ALONG)), int(round(c * PT_ACROSS))
            if sy + n * mc > H:              # a code too big for the tape: its squares made smaller
                mc = max(1, (H - sy) // n)
                ma = 2 * mc
        for r, line in enumerate(M):
            for k, dark in enumerate(line):
                if dark:
                    cv.box(sx + k * ma, sy + r * mc, sx + (k + 1) * ma - 1, sy + (r + 1) * mc - 1)
        qr = dict(text=text, version=info['version'], level=info['level'], squares=n,
                  along=ma, across=mc, x=sx, y=sy)
    # The copy says when its words only fit under P-touch's smallest size, or not at all, as the
    # new look does (the review of Group 70b: it never did, so a long place id printed at a few
    # points with no word before the tape was used).
    cramped = ''
    if over:
        cramped = "its words don't fit their space on this label, even at the smallest size"
    elif small:
        cramped = "its words are drawn under the smallest size (%s pt)" % COPY_FLOOR_PT
    return cv, qr, sizes, int(round(tpl['length'] * PT_ALONG)), int(round(ax * PT_ALONG)), cramped


# --------------------------------------------------------------------------- the label

class Label:
    """One label as the printer prints it.

    `canvas` is its print area (`width` dots along at 360 dpi by 128 across at 180 dpi); the whole
    label is `length` dots long, its print area starting `margin` dots in (the driver's 2 mm).
    `qr` is its code: {text, version, level, squares, along, across, x, y} (a square's dots along
    and across, its top left corner in the print area). `sizes` lists each text drawn: (what, its
    size, its lines), in 180-dpi rows for layout R and in points for the copy. `missing` holds the
    characters the font doesn't have, drawn as '?'. `cramped` says, in words, when the words only
    fit under the smallest size or broken inside a word; '' otherwise. `arrangement` says where a
    layout R label put its brand and type ('' for the copy)."""

    def __init__(self, kind, look, canvas, length, margin, qr, sizes, missing, cramped, arrangement=''):
        self.kind, self.look = kind, look
        self.canvas = canvas
        self.width = canvas.w
        self.length = length
        self.margin = margin
        self.qr = qr
        self.sizes = sizes
        self.missing = sorted(missing)
        self.cramped = cramped
        self.arrangement = arrangement

    @property
    def length_mm(self):
        return round(self.length / float(DPI_ALONG) * 25.4, 2)

    def describe(self):
        """What a helper needs to print it, beside its picture."""
        return dict(kind=self.kind, look=self.look, length_dots=self.length, margin_dots=self.margin,
                    width_dots=self.width, height_dots=BAND, dpi_along=DPI_ALONG,
                    dpi_across=DPI_ACROSS, length_mm=self.length_mm, qr_text=self.qr['text'] if self.qr else '',
                    missing=self.missing, cramped=self.cramped)


def draw(kind, row, look='r'):
    """One label as the printer prints it. `kind` is spool, filament, location or slot; `row` the
    label CSV's row for it (labels_csv's columns); `look` 'r' or 'copy' (a location or slot label
    is always the copy). Raises Unavailable, or DoesNotFit for words no size takes."""
    if kind not in KINDS:
        raise ValueError('no such label kind: %r' % (kind,))
    look = look_for(kind, look)
    with _LOCK:
        _libs()
        missing = set()
        if look == 'copy':
            cv, qr, sizes, length, margin, cramped = _layout_copy(kind, row, missing)
            return Label(kind, look, cv, length, margin, qr, sizes, missing, cramped)
        tries = ((FLOOR, False, ''),
                 (FLOOR, True, 'a word was broken to fit its line'),
                 (11, True, 'its words are drawn under the smallest size (13 dots)'),
                 (9, True, 'its words are drawn under the smallest size (13 dots)'))
        for floor, hard, why in tries:
            got = _layout_r(kind, row, floor, hard, missing)
            if got:
                cv, qr, sizes, arrangement = got
                return Label(kind, look, cv, R_LENGTH, FEED, qr, sizes, missing, why, arrangement)
    raise DoesNotFit("%s's words don't fit its label even at the smallest size: shorten its "
                     "colour or type in Spoolman, or print it in the P-touch style."
                     % (('#%s' % row.get('ID')) if kind == 'spool' else ('Filament #%s' % row.get('ID'))))


# --------------------------------------------------------------------------- pictures

def print_png(label):
    """The print area as a 1-bit PNG: `width` dots along (360 dpi) by 128 across (180 dpi)."""
    with _LOCK:
        img = label.canvas.image()
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return buf.getvalue()


def preview_png(label, scale=1):
    """The label as it looks on the tape: its whole length on 24 mm of white tape, each row drawn
    twice so the dots are square (360 x 360 dpi), then `scale` times bigger."""
    _, Image = _libs()
    with _LOCK:
        band = label.canvas.image().convert('L')
    tape = Image.new('L', (label.length, 2 * TAPE_ROWS), 255)
    tape.paste(band.resize((band.width, 2 * band.height), Image.NEAREST),
               (label.margin, TAPE_ROWS - BAND))
    if scale != 1:
        tape = tape.resize((tape.width * scale, tape.height * scale), Image.NEAREST)
    buf = io.BytesIO()
    tape.save(buf, 'PNG')
    return buf.getvalue()
