"""Group 66.10 (Derek, 2026-12-01: "We should convert text values (Min-Max) into valid
min max values and use where we can"): Prusament's reader gives each temperature as a
whole number. A "Min-Max" text is split into the min and the max, and anything that
isn't a figure is left out, never passed on as text: Spoolman's temperatures are whole
numbers, a text there had the dashboard scan's whole filament write refused, and a
number box draws it blank.

Every user of the reader gets the same figures: the dashboard's Prusament scan (its
blank-temperature fill and its suggestions), the Add wizard's prefill, Edit Filament's
Import from External, and Edit Spool's list of Prusament's values.

No range text was in dev's copy of the data on 2026-12-01 (Prusament's page gives each
end on its own, `he_min` / `he_max` / `hb_min` / `hb_max`), so this is insurance at the
one place FCC reads temperature text from outside."""
import json
import os
import sys
from unittest.mock import Mock, patch

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import external_parsers  # noqa: E402


def _spools_read(spools):
    """read_spool_list's stand-in: the spool list as read. Group 67.2 reads the
    Prusament match through it, so a list FCC couldn't read is never "not in
    inventory yet"."""
    return patch("spoolman_api.read_spool_list", return_value=(spools, None))


def _filament_spools_read(spools):
    """read_filament_spools's stand-in: the filament's spools as read (Group 67.2's
    one strict per-filament read, which replaced get_spools_for_filament)."""
    return patch("spoolman_api.read_filament_spools", return_value=(spools, None))

URL = "https://prusament.com/spool/17705/5b1a183b26/"


def _page(**fil):
    """Prusament's spool page as the reader fetches it, its filament object holding `fil`."""
    data = {"ff_goods_id": 17705, "weight": 1000, "spool_weight": 193,
            "filament": dict({"name": "Prusament PLA Galaxy Black 1kg", "material": "PLA",
                              "color_rgb": "#3d3e3d", "color_name": "Galaxy Black"}, **fil)}
    r = Mock()
    r.ok = True
    r.text = "<html><script>var spoolData = '" + json.dumps(data) + "';</script></html>"
    return r


def _read(**fil):
    with patch("requests.get", return_value=_page(**fil)):
        out = external_parsers.PrusamentParser.search(URL)
    assert len(out) == 1, out
    return out[0]


@pytest.mark.parametrize("raw, want", [
    (215, (215, 215, False)),
    (215.0, (215, 215, False)),
    (215.4, (215, 215, False)),
    (215.5, (216, 216, False)),
    (214.5, (215, 215, False)),                     # half up, never to even (round() gives 214)
    (999, (999, 999, False)),
    ("215", (215, 215, False)),
    (" 215 °C ", (215, 215, False)),
    ("215C", (215, 215, False)),
    ("215ºC", (215, 215, False)),
    ("215°", (215, 215, False)),
    ("205-225", (205, 225, True)),
    ("205 - 225 °C", (205, 225, True)),
    ("205–225", (205, 225, True)),            # en dash
    ("205—225", (205, 225, True)),            # em dash
    ("205 °C – 225 °C", (205, 225, True)),
    ("205 to 225", (205, 225, True)),
    ("205 TO 225", (205, 225, True)),
    ("205~225", (205, 225, True)),
    ("225-205", (205, 225, True)),                  # its ends in order
    ("215 ± 10", (205, 225, True)),
    ("215+/-10 °C", (205, 225, True)),
    ("215-215", (215, 215, True)),
])
def test_a_temperature_is_read_as_one_figure_or_a_range(raw, want):
    assert external_parsers._temp_span(raw) == want


@pytest.mark.parametrize("raw", [
    None, "", "   ", 0, "0", -5, "-5", True, False, [205, 225], {"min": 205},
    "hot", "<70", "<70 C", "?", "450°F", "200-450°F", "215,5", "~215", "215-", "-225",
    "5 ± 10", "0-60", float("nan"), float("inf"),
    # Review of 66.10 (R-P1): checked before rounding, 0.4 became 0 and reached the
    # dashboard scan's fill; nothing stopped a figure Spoolman's whole-number field refuses.
    0.4, "0.4", "0.4-1.2", "5 ± 4.6", 1000, "1000", "99999999999999999999",
])
def test_anything_else_is_no_figure(raw):
    assert external_parsers._temp_span(raw) is None


