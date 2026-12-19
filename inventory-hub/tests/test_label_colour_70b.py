"""Group 70b (Derek, 2026-12-16): the colour a label prints for a filament with no Original
Color, from a name "Family (Maker's name)". labels_csv.get_color_name feeds the P-touch CSV's
Color column, both of FCC's drawn looks and the Activity Log's "a new label reads ..." words,
so each says the same.

His words: "the color can be a bit on the small side"; the tags in his brackets are there
because Spoolman can't filter or sort on a tag ("Including the tags was a way to get the color
and some of the tags into the list of colors"); and he picked the two rules that hold for any
name over taking the brackets always ("I don't want to get too crazy here with the names and
trying to figure it out, when it only works for this instance, and could break others")."""
from __future__ import annotations

import json
import os
import sys

import pytest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, HUB)

import label_render  # noqa: E402
import labels_csv  # noqa: E402


def fil(name, tags=None, original=None):
    extra = {}
    if tags is not None:
        extra["filament_attributes"] = json.dumps(tags)
    if original is not None:
        extra["original_color"] = json.dumps(original)
    return {"id": 7, "name": name, "material": "PETG", "color_hex": "05AADD", "extra": extra,
            "vendor": {"id": 3, "name": "Some Brand"}}


@pytest.mark.parametrize("name, tags, colour", [
    # Brackets that repeat a colour word and add words of their own are the colour alone.
    ("Black (Galaxy Black)", [], "Galaxy Black"),
    ("Brown Light (Frosted Brown)", [], "Frosted Brown"),
    ("Green  (Burnt Titanium Green)", [], "Burnt Titanium Green"),
    ("Red (Red-Blue)", [], "Red-Blue"),
    ("Grün (Grün Hell)", [], "Grün Hell"),
    # A bracket piece that is one of the filament's own tags is left out: the type line prints it.
    ("Blue (Gradient Blue-Purple, Transparent, High Speed)", ["High Speed", "Transparent"],
     "Gradient Blue-Purple"),
    ("Purple (Iris Purple, Carbon Fiber)", ["Carbon Fiber"], "Iris Purple"),
    ("Beige (Macaron Rainbow, Matte)", ["Matte"], "Beige (Macaron Rainbow)"),
    # Brackets holding only tags print the colour before them, never a tag alone.
    ("Blue (Matte)", ["Matte"], "Blue"),
    ("Red (Transparent)", ["Transparent"], "Red"),
    ("Silk Gold (Silk)", ["Silk"], "Silk Gold"),
    ("Clear (Translucent, Transparent)", ["Transparent"], "Clear (Translucent)"),
    # A tag is compared whole, in any case and spacing; a tag inside a piece stays.
    ("Black (high  speed)", ["High Speed"], "Black"),
    ("Blue (Silk Blue Purple Black)", ["Silk"], "Silk Blue Purple Black"),
    # Anything else prints as it is.
    ("White (Marble Cement Gray)", [], "White (Marble Cement Gray)"),
    ("Blue (Matte)", [], "Blue (Matte)"),
    ("Orange (Goldfish)", ["Matte"], "Orange (Goldfish)"),
    ("Galaxy Black (Black)", [], "Galaxy Black (Black)"),
    ("Silk Gold (Silk)", [], "Silk Gold (Silk)"),
    ("Black (Black 2)", [], "Black (Black 2)"),
    ("Galaxy Black", ["Silk"], "Galaxy Black"),
    ("(Galaxy Black)", [], "(Galaxy Black)"),
    ("Blue (Gradient (Light) Blue)", [], "Blue (Gradient (Light) Blue)"),
    ("Blue (Sky Blue) Matte", [], "Blue (Sky Blue) Matte"),
])
def test_the_colour_a_label_prints_from_a_name(name, tags, colour):
    assert labels_csv.get_color_name(fil(name, tags)) == colour


def test_original_color_still_wins_as_typed():
    assert labels_csv.get_color_name(
        fil("Black (Galaxy Black)", ["Matte"], original="Galaxy Black, Matte")) == "Galaxy Black, Matte"


@pytest.mark.parametrize("raw", ["not json", None, "", '{"a": 1}', "[1, null]", 42, {"a": 1}])
def test_tags_it_cant_use_leave_out_nothing(raw):
    f = fil("Blue (Matte)")
    f["extra"]["filament_attributes"] = raw
    assert labels_csv.get_color_name(f) == "Blue (Matte)"


def test_an_old_records_tag_text_is_read_as_tags():
    f = fil("Blue (Matte)")
    f["extra"]["filament_attributes"] = "Silk, Matte"
    assert labels_csv.get_color_name(f) == "Blue"


def test_the_csv_the_activity_logs_words_and_the_drawn_label_say_the_same(monkeypatch):
    f = fil("Blue (Gradient Blue-Purple, Transparent, High Speed)", ["High Speed", "Transparent"])
    row = labels_csv.spool_label_row({"id": 68, "filament": f, "remaining_weight": 500}, 68)
    assert (row["Color"], row["Type"]) == ("Gradient Blue-Purple", "High Speed Transparent PETG")
    assert labels_csv.filament_label_row(f, 7)["Color"] == "Gradient Blue-Purple"
    assert labels_csv.label_words(f) == "Some Brand · Gradient Blue-Purple · High Speed Transparent PETG"

    drawn = []
    real = label_render._Face.draw

    def spy(self, cv, x, base, text, px):
        drawn.append(text)
        return real(self, cv, x, base, text, px)

    for look in ("r", "copy"):
        drawn.clear()
        with monkeypatch.context() as m:
            m.setattr(label_render._Face, "draw", spy)
            label_render.draw("spool", row, look)
        assert "Gradient Blue-Purple" in drawn, (look, drawn)
        assert not any("Transparent, High Speed" in t for t in drawn), (look, drawn)
