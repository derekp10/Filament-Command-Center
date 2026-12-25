"""Group 67.4 (C10): one Activity Log line per module, driven with text that holds
HTML (`Silk <Gold> & "Co"`), comes out escaped, and escaped once.

The AST canary (tests/test_activity_log_escaped.py) holds every log line in every
backend module to the rule. These run the real code, so a line that escapes twice (a
name escaped where it was built and again at the log call: the canary's two false
alarms, stock_report's exclusion lines and Delete spool's) is red too. routes_inventory's
and spoolman_api's lines are driven by tests/test_create_words_67_5.py and
tests/test_startup_fields_67_3.py, print_deduct's and print_monitor's by
tests/test_deduct_accuracy_56.py. RED on 508843bc where the case says so.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import locations_db  # noqa: E402
import logic  # noqa: E402
import print_deduct  # noqa: E402
import print_file_watch  # noqa: E402
import routes_config_attrs  # noqa: E402
import routes_inventory  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402
import stock_report  # noqa: E402

NASTY = 'Silk <Gold> & "Co"'
ESCAPED = 'Silk &lt;Gold&gt; &amp; "Co"'
HELPERS = ("print_deduct._esc", "logic._audit_esc", "routes_config_attrs._esc",
           "routes_inventory._esc_log", "print_file_watch._esc")


def _helper(path):
    mod, name = path.split(".")
    return getattr({"print_deduct": print_deduct, "logic": logic, "routes_config_attrs": routes_config_attrs,
                    "routes_inventory": routes_inventory, "print_file_watch": print_file_watch}[mod], name)


@pytest.fixture
def lines(monkeypatch):
    got = []
    monkeypatch.setattr(state, "add_log_entry",
                        lambda msg, category="INFO", color_hex=None, meta=None: got.append(msg))
    return got


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as c:
        yield c


# --- the escaper --------------------------------------------------------------------

def test_state_esc_escapes_element_text():
    """RED on 508843bc: there was no state.esc."""
    assert state.esc(NASTY) == ESCAPED, "quotes stay: a log line is element text"
    assert state.esc(57) == "57" and state.esc(None) == "None"


@pytest.mark.parametrize("path", HELPERS)
def test_every_modules_helper_is_state_esc(monkeypatch, path):
    """RED on 508843bc: each module had its own html.escape copy."""
    monkeypatch.setattr(state, "esc", lambda text: f"[esc {text}]")
    assert _helper(path)("x") == "[esc x]", f"{path} doesn't call state.esc"


# --- one line per module -------------------------------------------------------------

def test_logic_a_move_that_landed_after_an_error_is_logged_escaped(monkeypatch, lines):
    """_move_write's WARNING. RED on 508843bc: the target and Spoolman's words went in raw."""
    monkeypatch.setattr(spoolman_api, "update_spool", lambda sid, payload: None)
    monkeypatch.setattr(spoolman_api, "LAST_SPOOLMAN_ERROR", f"HTTP 500: {NASTY}")
    monkeypatch.setattr(spoolman_api, "get_spool",
                        lambda sid: {"id": 5, "location": "BIN<1>&2", "extra": {}})
    extra = {k: "" for k in spoolman_api.SYSTEM_MANAGED_EXTRAS}
    assert logic._move_write(5, "BIN<1>&2", extra) is True
    [line] = lines
    assert "Spool #5 -> BIN&lt;1&gt;&amp;2 (HTTP 500: " + ESCAPED + ")" in line, line


STOCK_NAME = 'Silk <Gold> & "Co" Blue'


def test_stock_report_an_exclusion_is_logged_escaped_once(monkeypatch, lines):
    """The name and the note were escaped where they were built, so the canary read the
    line as raw; they are kept raw now and escaped at the log call, exactly once. (The
    name doesn't end in a quote: stock_report._text strips one, for its JSON-string
    extras, from the filament's own name too: older than 67.4, a follow-up.)"""
    fil = {"id": 12, "name": STOCK_NAME, "material": "pla", "vendor": {"name": "A&B"}, "extra": {}}
    monkeypatch.setattr(stock_report, "_filament_for_change", lambda fid: fil)
    monkeypatch.setattr(spoolman_api, "update_filament", lambda fid, data: {"id": 12})
    stock_report.exclude_filament(12, "other", note="<b>bad</b> & worse")
    [line] = lines
    assert line == ('🔕 Excluded A&amp;B PLA Silk &lt;Gold&gt; &amp; "Co" Blue from Low and Out '
                    '(Other: &lt;b&gt;bad&lt;/b&gt; &amp; worse)'), line


def test_stock_report_an_include_again_is_logged_escaped_once(monkeypatch, lines):
    fil = {"id": 12, "name": STOCK_NAME, "material": "pla", "vendor": {"name": "A&B"},
           "extra": {stock_report.EXCLUDE_KEY: '"Other"'}}
    monkeypatch.setattr(stock_report, "_filament_for_change", lambda fid: fil)
    monkeypatch.setattr(spoolman_api, "update_filament", lambda fid, data: {"id": 12})
    stock_report.include_again(12)
    [line] = lines
    assert line.startswith('↩️ A&amp;B PLA Silk &lt;Gold&gt; &amp; "Co" Blue is included in Low and Out '
                           'again'), line


def test_routes_locations_a_deleted_spool_is_logged_escaped_once(client, monkeypatch, lines):
    """The filament's name was escaped where the label was built (the canary's other
    false alarm); it is escaped at the log call now, once."""
    monkeypatch.setattr(spoolman_api, "get_spool", lambda sid: {"id": 5, "filament": {"name": NASTY}})
    monkeypatch.setattr(spoolman_api, "delete_spool", lambda sid: True)
    r = client.delete("/api/spool/5")
    assert r.status_code == 200, r.get_data(as_text=True)
    assert lines == [f"🗑️ Deleted Spool #5 ({ESCAPED})"], lines


def test_routes_scan_a_filament_edit_logs_its_values_escaped(client, monkeypatch, lines):
    """The edit line's values are typed names and notes (the canary can't see them).
    RED on 508843bc: they went in raw."""
    monkeypatch.setattr(spoolman_api, "get_filament",
                        lambda fid: {"id": 7, "name": "Old & plain", "comment": "", "extra": {}})
    monkeypatch.setattr(spoolman_api, "update_filament", lambda fid, data: {"id": 7})
    r = client.post("/api/update_filament", json={"id": 7, "data": {"name": NASTY, "comment": "&" * 70}})
    assert r.get_json()["success"] is True, r.get_json()
    [line] = lines
    assert f"name: Old &amp; plain → {ESCAPED}" in line, line
    # cut to 57 characters first, then escaped: never half an entity
    assert "comment: ∅ → " + "&amp;" * 57 + "…" in line, line


def test_routes_scan_a_slot_scan_refusal_escapes_the_rows_type(client, monkeypatch, lines):
    """The row's Type is typed in the locations editor (the canary can't see it).
    RED on 508843bc: the Type and the target went in raw."""
    monkeypatch.setattr(locations_db, "load_locations_checked",
                        lambda: ([{"LocationID": "SHELF&1", "Type": "Shelf <odd>"}], None))
    r = client.post("/api/identify_scan", json={"text": "LOC:SHELF&1:SLOT:2", "source": "barcode"})
    assert r.status_code < 500, r.get_data(as_text=True)[:300]
    assert any("invalid (type=Shelf &lt;odd&gt;)" in line and "<b>SHELF&amp;1</b>" in line
               for line in lines), lines


def test_routes_config_attrs_an_added_tag_is_logged_escaped(client, monkeypatch, lines):
    """RED on 508843bc: the typed tag went in raw."""
    monkeypatch.setattr(spoolman_api, "update_extra_field_choices",
                        lambda entity, key, choices: {"success": True})
    r = client.post("/api/filament_attributes/add_choice", json={"choice": NASTY})
    assert r.get_json()["success"] is True
    assert lines == ["🏷️ Filament Attributes: added choice 'Silk &lt;Gold&gt; &amp; \"Co\"'"], lines


def test_routes_bindings_a_printer_connection_is_logged_escaped(client, monkeypatch, lines):
    """RED on 508843bc: the printer's name went in raw."""
    rows = [{"LocationID": "PR-1", "Type": "Printer", "Name": NASTY}]
    monkeypatch.setattr(locations_db, "load_locations_list", lambda: rows)
    monkeypatch.setattr(locations_db, "set_printer_credentials", lambda rows, name, ip, key: (rows, True))
    monkeypatch.setattr(locations_db, "save_locations_list", lambda rows: True)
    r = client.put("/api/printer_creds", json={"printer_name": NASTY, "ip_address": "10.0.0.9", "api_key": ""})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert lines == [f"🔐 Printer connection updated for {ESCAPED}"], lines