@pytest.mark.parametrize("lo, hi, want", [
    (205, 225, (205, 225)),
    (205, None, (205, None)),
    (None, 225, (None, 225)),
    ("215-230", None, (215, 230)),        # a min's range gives the max its high end
    (None, "225-235", (225, 235)),        # a max's range gives the min its low end
    ("205-215", 230, (205, 230)),         # the max's own figure stands
    (200, "225-235", (200, 235)),         # the min's own figure stands
    ("205-215", "225-235", (205, 235)),
    ("215 ± 10", None, (205, 225)),
    ("hot", "225-235", (225, 235)),       # no figure for the min: the max's range gives one
    (205, 205, (205, 205)),
    (None, None, (None, None)),
    ("", "", (None, None)),
    ("450°F", "hot", (None, None)),
])
def test_a_range_fills_the_end_there_is_no_figure_for(lo, hi, want):
    assert external_parsers.temp_pair(lo, hi) == want


def test_the_reader_splits_a_range_into_the_min_and_the_max():
    obj = _read(he_min="215-230", hb_max="60 - 70 °C")
    assert obj["settings_extruder_temp"] == 215
    assert obj["extra"]["nozzle_temp_max"] == "230"
    assert obj["settings_bed_temp"] == 60
    assert obj["extra"]["bed_temp_max"] == "70"


def test_the_reader_gives_whole_numbers():
    obj = _read(he_min="205", he_max=225.0, hb_min=40, hb_max="60")
    assert obj["settings_extruder_temp"] == 205
    assert type(obj["settings_extruder_temp"]) is int
    assert obj["extra"]["nozzle_temp_max"] == "225"
    assert obj["settings_bed_temp"] == 40
    assert obj["extra"]["bed_temp_max"] == "60"


def test_the_reader_leaves_out_what_isnt_a_figure():
    obj = _read(he_min="hot", he_max="450°F", hb_min=0, hb_max=True)
    assert obj["settings_extruder_temp"] is None
    assert obj["settings_bed_temp"] is None
    assert "nozzle_temp_max" not in obj["extra"]
    assert "bed_temp_max" not in obj["extra"]


def test_the_figures_prusaments_page_gives_today_are_unchanged():
    obj = _read(he_min=205, he_max=225, hb_min=40, hb_max=60)
    assert (obj["settings_extruder_temp"], obj["extra"]["nozzle_temp_max"]) == (205, "225")
    assert (obj["settings_bed_temp"], obj["extra"]["bed_temp_max"]) == (40, "60")


def test_the_dashboard_scan_fills_a_blank_filament_from_a_split_range():
    """The scan's blank-temperature fill, on the real reader: a range there went to
    Spoolman's whole-number field as text, and Spoolman refused the whole write."""
    app_module.app.config["TESTING"] = True
    client = app_module.app.test_client()
    matched = {"id": 42, "extra": {"product_url": URL}, "filament": {"id": 7}}
    blank = {"id": 7, "name": "Prusament PLA", "settings_extruder_temp": None,
             "settings_bed_temp": None, "extra": {"product_url": URL}}
    with patch("requests.get", return_value=_page(he_min="215-230", hb_min="60", hb_max="60-70")), \
         _spools_read([matched]), \
         patch("spoolman_api.get_filament_answer", return_value=(blank, True)), \
         _filament_spools_read([matched]), \
         patch("spoolman_api.update_spool", return_value={"id": 42}), \
         patch("spoolman_api.update_filament_or_raise", return_value={"id": 7}) as upd:
        res = client.post("/api/identify_scan", json={"text": URL, "source": "barcode"}).get_json()
    assert res["type"] == "prusament_matched" and res["status"] == "ok", res
    fid, data = upd.call_args[0]
    assert fid == 7
    assert data["settings_extruder_temp"] == 215
    assert data["extra"]["nozzle_temp_max"] == "230"
    assert data["settings_bed_temp"] == 60
    assert data["extra"]["bed_temp_max"] == "70"
