"""Group 66.10 review (2026-12-05, workflow wf_c3b51542-bcd): the server half's fixes.

Derek's rule (c) for a Prusament total correction (2026-12-05: "We should make sure we
don't overwrite the existing used filament if for some reason it was assumed to just be a
base 1kg") keeps the spool's grams left only when they came from a scale. The review found
that "a weighing on record" said more than that:

  - A1: a used weight typed in Set Used (the Quick-Weigh's, the weigh-out list's, Edit
    Spool's Weigh from Scale) and a reading saved with its empty weight skipped were
    stamped like a scale reading, so the keep started on the grams left and said they came
    from the scale. And a scale reading stayed "the scale's" after the spool's weights were
    changed by hand (Spoolman's own page, Edit Spool's boxes). Now each stamp says whether
    it was a scale reading (`scale`) and the grams left it left (`left`), and the keep
    starts on the grams left only while the record's grams left are that reading less what
    FCC charged since (`basis`: scale / typed / moved / none).
  - A2: a weighing older than the spool itself (a deleted spool's, its id given to the next
    one by Spoolman on SQLite) counts for nothing.
  - A3: a lost answer to an empty-weight correction is read back like a total.
  - A4: a stamp store FCC can't read is never written over: set aside, said once.
  - A5: keeping the grams left under a gram above the new total says what it leaves.
  - A6: a Prusament keep-left move is said as FCC's move of the used weight, never as a
    charge, either way.
  - A8: the "changed since" line names the spool once.
  - B2: the apply route refuses a total whose spool's used grams moved since the screen
    showed them (`expected.used_weight`): the keep was chosen against them.
  - B4: the preview says why it offers nothing (archived, no figures, the same); the
    archived refusal names the spool once.
  - C3: a hidden tag added back through the wizard's door is shown again.
  - E7 / F4: no negative grams in a keep's words.
  - E10: a weigh-out list save with no details names the weigh-out list.

Offline: the real routes and update_spool over tests/spoolman_extra_fake.SpoolmanHTTPFake
(Spoolman 0.27.0), whose PATCH works out the used weight from a weight left as Spoolman
does. Base proof: on 923015db 28 of the 30 cases fail; the 2 that pass are guards of what
stays (used grams within a gram of what the screen showed still write, and an empty weight
corrected alone never looks at the used grams).
"""
from __future__ import annotations

import copy
import datetime
import glob
import json
import os
import sys
import time

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from unittest.mock import patch  # noqa: E402

import attr_migration  # noqa: E402
import print_deduct  # noqa: E402
import routes_scan  # noqa: E402
import spoolman_api as sm_api  # noqa: E402
import state  # noqa: E402
import weigh_stamps  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake  # noqa: E402

APPLY = "/api/spool/prusament_apply_weights"
PREVIEW = "/api/spool/prusament_weights"
UPDATE = "/api/spool/update"
EDIT = "/api/edit_spool_wizard"
HOST = "HTTPConnectionPool(host='spoolman.test', port=7913)"
TIMEOUT = f"{HOST}: Read timed out. (read timeout=15)"
REGISTERED = "2026-01-10T08:00:00Z"
FIL = {"id": 7, "name": "PLA Galaxy Black", "material": "PLA", "weight": 1000.0, "spool_weight": None,
       "vendor": {"id": 3, "name": "Prusament", "empty_spool_weight": 201.0}}


@pytest.fixture(autouse=True)
def _isolate_state():
    prior = (state.RECENT_LOGS, state.UNDO_STACK, state.GLOBAL_BUFFER)
    state.RECENT_LOGS, state.UNDO_STACK, state.GLOBAL_BUFFER = [], [], []
    try:
        yield
    finally:
        state.RECENT_LOGS, state.UNDO_STACK, state.GLOBAL_BUFFER = prior


@pytest.fixture
def client():
    import app as app_module
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


