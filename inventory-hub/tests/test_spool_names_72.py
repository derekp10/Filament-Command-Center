"""Group 72 (Derek, 2026-12-27): "we really should include the name and the swatch color as well
instead of just only referencing the spool id". state.name_spools draws a line about more than
one spool, each with its swatch, number and name; spoolman_api.spool_ref is what it is drawn from.
"""
from __future__ import annotations

import os
import re
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import spoolman_api  # noqa: E402
import state  # noqa: E402

SPOOLS = {"42": {"id": 42, "name": "Creality PETG (White)", "color": "FFFFFF"},
          "229": {"id": 229, "name": "Jessie PLA (Rainbow)", "color": "ff0000,00ff00"}}


def _words(html):
    return re.sub(r"<[^>]+>", "", html)


@pytest.fixture
def written(monkeypatch):
    """What reaches the Activity Log and what reaches hub.log."""
    lines = []
    monkeypatch.setattr(state, "RECENT_LOGS", [])
    monkeypatch.setattr(state.logger, "info", lines.append)
    monkeypatch.setattr(state.logger, "warning", lines.append)
    return lines


def test_each_spool_gets_its_swatch_and_name():
    line = state.name_spools("HEAD-1: #42 came off, and #229 prints from there.", SPOOLS)
    assert _words(line) == ("HEAD-1: #42 Creality PETG (White) came off, and #229 Jessie PLA (Rainbow) "
                            "prints from there.")
    assert "background-color:#FFFFFF;" in line
    assert "conic-gradient(#ff0000 0% 50.0%, #00ff00 50.0% 100.0%)" in line


def test_a_swatch_never_parts_from_its_number():
    assert re.search(r'white-space:nowrap"><span class="fcc-log-swatch"[^>]*></span>#42</span>',
                     state.name_spools("#42", SPOOLS))


def test_a_spool_it_does_not_know_keeps_its_number():
    assert state.name_spools("#7 and #42", {}) == "#7 and #42"
    assert state.name_spools("#7", {"7": {}}) == "#7"
    assert _words(state.name_spools("#7 went", {"7": {"name": "", "color": ""}})) == "#7 went"


def test_only_a_spools_number_is_one():
    """A longer number, and a word with a # in it, are left alone."""
    assert state.name_spools("#421 and PLA#42 stay", SPOOLS) == "#421 and PLA#42 stay"


def test_words_escaped_already_are_named_as_they_are():
    """The charge's lines and the card's, whose outside text is escaped where they are built. An
    apostrophe escaped as &#39; there would be no spool #39."""
    spools = dict(SPOOLS, **{"39": {"name": "Acme PLA (Red)", "color": "ff0000"}})
    line = state.name_spools("<b>Head &amp; 1</b>: #42&#39;s &lt;record&gt;", spools, escaped=True)
    assert line.startswith("<b>Head &amp; 1</b>: <span") and line.count("fcc-log-swatch") == 1
    assert _words(line) == "Head &amp; 1: #42 Creality PETG (White)&#39;s &lt;record&gt;"


def test_names_and_words_are_escaped_and_a_color_is_only_a_color():
    line = state.name_spools("<i>#42</i>", {"42": {"name": "Silk <b>&</b>", "color": 'red;"><script>'}})
    assert "<i>" not in line and "&lt;i&gt;" in line
    assert "Silk &lt;b&gt;&amp;&lt;/b&gt;" in line
    assert "script" not in line and "background-color:#888888;" in line


def test_a_name_that_holds_a_number_is_not_drawn_twice():
    line = state.name_spools("#42", {"42": {"name": "Gray #229", "color": "888888"}, "229": SPOOLS["229"]})
    assert _words(line) == "#42 Gray #229"


def test_hub_log_gets_the_words_without_the_drawing(written):
    state.add_log_entry("🔁 " + state.name_spools("#42 → #229", SPOOLS), "INFO")
    assert written == ["🔁 #42 Creality PETG (White) → #229 Jessie PLA (Rainbow)"]
    assert state.RECENT_LOGS[0]["msg"].count("fcc-log-swatch") == 2


def test_a_line_with_no_spools_drawn_is_written_as_it_is(written):
    state.add_log_entry("⚠️ <b>Smart Load:</b> 5 &lt; 6", "WARNING", "ff0000")
    assert written == ["⚠️ <b>Smart Load:</b> 5 &lt; 6"]
    assert state.RECENT_LOGS[0]["msg"].startswith(
        '<span style="display:inline-block;width:24px;height:24px;border-radius:50%;background-color:#ff0000;')


def test_what_names_a_spool():
    record = {"id": 42, "remaining_weight": 37.8, "external_id": "39", "extra": {},
              "filament": {"name": "White", "material": "petg", "color_hex": "FFFFFF", "vendor": {"name": "Creality"}}}
    assert spoolman_api.spool_ref(record) == {
        "id": 42, "name": "Creality PETG (White)", "display": "#42 [Legacy: 39] Creality PETG (White)",
        "color": "FFFFFF", "color_direction": "longitudinal", "grams": 37.8}


@pytest.mark.parametrize("record", [None, {}, {"used_weight": 1}])
def test_no_record_names_nothing(record):
    assert spoolman_api.spool_ref(record) == {}


def test_a_spool_with_no_filament_has_no_name():
    ref = spoolman_api.spool_ref({"id": 7, "extra": {}})
    assert ref["name"] == "" and ref["display"].startswith("#7")
