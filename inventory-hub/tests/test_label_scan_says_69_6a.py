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

import app as app_module
import spoolman_api
from test_audit_no_label_58 import refuse_writes
from test_audit_session_58 import add_spool, env, scan_answer  # noqa: F401  (env: the fixture)

LABEL = "needs_label_print"
SHEET = "https://docs.google.com/spreadsheets/d/1AbCdEf/edit#gid=0&range={row}:{row}"
SPOOL_SAID = ("Confirmed Spool #57's label, so its “needs a new label” flag is cleared. "
              "A new label reads “Some Brand · Red · PLA”.")
BUTTON = ('<button type="button" class="btn btn-sm btn-outline-warning ms-2 py-0 px-1 fcc-reflag-btn" '
          'data-reflag-type="{kind}" data-reflag-id="{iid}">🏷️ Flag it again</button>')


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
    assert answer["label_cleared"] == (SPOOL_SAID + " If the one you scanned doesn't, press 🏷️ Flag it again "
                                       "on its Activity Log line.")
    assert wire(env, "spool", 57) == "false"
    said = lines(env, "Flag it again")
    assert said == [("🏷️ " + SPOOL_SAID + " If the one you scanned doesn't, press Flag it again. "
                     + BUTTON.format(kind="spool", iid=57), "WARNING")]
    assert not lines(env, "Label Verified")


def test_its_words_are_escaped_in_the_log_and_raw_in_the_toast(env):
    """The label's words are Spoolman's own fields: outside text, in a line the Activity
    Log draws as HTML."""
    add_spool(env, 57, "LR-MDB-1", name="Robin's <Egg> & Blue", needs_label_print=True)
    answer = read("ID:57")
    assert "“Some Brand · Robin's <Egg> & Blue · PLA”" in answer["label_cleared"]
    (msg, _cat), = lines(env, "Flag it again")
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
    assert lines(env, "Label Verified") and not lines(env, "Flag it again")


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
    assert lines(env, "Failed to verify Spool #57 label") and not lines(env, "Flag it again")


# --- a filament's label read: FIL: follows ID: (Derek, 2026-12-09) ----------------------------

def test_a_fil_read_that_clears_a_flag_says_so_too(env):
    add_filament(env, 12, needs_label_print=True)
    answer = read("FIL:12")
    assert answer["type"] == "filament" and answer["id"] == 12
    said = ("Confirmed Filament #12's label and sample, so its “needs a new label” flag is cleared. "
            "A new label reads “Some Brand · Red · PLA”.")
    assert answer["label_cleared"] == said + " If the one you scanned doesn't, press 🏷️ Flag it again on its Activity Log line."
    assert wire(env, "filament", 12) == "false" and wire(env, "filament", 12, "sample_printed") == "true"
    assert lines(env, "Flag it again") == [("🏷️ " + said + " If the one you scanned doesn't, press Flag it again. "
                                            + BUTTON.format(kind="filament", iid=12), "WARNING")]
    assert not lines(env, "Label & Sample Verified")


def test_a_fil_read_with_no_status_is_verified_as_before(env):
    """A pin."""
    add_filament(env, 12)
    answer = read("FIL:12")
    assert "label_cleared" not in answer
    assert lines(env, "Label & Sample Verified") and not lines(env, "Flag it again")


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