@pytest.fixture
def lines():
    """Every Activity Log line as (message, category)."""
    got = []
    with patch("state.add_log_entry", side_effect=lambda m, c="INFO", *a, **k: got.append((m, c))):
        yield got


@pytest.fixture
def spoolman(monkeypatch):
    """Spool #42: no total of its own (its filament's 1000 g), 300 g used, no empty weight
    of its own (its brand's 201 g). `lost` set to "landed" or "lost" makes the next PATCH's
    answer go missing, after or before it lands; `down_after_lost` then fails every read."""
    fake = SpoolmanHTTPFake(version="0.27.0")
    fake.add("spool", 42, {}, location="SHELF-1", initial_weight=None, used_weight=300.0,
             spool_weight=None, archived=False, registered=REGISTERED, filament=copy.deepcopy(FIL))
    fake.lost = None
    fake.down_after_lost = False

    def patch_(url, json=None, timeout=None, **kw):  # noqa: A002 — requests' kwarg
        body = dict(json or {})
        lost = fake.lost
        fake.lost = None
        if lost == "lost":
            fake.down = fake.down_after_lost
            raise requests.exceptions.ReadTimeout(TIMEOUT)
        if "remaining_weight" in body and "used_weight" not in body:
            # Spoolman stores a weight left as the used weight.
            rec = fake.records["spool"].get(42) or {}
            total = rec.get("initial_weight") or (rec.get("filament") or {}).get("weight") or 0
            body["used_weight"] = max(float(total) - float(body.pop("remaining_weight")), 0.0)
        out = fake.patch(url, json=body, timeout=timeout, **kw)
        if lost == "landed":
            fake.down = fake.down_after_lost
            raise requests.exceptions.ReadTimeout(TIMEOUT)
        return out

    monkeypatch.setattr(sm_api.config_loader, "get_api_urls", lambda: ("http://spoolman.test", "http://fb"))
    monkeypatch.setattr(sm_api.requests, "get", fake.get)
    monkeypatch.setattr(sm_api.requests, "patch", patch_)
    for name in ("_FIELD_SCHEMA_CACHE", "_SPOOLMAN_VERSION_CACHE"):
        getattr(sm_api, name, {}).clear()
    yield fake
    for name in ("_FIELD_SCHEMA_CACHE", "_SPOOLMAN_VERSION_CACHE"):
        getattr(sm_api, name, {}).clear()


def _rec(fake):
    return fake.records["spool"][42]


def _preview(client, net=1012, tare=201, **extra):
    q = {"id": 42, "net": net, "tare": tare, **extra}
    return client.get(PREVIEW, query_string=q).get_json()


def _keep(client, net=1012):
    body = _preview(client, net=net)
    assert body["success"] and body["offer"], body
    return body["offer"]["keep"]


def _weigh(client, mode, used, reading, tare=None, skipped=False, screen="quick"):
    """A weigh screen's save of spool #42's used weight, as the Quick-Weigh sends it."""
    body = {"id": 42, "updates": {"used_weight": used},
            "based_on": {"mode": "net" if skipped else mode, "capacity": 1000.0, "used": 300.0,
                         "screen": screen},
            "weigh": {"source": "quick_weigh" if screen == "quick" else "weigh_out",
                      "mode": "net" if skipped else mode, "reading": reading, "tare": tare,
                      "tare_skipped": skipped}}
    res = client.post(UPDATE, json=body).get_json()
    assert res.get("success") is not False, res
    return res


# --------------------------------------------------------------------------- #
# A1: only a scale reading whose grams left still stand starts on keeping them  #
# --------------------------------------------------------------------------- #

def test_a_used_weight_typed_in_set_used_is_no_scale_reading(client, spoolman):
    _weigh(client, "set_used", 320.0, 320.0)
    assert _rec(spoolman)["used_weight"] == 320.0
    keep = _keep(client)
    assert keep["default"] == "used", keep
    assert keep["basis"] == "typed", keep
    assert keep["weighed"]["how"] == "the Quick-Weigh", keep


