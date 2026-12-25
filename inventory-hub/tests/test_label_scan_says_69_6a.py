"""Group 69.6a: a label read that clears a "needs a new label" flag says so.

Derek's call 1 (2026-12-09), answer (a) with a way back: "Keep todays rule, say so,
and give a way to undue, and re flag the need for a label. (Possibly even list what
the new label should say. so user can confirm if a new label is present.)"

Outside an audit a scanner's read of a spool's ID: label (or a filament's FIL: label)
still confirms it, as the Label Backlog's own workflow needs: a new label reads ID:57,
as the old one did. When the record was flagged for a new label, the read now says so,
in a toast (the answer's `label_cleared`) and one WARNING Activity Log line, which names
what a new label reads (labels_csv.label_words: the label CSV's Brand, Color and Type)
and carries 🏷️ Flag it again, a button that posts /api/print_queue/set_flag with
`say` (its words and its own INFO line).

And Derek's veto note: an old label is a link to his spreadsheet, and a link "should
never count as a printed label". It never did (routes_scan._is_label_read wants an ID:
label, the filament branch a FIL: label, each from a scanner); the link tests below
hold it, on a spool and on a filament, each flagged.

On the real routes over tests/spoolman_extra_fake.SpoolmanHTTPFake. RED on e3b293a7
unless a test says it pins what was already right. The page half is
test_label_scan_says_69_6a_js.py.
"""
from __future__ import annotations

import copy
from urllib.parse import urlsplit

import requests

import app as app_module
import spoolman_api
from test_audit_no_label_58 import refuse_writes
from test_audit_session_58 import add_spool, env, scan_answer  # noqa: F401  (env: the fixture)

LABEL = "needs_label_print"
SHEET = "https://docs.google.com/spreadsheets/d/1AbCdEf/edit#gid=0&range={row}:{row}"
SPOOL_SAID = ("Confirmed Spool #57's label, so its “needs a new label” flag is cleared. "
              "A new label reads “Some Brand · Red · PLA”.")
# PIN UPDATED DELIBERATELY (Group 69's review, C4): the button names what it flags, so a
# line that slid under the pointer can't flag another spool unseen.
BUTTON = ('<button type="button" class="btn btn-sm btn-outline-warning ms-2 py-0 px-1 fcc-reflag-btn" '
          'data-reflag-type="{kind}" data-reflag-id="{iid}">🏷️ {words}</button>')
SPOOL_BUTTON = BUTTON.format(kind="spool", iid=57, words="Flag #57 again")


def read(text):
    """A scanner's read, outside an audit."""
    return scan_answer(text, source="barcode", ask=False)


def wire(env, entity, iid, key=LABEL):
    return env["fake"].extra(entity, iid).get(key)


FILAMENT_FIELDS = [{"key": "needs_label_print", "field_type": "boolean", "name": "Needs Label Print"},
                   {"key": "sample_printed", "field_type": "boolean", "name": "Sample Printed"}]


def add_filament(env, fid, name="Red", legacy=None, **extra):
    """A filament on the fake, whose field list then has the label fields (Spoolman
    refuses a save carrying an extra field it doesn't know)."""
    known = env["fake"].fields.setdefault("filament", [])
    for field in FILAMENT_FIELDS:
        if field["key"] not in {f["key"] for f in known}:
            known.append(dict(field))
    fields = dict(name=name, material="PLA", color_hex="72071C", vendor={"id": 1, "name": "Some Brand"})
    if legacy is not None:
        fields["external_id"] = legacy
    return env["fake"].add("filament", fid, {k: ("true" if v is True else "false" if v is False else v)
                                             for k, v in extra.items()}, **fields)


def post(path, body):
    res = app_module.app.test_client().post(path, json=body)
    assert res.status_code == 200, res.get_data(as_text=True)
    return res.get_json()


def lines(env, words):
    return [(msg, cat) for msg, cat, _color in env["logs"] if words in msg]


# --- a spool's label read --------------------------------------------------------------------

