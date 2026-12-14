"""Group 70.4 (e): the sample locations file, `data/locations.json.example`, and the
data folder's README, offline.

The old sample was six rows of the owner's own ids, with emoji, five Types, no
Printer row, no `toolheads`, no `parent_id` and no `slot_targets`, and the README
promised Types it lacked and named two of today's runtime files. The new one is
made up (a workshop and an office), holds one row for each Type the location editor
offers, and is already in the form FCC writes, so a fresh install copied from it
starts with a tree every start-up migration leaves as it is.

Pinned here: the file passes every rule `tests/test_locations_json_integrity.py`
holds dev's real file to (its one HTTP check left out, as it asks the running
container); the start-up migrations change nothing in it; each Printer's
`toolheads` names head rows parented to it, one printer for each kind of head;
the four-slot Dryer Box's `slot_targets` name heads the file holds, and the
one-spool box is bound to nothing; no printer login, no character outside ASCII
(no emoji), none of the owner's ids or rooms; the editor's built-in Types are
exactly the file's, and the README's Seed file names each; the README's runtime
table names every file FCC's stores write. And the pre-commit hook the README
promises does refuse a staged runtime file: its one-pattern form, a lookahead
grep -E doesn't have, let `data/locations.json` through. RED on b9d62439, but for the
guards: the ten integrity rules, the README's seed check and the three hook cases of
files at the repo's root or under data/ by name, which held there too.

Group 70's review: each place's id starts with its parent's (WORKSHOP-SH1 in WORKSHOP,
PRINTER1-1 on PRINTER1), so a Room's or a Printer's window lists the spools on the
places in it (r4-1: they read EMPTY, while the Locations table counted their spools);
each integrity rule reads its own copy of the sample (r4-2: the parent-id rule wrote
parent_id into the shared rows, so the two tests that the sample holds it already could
never fail); the hook refuses a runtime file renamed into place and one whose name is
outside ASCII, and names each offender whole (r4-3); it is tracked executable, or git
on Linux or macOS ignores it (critic-2); and the README's runtime table names the print
queue's file and the set-aside copies of a store FCC couldn't read (r4-4). On a8bec395
(with its own hook) the window, README, rename, outside-ASCII and executable tests are
red, and so is each refusal case, on its path printed whole in quotes; the copy per
rule is the test's own fix, with no red of its own.
"""
from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import locations_db
import test_locations_json_integrity as integrity

HUB = Path(__file__).resolve().parent.parent
REPO = HUB.parent
EXAMPLE = HUB / "data" / "locations.json.example"
README = HUB / "data" / "README.md"
LOC_MGR = HUB / "static" / "js" / "modules" / "inv_loc_mgr.js"
HOOK = REPO / ".githooks" / "pre-commit"

# The owner's own place ids and room names, which a made-up sample never holds.
NOT_MADE_UP = ("xl-", "rcoi", "core1", "cr-", "lr-", "pm-", "indx", "computer room", "living room")


@pytest.fixture(scope="module")
def sample():
    raw = EXAMPLE.read_text(encoding="utf-8")
    return raw, json.loads(raw)


def _rows(sample):
    return copy.deepcopy(sample[1])


def _by_id(rows):
    return {str(r["LocationID"]).upper(): r for r in rows}


def _builtin_types():
    src = LOC_MGR.read_text(encoding="utf-8")
    block = src[src.index("const _LOC_BUILTIN_TYPES = ["):]
    block = block[:block.index("];")]
    types = re.findall(r"\{\s*v:\s*'([^']+)'", block)
    assert len(types) >= 10, block
    return types