def test_a_gross_reading_starts_on_keeping_its_grams_left(client, spoolman):
    _weigh(client, "gross", 320.0, 881.0, tare=201.0)         # 680 g left, by the scale
    keep = _keep(client)
    assert keep["default"] == "left" and keep["basis"] == "scale", keep
    assert keep["left"] == {"used": 332.0, "left": 680.0, "blocked": None}, keep


def test_a_reading_saved_with_its_empty_weight_skipped_is_no_scale_reading(client, spoolman):
    _weigh(client, "gross", 119.0, 881.0, skipped=True)       # the gross reading saved as left
    keep = _keep(client)
    assert keep["default"] == "used" and keep["basis"] == "typed", keep


def test_a_scale_reading_changed_by_hand_since_no_longer_counts(client, spoolman):
    _weigh(client, "gross", 320.0, 881.0, tare=201.0)
    _rec(spoolman)["used_weight"] = 350.0                       # Spoolman's own page
    keep = _keep(client)
    assert keep["default"] == "used" and keep["basis"] == "moved", keep
    assert keep["weighed"]["how"] == "the Quick-Weigh", keep


def test_a_print_fcc_charged_since_the_reading_keeps_it_the_scales(client, spoolman):
    _weigh(client, "gross", 320.0, 881.0, tare=201.0)
    weigh_stamps.note_charge(42, 20.0)
    _rec(spoolman)["used_weight"] = 340.0                       # the charge, as Spoolman holds it
    keep = _keep(client)
    assert keep["default"] == "left" and keep["basis"] == "scale", keep
    assert keep["left"]["left"] == 660.0, keep


def test_a_keep_left_correction_since_the_reading_keeps_it_the_scales(client, spoolman):
    _weigh(client, "gross", 320.0, 881.0, tare=201.0)
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"initial_weight": 1012.0}, "keep": "left",
                                   "expected": {"initial_weight": 1000.0, "used_weight": 320.0}}).get_json()
    assert res["status"] == "success", res
    keep = _keep(client, net=1020)
    assert keep["default"] == "left" and keep["basis"] == "scale", keep


def test_a_stamp_from_before_this_fix_counts_for_nothing(client, spoolman):
    """A stamp written before stamps said what they were (prod's since Group 64) can't
    say whether a scale gave the grams left: the keep starts on the used grams."""
    weigh_stamps.note(42, "the Quick-Weigh", at=time.time() - 3600)
    keep = _keep(client)
    assert keep["default"] == "used" and keep["basis"] == "none" and keep["weighed"] is None, keep


def test_edit_spools_weigh_from_scale_says_whether_it_was_a_scale_reading(client, spoolman):
    base = {"spool_id": 42, "filament_id": 7, "spool_data": {"used_weight": 320.0}}
    res = client.post(EDIT, json={**base, "used_based_on": {"mode": "reading", "scale": True}}).get_json()
    assert res.get("success"), res
    stamp = weigh_stamps.last(42)
    assert stamp["how"] == "Edit Spool" and stamp["scale"] is True and stamp["left"] == 680.0, stamp
    assert _keep(client)["basis"] == "scale"
    res = client.post(EDIT, json={"spool_id": 42, "filament_id": 7, "spool_data": {"used_weight": 330.0},
                                  "used_based_on": {"mode": "reading", "scale": False}}).get_json()
    assert res.get("success"), res
    assert weigh_stamps.last(42)["scale"] is False
    assert _keep(client)["basis"] == "typed"


# --------------------------------------------------------------------------- #
# A2: a weighing older than the spool                                          #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("registered", [REGISTERED, "2026-01-10T08:00:00", "2026-01-10T08:00:00.123456Z",
                                        "2026-01-10T08:00:00.1234Z"])
