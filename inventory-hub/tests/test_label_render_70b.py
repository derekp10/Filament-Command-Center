"""Group 70b.2: FCC's own label drawer (label_render.py).

FCC draws each label as the PT-P710BT prints it: 128 dots across the tape at 180 dpi, 360
dots an inch along it, the letters fitted to that grid by FreeType (Liberation Sans, bundled).
Two looks (D2 (c)): layout R for spool and filament labels, and a copy of today's P-touch
templates for every kind. Layout R's port drew the six spools of the strip Derek approved
(round-2/r_strip.png, 2026-12-15) dot for dot the same as the research drawer (checked once,
2026-12-16: the research pictures are git-ignored); the goldens here pin that look, its words
grown into the rows the tape still has since D6 (b), 2026-12-17 (tests/test_label_grow_70b.py).

Every code is read back by tests/qr_reader.py, written apart from the encoder. Offline: no
Spoolman, no browser. UPDATE_LABEL_GOLDENS=1 takes the golden pictures again.
"""
from __future__ import annotations

import io
import os
import subprocess
import sys
import threading

import pytest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, HUB)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import label_render  # noqa: E402
import qr_reader  # noqa: E402

GOLDENS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "label_goldens")

SPOOL = {"ID": 57, "Brand": "Northwind", "Color": "Purple (Iris Purple, Carbon Fiber)",
         "Type": "Carbon Fiber PETG", "Hex": "9929bd", "Red": 153, "Green": 41, "Blue": 189,
         "filament_id": 12, "filament_vendor_id": 4, "QR_Code": "ID:57"}
SWATCH = {"ID": 12, "Brand": "Northwind", "Color": "Galaxy Black", "Type": "Silk PLA",
          "Hex": "3d3e3d", "Red": 61, "Green": 62, "Blue": 61, "QR_Code": "FIL:12"}
LOCATION = {"LocationID": "SHELF-1", "Name": "Shelf 1", "Cleaned_Name": "Shelf 1",
            "QR_Code": "LOC:SHELF-1"}
SLOT = {"LocationID": "DRYBOX-1", "Slot": "Slot 2", "Name": "Dry Box 1 Slot 2",
        "Cleaned_Name": "Dry Box 1 Slot 2", "QR_Code": "LOC:DRYBOX-1:SLOT:2"}
LONG_BRAND = dict(SPOOL, ID=2468, Brand="Superlongbrandname3D", QR_Code="ID:2468")
LONG_COLOUR = dict(SPOOL, Color="Blue (Gradient Blue-Purple, Transparent, High Speed)")

SAMPLES = {
    "r_spool": ("spool", SPOOL, "r"),
    "r_swatch": ("filament", SWATCH, "r"),
    "r_long_brand": ("spool", LONG_BRAND, "r"),
    "r_long_colour": ("spool", LONG_COLOUR, "r"),
    "copy_spool": ("spool", SPOOL, "copy"),
    "copy_swatch": ("filament", SWATCH, "copy"),
    "copy_location": ("location", LOCATION, "copy"),
    "copy_slot": ("slot", SLOT, "copy"),
}


def read_code(label):
    """The label's QR read back from its own dots: each square must be one solid colour."""
    q = label.qr
    cv = label.canvas
    problems = []
    grid = []
    for r in range(q["squares"]):
        row = []
        for c in range(q["squares"]):
            vals = {cv.black(q["x"] + c * q["along"] + dx, q["y"] + r * q["across"] + dy)
                    for dy in range(q["across"]) for dx in range(q["along"])}
            if len(vals) != 1:
                problems.append((r, c))
            row.append(vals.pop() if len(vals) == 1 else True)
        grid.append(row)
    assert not problems, f"squares not one solid colour: {problems[:5]}"
    return qr_reader.read_grid(grid)


def ink_in(label, x0, x1, y0=0, y1=label_render.BAND):
    return any(label.canvas.black(x, y) for x in range(max(0, x0), min(label.width, x1))
               for y in range(y0, y1))


