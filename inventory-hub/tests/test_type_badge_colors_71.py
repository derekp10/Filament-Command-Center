"""The color of each kind of location's badge, picked in Settings (type_badges.py; Group 71.5).

Derek, 2026-12-26: "maybe these colors should be customizable in settings, maybe?" ... "we should
go ahead and just incorporate the color thing in settings in this round too". config.json's
type_badge_colors holds the picked ones only; every toolhead Type shares one, and so do a room
and a virtual room; /api/locations (the heartbeat's locations too) carries a row's color as its
TypeColor, so every browser draws it with the row.

On the real routes, over made-up places and a config in memory, or (`files`) a real config.json
in a temp folder. No Spoolman, no printer, no browser: offline.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import config_loader  # noqa: E402
import locations_db  # noqa: E402
import routes_state_pulse  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402
import type_badges  # noqa: E402


def _row(lid, type_, **more):
    return dict({"LocationID": lid, "Name": lid, "Type": type_, "Max Spools": "1", "parent_id": None}, **more)


ROWS = [
    _row("PRINTER-1", "Printer"),
    _row("HEAD-1", "Tool Head"), _row("HEAD-2", "MMU Slot"), _row("HEAD-3", "No MMU Direct Load"),
    _row("BOX-1", "Dryer Box", **{"Max Spools": "4"}), _row("BOX-2", "Dryer Box"),
    _row("ROOM-1", "Room"), _row("ZONE-1", "Virtual Room"),
    _row("BIN-1", "Parts <b>Bin</b>"), _row("BIN-2", "parts <B>bin</B>"),
    _row("A-1", "Attic"), _row("NONE-1", ""),
]


@pytest.fixture
def fcc(monkeypatch):
    """FCC over ROWS and a config in memory: `rows` and `cfg` may be changed by a test, `written`
    holds each write asked for, `log` the Activity Log's lines and `shades` their colors, `ends`
    how the next writes end."""
    rows = [dict(r) for r in ROWS]
    cfg, written, log, shades = {"other": 1}, [], [], []
    ends = {"with": (True, None)}

    def write(change):
        changes = change(dict(cfg))
        if not changes:
            return True, None
        written.append({k: dict(v) for k, v in changes.items()})
        if ends["with"][0]:
            cfg.update(changes)
        return ends["with"]

    def line(msg, category="INFO", color=None, *a, **k):
        log.append((category, msg))
        shades.append(color)

    monkeypatch.setattr(config_loader, "_write_merged_config", write)
    monkeypatch.setattr(config_loader, "load_config", lambda: dict(cfg))
    monkeypatch.setattr(locations_db, "load_locations_list", lambda: [dict(r) for r in rows])
    monkeypatch.setattr(locations_db, "last_read_failed", lambda: False)
    monkeypatch.setattr(spoolman_api, "get_all_locations", lambda: [])
    monkeypatch.setattr(spoolman_api, "read_spool_list", lambda allow_archived=False: ([], None))
    monkeypatch.setattr(state, "add_log_entry", line)
    client = app_module.app.test_client()
    return SimpleNamespace(rows=rows, cfg=cfg, written=written, log=log, shades=shades, ends=ends, client=client,
                           get=lambda: client.get("/api/type_badges"),
                           pick=lambda kind, color: client.post("/api/type_badges", json={"kind": kind, "color": color}))


def _colors(fcc):
    """{LocationID: TypeColor} of the rows /api/locations answers with one."""
    return {r["LocationID"]: r["TypeColor"] for r in fcc.client.get("/api/locations").get_json() if "TypeColor" in r}


def test_the_list_is_the_persons_kinds_the_toolheads_and_the_rooms_as_one_each(fcc):
    r = fcc.get()
    assert r.status_code == 200 and r.get_json() == {"success": True, "kinds": [
        {"kind": "Printer", "types": ["Printer"], "count": 1, "color": None},
        {"kind": "Tool Head", "types": ["Tool Head", "MMU Slot", "No MMU Direct Load"], "count": 3, "color": None},
        {"kind": "Dryer Box", "types": ["Dryer Box"], "count": 2, "color": None},
        {"kind": "Room", "types": ["Room", "Virtual Room"], "count": 2, "color": None},
        {"kind": "Attic", "types": ["Attic"], "count": 1, "color": None},
        # A person's own Type is one, whatever its case, as in the location editor's Type list.
        {"kind": "Parts <b>Bin</b>", "types": ["Parts <b>Bin</b>", "parts <B>bin</B>"], "count": 2, "color": None}]}


@pytest.mark.parametrize("kind, wear_it", [
    ("Printer", ["PRINTER-1"]), ("Tool Head", ["HEAD-1", "HEAD-2", "HEAD-3"]), ("MMU Slot", ["HEAD-1", "HEAD-2", "HEAD-3"]),
    ("Virtual Room", ["ROOM-1", "ZONE-1"]), ("dryer  box", ["BOX-1", "BOX-2"]), ("PARTS <b>bin</b>", ["BIN-1", "BIN-2"])])
def test_a_picked_color_is_on_every_row_of_its_kind_and_on_no_other(fcc, kind, wear_it):
    assert _colors(fcc) == {}
    r = fcc.pick(kind, "#3D2C66")
    assert r.status_code == 200 and r.get_json() == {"success": True}
    assert _colors(fcc) == {lid: "#3d2c66" for lid in wear_it}
    assert [k["color"] for k in fcc.get().get_json()["kinds"] if k["color"]] == ["#3d2c66"]
    assert list(fcc.cfg["type_badge_colors"].values()) == ["#3d2c66"] and fcc.cfg["other"] == 1
    # The heartbeat's rows are the same ones.
    beat = routes_state_pulse._pulse_section_locations
    with app_module.app.app_context():
        assert {r["LocationID"] for r in beat() if r.get("TypeColor") == "#3d2c66"} == set(wear_it)


def test_picking_again_replaces_it_and_the_default_takes_it_off(fcc):
    fcc.pick("Room", "#111111")
    fcc.pick("MMU Slot", "#222222")
    fcc.pick("Room", "#333333")
    assert fcc.cfg["type_badge_colors"] == {"Room": "#333333", "Tool Head": "#222222"}
    assert fcc.pick("Room", None).get_json() == {"success": True}
    assert fcc.cfg["type_badge_colors"] == {"Tool Head": "#222222"}
    assert _colors(fcc) == {"HEAD-1": "#222222", "HEAD-2": "#222222", "HEAD-3": "#222222"}
    # The color it has already, and the default it has already, write nothing.
    n = len(fcc.written)
    assert fcc.pick("Tool Head", "#222222").status_code == fcc.pick("Attic", None).status_code == 200
    assert len(fcc.written) == n


def test_a_kind_nobody_has_any_more_stays_listed_while_it_has_a_color(fcc):
    """So its color can still be taken off."""
    fcc.pick("Attic", "#123456")
    fcc.rows[:] = [r for r in fcc.rows if r["Type"] != "Attic"]
    assert {"kind": "Attic", "types": ["Attic"], "count": 0, "color": "#123456"} in fcc.get().get_json()["kinds"]
    fcc.pick("Attic", None)
    assert "Attic" not in [k["kind"] for k in fcc.get().get_json()["kinds"]]


@pytest.mark.parametrize("body", [
    {}, {"kind": "Room"}, {"color": "#123456"}, {"kind": "", "color": "#123456"}, {"kind": "  ", "color": None},
    {"kind": None, "color": "#123456"}, {"kind": 5, "color": "#123456"}, {"kind": ["Room"], "color": "#123456"},
    {"kind": "Virtual", "color": "#123456"}, {"kind": "unknown", "color": "#123456"}, {"kind": "Spoolman Native", "color": "#123456"},
    {"kind": "Room", "color": ""}, {"kind": "Room", "color": "red"}, {"kind": "Room", "color": "#fff"},
    {"kind": "Room", "color": "#12345g"}, {"kind": "Room", "color": "#123456; background:url(//x)"},
    {"kind": "Room", "color": "#123456\n"[:8] + "x"}, {"kind": "Room", "color": 5}, {"kind": "Room", "color": False},
    [], "Room"])
def test_what_is_no_kind_or_no_color_is_refused_and_nothing_is_written(fcc, body):
    r = fcc.client.post("/api/type_badges", json=body)
    assert r.status_code == 400 and r.get_json()["success"] is False
    assert r.get_json()["msg"] == "Name a kind of location and a color like #3d2c66, or no color for its default."
    assert fcc.written == [] and fcc.log == []


def test_a_settings_file_edited_by_hand_is_read_for_what_it_can_be(fcc):
    fcc.cfg["type_badge_colors"] = {"dryer box": " #AABBCC ", "Room": "blue", "Cart": 5, "Virtual": "#111111", "": "#222222",
                                    "MMU Slot": "#010203", "Tool Head": "#040506", "attic": "#0a0b0c"}
    assert type_badges.colors() == {"Dryer Box": "#aabbcc", "Tool Head": "#010203", "attic": "#0a0b0c"}
    assert _colors(fcc) == {"BOX-1": "#aabbcc", "BOX-2": "#aabbcc", "HEAD-1": "#010203", "HEAD-2": "#010203",
                            "HEAD-3": "#010203", "A-1": "#0a0b0c"}
    assert [k["kind"] for k in fcc.get().get_json()["kinds"]].count("Attic") == 1
    fcc.pick("Attic", "#ffffff")        # the one entry, not a second one in another case
    assert [k for k in fcc.cfg["type_badge_colors"] if k.lower() == "attic"] == ["Attic"]


@pytest.mark.parametrize("junk", [None, [], ["Room"], "#123456", 5])
def test_a_setting_that_is_no_list_of_colors_is_none_picked(fcc, junk):
    fcc.cfg["type_badge_colors"] = junk
    assert type_badges.colors() == {} and _colors(fcc) == {} and fcc.get().status_code == 200


def test_a_color_in_the_locations_file_is_never_a_rows_color(fcc):
    fcc.rows[0]["TypeColor"] = "#123456"
    assert _colors(fcc) == {}


def test_settings_that_cant_be_read_leave_the_locations_their_own_looks(fcc, monkeypatch):
    def broken():
        raise OSError("busy")
    monkeypatch.setattr(config_loader, "load_config", broken)
    assert fcc.client.get("/api/locations").status_code == 200 and _colors(fcc) == {}


def test_a_locations_file_fcc_cant_read_is_said(fcc, monkeypatch):
    """Never an empty list, and a color saved meanwhile is said to be saved. hub.log says why."""
    words = "FCC couldn't read the locations file, so it can't list your kinds of location. Try again in a moment."
    said = []
    monkeypatch.setattr(locations_db, "load_locations_checked", lambda: (None, "a made-up reason"))
    monkeypatch.setattr(state.logger, "error", lambda msg, *a, **k: said.append(msg))
    r = fcc.get()
    assert r.status_code == 503 and r.get_json() == {"success": False, "error": "locations_unread", "msg": words}
    assert said == ["Badge colors: couldn't read locations.json: a made-up reason"]
    r = fcc.pick("Room", "#123456")
    assert r.status_code == 200 and r.get_json() == {"success": True}
    assert fcc.cfg["type_badge_colors"] == {"Room": "#123456"}


def test_a_color_that_wasnt_saved_is_said_in_words_and_in_the_activity_log(fcc):
    fcc.ends["with"] = (False, "config write failed: <disk full>")
    r = fcc.pick("Parts <b>Bin</b>", "#123456")
    assert r.status_code == 500 and r.get_json()["msg"] == (
        "Couldn't save the color for Parts <b>Bin</b>: FCC's settings file couldn't be read or written. "
        "Try again in a moment; if it fails again, the Activity Log says why.")
    assert fcc.log == [("WARNING", "⚠️ Couldn't save the badge color for Parts &lt;b&gt;Bin&lt;/b&gt;: "
                                   "config write failed: &lt;disk full&gt;")]
    assert fcc.shades == ["ffaa00"]


@pytest.fixture
def real_config():
    """config_loader's own functions, taken before `fcc` stands in for them (conftest's guard of
    dev's real file with them)."""
    return {name: getattr(config_loader, name) for name in ("_write_merged_config", "load_config")}