def test_a_weighing_older_than_the_spool_counts_for_nothing(client, spoolman, registered):
    _rec(spoolman)["registered"] = registered
    born = datetime.datetime(2026, 1, 10, 8, 0, tzinfo=datetime.timezone.utc).timestamp()
    weigh_stamps.note(42, "the Quick-Weigh", at=born - 90 * 24 * 3600, scale=True, left=700.0)
    keep = _keep(client)
    assert keep["default"] == "used" and keep["basis"] == "none" and keep["weighed"] is None, keep
    weigh_stamps.note(42, "the Quick-Weigh", at=born + 3600, scale=True, left=700.0)
    assert _keep(client)["basis"] == "scale"


# --------------------------------------------------------------------------- #
# A3: a lost answer to an empty-weight correction is read back                  #
# --------------------------------------------------------------------------- #

def test_a_lost_answer_to_an_empty_weight_that_landed_is_a_success(client, spoolman, lines):
    spoolman.lost = "landed"
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"spool_weight": 193.0},
                                   "expected": {"spool_weight": 201.0}}).get_json()
    assert _rec(spoolman)["spool_weight"] == 193.0
    assert res["status"] == "success", res
    assert not [m for m, c in lines if c == "ERROR"], lines


def test_a_lost_answer_to_an_empty_weight_that_didnt_land_says_so(client, spoolman, lines):
    spoolman.lost = "lost"
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"spool_weight": 193.0},
                                   "expected": {"spool_weight": 201.0}}).get_json()
    assert _rec(spoolman)["spool_weight"] is None
    assert res["status"] == "error" and not res.get("may_have_saved"), res
    assert res["msg"].startswith("Spool #42's weights weren't changed"), res


def test_a_lost_answer_to_a_total_that_didnt_land_says_so(client, spoolman, lines):
    spoolman.lost = "lost"
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"initial_weight": 1012.0}, "keep": "used",
                                   "expected": {"initial_weight": 1000.0}}).get_json()
    assert res["status"] == "error" and not res.get("may_have_saved"), res
    assert res["msg"].startswith("Spool #42's weights weren't changed"), res
    assert [m for m, c in lines if c == "ERROR" and "Prusament weight apply failed" in m], lines


def test_a_lost_answer_fcc_cant_check_is_no_failure_line(client, spoolman, lines):
    spoolman.lost = "landed"
    spoolman.down_after_lost = True
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"spool_weight": 193.0},
                                   "expected": {"spool_weight": 201.0}}).get_json()
    assert res["status"] == "error" and res.get("may_have_saved") is True, res
    assert not [m for m, c in lines if c == "ERROR"], lines
    assert [m for m, c in lines if c == "WARNING" and "couldn't tell" in m], lines


# --------------------------------------------------------------------------- #
# A4: a store FCC can't read                                                   #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("bad", ["{not json", "[1, 2]"])
def test_a_store_fcc_cant_read_is_set_aside_never_written_over(lines, bad):
    path = weigh_stamps._STORE_PATH
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(bad)
    assert weigh_stamps.last(42) is None
    assert weigh_stamps.charged_after(42, 0) == 0.0
    assert open(path, encoding="utf-8").read() == bad            # a read writes nothing
    said = [m for m, c in lines if "weigh_stamps.json" in m]
    assert len(said) == 1, lines                                   # said once, not per read
    weigh_stamps.note(42, "the Quick-Weigh", scale=True, left=700.0)
    aside = glob.glob(path + ".unreadable-*")
    assert len(aside) == 1 and open(aside[0], encoding="utf-8").read() == bad, aside
    assert weigh_stamps.last(42)["left"] == 700.0
    assert [m for m, c in lines if c == "ERROR" and os.path.basename(aside[0]) in m], lines


# --------------------------------------------------------------------------- #
# A5, E7 / F4: what a keep says                                                #
# --------------------------------------------------------------------------- #

