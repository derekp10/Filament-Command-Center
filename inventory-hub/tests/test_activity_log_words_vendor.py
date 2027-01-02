"""The manufacturer editor's Save logs only what changed.

An untouched Save said "extra.website: "" → (cleared)" (the window sent the clear for a
blank box at every Save, and the line named every sentinel) and "empty_spool_weight:
123.0 → 123". The page half runs on the Edit Filament page (tests/edit_filament_harness.py,
the real inv_details.js), the server half on the real PATCH route over
tests/spoolman_extra_fake.py. Made-up names only.
"""
from __future__ import annotations

import copy
import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import routes_inventory  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402
from edit_filament_harness import errors, load, posts_to  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake  # noqa: E402

SENTINEL = "__FCC_DELETE_EXTRA__"


# --- the server's line -------------------------------------------------------

def _line(before, data, uncleared=()):
    return routes_inventory._format_vendor_edit_log(5, before, data, uncleared=uncleared)


def _sent(**over):
    """What the editor sends for a manufacturer with no website and nothing typed."""
    return dict({"name": "Acme", "comment": "", "external_id": "", "empty_spool_weight": None}, **over)


@pytest.mark.parametrize("before, data", [
    ({"id": 5, "name": "Acme", "empty_spool_weight": 123.0, "extra": {"website": '""'}},
     _sent(empty_spool_weight=123, extra={"website": SENTINEL})),
    ({"id": 5, "name": "Acme"}, _sent(extra={"website": SENTINEL})),
    ({"id": 5, "name": "Acme"}, _sent()),
    ({"id": 5, "name": "Acme", "comment": "a\r\nb", "extra": {"website": '"https://acme.example"'}},
     _sent(comment="a\nb", extra={"website": '"https://acme.example"'})),
    ({"id": 5, "name": "Acme", "extra": {"website": '""'}}, _sent(extra={"website": ""})),
])
def test_an_untouched_save_names_nothing(before, data):
    assert _line(before, data) == "✏️ Vendor #5 saved, nothing changed"


def test_real_changes_keep_their_wording_and_a_stored_blank_reads_empty():
    before = {"id": 5, "name": "Acme", "empty_spool_weight": 123.0, "extra": {"website": '""'}}
    line = _line(before, _sent(empty_spool_weight=150, comment="hi", extra={"website": '"https://acme.example"'}))
    assert line == ('✏️ Vendor #5 edited — comment: (empty) → hi · empty_spool_weight: 123.0 → 150 · '
                    'extra.website: (empty) → "https://acme.example"')


def test_a_clear_is_said_for_a_key_that_held_something():
    before = {"id": 5, "name": "Acme", "extra": {"website": '"https://acme.example"'}}
    sent = _sent(extra={"website": SENTINEL})
    assert _line(before, sent) == '✏️ Vendor #5 edited — extra.website: "https://acme.example" → (cleared)'
    assert _line(before, sent, uncleared=("website",)).endswith('→ (not cleared)')


def test_before_not_read_makes_up_no_old_values():
    line = _line({}, _sent(name="Acme Two", extra={"website": SENTINEL}))
    assert line.startswith("✏️ Vendor #5 edited (before not read) — name → Acme Two")
    assert "extra.website → (cleared)" in line
    assert "(empty) →" not in line


def test_the_route_logs_no_change_for_an_untouched_save(monkeypatch):
    import app as app_module
    fake = SpoolmanHTTPFake(fields={"vendor": [{"key": "website", "field_type": "text", "name": "Vendor Website"}]})
    fake.add("vendor", 3, {"website": '""'}, name="Acme", empty_spool_weight=123.0)
    logs = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: logs.append(msg))
    with patch.object(spoolman_api.config_loader, "get_api_urls", return_value=("http://sm.test", "http://fb")), \
            patch.object(spoolman_api.requests, "get", side_effect=fake.get), \
            patch.object(spoolman_api.requests, "patch", side_effect=fake.patch):
        res = app_module.app.test_client().patch("/api/vendors/3", json={"data": copy.deepcopy(
            _sent(empty_spool_weight=123))}).get_json()
    assert res["success"] is True, res
    assert logs == ["✏️ Vendor #3 saved, nothing changed"]


def test_before_not_read_names_what_was_typed_and_what_stayed():
    typed = {"extra": {"website": '"https://acme.example"'}}
    assert _line({}, typed) == '✏️ Vendor #5 edited (before not read) — extra.website → "https://acme.example"'
    kept = _line({}, {"extra": {"website": SENTINEL}}, uncleared=("website",))
    assert kept.endswith("extra.website → (not cleared)")