# Every rule the integrity file holds dev's real locations.json to, but its HTTP one.
INTEGRITY_RULES = [
    "test_locations_file_is_valid_json",
    "test_locations_file_is_a_nonempty_list",
    "test_every_row_is_a_dict_with_LocationID_and_Type",
    "test_no_duplicate_LocationIDs",
    "test_each_row_has_minimum_schema_for_its_type",
    "test_no_unbalanced_quotes_in_string_fields",
    "test_no_blank_type_on_parent_rows",
    "test_every_row_has_parent_id_after_migration",
    "test_parent_id_is_string_or_none_after_migration",
    "test_parent_id_is_immediate_parent_fixpoint",
]


@pytest.mark.parametrize("rule", INTEGRITY_RULES)
def test_the_sample_passes_the_real_files_integrity_rules(sample, rule):
    """Guard. Each rule gets its own copy: the parent-id rule migrates the rows it is
    handed (the review of Group 70, r4-2)."""
    getattr(integrity, rule)((sample[0], copy.deepcopy(sample[1])))


def test_a_rooms_and_a_printers_window_list_the_spools_in_their_places(sample):
    """A place's window lists the spools whose own place is it, or whose place's id
    starts with its id (spoolman_api._build_location_match: the first segment, never
    the parent_id tree). Each place in the sample is named after its parent, so a Room
    lists the spools on its shelves, carts and boxes, and a Printer those on its heads
    (r4-1). A Room never lists a printer's heads (by design: a room-wide clear can't
    take a spool off a printing head)."""
    import spoolman_api
    rows = _rows(sample)
    by_parent = {}
    for r in rows:
        by_parent.setdefault(r.get("parent_id"), []).append(r)
    unlisted = []
    for parent in rows:
        if parent["Type"] not in ("Room", "Printer"):
            continue
        kids = [k for k in by_parent.get(parent["LocationID"], []) if k["Type"] != "Printer"]
        for kid in kids:
            spool = {"id": 1, "location": kid["LocationID"], "extra": {}, "filament": {}}
            if not spoolman_api._build_location_match(spool, parent["LocationID"].upper()):
                unlisted.append(f"{kid['LocationID']} in {parent['LocationID']}")
    assert not unlisted, unlisted
    assert any(r["Type"] == "Room" and by_parent.get(r["LocationID"]) for r in rows)


def test_every_row_has_its_parent_id_already(sample):
    rows = _rows(sample)
    missing = [r["LocationID"] for r in rows if "parent_id" not in r]
    assert not missing, missing


def test_the_start_up_migrations_leave_the_sample_as_it_is(sample):
    """What startup_migrations.py runs on a fresh install copied from the sample,
    with no feeder_map and no printer_map in its settings."""
    rows = _rows(sample)
    steps = [
        ("parent ids", lambda r: locations_db.migrate_parent_ids_if_needed(r)),
        ("printer rows", lambda r: locations_db.migrate_printers_to_rows_if_needed(r, {})),
        ("immediate parents", lambda r: locations_db.migrate_immediate_parent_ids_if_needed(r)),
        ("wall and row grouping", lambda r: locations_db.migrate_shelf_grouping_rows_if_needed(r)),
        ("toolheads", lambda r: locations_db.migrate_printer_map_to_toolheads_if_needed(r, {}, prime_only=True)),
    ]
    for name, step in steps:
        out, changed = step(rows)
        assert not changed and out == sample[1], f"the {name} migration changed the sample"
        rows = out


def test_each_printer_lists_head_rows_parented_to_it_one_printer_for_each_kind_of_head(sample):
    rows = _rows(sample)
    by_id = _by_id(rows)
    printers = [r for r in rows if r["Type"] == "Printer"]
    assert printers, "the sample has no Printer row"
    listed, kinds = [], set()
    for p in printers:
        heads = p.get("toolheads") or []
        assert heads, f"{p['LocationID']} lists no toolheads"
        assert sorted(h["position"] for h in heads) == list(range(len(heads))), p
        head_kinds = set()
        for h in heads:
            row = by_id.get(str(h["location_id"]).upper())
            assert row is not None, f"{p['LocationID']} lists {h['location_id']}, which isn't a row"
            assert row["Type"] in locations_db.TOOLHEAD_TYPES, row
            assert row["parent_id"] == p["LocationID"], row
            head_kinds.add(row["Type"])
            listed.append(row["LocationID"])
        assert len(head_kinds) == 1, f"{p['LocationID']} mixes kinds of head: {head_kinds}"
        kinds |= head_kinds
    assert kinds == set(locations_db.TOOLHEAD_TYPES), kinds
    heads = [r["LocationID"] for r in rows if r["Type"] in locations_db.TOOLHEAD_TYPES]
    assert sorted(listed) == sorted(heads), "a head row no Printer lists, or one listed twice"