def test_keeping_the_grams_left_just_over_the_new_total_says_what_it_leaves(client, spoolman):
    _rec(spoolman).update(initial_weight=1000.0, used_weight=300.0)
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"initial_weight": 699.5},
                                   "keep": "left"}).get_json()
    rec = _rec(spoolman)
    assert res["status"] == "success", res
    assert res["left"] == pytest.approx(rec["initial_weight"] - rec["used_weight"]) == pytest.approx(699.5), res
    assert res["used"] == 0.0, res


def test_a_spool_used_past_its_total_has_no_negative_grams_to_keep():
    math = routes_scan._pm_keep_math(1100.0, 1000.0, 1200.0)
    assert math["left"] == {"used": None, "left": None,
                            "blocked": "Its record shows 1100 g used against a 1000 g total, "
                                       "so nothing is left to keep."}, math
    small = routes_scan._pm_keep_math(999.5, 1000.0, 1200.0)["left"]
    assert small["blocked"] == "Its record has only 0.5 g left on it, too little to keep.", small
    assert small["left"] == 0.5, small


# --------------------------------------------------------------------------- #
# A6: a Prusament move of the used weight is no charge                         #
# --------------------------------------------------------------------------- #

def test_a_held_prints_words_call_a_keep_left_move_fccs_own_move():
    end_at = time.time() - 600
    weigh_stamps.note_own_change(42, 65.0, at=end_at + 60)
    info = print_deduct._weighed_info(42, 300.0, 400.0, end_at)
    words = print_deduct._weighed_words(dict(info, toolhead="HEAD-1"), 12.4)
    assert "charged by FCC" not in words, words
    assert "FCC itself moved its used weight 65.00 g up since" in words, words
    weigh_stamps.note_own_change(43, -35.0, at=end_at + 60)
    info = print_deduct._weighed_info(43, 300.0, 250.0, end_at)
    words = print_deduct._weighed_words(dict(info, toolhead="HEAD-1"), 12.4)
    assert "FCC itself moved its used weight 35.00 g down since" in words, words


def test_a_charge_and_a_move_are_each_said():
    end_at = time.time() - 600
    weigh_stamps.note_charge(42, 12.4, at=end_at + 30)
    weigh_stamps.note_own_change(42, 65.0, at=end_at + 60)
    info = print_deduct._weighed_info(42, 300.0, 400.0, end_at)
    assert info["ours"] == pytest.approx(77.4), info
    words = print_deduct._weighed_words(dict(info, toolhead="HEAD-1"), 5.0)
    assert "12.40 g of it charged by FCC since, and FCC itself moved its used weight 65.00 g up since" in words, words


# --------------------------------------------------------------------------- #
# A8 + B2: the apply route's "changed since" refusals                          #
# --------------------------------------------------------------------------- #

def test_a_total_whose_used_grams_moved_since_the_screen_showed_them_writes_nothing(client, spoolman, lines):
    """The keep was chosen against the used grams the screen showed: a reading saved in
    the same Edit Spool Save (or a weighing since) moved them, and keeping the used grams
    would then shift that reading by the whole correction."""
    before = len(spoolman.patches)
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"initial_weight": 1012.0}, "keep": "used",
                                   "expected": {"initial_weight": 1000.0, "used_weight": 280.0}}).get_json()
    assert res["status"] == "changed", res
    assert res["msg"] == ("Spool #42's used weight is 300 g now, not the 280 g shown when you chose, "
                          "so nothing was changed. Look at it again and choose."), res
    assert len(spoolman.patches) == before
    warned = [m for m, c in lines if c == "WARNING"]
    assert warned and warned[-1].startswith("⚠️ Spool #42's used weight") and "Spool #42: Spool #42" not in warned[-1], lines