def test_before_not_read_with_nothing_to_name_claims_nothing():
    assert _line({}, {"extra": {}}) == "✏️ Vendor #5 saved (before not read)"


# --- the page's Save ---------------------------------------------------------

ACME = {"id": 3, "name": "Acme", "empty_spool_weight": 123.0, "external_id": "", "extra": {}}
ACME_SITE = dict(ACME, extra={"website": '"https://acme.example"'})


@pytest.fixture
def ed(isolated_page):
    return load(isolated_page, {"/api/vendors": {"success": True, "vendors": [ACME]}})


def _open(ed, record=ACME):
    ed.evaluate("(v) => { window.__answers['/api/vendors'] = { success: true, vendors: [v] }; }", record)
    ed.evaluate("() => window.openVendorEditModal(3)")
    ed.wait_for_function("() => document.getElementById('vendorEditModal').classList.contains('show')")
    ed.wait_for_timeout(60)


def _save(ed, answer=None):
    """Press Save, answered `answer`; the data it sent."""
    answer = {"success": True, "vendor": ACME} if answer is None else answer
    ed.evaluate("(a) => { window.__answers['PATCH /api/vendors/3'] = a; }", answer)
    before = len(posts_to(ed, "/api/vendors/3"))
    ed.evaluate("() => window.vendorEditSave()")
    ed.wait_for_timeout(80)
    sent = posts_to(ed, "/api/vendors/3")
    assert len(sent) == before + 1, sent
    return sent[-1]["body"]["data"]


def _site(ed, value):
    ed.locator("#vendoredit-website").fill(value)


def test_an_untouched_blank_website_is_not_sent(ed):
    _open(ed)
    assert "extra" not in _save(ed)
    assert errors(ed) == []


def test_an_untouched_website_is_sent_back(ed):
    """A guard."""
    _open(ed, ACME_SITE)
    assert _save(ed)["extra"] == {"website": '"https://acme.example"'}


def test_an_emptied_website_is_cleared(ed):
    """A guard."""
    _open(ed, ACME_SITE)
    _site(ed, "")
    assert _save(ed)["extra"] == {"website": SENTINEL}


def test_a_typed_website_is_sent(ed):
    """A guard."""
    _open(ed)
    _site(ed, "https://acme.example")
    assert _save(ed)["extra"] == {"website": '"https://acme.example"'}


@pytest.mark.parametrize("answer", ["__reject__", {"__status": 502, "__body": {
    "success": False, "may_have_saved": True, "msg": "FCC couldn't tell"}}])
def test_a_website_that_may_have_landed_can_still_be_cleared(ed, answer):
    """A guard: the old code cleared it too."""
    _open(ed)
    _site(ed, "https://acme.example")
    _save(ed, answer)
    _site(ed, "")
    assert _save(ed)["extra"] == {"website": SENTINEL}


def test_a_fresh_open_forgets_the_earlier_save(ed):
    _open(ed)
    _site(ed, "https://acme.example")
    _save(ed, "__reject__")
    _open(ed)
    assert "extra" not in _save(ed)


def test_a_refill_forgets_the_earlier_save(ed):
    """The box typed, unanswered, emptied again, then the open editor filled anew."""
    _open(ed)
    _site(ed, "https://acme.example")
    _save(ed, "__reject__")
    _site(ed, "")
    ed.evaluate("(v) => document.dispatchEvent(new CustomEvent('vendor:updated', "
                "{ detail: { id: '3', vendor: v } }))", dict(ACME, name="Acme Two"))
    assert ed.locator("#vendoredit-name").input_value() == "Acme Two"
    assert "extra" not in _save(ed)


def test_a_refill_is_what_the_box_was_filled_with(ed):
    """A guard: a record that fills a website in, then an emptied box, clears."""
    _open(ed)
    ed.evaluate("(v) => document.dispatchEvent(new CustomEvent('vendor:updated', "
                  "{ detail: { id: '3', vendor: v } }))", ACME_SITE)
    assert ed.locator("#vendoredit-website").input_value() == "https://acme.example"
    _site(ed, "")
    assert _save(ed)["extra"] == {"website": SENTINEL}


def test_create_mode_is_as_it_was(ed):
    """A guard."""
    ed.evaluate("() => window.openVendorCreateModal({ name: 'Acme Two' })")
    ed.evaluate("() => window.vendorEditSave()")
    ed.wait_for_timeout(80)
    assert posts_to(ed, "/api/vendors")[0]["body"]["data"]["extra"] == {"website": ""}