def test_a_read_that_clears_a_flag_says_so_and_names_the_new_label(env):
    """Before, "✔️ Spool #57 Label Verified", the same line as for a label never flagged,
    and no toast: #57 left the Backlog, and its reprint was forgotten unseen."""
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    answer = read("ID:57")
    assert answer["type"] == "spool" and answer["id"] == 57
    assert answer["label_cleared"] == (SPOOL_SAID + " If the one you scanned doesn't, press 🏷️ Flag #57 again "
                                       "on its Activity Log line.")
    assert wire(env, "spool", 57) == "false"
    said = lines(env, "Flag #57 again")
    assert said == [("🏷️ " + SPOOL_SAID + " If the one you scanned doesn't, press Flag #57 again. "
                     + SPOOL_BUTTON, "WARNING")]
    assert not lines(env, "Label Verified")


def test_its_words_are_escaped_in_the_log_and_raw_in_the_toast(env):
    """The label's words are Spoolman's own fields: outside text, in a line the Activity
    Log draws as HTML."""
    add_spool(env, 57, "LR-MDB-1", name="Robin's <Egg> & Blue", needs_label_print=True)
    answer = read("ID:57")
    assert "“Some Brand · Robin's <Egg> & Blue · PLA”" in answer["label_cleared"]
    (msg, _cat), = lines(env, "Flag #57 again")
    assert "Robin's &lt;Egg&gt; &amp; Blue" in msg and "<Egg>" not in msg


def test_the_label_words_are_the_label_csvs(env):
    """The words name what the label prints: its original colour over the name, its tags
    before the material, an emoji as the label spells it."""
    env["fake"].add("spool", 58, {LABEL: "true"}, location="LR-MDB-1", remaining_weight=500.0,
                    used_weight=100.0, initial_weight=1000.0, archived=False,
                    filament={"id": 9, "name": "Black (Galaxy Black)", "material": "PLA", "color_hex": "111111",
                              "vendor": {"id": 2, "name": "Prusament"},
                              "extra": {"original_color": '"Galaxy Black"', "filament_attributes": '["Silk"]'}})
    answer = read("ID:58")
    assert "A new label reads “Prusament · Galaxy Black · Silk PLA”." in answer["label_cleared"]


def test_a_read_with_no_status_is_verified_as_before(env):
    """A pin: a spool with no label status is confirmed, with the old line and no toast."""
    add_spool(env, 57, "LR-MDB-1")
    answer = read("ID:57")
    assert "label_cleared" not in answer
    assert wire(env, "spool", 57) == "false"
    assert lines(env, "Label Verified") and not lines(env, "fcc-reflag-btn")


def test_a_typed_id_clears_nothing(env):
    """A pin: a typed id reads no label."""
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    answer = scan_answer("ID:57", source="keyboard", ask=False)
    assert "label_cleared" not in answer
    assert wire(env, "spool", 57) == "true"


def test_a_refused_write_clears_nothing_and_says_nothing_cleared(env, monkeypatch):
    """A pin: a write Spoolman refused clears nothing, and says why, as before."""
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    refuse_writes(env, monkeypatch)
    answer = read("ID:57")
    assert "label_cleared" not in answer
    assert wire(env, "spool", 57) == "true"
    assert lines(env, "Failed to verify Spool #57 label") and not lines(env, "fcc-reflag-btn")


# --- a filament's label read: FIL: follows ID: (Derek, 2026-12-09) ----------------------------

def test_a_fil_read_that_clears_a_flag_says_so_too(env):
    """PIN UPDATED DELIBERATELY (Group 69's review, C1): a swatch prints its Hex and
    R/G/B too, and the words name them; the button names the filament (C4)."""
    add_filament(env, 12, needs_label_print=True)
    answer = read("FIL:12")
    assert answer["type"] == "filament" and answer["id"] == 12
    said = ("Confirmed Filament #12's label and sample, so its “needs a new label” flag is cleared. "
            "A new label reads “Some Brand · Red · PLA, Hex 72071C (R114 G7 B28)”.")
    assert answer["label_cleared"] == (said + " If the one you scanned doesn't, press 🏷️ Flag filament #12 again "
                                       "on its Activity Log line.")
    assert wire(env, "filament", 12) == "false" and wire(env, "filament", 12, "sample_printed") == "true"
    assert lines(env, "Flag filament #12 again") == [
        ("🏷️ " + said + " If the one you scanned doesn't, press Flag filament #12 again. "
         + BUTTON.format(kind="filament", iid=12, words="Flag filament #12 again"), "WARNING")]


