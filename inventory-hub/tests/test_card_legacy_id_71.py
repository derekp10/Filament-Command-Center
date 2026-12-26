"""A spool card shows the number on the spool's old label (Group 71.1).

The core card keeps a line above its weight for it (.fcc-subtext) and read
`details.external_id`, which nothing sent: format_spool_display works the number out (the
spool's own, else its filament's), put it only in the display text ("[Legacy: 42]"), so
the line was always empty. A card a test staged with one read "[Legacy:", the first word
of "[Legacy: 42]" (Group 50.8's picture).

The card's half is in test_card_free_text_escaped_js.py. This is the server's: the real
format_spool_display, and the search the 🔍 panel's cards come from, over an in-memory
Spoolman. RED on 03e6524b but for the display text, a pin.
"""
from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import spoolman_api  # noqa: E402


def _spool(spool_id=None, filament_id=None):
    s = {"id": 77, "remaining_weight": 500.0, "location": "SHELF-1", "extra": {}, "archived": False,
         "filament": {"id": 5, "name": "Red", "material": "PLA", "color_hex": "aa0000", "extra": {},
                      "vendor": {"id": 1, "name": "Acme"}}}
    if spool_id is not None:
        s["external_id"] = spool_id
    if filament_id is not None:
        s["filament"]["external_id"] = filament_id
    return s


@pytest.mark.parametrize("spool_id, filament_id, shown", [
    (None, "42", "42"),             # what FCC's filaments hold: the old sheet's row
    ("43", "42", "43"),             # the spool's own wins
    ("", "42", "42"),
    (None, '"42"', "42"),           # a value kept as JSON
    ("None", "42", "42"),
    (None, "Row 12 b", "Row 12 b"),  # whole, a space in it too
    (None, None, ""), ("", "", ""), ("None", "None", ""),
], ids=["the filament's", "its own", "a blank own", "quoted", "a None text", "with a space", "none", "blanks", "None texts"])
def test_a_spools_card_gets_its_old_labels_number(spool_id, filament_id, shown):
    info = spoolman_api.format_spool_display(_spool(spool_id, filament_id))
    assert info["details"]["external_id"] == shown
    assert (f"[Legacy: {shown}]" in info["text"]) is bool(shown)


def test_the_searchs_cards_carry_it():
    r = MagicMock(ok=True, status_code=200)
    r.json.return_value = [_spool(None, "42")]
    with patch.object(spoolman_api.requests, "get", return_value=r):
        found = spoolman_api.search_inventory(query="red", target_type="spool")
    assert [s["details"]["external_id"] for s in found] == ["42"]
