"""An Edit Spool Save leaves an Activity Log line naming the spool and what changed.

A Save of the empty spool weight left only "DIRTY SPOOL DATA: {...}" in hub.log, with no
spool number. The real route and the real update_spool run over
tests/spoolman_extra_fake.py. Made-up names only.
"""
from __future__ import annotations

import copy
import os
import sys
from unittest.mock import patch

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import spoolman_api  # noqa: E402
import state  # noqa: E402
import stock_report  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake  # noqa: E402

SENTINEL = "__FCC_DELETE_EXTRA__"
FILAMENT = {"id": 7, "name": "White", "material": "PLA", "color_hex": "ffffff", "weight": 1000.0,
            "vendor": {"id": 3, "name": "Acme"}, "extra": {}}
SPOOL_FIELDS = [{"key": k, "field_type": t, "name": k} for k, t in (
    ("needs_label_print", "boolean"), ("is_refill", "boolean"), ("purchase_url", "text"),
    ("product_url", "text"), ("spool_temp", "text"))]


@pytest.fixture
def logs(monkeypatch):
    calls = []
    monkeypatch.setattr(state, "add_log_entry",
                        lambda msg, *a, **k: calls.append((msg, a[1] if len(a) > 1 else None)))
    monkeypatch.setattr(stock_report, "check_after_weight_change", lambda *a, **k: None)
    return calls


def _fake(extra=None, **fields):
    fake = SpoolmanHTTPFake(fields={"spool": copy.deepcopy(SPOOL_FIELDS)})
    rec = {"location": "SHELF-1", "used_weight": 100.0, "initial_weight": 1000.0, "spool_weight": 120.0,
           "archived": False, "filament": copy.deepcopy(FILAMENT)}
    rec.update(fields)
    fake.add("spool", 42, extra or {}, **rec)
    return fake


def _save(fake, spool_data, **body):
    """The test client sends the keys sorted; the line names fields in the order sent."""
    import app as app_module
    with patch.object(spoolman_api.config_loader, "get_api_urls", return_value=("http://sm.test", "http://fb")), \
            patch.object(spoolman_api.requests, "get", side_effect=fake.get), \
            patch.object(spoolman_api.requests, "patch", side_effect=fake.patch):
        return app_module.app.test_client().post("/api/edit_spool_wizard", json=dict(
            {"spool_id": 42, "spool_data": spool_data}, **body)).get_json()


def _edited(logs):
    return [m for m, _c in logs if m.startswith("✏️ #42") and " edited — " in m]


def test_the_line_names_the_spool_and_each_change(logs):
    res = _save(_fake(), {"spool_weight": 170.8, "price": 25.0, "location": "SHELF-1", "archived": False})
    assert res["success"] is True, res
    assert _edited(logs) == ["✏️ #42 Acme PLA (White) edited — Price: (empty) → 25 · "
                             "Empty spool weight: 120 g → 170.8 g"]
    assert [c for m, c in logs if " edited — " in m] == ["ffffff"]


def test_an_untouched_save_writes_no_line(logs):
    """What the page sends with nothing changed: blank comment, unticked boxes, text wrapped."""
    fake = _fake({"purchase_url": '"https://shop.example/a"'})
    res = _save(fake, {"spool_weight": 120.0, "comment": "", "archived": False, "location": "SHELF-1",
                       "extra": {"needs_label_print": False, "is_refill": False,
                                 "purchase_url": '"https://shop.example/a"'}})
    assert res["success"] is True, res
    assert _edited(logs) == []


def test_extras_use_fccs_labels_and_yes_or_no(logs):
    fake = _fake({"is_refill": "true", "purchase_url": '"https://shop.example/a"'})
    res = _save(fake, {"extra": {"needs_label_print": True, "is_refill": False, "purchase_url": SENTINEL,
                                 "container_slot": "3"}})
    assert res["success"] is True, res
    [line] = _edited(logs)
    assert line.split(" edited — ")[1].split(" · ") == [
        "Is Refill: Yes → No", "Needs Label Print: (empty) → Yes",
        "Purchase Link: https://shop.example/a → (cleared)"]
    assert SENTINEL not in line


def test_a_clear_spoolman_kept_says_not_cleared(logs, monkeypatch):
    real = spoolman_api.update_spool

    def keeps(sid, data):
        out = real(sid, data)
        out["fcc_uncleared_extras"] = ["purchase_url"]
        return out

    monkeypatch.setattr(spoolman_api, "update_spool", keeps)
    _save(_fake({"purchase_url": '"https://shop.example/a"'}), {"extra": {"purchase_url": SENTINEL}})
    assert _edited(logs)[0].endswith("Purchase Link: https://shop.example/a → (not cleared)")


def test_a_cleared_number_reads_cleared(logs):
    _save(_fake(price=25.0), {"price": None, "spool_weight": None})
    assert _edited(logs)[0].endswith("Price: 25 → (cleared) · Empty spool weight: 120 g → (cleared)")


def test_outside_text_is_cut_then_escaped(logs):
    _save(_fake(comment="old"), {"comment": "<b>" + "x" * 80})
    assert _edited(logs)[0].endswith("Comment: old → &lt;b&gt;" + "x" * 54 + "…")


def test_weights_and_archived_and_location_keep_to_their_own_lines(logs):
    res = _save(_fake(), {"used_weight": 200.0, "initial_weight": 1000.0, "archived": False,
                          "location": "SHELF-1"})
    assert res["success"] is True, res
    assert _edited(logs) == []
    assert any("Weight updated" in m for m, _c in logs), logs


def test_a_lost_answer_read_back_as_landed_is_logged(logs):
    fake = _fake()
    fake.lose_answer[("PATCH", "/api/v1/spool/42")] = requests.exceptions.ReadTimeout("slow")
    res = _save(fake, {"archived": True, "comment": "used up"})
    assert res["success"] is True, res
    assert _edited(logs) == ["✏️ #42 Acme PLA (White) edited — Comment: (empty) → used up"]


def test_a_refused_write_logs_no_edit_line(logs):
    """A guard."""
    fake = _fake()
    fake.script("PATCH", "/api/v1/spool/42", (400, {"message": "no"}))
    assert _save(fake, {"comment": "x"})["success"] is False
    assert _edited(logs) == []


def test_it_is_written_when_the_filament_half_is_refused(logs, monkeypatch):
    monkeypatch.setattr(spoolman_api, "update_filament", lambda *a, **k: None)
    res = _save(_fake(), {"comment": "x"}, filament_id=7, filament_data={"name": "Gold"})
    assert res["success"] is False and res["spool_saved"] is True, res
    assert len(_edited(logs)) == 1


def test_a_line_that_cant_be_built_never_fails_the_save(logs, monkeypatch):
    """A guard."""
    monkeypatch.setattr(spoolman_api, "spool_ref", lambda *a: 1 / 0)
    assert _save(_fake(), {"comment": "x"})["success"] is True


def test_hub_log_says_which_spool(logs, monkeypatch):
    said = []
    monkeypatch.setattr(state.logger, "info", lambda msg, *a, **k: said.append(msg))
    _save(_fake(), {"comment": "x"})
    assert any(str(m).startswith("DIRTY SPOOL DATA (Spool #42): ") for m in said), said
