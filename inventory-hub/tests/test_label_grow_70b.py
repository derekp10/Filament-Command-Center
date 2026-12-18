"""Group 70b, D6 (b): layout R's words grow into the rows the tape still has.

Derek, 2026-12-17, after the bigger-words picture: "B ... I want as much of that space used to
make the words as legible as possible"; "Large and legible is always prefered, on every item";
on spools #1 and #297 "there might be enough space there to increase the color label and have
everything else move up or down a bit to accomidate". label_render._layout_r plans each label at
the sizes Derek approved (R), then grows every line by the same share of its planned size until
no line can (R_BASE and its rules in label_render.py). These rows are his examples, the words as
the label CSV gives them (dev's records, 2026-12-17). Offline: no Spoolman, no browser.
"""
from __future__ import annotations

import os
import sys

import pytest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, HUB)

import label_render  # noqa: E402

pytestmark = pytest.mark.skipif(not label_render.available()[0], reason="Pillow / freetype-py not installed")


def _spool(sid, brand, typ, colour, hexv, fil, ven):
    r, g, b = (int(hexv[i:i + 2], 16) for i in (0, 2, 4))
    return {"ID": sid, "Brand": brand, "Type": typ, "Color": colour, "Hex": hexv,
            "Red": r, "Green": g, "Blue": b, "filament_id": fil, "filament_vendor_id": ven,
            "QR_Code": "ID:%d" % sid}


S108 = _spool(108, "Flashforge", "Carbon Fiber PETG", "Iris Purple", "9929bd", 95, 24)
S1 = _spool(1, "Overture", "Silk PLA", "Silk Gold", "f9e352", 1, 1)
S297 = _spool(297, "Prusament", "PLA", "ColorMix Silver Glitter", "a4a09f", 187, 9)
S187 = _spool(187, "Tinmorry", "Glass Fiber PETG", "Frosted Brown", "a27854", 154, 32)
S68 = _spool(68, "IEMAI", "High Speed Transparent PETG", "Gradient Blue-Purple", "05aadd", 60, 16)
S8 = _spool(8, "Sunlu", "PLA", "Porcelain White", "fafefe", 7, 4)
S56 = dict(_spool(56, "GiantArm", "Transparent PLA", "Clear", "ffffff", 49, 17), Hex="")
F95 = dict(_spool(95, "Flashforge", "Carbon Fiber PETG", "Iris Purple", "9929bd", 0, 0), QR_Code="FIL:95")
F24 = {"ID": 24, "Brand": "Polymaker", "Type": "PVA", "Color": "Clear", "QR_Code": "FIL:24"}
LONG = _spool(2468, "Superlongbrandname3D", "Carbon Fiber PETG",
              "Blue (Gradient Blue-Purple, Transparent, High Speed)", "9929bd", 12, 4)

ROWS = [("spool", S108), ("spool", S1), ("spool", S297), ("spool", S187), ("spool", S68),
        ("spool", S8), ("spool", S56), ("filament", F95), ("filament", F24), ("spool", LONG)]


def _both(kind, row):
    """{role: (px, lines)} as planned and as drawn (grown)."""
    with label_render._LOCK:
        label_render._libs()
        got = label_render._layout_r(kind, row, label_render.FLOOR, False, set(), grow=False)
    assert got, row
    planned = {r: (px, n) for r, px, n in got[2]}
    label = label_render.draw(kind, row, "r")
    assert label.cramped == ""
    return planned, {r: (px, n) for r, px, n in label.sizes}, label


def _words_rows(label):
    """The rows with ink right of the code: (first, last) of the words."""
    q = label.qr
    x0 = q["x"] + q["squares"] * q["along"] + label_render.WORDS_AFTER * q["along"]
    rows = [y for y in range(label_render.BAND)
            if any(label.canvas.black(x, y) for x in range(x0, label.width))]
    return rows[0], rows[-1]


@pytest.mark.parametrize("kind,row", ROWS, ids=[r["QR_Code"] for _k, r in ROWS])
def test_no_line_is_smaller_than_planned_and_the_lines_keep_their_order(kind, row):
    """Every line at least its planned size; the colour at most 3/4 of the number and the number
    at most twice the colour; the brand, type, hex and the bottom line at most 85% of the colour
    (each unless the plan already had it so)."""
    planned, grown, _label = _both(kind, row)
    assert set(planned) == set(grown)
    for role, (px, _n) in planned.items():
        assert grown[role][0] >= px, (role, planned, grown)
    num, col = grown["number"][0], grown["color"][0]

    def within(role, most):
        return grown[role][0] <= max(int(most), planned[role][0])

    assert within("color", num * 0.75), grown
    if row.get("Color"):
        assert within("number", col * 2.0), grown
        for role in ("brand", "type", "hex", "info"):
            if role in grown:
                assert within(role, col * 0.85), (role, grown)