def test_labels_can_be_drawn_here():
    assert label_render.available() == (True, "")


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_every_labels_code_reads_back_as_its_text(name):
    kind, row, look = SAMPLES[name]
    label = label_render.draw(kind, row, look)
    read = read_code(label)
    assert read["ok"], read.get("problems")
    assert read["text"] == row["QR_Code"]
    assert read["level"] == "H"


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_every_label_is_the_printers_page(name):
    kind, row, look = SAMPLES[name]
    label = label_render.draw(kind, row, look)
    assert label.canvas.h == label_render.BAND == 128
    assert label.margin == 28                       # the driver's 2 mm at each end
    assert label.length == label.width + 2 * label.margin
    if kind in ("spool", "filament"):
        assert (label.length, label.length_mm) == (688, 48.54)     # today's spool label
    else:
        assert (label.length, label.length_mm) == (856, 60.4)      # today's location label
    from PIL import Image
    img = Image.open(io.BytesIO(label_render.print_png(label)))
    assert (img.mode, img.size) == ("1", (label.width, 128))
    prev = Image.open(io.BytesIO(label_render.preview_png(label, scale=2)))
    assert prev.size == (2 * label.length, 2 * 340)                # 24 mm of tape, dots square


def test_layout_r_has_the_biggest_code_with_its_white():
    """21 squares of 6 dots (17.8 mm), at the print area's edge (the printer's 2 mm margin is
    the white before it), 2 squares of white after it before the words (Derek, 2026-12-16: the
    tighter test strip scanned through his Drybox, and "the tighter labels read better to me")."""
    label = label_render.draw("spool", SPOOL, "r")
    q = label.qr
    assert (q["version"], q["squares"], q["along"], q["across"]) == (1, 21, 12, 6)
    assert (q["x"], label.margin) == (0, 28)
    end = q["x"] + q["squares"] * q["along"]
    assert label_render.WORDS_AFTER == 2
    assert not ink_in(label, end, end + 2 * q["along"])
    assert ink_in(label, end + 2 * q["along"], end + 4 * q["along"]), "the words start 2 squares on"


def test_the_spool_and_swatch_copies_keep_the_templates_code_squares_and_place():
    """The spool and swatch copies are today's labels, the new look's fallback."""
    for kind, row in (("spool", SPOOL), ("filament", SWATCH)):
        q = label_render.draw(kind, row, "copy").qr
        assert (q["along"], q["across"], q["x"], q["y"]) == (10, 5, 20, 9)


@pytest.mark.parametrize("kind,row,squares,across", [
    ("location", LOCATION, 25, 5),            # LOC:SHELF-1, 11 characters: a 25-square code
    ("location", dict(LOCATION, LocationID="XL-1", QR_Code="LOC:XL-1"), 21, 6),
    ("slot", SLOT, 25, 5),
])
def test_location_and_slot_codes_are_as_big_as_the_tape_takes(kind, row, squares, across):
    """Derek, 2026-12-16: "the QR seems a little small, we should make it as big as we can, so a
    scanner can read it easily". Today's template drew 4-dot squares; the code now takes the
    tape's height, centred across it, where the new look puts its code (at the print area's
    edge, 2 squares of white before the table), and the label keeps its 60.4 mm (the clips of
    his wall mounts)."""
    label = label_render.draw(kind, row, "copy")
    q = label.qr
    assert (q["squares"], q["across"], q["along"]) == (squares, across, 2 * across)
    assert q["y"] == (label_render.BAND - squares * across) // 2
    assert (q["x"], label.margin) == (0, 28)
    end = q["x"] + squares * q["along"]
    assert not ink_in(label, end, end + 2 * q["along"]), "ink in the white after the code"
    assert ink_in(label, end + 2 * q["along"], end + 2 * q["along"] + 2), "no table 2 squares on"
    assert (label.length, label.length_mm) == (856, 60.4)
    read = read_code(label)
    assert read["ok"] and read["text"] == row["QR_Code"]