def test_the_dryer_boxes_bindings_name_heads_the_sample_holds(sample):
    rows = _rows(sample)
    pm = locations_db.build_printer_map_from_rows(rows)
    boxes = [r for r in rows if r["Type"] == "Dryer Box"]
    multi = [b for b in boxes if int(b["Max Spools"] or 0) > 1]
    single = [b for b in boxes if str(b["Max Spools"]) == "1"]
    assert multi and single, boxes
    for box in multi:
        bound = locations_db.bindings_from_row(box)
        assert bound, f"{box['LocationID']} feeds nothing"
        assert all(1 <= int(slot) <= int(box["Max Spools"]) for slot in bound), bound
        assert len(bound) < int(box["Max Spools"]), "no slot is left unbound (staging only)"
        errors = locations_db.validate_slot_targets(box["extra"]["slot_targets"], rows, pm)
        assert errors == [], errors
    for box in single:
        assert locations_db.bindings_from_row(box) == {}, box


def test_the_sample_is_made_up_with_no_login_and_no_emoji(sample):
    raw, rows = sample
    assert raw.isascii(), [ch for ch in raw if not ch.isascii()]
    assert not any("printer_creds" in r for r in rows)
    low = raw.lower()
    found = [w for w in NOT_MADE_UP if w in low]
    assert not found, found


def test_the_sample_holds_exactly_the_editors_built_in_types(sample):
    held = {r["Type"] for r in sample[1]}
    assert held == set(_builtin_types()), (sorted(held), sorted(_builtin_types()))


def test_the_readme_seed_file_section_names_every_type_the_sample_holds(sample):
    text = README.read_text(encoding="utf-8")
    seed = text[text.index("## Seed file"):]
    seed = " ".join(seed.split())
    missing = [t for t in sorted({r["Type"] for r in sample[1]}) if t not in seed]
    assert not missing, missing


def test_the_readmes_runtime_table_names_every_file_fccs_stores_write():
    import archive_takeoff
    import attr_migration
    import cancel_fetch_store
    import cancel_review_store
    import print_deduct_ledger
    import print_tracker_store
    import weigh_stamps
    text = README.read_text(encoding="utf-8")
    table = text[text.index("## Files you'll see here at runtime"):text.index("## Bootstrap")]
    import print_queue_store
    names = [os.path.basename(p) for p in (
        locations_db.JSON_FILE, cancel_review_store._STORE_PATH, cancel_fetch_store._STORE_PATH,
        print_deduct_ledger._LEDGER_PATH, print_tracker_store._STORE_PATH, archive_takeoff._STORE_PATH,
        weigh_stamps._STORE_PATH, attr_migration._HIDDEN_PATH, print_queue_store._STORE_PATH)]
    names += [attr_migration._RECOVERY_PREFIX, "config.json.bak", "locations.json.pre-"]
    # The copy a store sets aside when it can't read its file (the review of Group 70,
    # r4-4): weigh_stamps, archive_takeoff and print_queue_store write one.
    names += ["<store>.unreadable-"]
    missing = [n for n in names if f"`{n}" not in table]
    assert not missing, missing
    assert "`app.py` startup" not in text, "the backups are startup_migrations.py's"