@pytest.fixture
def files(real_config, fcc, monkeypatch, tmp_path):
    """The same FCC over a real config.json, written by config_loader itself."""
    for name, fn in real_config.items():
        monkeypatch.setattr(config_loader, name, fn)
    monkeypatch.setattr(config_loader, "_BUSY_WAITS", (0, 0))
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"spoolman_port": 1234, "mine": "kept"}), encoding="utf-8")
    monkeypatch.setattr(config_loader, "get_config_path", lambda: (str(path), "TEST"))
    monkeypatch.setattr(config_loader, "get_config_backup_path", lambda: str(path) + ".bak")
    fcc.path, fcc.read = path, lambda: json.loads(path.read_text(encoding="utf-8"))
    return fcc


def test_a_pick_mends_a_broken_settings_file_from_its_last_good_copy(files):
    """As every other setting's save does; the colors that copy holds stay."""
    for kind, color in (("Room", "#111111"), ("Printer", "#222222"), ("Room", "#333333")):
        assert files.pick(kind, color).status_code == 200
    whole = files.path.read_text(encoding="utf-8")
    assert files.read() == {"spoolman_port": 1234, "mine": "kept", "type_badge_colors": {"Room": "#333333", "Printer": "#222222"}}
    files.path.write_text(whole.replace(",", "", 1), encoding="utf-8")         # a comma lost by hand
    assert files.pick("Attic", "#444444").get_json() == {"success": True}
    # Its last good copy is from before the last change.
    assert files.read() == {"spoolman_port": 1234, "mine": "kept",
                            "type_badge_colors": {"Room": "#111111", "Printer": "#222222", "Attic": "#444444"}}