def test_layout_r_keeps_dereks_smallest_letters():
    """Nothing under 13 dots tall (Derek's floor, the second test strip), even for the longest
    colour name in his data."""
    for row in (SPOOL, SWATCH, LONG_BRAND, LONG_COLOUR):
        label = label_render.draw("spool" if row is not SWATCH else "filament", row, "r")
        assert label.cramped == ""
        assert all(px >= 13 for _role, px, _n in label.sizes), label.sizes


def _lines_ink(monkeypatch, kind, row):
    """The label, and each line of words as label_render drew it: (its text, its dots)."""
    calls = []
    real = label_render._Face.draw

    def spy(self, cv, x, base, text, px):
        pen, dots = 0, set()
        for ch in text:
            adv, glyph_dots, _top, _desc = self.glyph(ch, px)
            ox = x + int(round(pen / 64.0))
            dots.update((ox + dx, base + dy) for dx, dy in glyph_dots)
            pen += adv
        calls.append((text, dots))
        return real(self, cv, x, base, text, px)

    with monkeypatch.context() as m:
        m.setattr(label_render._Face, "draw", spy)
        label = label_render.draw(kind, row, "r")
    return label, calls


def test_no_two_lines_of_words_touch(monkeypatch):
    """A letter that hangs below its line (y, g, p) beside the number keeps the same gap from
    the line under it as any line does. Before 2026-12-16 the y of "Eryone" touched "High Speed
    PETG" and the g of "Flashforge" "Carbon Fiber PETG" (swatch #95, printed that morning): 44 of
    dev's 458 spool and swatch labels had two lines touching."""
    rows = [("spool", SPOOL), ("filament", SWATCH), ("spool", LONG_BRAND), ("spool", LONG_COLOUR),
            ("spool", dict(SPOOL, Brand="Eryone", Type="High Speed PETG",
                           Color="Blue (Burnt Titanium Blue)")),
            ("spool", dict(SPOOL, Brand="Anycubic", Type="PETG", Color="Black")),
            ("spool", dict(SPOOL, Brand="Northwind Supply", Type="PLA", Color="Galaxy Black")),
            ("spool", dict(SPOOL, Type="Glossy PLA", Color="Black")),
            ("filament", dict(SWATCH, ID=95, Brand="Flashforge", Type="Carbon Fiber PETG",
                              Color="Purple (Iris Purple, Carbon Fiber)", QR_Code="FIL:95"))]
    seen = set()
    for kind, row in rows:
        label, calls = _lines_ink(monkeypatch, kind, row)
        seen.add(label.arrangement)
        for i in range(len(calls)):
            for j in range(i + 1, len(calls)):
                near = {(x + dx, y + dy) for x, y in calls[i][1] for dx in (-1, 0, 1)
                        for dy in (-1, 0, 1)}
                assert not (near & calls[j][1]), (
                    f"{kind} {row['ID']}: {calls[i][0]!r} touches {calls[j][0]!r}")
    assert {label_render.ARRANGEMENTS[m] for m in ("bt", "b1", "b2", "under")} <= seen, seen


def test_a_brand_too_long_to_stand_beside_the_number_goes_under_it():
    label = label_render.draw("spool", LONG_BRAND, "r")
    assert label.arrangement == "the brand and the type under the number"
    assert label_render.draw("spool", SPOOL, "r").arrangement != label.arrangement


def test_a_swatch_reads_its_number_as_a_spool_does_and_its_rgb():
    """A swatch's number reads #12, as a spool label's does (Derek, 2026-12-16, (b)), its
    bottom line is its R, G and B, and its code still names the filament."""
    label = label_render.draw("filament", SWATCH, "r")
    texts = label_render._r_texts("filament", SWATCH, set())
    assert texts["number"] == "#12"
    assert texts["info"] == "R 61  G 62  B 61"
    assert texts["hex"] == "#3D3E3D"
    assert label.cramped == ""
    read = read_code(label)
    assert read["ok"] and read["text"] == "FIL:12"