def test_a_swatchs_words_name_the_colour_a_hex_only_change_gave_it(env):
    """Group 69's review, C1: a colour corrected in Edit Filament changes only the swatch's
    Hex and R/G/B, and asks for a reprint. The old swatch's FIL: read matched words that
    named Brand · Color · Type alone, so nobody pressed Flag again and the reprint was lost."""
    add_filament(env, 12, needs_label_print=True)
    env["fake"].records["filament"][12]["color_hex"] = "B00020"
    answer = read("FIL:12")
    assert "A new label reads “Some Brand · Red · PLA, Hex B00020 (R176 G0 B32)”." in answer["label_cleared"]


def test_a_spools_words_name_no_hex(env):
    """A spool's label prints no Hex (23.3): its words stay Brand · Color · Type."""
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    assert "“Some Brand · Red · PLA”." in read("ID:57")["label_cleared"]
    assert not lines(env, "Label & Sample Verified")


def test_a_fil_read_with_no_status_is_verified_as_before(env):
    """A pin."""
    add_filament(env, 12)
    answer = read("FIL:12")
    assert "label_cleared" not in answer
    assert lines(env, "Label & Sample Verified") and not lines(env, "fcc-reflag-btn")


# --- an old label is a link to the sheet, and never a label read (Derek's veto note) ---------

def test_a_sheet_links_read_never_clears_a_spools_flag(env):
    """A pin (it was already so): the link finds the spool and confirms nothing."""
    add_filament(env, 7, legacy="120")
    filament = dict(env["fake"].records["filament"][7])
    env["fake"].add("spool", 57, {LABEL: "true"}, location="LR-MDB-1", remaining_weight=500.0, used_weight=100.0,
                    initial_weight=1000.0, archived=False, filament=filament)
    answer = read(SHEET.format(row=120))
    assert answer["type"] == "spool" and answer["id"] == 57
    assert "label_cleared" not in answer
    assert wire(env, "spool", 57) == "true"
    assert not env["fake"].patches


def test_a_sheet_links_read_never_clears_a_filaments_flag(env):
    """A pin (it was already so): a link to a filament with no spools opens it and confirms
    nothing."""
    add_filament(env, 8, legacy="121", needs_label_print=True)
    answer = read(SHEET.format(row=121))
    assert answer["type"] == "filament" and answer["id"] == 8
    assert "label_cleared" not in answer
    assert wire(env, "filament", 8) == "true"
    assert not env["fake"].patches


# --- 🏷️ Flag it again -------------------------------------------------------------------------

def test_flag_it_again_flags_the_spool_and_says_so(env):
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    read("ID:57")
    answer = post("/api/print_queue/set_flag", {"id": 57, "type": "spool", "say": True})
    said = "Spool #57 needs a new label again, so it is back in the 🏷️ Label Backlog."
    assert answer == {"success": True, "msg": said}
    assert wire(env, "spool", 57) == "true"
    assert lines(env, "needs a new label again") == [("🏷️ " + said, "INFO")]


def test_flag_it_again_on_a_filament(env):
    add_filament(env, 12)
    answer = post("/api/print_queue/set_flag", {"id": 12, "type": "filament", "say": True})
    assert answer == {"success": True,
                      "msg": "Filament #12 needs a new label again, so it is back in the 🏷️ Label Backlog."}
    assert wire(env, "filament", 12) == "true"


def test_a_queue_add_still_flags_without_a_word(env):
    """A pin: window.addToQueue's set_flag sends no `say`, and writes no line."""
    add_spool(env, 57, "LR-MDB-1")
    assert post("/api/print_queue/set_flag", {"id": 57, "type": "spool"}) == {"success": True}
    assert wire(env, "spool", 57) == "true"
    assert not lines(env, "needs a new label again")