@pytest.mark.parametrize("kind, color, then", [
    ("Printer", "#333333", {"Room": "#111111", "Attic": "#222222", "Printer": "#333333"}),
    ("Attic", None, {"Room": "#111111"})])
def test_a_settings_file_that_is_only_busy_loses_no_color(files, monkeypatch, kind, color, then):
    """A backup program holds it for a moment. Its last good copy is from before the color picked
    last: worked out from that, a pick lost that color, and its own default back did nothing."""
    assert files.pick("Room", "#111111").status_code == files.pick("Attic", "#222222").status_code == 200
    left = [1]

    def held(file, mode="r", *a, **k):
        if str(file) == str(files.path) and "r" in mode and left:
            left.pop()
            raise PermissionError(13, "Permission denied", str(file))
        return open(file, mode, *a, **k)

    monkeypatch.setattr(config_loader, "open", held, raising=False)
    assert files.pick(kind, color).get_json() == {"success": True} and left == []
    assert files.read() == {"spoolman_port": 1234, "mine": "kept", "type_badge_colors": then}


def test_a_broken_settings_file_with_no_good_copy_is_left_as_it_is(files):
    """config_loader.load_config answers for it with FCC's defaults, which hold no color."""
    broken = '{"type_badge_colors": {"Room": "#111111"} "mine": "kept"}'
    files.path.write_text(broken, encoding="utf-8")
    r = files.pick("Attic", "#333333")
    assert r.status_code == 500 and r.get_json()["msg"] == (
        "Couldn't save the color for Attic: FCC's settings file couldn't be read or written. "
        "Try again in a moment; if it fails again, the Activity Log says why.")
    assert files.path.read_text(encoding="utf-8") == broken
    assert files.log[-1][1].startswith("⚠️ Couldn't save the badge color for Attic: refusing to save: ")


def test_a_pick_is_one_line_in_the_activity_log(fcc):
    fcc.pick("MMU Slot", "#3D2C66")
    fcc.pick("Parts <b>Bin</b>", "#123456")
    fcc.pick("MMU Slot", None)
    assert fcc.log == [("INFO", "🎨 Badge color for toolheads: #3d2c66."),
                       ("INFO", "🎨 Badge color for Parts &lt;b&gt;Bin&lt;/b&gt;: #123456."),
                       ("INFO", "🎨 Badge color for toolheads: back to its default.")]
    assert fcc.shades == ["3d2c66", "123456", None]     # the color picked is the line's own mark


def test_two_kinds_picked_at_once_are_both_kept(files):
    """Each pick reads the colors, changes one and writes them all."""
    picks = [("Room", "#111111"), ("Printer", "#222222"), ("Attic", "#333333")]
    threads = [threading.Thread(target=type_badges.set_color, args=p) for p in picks]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert files.read()["type_badge_colors"] == dict(picks)