def test_words_no_size_takes_are_broken_and_said():
    row = dict(SPOOL, Color="Supercalifragilisticexpialidociousfilamentcolourname" * 2)
    label = label_render.draw("spool", row, "r")
    assert label.cramped
    assert read_code(label)["ok"]


def test_a_character_the_font_lacks_prints_as_a_question_mark_and_is_named():
    row = dict(SPOOL, Brand="\U0001F98A Foxy")
    label = label_render.draw("spool", row, "r")
    assert label.missing == ["\U0001F98A"]
    assert label_render._r_texts("spool", row, set())["brand"] == "? Foxy"


def test_location_and_slot_labels_are_the_copy():
    for kind, row in (("location", LOCATION), ("slot", SLOT)):
        assert label_render.draw(kind, row, "r").look == "copy"
    assert label_render.look_for("spool", "r") == "r"
    assert label_render.look_for("spool", "nonsense") == "r"


def test_a_label_kind_fcc_doesnt_know_is_refused():
    with pytest.raises(ValueError):
        label_render.draw("bin", SPOOL, "r")


def test_two_threads_draw_the_same_labels():
    want = {name: bytes(label_render.draw(*SAMPLES[name]).canvas.bits) for name in SAMPLES}
    got, errors = {}, []

    def work(names):
        try:
            for name in names:
                got[name] = bytes(label_render.draw(*SAMPLES[name]).canvas.bits)
        except Exception as e:      # pragma: no cover - only on a failure
            errors.append(e)

    names = sorted(SAMPLES)
    ts = [threading.Thread(target=work, args=(names,)), threading.Thread(target=work, args=(names[::-1],))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errors
    assert got == want


def test_a_missing_font_is_said_in_words(monkeypatch, tmp_path):
    monkeypatch.setattr(label_render, "FONTS_DIR", str(tmp_path))
    monkeypatch.setattr(label_render, "_FACES", {})
    ok, why = label_render.available()
    assert not ok
    assert "LiberationSans" in why and "missing" in why
    with pytest.raises(label_render.Unavailable):
        label_render.draw("spool", SPOOL, "r")


def test_missing_libraries_are_said_in_words(monkeypatch):
    monkeypatch.setattr(label_render, "_LIBS", [])
    monkeypatch.setattr(label_render, "_FACES", {})
    monkeypatch.setitem(sys.modules, "freetype", None)
    ok, why = label_render.available()
    assert not ok and "freetype-py" in why
    with pytest.raises(label_render.Unavailable) as e:
        label_render.draw("spool", SPOOL, "r")
    assert "isn't installed" in e.value.words


def test_fcc_imports_the_drawer_without_pillow_or_freetype():
    """Prod's app has neither until its Command is edited (D1): FCC must start all the same."""
    code = ("import sys; sys.path.insert(0, sys.argv[1]); "
            "sys.modules['PIL'] = None; sys.modules['freetype'] = None; "
            "import label_render; print(label_render.available()[0])")
    out = subprocess.run([sys.executable, "-I", "-c", code, HUB], cwd=HUB, capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "False"


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_each_look_is_drawn_dot_for_dot_as_its_golden(name):
    """The look, pinned: a change to the drawer, the fonts or FreeType shows up here. Take
    them again with UPDATE_LABEL_GOLDENS=1 once a change is meant (and looked at)."""
    from PIL import Image
    label = label_render.draw(*SAMPLES[name])
    path = os.path.join(GOLDENS, name + ".png")
    if os.environ.get("UPDATE_LABEL_GOLDENS") == "1":
        os.makedirs(GOLDENS, exist_ok=True)
        with open(path, "wb") as f:
            f.write(label_render.print_png(label))
    assert os.path.exists(path), f"no golden {name}.png: run with UPDATE_LABEL_GOLDENS=1"
    gold = Image.open(path).convert("L")
    assert gold.size == (label.width, label_render.BAND)
    want = bytes(1 if v < 128 else 0 for v in gold.tobytes())
    assert bytes(label.canvas.bits) == want, f"{name} isn't drawn as its golden"