def test_flag_it_again_refused_says_why_in_words(env, monkeypatch):
    """A pin of the refusal's words (refusal_words), which the button's toast shows."""
    add_spool(env, 57, "LR-MDB-1")
    refuse_writes(env, monkeypatch, body="database is locked")
    answer = post("/api/print_queue/set_flag", {"id": 57, "type": "spool", "say": True})
    assert answer["success"] is False
    assert "database is locked" in answer["msg"] and "http" not in answer["msg"].lower()
    assert not lines(env, "needs a new label again")
    assert spoolman_api.LAST_SPOOLMAN_ERROR



# --- a write whose answer was lost (Group 69's review, C2 and C6) ------------------------------

TIMED_OUT = "HTTPConnectionPool(host='spoolman.test', port=7000): Read timed out. (read timeout=15)"


def _lose(env, path):
    """The next PATCH of `path` lands and its answer is lost."""
    env["fake"].lose_answer[("PATCH", path)] = requests.exceptions.ReadTimeout(TIMED_OUT)


def _lose_and_go_quiet(env, monkeypatch, path):
    """The write lands, its answer is lost, and the read-back gets no answer either."""
    fake = env["fake"]
    _lose(env, path)
    real_patch = fake.patch

    def patch_then_down(url, json=None, timeout=None, **kw):  # noqa: A002 (requests' kwarg)
        try:
            return real_patch(url, json=json, timeout=timeout, **kw)
        except Exception:
            fake.down = True
            raise
    monkeypatch.setattr(spoolman_api.requests, "patch", patch_then_down)


UNSURE = "FCC couldn't tell whether Spool #57's label was confirmed (Spoolman didn't answer in time)."
UNSURE_TAIL = ("If it was, its “needs a new label” flag is cleared: press {press} to keep it in the Label Backlog "
               "if the label you scanned is the old one.")


def test_a_label_read_whose_answer_was_lost_but_landed_says_it_cleared(env):
    """C2: the confirm landed and its answer was lost: "❌ Failed to verify Spool #57
    label: HTTPConnectionPool(host=...)", no toast, no button, and the flag cleared unseen."""
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    _lose(env, "/api/v1/spool/57")
    answer = read("ID:57")
    assert answer["label_cleared"].startswith(SPOOL_SAID), answer
    assert wire(env, "spool", 57) == "false"
    assert lines(env, "Flag #57 again") and not lines(env, "Failed to verify")


def test_a_label_read_fcc_couldnt_read_back_says_it_cant_tell(env, monkeypatch):
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    _lose_and_go_quiet(env, monkeypatch, "/api/v1/spool/57")
    answer = read("ID:57")
    assert answer["label_cleared"] == (
        UNSURE + " " + UNSURE_TAIL.format(press="🏷️ Flag #57 again on its Activity Log line")), answer
    assert lines(env, "FCC couldn't tell") == [
        ("⚠️ " + UNSURE + " " + UNSURE_TAIL.format(press="Flag #57 again") + " " + SPOOL_BUTTON, "WARNING")]
    assert not lines(env, "Failed to verify")


def test_its_toast_names_the_error_its_own_write_saw(env, monkeypatch):
    """Spoolman's last error is read beside the write that failed, never later: another
    request's refusal landing between the write and the answer (here, during the read-back)
    put its words in the toast, "(Spoolman refused it: database is locked)"."""
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    _lose_and_go_quiet(env, monkeypatch, "/api/v1/spool/57")
    real = spoolman_api.get_spool_answer

    def read_back_meanwhile(sid):
        answer = real(sid)
        spoolman_api.LAST_SPOOLMAN_ERROR = 'HTTP 500: {"message": "database is locked"}'
        return answer
    monkeypatch.setattr(spoolman_api, "get_spool_answer", read_back_meanwhile)
    answer = read("ID:57")
    assert answer["label_cleared"] == (
        UNSURE + " " + UNSURE_TAIL.format(press="🏷️ Flag #57 again on its Activity Log line")), answer