def test_dereks_examples_grow_where_he_saw_room():
    """#1's colour grows past last night's 26 dots, #297's breaks onto two lines and grows past
    its 18, and the small lines he liked bigger ("the Fil/Ven ID and the Hex", swatch #95's "RGB
    values are way more easier to read") grow too."""
    _p, one, _l = _both("spool", S1)
    assert one["color"][0] >= 28, one
    assert one["hex"][0] >= 18 and one["info"][0] >= 18, one
    planned, s297, _l = _both("spool", S297)
    assert planned["color"] == (18, 1)
    assert s297["color"][1] == 2 and s297["color"][0] >= 22, s297
    _p, f95, _l = _both("filament", F95)
    assert f95["info"][0] >= 16 and f95["hex"][0] >= 16, f95
    _p, s108, _l = _both("spool", S108)
    assert s108["color"][0] >= 24 and s108["info"][0] >= 16, s108


def test_a_label_with_room_is_filled():
    """Planned, #1's words left about a quarter of the tape's rows empty; grown, the rows are used
    up to what the spacing keeps."""
    with label_render._LOCK:
        label_render._libs()
        cv, qr, _sizes, _arr = label_render._layout_r("spool", S1, label_render.FLOOR, False, set(),
                                                      grow=False)
    planned = label_render.Label("spool", "r", cv, label_render.R_LENGTH, label_render.FEED, qr,
                                 _sizes, set(), "")
    top, bottom = _words_rows(planned)
    assert top + (label_render.BAND - 1 - bottom) >= 20
    top, bottom = _words_rows(label_render.draw("spool", S1, "r"))
    assert top + (label_render.BAND - 1 - bottom) <= 8, (top, bottom)


def test_a_full_label_is_left_as_planned():
    """#68's words fill its label at the planned sizes: nothing grows, nothing moves."""
    planned, grown, _l = _both("spool", S68)
    assert planned == grown


def test_a_brand_beside_the_number_never_grows_into_a_second_number():
    """Before the colour limit, #68's "IEMAI" grew to 36 dots beside its 41-dot number."""
    planned, grown, _l = _both("spool", S68)
    assert grown["brand"][0] <= max(planned["brand"][0], int(0.85 * grown["color"][0])), grown


def _beside_gap(monkeypatch, row):
    """The rows between the brand's lowest dot and the type's highest, beside the number."""
    calls = []
    real = label_render._Face.draw

    def spy(self, cv, x, base, text, px):
        ys = [base + dy for ch in text for _dx, dy in self.glyph(ch, px)[1]]
        calls.append((text, min(ys), max(ys)))
        return real(self, cv, x, base, text, px)

    with monkeypatch.context() as m:
        m.setattr(label_render._Face, "draw", spy)
        label = label_render.draw("spool", row, "r")
    assert label.arrangement == label_render.ARRANGEMENTS["bt"]
    brand = next(c for c in calls if c[0] == row["Brand"])
    typ = next(c for c in calls if c[0] == row["Type"])
    return typ[1] - brand[2] - 1


def test_the_brand_and_type_beside_the_number_stay_together(monkeypatch):
    """A bigger number alone pulled "Sunlu" and "PLA" beside it 20 rows apart (#8, 2026-12-17);
    the number at most twice the colour keeps them together (9 rows at most on dev's labels)."""
    for row in (S8, S1, S297):
        assert _beside_gap(monkeypatch, row) <= 9, row["ID"]


def test_a_colour_breaks_onto_another_line_only_when_it_gains_four_dots():
    """The fitter's price of a line: a colour that fills its line takes a second only to be 4 dots
    bigger, never 1 (#297: 18 on one line, 25 on two)."""
    planned, grown, _l = _both("spool", S297)
    if grown["color"][1] > planned["color"][1]:
        assert grown["color"][0] >= planned["color"][0] + 4
    for kind, row in ROWS:
        planned, grown, _l = _both(kind, row)
        if grown["color"][1] > planned["color"][1]:
            assert grown["color"][0] - 3 * (grown["color"][1] - 1) > planned["color"][0], row


def test_growing_keeps_every_code_and_the_printers_page():
    """The words grow; the code, the label's length and the print area stay as planned."""
    for kind, row in ROWS:
        label = label_render.draw(kind, row, "r")
        assert label.length == label_render.R_LENGTH and label.margin == label_render.FEED
        assert label.canvas.h == label_render.BAND
        assert label.qr["text"] == row["QR_Code"]