def test_used_grams_within_a_gram_of_what_the_screen_showed_still_write(client, spoolman):
    """Guard (B2): the check allows the gram a screen rounds to."""
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"initial_weight": 1012.0}, "keep": "used",
                                   "expected": {"initial_weight": 1000.0, "used_weight": 300.6}}).get_json()
    assert res["status"] == "success", res


def test_an_empty_weight_alone_doesnt_care_about_the_used_grams(client, spoolman):
    """Guard (B2): only a total's keep was chosen against the used grams."""
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"spool_weight": 193.0},
                                   "expected": {"spool_weight": 201.0, "used_weight": 280.0}}).get_json()
    assert res["status"] == "success", res


def test_the_total_changed_line_names_the_spool_once(client, spoolman, lines):
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"initial_weight": 1012.0}, "keep": "used",
                                   "expected": {"initial_weight": 990.0}}).get_json()
    assert res["status"] == "changed", res
    warned = [m for m, c in lines if c == "WARNING"]
    assert warned and warned[-1].startswith("⚠️ Spool #42's total is 1000 g now"), lines


# --------------------------------------------------------------------------- #
# B4: why there's nothing to offer                                             #
# --------------------------------------------------------------------------- #

def test_the_preview_says_why_it_offers_nothing(client, spoolman):
    same = _preview(client, net=1000, tare=201)
    assert same["offer"] is None and same["why"] == "same", same
    nothing = _preview(client, net=1000, tare="", net_default=1)
    assert nothing["offer"] is None and nothing["why"] == "no_figures", nothing
    _rec(spoolman)["archived"] = True
    archived = _preview(client, net=1012, tare=193)
    assert archived["offer"] is None and archived["why"] == "archived", archived


def test_the_archived_refusal_names_the_spool_once(client, spoolman):
    _rec(spoolman)["archived"] = True
    res = client.post(APPLY, json={"spool_id": 42, "updates": {"initial_weight": 1012.0}}).get_json()
    assert res["status"] == "blocked", res
    assert res["msg"] == ("Spool #42 is archived, so its weights weren't changed "
                          "(that would bring it back into stock)."), res


# --------------------------------------------------------------------------- #
# C3: a hidden tag added back through the wizard's door                        #
# --------------------------------------------------------------------------- #

def test_a_hidden_tag_added_back_from_the_wizard_is_shown_again(client, tmp_path, monkeypatch, lines):
    monkeypatch.setattr(attr_migration, "_HIDDEN_PATH", str(tmp_path / "attr_hidden_choices.json"))
    attr_migration.hide_choice("Silk")
    attr_migration.hide_choice("Matte")
    with patch.object(sm_api, "update_extra_field_choices", return_value={"success": True}):
        res = client.post("/api/external/fields/add_choice",
                          json={"entity_type": "filament", "key": "filament_attributes",
                                "new_choice": "Silk"}).get_json()
        assert res["success"] is True, res
        assert attr_migration.load_hidden_choices() == ["Matte"]
        assert [m for m, c in lines if "Silk" in m], lines
        other = client.post("/api/external/fields/add_choice",
                            json={"entity_type": "filament", "key": "slicer_profile",
                                  "new_choice": "Matte"}).get_json()
        assert other["success"] is True, other
        assert attr_migration.load_hidden_choices() == ["Matte"]   # another field's choice: no change


# --------------------------------------------------------------------------- #
# E10: the weigh-out list's save with no details                               #
# --------------------------------------------------------------------------- #

def test_a_weigh_out_save_with_no_details_names_the_weigh_out_list(client, spoolman):
    body = {"id": 42, "updates": {"remaining_weight": 680.0},
            "weigh": {"source": "weigh_out", "mode": "net", "reading": 680.0, "tare": None,
                      "tare_skipped": False}}
    res = client.post(UPDATE, json=body).get_json()
    assert res.get("success") is not False, res
    stamp = weigh_stamps.last(42)
    assert stamp["how"] == "the weigh-out list" and stamp["scale"] is True and stamp["left"] == 680.0, stamp