def _write_says_nothing(monkeypatch, entity="spool"):
    """The next write reports failure with no error text at all (a stand-in's None), and
    the read-back after it gets no answer."""
    written = []

    def update(iid, data, *args, **kwargs):
        written.append(iid)
        spoolman_api.LAST_SPOOLMAN_ERROR = None
        return None
    real = getattr(spoolman_api, f"get_{entity}_answer")

    def read_back(iid):
        return (None, False) if written else real(iid)
    monkeypatch.setattr(spoolman_api, f"update_{entity}", update)
    monkeypatch.setattr(spoolman_api, f"get_{entity}_answer", read_back)


def test_a_label_read_with_no_error_text_makes_up_no_reason(env, monkeypatch):
    """With no error text, the words said "(unknown error)", FCC's own stand-in."""
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    _write_says_nothing(monkeypatch)
    answer = read("ID:57")
    said = "FCC couldn't tell whether Spool #57's label was confirmed."
    assert answer["label_cleared"] == (
        said + " " + UNSURE_TAIL.format(press="🏷️ Flag #57 again on its Activity Log line")), answer
    assert lines(env, "FCC couldn't tell") == [
        ("⚠️ " + said + " " + UNSURE_TAIL.format(press="Flag #57 again") + " " + SPOOL_BUTTON, "WARNING")]


def test_flag_again_with_no_error_text_makes_up_no_reason(env, monkeypatch):
    """With no error text, the words said FCC couldn't tell "(Spoolman rejected the
    update)", its own fallback, which says the opposite."""
    add_spool(env, 57, "LR-MDB-1")
    _write_says_nothing(monkeypatch)
    answer = post("/api/print_queue/set_flag", {"id": 57, "type": "spool", "say": True})
    assert answer == {"success": False, "unsure": True,
                      "msg": "FCC couldn't tell whether Spool #57 was flagged for a new label again. Press it "
                             "again: if it was flagged, that changes nothing."}


def test_a_label_read_with_no_status_fcc_couldnt_read_back_offers_no_button(env, monkeypatch):
    """No flag was up, so no reprint is at risk: its line, and no toast or button."""
    add_spool(env, 57, "LR-MDB-1")
    _lose_and_go_quiet(env, monkeypatch, "/api/v1/spool/57")
    answer = read("ID:57")
    assert "label_cleared" not in answer
    assert lines(env, "FCC couldn't tell") == [("⚠️ " + UNSURE + " Scan it again to confirm it.", "WARNING")]


def test_an_audits_label_check_whose_answer_was_lost_but_landed_confirms_it(env):
    """In an audit the same lost answer said "its label couldn't be confirmed"."""
    from test_audit_session_58 import start
    add_spool(env, 57, "LR-MDB-1")
    start(env, "LR-MDB-1")
    _lose(env, "/api/v1/spool/57")
    answer = scan_answer("ID:57", source="barcode")
    assert "warning" not in answer, answer
    assert wire(env, "spool", 57) == "false"


def test_a_fil_read_fcc_couldnt_read_back_says_it_cant_tell(env, monkeypatch):
    add_filament(env, 12, needs_label_print=True)
    _lose_and_go_quiet(env, monkeypatch, "/api/v1/filament/12")
    answer = read("FIL:12")
    assert answer["label_cleared"].startswith(
        "FCC couldn't tell whether Filament #12's label was confirmed (Spoolman didn't answer in time)."), answer
    assert lines(env, "Flag filament #12 again") and not lines(env, "Failed to verify")


def test_flag_again_on_an_archived_spool_says_the_backlog_wont_list_it(env):
    """Group 69's review, C3: the Backlog lists spools in stock only, and the words said
    it was back there. Its flag starts cleared, as a label read leaves it before Flag
    again is offered (a flag up already writes nothing: Group 70.4 (f))."""
    add_spool(env, 57, "LR-MDB-1", needs_label_print=False)
    env["fake"].records["spool"][57]["archived"] = True
    answer = post("/api/print_queue/set_flag", {"id": 57, "type": "spool", "say": True})
    said = ("Spool #57 needs a new label again, but it is archived, so the 🏷️ Label Backlog doesn't list it: "
            "it shows there once the spool is back in stock.")
    assert answer == {"success": True, "msg": said}
    assert wire(env, "spool", 57) == "true"
    assert lines(env, "needs a new label again") == [("🏷️ " + said, "INFO")]