@pytest.fixture
def git_sh():
    sh, git = shutil.which("sh"), shutil.which("git")
    if not sh or not git:
        pytest.skip("needs sh and git on PATH (Git for Windows' usr/bin, or any Unix)")
    return sh, git


def _hook(tmp_path, sh, git, staged):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    run = lambda *a: subprocess.run(a, cwd=tmp_path, env=env, capture_output=True,
                                    encoding="utf-8", errors="replace")
    assert run(git, "init", "-q", ".").returncode == 0
    for rel in staged:
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x\n", encoding="utf-8")
        assert run(git, "add", "-f", "--", rel).returncode == 0
    return run(sh, str(HOOK))


@pytest.mark.parametrize("staged", [
    ["inventory-hub/data/locations.json"],
    ["inventory-hub/data/README.md", "inventory-hub/data/print_deduct_ledger.json"],
    ["inventory-hub/data/locations.json.pre-parent-id-migration-20261213-120000.bak"],
    ["inventory-hub/locations.json"],
    ["inventory-hub/locations.json.pre-feedermap-migration-20261213-120000.bak"],
    ["inventory-hub/data/café queue.json"],
], ids=["data locations.json", "a store beside the README", "a data backup", "the old root file",
        "an old root backup", "a name outside ASCII with a space"])
def test_the_pre_commit_hook_refuses_a_staged_runtime_file(tmp_path, git_sh, staged):
    done = _hook(tmp_path, *git_sh, staged)
    assert done.returncode == 1, f"exit {done.returncode}: {done.stdout[-600:]} {done.stderr[-600:]}"
    refused = staged[-1]
    assert f'"{refused}"' in done.stdout, done.stdout[-600:]        # whole, in quotes (r4-3)


def test_the_pre_commit_hook_refuses_a_runtime_file_renamed_into_place(tmp_path, git_sh):
    """r4-3: `git mv` of the sample to data/locations.json is a rename (R), which the
    hook's filter left out."""
    sh, git = git_sh
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    run = lambda *a: subprocess.run(a, cwd=tmp_path, env=env, capture_output=True,
                                    encoding="utf-8", errors="replace")
    assert run(git, "init", "-q", ".").returncode == 0
    run(git, "config", "user.email", "test@example.invalid")
    run(git, "config", "user.name", "test")
    sample = tmp_path / "inventory-hub" / "data" / "locations.json.example"
    sample.parent.mkdir(parents=True)
    sample.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    assert run(git, "add", "-f", "--", "inventory-hub/data/locations.json.example").returncode == 0
    assert run(git, "commit", "-q", "--no-verify", "-m", "seed").returncode == 0
    assert run(git, "mv", "inventory-hub/data/locations.json.example",
               "inventory-hub/data/locations.json").returncode == 0
    done = run(sh, str(HOOK))
    assert done.returncode == 1, f"exit {done.returncode}: {done.stdout[-600:]} {done.stderr[-600:]}"
    assert '"inventory-hub/data/locations.json"' in done.stdout, done.stdout[-600:]


def test_the_pre_commit_hook_is_tracked_executable():
    """critic-2: tracked as 100644, git on Linux or macOS ignores the hook ("not set as
    executable"); Git for Windows runs it whatever its mode."""
    git = shutil.which("git")
    if not git:
        pytest.skip("needs git on PATH")
    out = subprocess.run([git, "ls-files", "-s", "--", ".githooks/pre-commit"], cwd=REPO,
                         capture_output=True, encoding="utf-8").stdout
    assert out.split()[:1] == ["100755"], out


def test_the_pre_commit_hook_lets_the_two_tracked_files_and_code_through(tmp_path, git_sh):
    staged = ["inventory-hub/data/README.md", "inventory-hub/data/locations.json.example",
              "inventory-hub/app.py", "docs/data/locations.json"]
    done = _hook(tmp_path, *git_sh, staged)
    assert done.returncode == 0, f"exit {done.returncode}: {done.stdout[-600:]} {done.stderr[-600:]}"