def test_flag_again_whose_answer_was_lost_but_landed_says_it_flagged(env):
    """Group 69's review, C6: it said "Couldn't flag", and the flag was set."""
    add_spool(env, 57, "LR-MDB-1")
    _lose(env, "/api/v1/spool/57")
    answer = post("/api/print_queue/set_flag", {"id": 57, "type": "spool", "say": True})
    assert answer == {"success": True,
                      "msg": "Spool #57 needs a new label again, so it is back in the 🏷️ Label Backlog."}
    assert wire(env, "spool", 57) == "true"


def test_flag_again_fcc_couldnt_read_back_says_it_cant_tell(env, monkeypatch):
    add_spool(env, 57, "LR-MDB-1")
    _lose_and_go_quiet(env, monkeypatch, "/api/v1/spool/57")
    answer = post("/api/print_queue/set_flag", {"id": 57, "type": "spool", "say": True})
    assert answer == {"success": False, "unsure": True,
                      "msg": "FCC couldn't tell whether Spool #57 was flagged for a new label again (Spoolman didn't "
                             "answer in time). Press it again: if it was flagged, that changes nothing."}
    assert not lines(env, "needs a new label again")


# --- the check of the review's fixes (L1, L2, L4, L5, L7) -------------------------------------

def _lose_before_it_lands(env, monkeypatch, path):
    """The PATCH's answer is lost before Spoolman has written it (it holds a write on its
    database past FCC's timeout while it answers reads), so the read-back still shows the
    old status. Returns what lands it, later."""
    fake = env["fake"]
    real_patch = fake.patch
    held = []

    def patch_held(url, json=None, timeout=None, **kw):  # noqa: A002 (requests' kwarg)
        if urlsplit(str(url)).path.rstrip("/") == path and not held:
            held.append((url, copy.deepcopy(json)))
            raise requests.exceptions.ReadTimeout(TIMED_OUT)
        return real_patch(url, json=json, timeout=timeout, **kw)
    monkeypatch.setattr(spoolman_api.requests, "patch", patch_held)
    return lambda: real_patch(held[0][0], json=held[0][1])


def test_a_label_confirm_that_lands_after_its_read_back_is_said_as_unsure(env, monkeypatch):
    """L2: a read-back that still showed the flag read as a failure: "❌ Failed to verify",
    no button and no toast, and then the write landed and the flag cleared unseen."""
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    land = _lose_before_it_lands(env, monkeypatch, "/api/v1/spool/57")
    answer = read("ID:57")
    assert answer["label_cleared"] == (
        UNSURE + " " + UNSURE_TAIL.format(press="🏷️ Flag #57 again on its Activity Log line")), answer
    assert lines(env, "FCC couldn't tell") == [
        ("⚠️ " + UNSURE + " " + UNSURE_TAIL.format(press="Flag #57 again") + " " + SPOOL_BUTTON, "WARNING")]
    assert not lines(env, "Failed to verify")
    land()
    assert wire(env, "spool", 57) == "false"


def test_a_fil_confirm_that_may_land_yet_names_its_own_writes_error(env, monkeypatch):
    """L2 for a filament, and L4: the failed line read Spoolman's last error again after the
    read-back, so it named another request's refusal ("database is locked")."""
    add_filament(env, 12, needs_label_print=True)
    _lose_before_it_lands(env, monkeypatch, "/api/v1/filament/12")
    real = spoolman_api.get_filament_answer

    def read_back_meanwhile(fid):
        answer = real(fid)
        spoolman_api.LAST_SPOOLMAN_ERROR = 'HTTP 500: {"message": "database is locked"}'
        return answer
    monkeypatch.setattr(spoolman_api, "get_filament_answer", read_back_meanwhile)
    answer = read("FIL:12")
    assert answer["label_cleared"].startswith(
        "FCC couldn't tell whether Filament #12's label was confirmed (Spoolman didn't answer in time)."), answer
    assert not lines(env, "Failed to verify") and not lines(env, "database is locked")
    assert lines(env, "Flag filament #12 again")


def test_a_refused_fil_confirm_names_its_own_writes_refusal(env, monkeypatch):
    """A pin of L4's line: a refusal Spoolman answered is said in its own words."""
    add_filament(env, 12, needs_label_print=True)
    refuse_writes(env, monkeypatch, body="database is locked")
    read("FIL:12")
    (msg, cat), = lines(env, "Failed to verify Filament #12 label")
    assert "database is locked" in msg and cat == "ERROR"


def test_an_archived_spools_unsure_words_promise_no_backlog(env, monkeypatch):
    """L5: the words said "press Flag #57 again to keep it in the Label Backlog", and the
    Backlog lists spools in stock only (C3's class)."""
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    env["fake"].records["spool"][57]["archived"] = True
    _lose_and_go_quiet(env, monkeypatch, "/api/v1/spool/57")
    answer = read("ID:57")
    tail = ("If it was, its “needs a new label” flag is cleared: press 🏷️ Flag #57 again on its Activity Log line "
            "if the label you scanned is the old one.")
    assert answer["label_cleared"] == UNSURE + " " + tail, answer
    (msg, _cat), = lines(env, "FCC couldn't tell")
    assert "Label Backlog" not in msg


REGISTERED = "2026-02-11T04:07:37Z"
NEWER = "2026-12-10T21:00:00Z"


def test_flag_again_names_its_record_by_its_time(env):
    """L7: the button sent only the number, and Spoolman gives a deleted highest id to the
    next record made."""
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    env["fake"].records["spool"][57]["registered"] = REGISTERED
    read("ID:57")
    (msg, _cat), = lines(env, "Flag #57 again")
    assert f'data-reflag-id="57" data-reflag-registered="{REGISTERED}">' in msg


def test_flag_again_on_a_newer_spool_of_that_number_flags_nothing(env):
    """L7: an old line's button for #57 flagged the newer #57, a spool never in the Backlog."""
    add_spool(env, 57, "LR-MDB-1")
    env["fake"].records["spool"][57]["registered"] = NEWER
    answer = post("/api/print_queue/set_flag", {"id": 57, "type": "spool", "say": True, "registered": REGISTERED})
    assert answer == {"success": False, "newer": True,
                      "msg": "Spool #57 is a newer spool now: the one that line named is no longer in Spoolman, "
                             "so nothing was flagged."}
    assert wire(env, "spool", 57) is None
    assert not env["fake"].patches and not lines(env, "needs a new label again")


def test_flag_again_on_a_newer_filament_of_that_number_flags_nothing(env):
    add_filament(env, 12)
    env["fake"].records["filament"][12]["registered"] = NEWER
    answer = post("/api/print_queue/set_flag", {"id": 12, "type": "filament", "say": True, "registered": REGISTERED})
    assert answer["success"] is False and answer["newer"] is True
    assert answer["msg"].startswith("Filament #12 is a newer filament now")
    assert not env["fake"].patches


def test_flag_again_on_the_same_record_flags_it(env):
    """A pin: the record its line named is flagged as before."""
    add_spool(env, 57, "LR-MDB-1")
    env["fake"].records["spool"][57]["registered"] = REGISTERED
    answer = post("/api/print_queue/set_flag", {"id": 57, "type": "spool", "say": True, "registered": REGISTERED})
    assert answer == {"success": True,
                      "msg": "Spool #57 needs a new label again, so it is back in the 🏷️ Label Backlog."}
    assert wire(env, "spool", 57) == "true"


def test_a_queue_add_fcc_couldnt_read_back_says_what_to_check(env, monkeypatch):
    """L1: a queue add's words said "Press it again", and a second press of 🖨️ finds the
    label queued already and sends nothing."""
    add_spool(env, 57, "LR-MDB-1")
    _lose_and_go_quiet(env, monkeypatch, "/api/v1/spool/57")
    answer = post("/api/print_queue/set_flag", {"id": 57, "type": "spool"})
    assert answer == {"success": False, "unsure": True,
                      "msg": "FCC couldn't tell whether Spool #57 was flagged for a new label (Spoolman didn't "
                             "answer in time). Its label is in the print queue: if #57 isn't in the 🏷️ Label "
                             "Backlog in a moment, take its label out of the queue and add it again."}
