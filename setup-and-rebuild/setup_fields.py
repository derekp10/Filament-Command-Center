import csv
import requests
import json
import os
import sys

# Add inventory-hub to path to import config_loader
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'inventory-hub')))
import config_loader

# --- CONFIGURATION ---
SPOOLMAN_IP, _ = config_loader.get_api_urls()
print(f"🔗 Target Spoolman Database: {SPOOLMAN_IP}")
DATA_FOLDER_NAME = "3D Print Data"
LISTS_FILENAME = "3D Print Supplies - Lists.csv"
FILAMENT_FILENAME = "3D Print Supplies - Filament.csv"

# Every step that failed, in words (Group 68.3): the last line says how the run went, and a run with
# any ends with exit status 1, which update.sh reads and mails. A field that isn't set up makes every
# save that uses it fail, and so does a choice or a type a field couldn't be given, so a run that left
# either is never "successful".
PROBLEMS = []

# The fields whose POST failed, by what that left (Group 68's review, X2), for the run's last lines: one
# that isn't in Spoolman (or may not be), which FCC's next start names too, and one that is there as it
# was, which only this run names (FCC's start checks that a field is there, never its type or choices).
_NOT_SET_UP = []
_NOT_UPDATED = []

# The check of Group 68's review fixes (G4). A field whose rebuild deleted it and then couldn't make
# it again is "isn't set up" (_post_failed), and a later create in the same run can make it: the
# container_slot migration's rebuild is followed by the plain create. _UNSET_PROBLEMS keeps each such
# problem by (entity, key), so that create's success takes it back (_set_up_after_all), and
# _REBUILT keeps the definition a rebuild deleted, so the field made again keeps its place in
# Spoolman's list and its unit (_keep_settings; its default only for the same type). Before, the
# run said "isn't set up" of a field it had made, and the field came back at the end of the list.
_UNSET_PROBLEMS = {}
_REBUILT = {}
# What each field POST of this run asked Spoolman for, by (entity, key): the run's end reads a field
# it still says isn't set up against it (_settle_unset_problems).
_ASKED = {}


def _problem(what):
    PROBLEMS.append(what)


def _short(text, limit=200):
    """Spoolman's answer, cut to a line for the problem list."""
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit] + "..."

# --- PATH FINDER HELPER ---
def find_file(filename):
    current_dir = os.path.dirname(os.path.abspath(__file__))
    for _ in range(4):
        check_path = os.path.join(current_dir, filename)
        if os.path.exists(check_path): return check_path
        data_path = os.path.join(current_dir, DATA_FOLDER_NAME)
        file_path = os.path.join(data_path, filename)
        if os.path.exists(data_path) and os.path.exists(file_path):
            print(f"📂 Found {filename} at: {file_path}")
            return file_path
        parent_dir = os.path.dirname(current_dir)
        if parent_dir == current_dir: break
        current_dir = parent_dir
    print(f"⚠️ Warning: Could not find '{filename}'.")
    return None

# --- FIELD LIST (Group 68.11) ---
# Spoolman's field POST replaces a field's whole definition (0.27.1): a property left out is
# reset. An omitted `order` becomes 0, so the field moves to the end of Spoolman's list (every
# update undid Settings' Restore Spoolman Field Order), and a unit or a default value left out
# is gone. So a run reads each entity's field list once (_field_list), leaves a field already
# set up as asked alone, and otherwise sends the order, unit and default value the field has
# (_keep_settings). FCC's own field writers follow the same rule (spoolman_api.field_post_payload);
# this script can't import that module (it would pull in Flask and FCC's state).
_FIELD_LISTS = {}


def _read_field_list(entity_type):
    """Spoolman's field list for entity_type: (fields, None), or (None, why) when it couldn't be
    read (no answer, an HTTP error, a 200 whose body isn't JSON or isn't a list). Entries that
    aren't objects are left out. Never raises."""
    try:
        resp = requests.get(f"{SPOOLMAN_IP}/api/v1/field/{entity_type}", timeout=5)
    except Exception as e:   # no answer: a RequestException, or anything else
        return None, f"no answer: {e}"
    if resp.status_code != 200:
        return None, f"HTTP {resp.status_code}"
    try:
        rows = resp.json()
    except ValueError:
        return None, "its answer wasn't JSON"
    if not isinstance(rows, list):
        return None, "its answer wasn't a list"
    return [f for f in rows if isinstance(f, dict)], None


def _field_list(entity_type):
    """The entity's field list, read once per run and kept until this run writes a field of
    that entity (_forget_field_list). A list that couldn't be read isn't kept: the next field
    reads it again."""
    if entity_type not in _FIELD_LISTS:
        rows, why = _read_field_list(entity_type)
        if why:
            return None, why
        _FIELD_LISTS[entity_type] = rows
    return _FIELD_LISTS[entity_type], None


def _forget_field_list(entity_type):
    _FIELD_LISTS.pop(entity_type, None)


# The fields whose entity's field list couldn't be read when their turn came, by entity: why the
# read failed (each reason once) and the fields' labels (Group 68's review, B5). A list that couldn't
# be read isn't kept, so a field after it reads it again and is checked: the run's end names, in one
# problem per entity, only the fields that went unchecked, with how many of the entity's fields this
# run tried (_FIELDS_TRIED). It said every field of the entity had (the check of the review fixes, G3).
_LISTS_UNREAD = {}
_FIELDS_TRIED = {}


def _quoted_list(names):
    quoted = [f"“{n}”" for n in names]
    return quoted[0] if len(quoted) == 1 else ", ".join(quoted[:-1]) + " and " + quoted[-1]


def _note_lists_unread():
    """One problem per entity with fields its unread field list kept from being checked."""
    for entity_type, unread in _LISTS_UNREAD.items():
        names = unread["names"]
        tried = max(_FIELDS_TRIED.get(entity_type, 0), len(names))
        why = "; ".join(unread["why"])
        if len(names) < tried:
            verb = "wasn't" if len(names) == 1 else "weren't"
            what = (f" for {len(names)} of FCC's {tried} {entity_type} fields, so {_quoted_list(names)} "
                    f"{verb} checked or set up")
        elif tried == 1:
            what = f", so FCC's {entity_type} field {_quoted_list(names)} wasn't checked or set up"
        else:
            what = f", so none of FCC's {tried} {entity_type} fields was checked or set up"
        _problem(f"Spoolman's {entity_type} field list couldn't be read ({why}){what}: run the update again"
                 f" once Spoolman answers")


def _parse_choices(raw):
    """A field's choices as Spoolman gave them: a list (an old Spoolman answered a string)."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = [c.strip() for c in raw.strip('[]').replace('"', '').split(',') if c.strip()]
    return list(raw) if isinstance(raw, list) else []


def _already_set_up(existing, payload, existing_choices):
    """True when Spoolman's definition already is what this run would send: the same name and
    type and, for a choice field, the same multi_choice and every choice the run merged."""
    if existing.get("name") != payload["name"] or existing.get("field_type") != payload["field_type"]:
        return False
    if payload["field_type"] != "choice":
        return True
    if bool(existing.get("multi_choice")) != bool(payload.get("multi_choice")):
        return False
    return set(payload.get("choices") or []) <= set(existing_choices)


def _keep_settings(existing, payload):
    """The field's order, unit and default value as Spoolman has them, onto the POST, so the
    POST resets none of them. A default value only while the type stays the same: an old type's
    default may be no value of the new type (the container_slot migration's rebuild)."""
    for prop in ("order", "unit"):
        if existing.get(prop) is not None:
            payload[prop] = existing[prop]
    if existing.get("default_value") is not None and existing.get("field_type") == payload["field_type"]:
        payload["default_value"] = existing["default_value"]


def _kept_words(existing, payload, existing_choices):
    """What a field Spoolman wouldn't update keeps, from the definition it has and the POST it
    refused, and what that means for a save (Group 68's review, X2)."""
    kept, saves = [], []
    if existing.get("name") != payload["name"]:
        kept.append(f"its label stays “{existing.get('name')}”")
    if existing.get("field_type") != payload["field_type"]:
        kept.append(f"its type stays {existing.get('field_type')}")
        saves.append("a save FCC makes of it may fail")
    elif payload["field_type"] == "choice":
        if bool(existing.get("multi_choice")) != bool(payload.get("multi_choice")):
            kept.append("it stays " + ("multi-choice" if existing.get("multi_choice") else "single-choice"))
            saves.append("a save FCC makes of it may fail")
        have = set(existing_choices)
        lacks = [c for c in (payload.get("choices") or []) if c not in have]
        if lacks:
            shown = ", ".join(f"“{c}”" for c in lacks[:5])
            more = f" and {len(lacks) - 5} more" if len(lacks) > 5 else ""
            kept.append(f"its choices lack {shown}{more}")
            saves.insert(0, "a save that uses a choice it lacks fails")
    if not kept:
        return "Spoolman keeps it as it was"
    words = "Spoolman keeps it as it was: " + "; ".join(kept)
    if saves:
        return words + ", so " + " and ".join(dict.fromkeys(saves))
    return words + ". Saves still work: only Spoolman's own label is out of date"


def _post_failed(entity_type, key, name, there, why, answered, kept):
    """A field POST that failed, in words (Group 68's review, X2: every failure read "isn't set
    up", and the run's last lines pointed at FCC's next start, which checks only that a field is
    there). `there`: the field is in Spoolman as it was (True), isn't (False), or may not be (None:
    its rebuild's delete got no answer). A POST with no answer may have landed: "may not". `kept`
    makes the words for what a field that is there keeps."""
    field = f"{entity_type} field {key} (“{name}”)"
    if there:
        _NOT_UPDATED.append(key)
        if answered:
            _problem(f"{field} couldn't be updated: {why}. {kept()}")
        else:
            _problem(f"{field} may not have been updated: {why}. If it wasn't, {kept()}")
        return
    _NOT_SET_UP.append(key)
    state = "isn't set up" if answered and there is False else "may not be set up"
    text = f"{field} {state}: {why}"
    _problem(text)
    _UNSET_PROBLEMS.setdefault((entity_type, key), []).append(text)


def _set_up_after_all(entity_type, key):
    """A field this run said wasn't set up (or may not be) was made after all: its problems go."""
    texts = _UNSET_PROBLEMS.pop((entity_type, key), [])
    for text in texts:
        if text in PROBLEMS:
            PROBLEMS.remove(text)
        if key in _NOT_SET_UP:
            _NOT_SET_UP.remove(key)
    if texts:
        print(f"   ℹ️ It is set up after all: the failure said above no longer stands.")


# --- API HELPER ---
def create_field(entity_type, key, name, f_type, choices=None, multi=False, force_reset=False, error_check=False):
    """Creates or updates a field in Spoolman.

    Parameters:
        force_reset: When True, DELETE the field schema first to allow type
            changes to take effect. **DANGER:** Spoolman wipes the value of
            this extra field on every spool/filament when the schema is
            deleted. The 2026-04-26 deployment-triggered slot-loss bug was
            caused by `container_slot` being defined with force_reset=True
            in the steady-state setup script — every deploy wiped slot
            assignments on un-deployed spools. Use only as part of a
            value-preserving one-time migration like
            `migrate_container_slot_to_text` below.
        error_check: When True, raise on Spoolman non-2xx response
            (excluding the legitimate "already exists" 400). Use on
            high-stakes fields where a silent setup failure would later
            present as runtime data corruption.

    Group 68.11: the field is looked up in the entity's field list first (_field_list). One
    already set up as asked is left alone ("Already set up."); any other POST carries the
    order, unit and default value the field has, which Spoolman's POST would otherwise reset.
    With a list that couldn't be read, nothing is sent for the field (Group 68's review, B5: it
    went as it always had, every setting reset, and the run could still end successful), and the
    run counts one problem for its entity, naming each field that went unchecked
    (_note_lists_unread), so update.sh says it failed and mails it. A rebuild
    (force_reset) still goes: its migration read the field first. Every request has a timeout.
    A POST that fails is said by what it left (_post_failed): a field that is there keeps what
    Spoolman had, and is never "isn't set up" (Group 68's review, X2).
    """
    print(f"🔧 Processing {entity_type} field: {name} ({key})...")

    _FIELDS_TRIED[entity_type] = _FIELDS_TRIED.get(entity_type, 0) + 1
    rows, why = _field_list(entity_type)
    existing = None
    if why and not force_reset:
        print(f"   ❌ Couldn't read Spoolman's {entity_type} field list ({why}), so this field wasn't checked"
              f" or changed: a POST without its settings would reset its place in Spoolman's list, its"
              f" unit and its default value.")
        unread = _LISTS_UNREAD.setdefault(entity_type, {"why": [], "names": []})
        if why not in unread["why"]:
            unread["why"].append(why)
        unread["names"].append(name)
        return
    if why:
        print(f"   ⚠️ Couldn't read Spoolman's {entity_type} field list ({why}), so this rebuild sends the"
              f" field without its place in Spoolman's list, its unit and its default value.")
    else:
        existing = next((f for f in rows if f.get("key") == key), None)

    # Whether a rebuild's delete went through: True (the field is gone until its POST lands), False
    # (no rebuild, or Spoolman refused the delete) or None (the delete got no answer: it may be gone).
    deleted = False
    if force_reset:
        print(f"   ⚠️ Force Reset enabled. Deleting old definition (will wipe stored values)...")
        try:
            del_resp = requests.delete(f"{SPOOLMAN_IP}/api/v1/field/{entity_type}/{key}", timeout=30)
            # FIX: Spoolman returns 200 OK with list of remaining fields on success
            if del_resp.status_code in [200, 204]:
                print("   🗑️ Deleted old field.")
                deleted = True
            elif del_resp.status_code == 404:
                print("   ℹ️ Old field not found (clean start).")
                deleted = True
            else:
                print(f"   ⚠️ Delete status {del_resp.status_code}: {del_resp.text}")
                _problem(f"{entity_type} field {key}: Spoolman refused to delete it for its rebuild "
                         f"(HTTP {del_resp.status_code}: {_short(del_resp.text)})")
                if error_check:
                    raise RuntimeError(
                        f"create_field force_reset DELETE failed for {entity_type}/{key}: "
                        f"{del_resp.status_code} {del_resp.text}"
                    )
        except RuntimeError:
            raise
        except Exception as e:
            print(f"   ❌ Connection Error during delete: {e}")
            deleted = None
            _problem(f"{entity_type} field {key}: no answer to its delete for the rebuild ({_short(e)})")
            if error_check:
                raise
        finally:
            _forget_field_list(entity_type)

    # --- [ALEX FIX] MERGE WITH THE EXISTING CHOICES, TO PREVENT "CANNOT REMOVE" ERROR ---
    existing_choices = []
    if f_type == "choice" and not force_reset and existing is not None:
        existing_choices = _parse_choices(existing.get('choices', []))

    payload = {"name": name, "field_type": f_type}
    if f_type == "choice":
        payload["multi_choice"] = multi

        # [ALEX FIX] Combine CSV choices with Existing DB choices
        merged_choices = set()
        if choices:
            merged_choices.update(choices)
        if existing_choices:
            merged_choices.update(existing_choices)

        if merged_choices:
            payload["choices"] = sorted([c for c in list(merged_choices) if str(c).strip()])

    if existing is not None and not force_reset and _already_set_up(existing, payload, existing_choices):
        print("   ✅ Already set up.")
        # A POST earlier in this run whose answer was lost (the container_slot rebuild's) landed
        # after all: what the run said of the field goes (the end check of Group 68, A1).
        _REBUILT.pop((entity_type, key), None)
        _set_up_after_all(entity_type, key)
        return
    if existing_choices:
        print(f"   ℹ️ Found {len(existing_choices)} existing choices. Merging to protect data.")
    if existing is not None:
        _keep_settings(existing, payload)
    elif not force_reset and (entity_type, key) in _REBUILT:
        # Deleted by this run's rebuild, which couldn't make it again (G4): its place and unit.
        _keep_settings(_REBUILT[(entity_type, key)], payload)
    if force_reset and deleted is not False and existing is not None:
        _REBUILT[(entity_type, key)] = existing
    there = None if (deleted is None and existing is not None) else (existing is not None and not deleted)

    def kept():
        return _kept_words(existing, payload, existing_choices)

    _ASKED[(entity_type, key)] = payload
    try:
        resp = requests.post(f"{SPOOLMAN_IP}/api/v1/field/{entity_type}/{key}", json=payload, timeout=15)
        if resp.status_code in [200, 201]:
            if force_reset:
                print("   ✅ Re-created.")
            elif existing is not None:
                print("   ✅ Updated.")
            else:
                print("   ✅ Created." if not why else "   ✅ Created/Updated.")
            _REBUILT.pop((entity_type, key), None)
            _set_up_after_all(entity_type, key)
        elif resp.status_code == 400 and "already exists" in resp.text:
            print("   ℹ️ Already exists.")
            _REBUILT.pop((entity_type, key), None)
            _set_up_after_all(entity_type, key)
        else:
            print(f"   ❌ Error {resp.status_code}: {resp.text}")
            _post_failed(entity_type, key, name, there,
                         f"Spoolman answered HTTP {resp.status_code}: {_short(resp.text)}", True, kept)
            if error_check:
                raise RuntimeError(
                    f"create_field POST failed for {entity_type}/{key}: "
                    f"{resp.status_code} {resp.text}"
                )
    except RuntimeError:
        raise
    except Exception as e:
        print(f"   ❌ Connection Error: {e}")
        _post_failed(entity_type, key, name, there, f"Spoolman didn't answer ({_short(e)})", False, kept)
        if error_check:
            raise
    finally:
        _forget_field_list(entity_type)


def _settle_unset_problems():
    """The check of the end check's fixes (M2): a field POST whose answer was lost may have landed,
    and the run took back what it said of such a field only when a later create of it found it set
    up (A1). The last create of a field has none after it (the container_slot migration's plain
    create, after its rebuild), so the run ended saying the field wasn't set up while Spoolman had
    it as asked. At the run's end, one read of each entity's field list for the fields it still
    says that of: one Spoolman has as the run asked is set up after all. A list that can't be read
    leaves them as said."""
    for entity_type in sorted({entity for entity, _key in _UNSET_PROBLEMS}):
        rows, why = _read_field_list(entity_type)
        if why:
            continue
        for row in rows:
            key = row.get("key")
            asked = _ASKED.get((entity_type, key))
            if ((entity_type, key) in _UNSET_PROBLEMS and asked is not None
                    and _already_set_up(row, asked, _parse_choices(row.get("choices", [])))):
                print(f"\nℹ️ The {entity_type} field {key} is set up in Spoolman as this run asked:"
                      f" a POST whose answer was lost landed.")
                _set_up_after_all(entity_type, key)


# --- FIELDS FCC RETIRED (Group 68.11) ---
# label_printed (spools and filaments) and spoolman_reprint (filaments) were retired in March
# 2026, and every update deleted them again. They have long been gone from Spoolman, and a
# field's delete wipes its value on every record, so a field of one of those names made again
# later (by a person, for their own use) was erased at the next update. A run now only says
# when one is there.
RETIRED_FIELDS = (("spool", "label_printed"), ("filament", "label_printed"), ("filament", "spoolman_reprint"))


def note_retired_fields():
    """Says, for each field FCC retired that Spoolman has, that FCC leaves it alone. Writes
    nothing. A list that couldn't be read says nothing here: create_field says it."""
    for entity_type, key in RETIRED_FIELDS:
        rows, why = _field_list(entity_type)
        if why:
            continue
        if any(f.get("key") == key for f in rows):
            print(f"ℹ️ Spoolman has a {entity_type} field named {key}, which FCC retired in March 2026."
                  f" FCC no longer deletes it at an update (a field's delete wipes its value on every"
                  f" {entity_type}): delete it in Spoolman's settings if nothing uses it.")


def _read_field_definition(entity_type, key):
    """Spoolman's field definition for entity_type/key, said three ways:
    (field, None) when the field list holds it, (None, None) when Spoolman answered
    a list without it, and (None, why) when the list couldn't be read (no answer,
    an HTTP error, or a 200 whose body isn't JSON or isn't a list). Never raises.

    Review R3-3 (Group 54): only a RequestException was caught, so a 200 whose body
    wasn't JSON raised ValueError out of the migration (and an entry that wasn't an
    object, AttributeError). On a rebuild that failed after its DELETE, that came
    before every snapshotted value was printed, and either way it stopped
    setup_fields before every field set up after the migration, on every deploy.

    Group 68.11: one read of the list (_read_field_list), never the run's kept copy,
    so a migration always reads afresh."""
    rows, why = _read_field_list(entity_type)
    if why:
        return None, why
    for f in rows:
        if f.get("key") == key:
            return f, None
    return None, None


def _get_field_definition(entity_type, key):
    """Return the current Spoolman field definition for entity_type/key,
    or None if absent / unreadable (`_read_field_definition` tells the two
    apart). Used by migrations to decide whether a value-preserving rebuild
    is needed."""
    return _read_field_definition(entity_type, key)[0]


def _as_text_wire(raw):
    """A stored extra value as a `text` field's wire form (a JSON string), or None
    when there is nothing to keep (JSON null, a blank).

    Spoolman stores and answers every extra value as JSON text and checks each
    write against the field's type, so a rebuild to `text` must restore values
    the new type takes: an integer field's `2` sent back as it was is refused
    ("Value is not a string."). Every value is put in this form before anything
    is deleted (Group 54.4):
      - a JSON string stays as it is ('"2"');
      - any other JSON (a number, a bool, a list) becomes its own JSON text as a
        string: '2' -> '"2"', 'true' -> '"true"', never Python's "True";
      - text that isn't JSON (a value from before Spoolman checked) becomes that
        text as a string: 'slot 2' -> '"slot 2"';
      - JSON null, '' and a blank string are skipped.
    """
    if raw is None:
        return None
    if not isinstance(raw, str):
        # Spoolman answers wire text; a parsed value goes back to it first.
        try:
            raw = json.dumps(raw)
        except (TypeError, ValueError):
            raw = str(raw)
    text = raw.strip()
    if not text:
        return None
    try:
        decoded = json.loads(text)
    except ValueError:
        return json.dumps(text)
    if decoded is None:
        return None
    if isinstance(decoded, str):
        return text if decoded.strip() else None
    return json.dumps(text)


def _spool_place(record):
    """Where a spool record says it is, '' for nowhere."""
    return str(record.get("location") or "").strip()


def _read_spool(url):
    """GET one spool: (record, None), (None, "gone") for a 404, or (None, why)."""
    try:
        r = requests.get(url, timeout=10)
    except requests.RequestException as e:
        return None, str(e)
    if r.status_code == 404:
        return None, "gone"
    if r.status_code != 200:
        return None, f"HTTP {r.status_code} {str(r.text)[:200]}"
    try:
        record = r.json()
    except ValueError:
        return None, "its answer wasn't JSON"
    if not isinstance(record, dict) or record.get("id") is None:
        return None, "its answer wasn't a spool"
    return record, None


def _print_slot_values(snapshot, sids):
    """One line per spool: its id, its slot value and where it was, so a value
    Spoolman no longer holds can be put back by hand."""
    for sid in sids:
        snap = snapshot[sid]
        print(f"      #{sid}: {json.loads(snap['value'])} (at {snap['location'] or 'no location'})")


def _plain_value(raw):
    """A stored extra as a person reads it (Group 68.9): the value a text field's wire form
    holds ('"4"' is 4), and a blank as the word blank."""
    value = raw
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
        except ValueError:
            value = raw
    if value is None or value == "":
        return "blank"
    return str(value)


def _restore_container_slot(sid, snap):
    """Put one snapshotted value back through a fresh read-merge-write of the
    spool's whole `extra`. Answers 'restored', 'kept', 'gone' or 'failed'.

    The read is the last look before the write. FCC keeps running through the
    deploy, so a spool may have changed since the snapshot: a spool deleted since
    is 'gone'; one that holds a `container_slot` again (FCC wrote it since the
    rebuild, a blank included, since a move to a place with no slot writes "")
    or that is somewhere else now is left as it is ('kept'); one that can't be
    read is sent nothing ('failed'), never a partial `extra`. A whole `extra`,
    as spoolman_api.update_spool sends it, because a Spoolman before 0.22
    replaced a spool's whole `extra` with a PATCH's."""
    value, was_at = snap["value"], snap["location"]
    url = f"{SPOOLMAN_IP}/api/v1/spool/{sid}"
    record, why = _read_spool(url)
    if why == "gone":
        print(f"   ℹ️ Spool #{sid} was deleted since the snapshot; nothing to restore.")
        return "gone"
    if record is None:
        print(f"   ⚠️ Couldn't read spool #{sid} again ({why}), so nothing was sent for it.")
        return "failed"
    extra = record.get("extra")
    if not isinstance(extra, dict):
        extra = {}
    if "container_slot" in extra:
        print(f"   ℹ️ Spool #{sid} was given a slot value since the rebuild "
              f"({_plain_value(extra.get('container_slot'))}); kept that one.")
        return "kept"
    now_at = _spool_place(record)
    if now_at != was_at:
        print(f"   ℹ️ Spool #{sid} moved since the snapshot ({was_at or 'no location'} -> "
              f"{now_at or 'no location'}), so its old slot no longer applies; left it as it is.")
        return "kept"
    body = {"extra": {**{k: v for k, v in extra.items() if v is not None}, "container_slot": value}}
    try:
        r = requests.patch(url, json=body, timeout=10)
        if r.ok:
            return "restored"
        why = f"{r.status_code} {str(r.text)[:200]}"
    except requests.RequestException as e:
        why = str(e)
    # A write that timed out may still have landed (it is a READ timeout): look again
    # before calling it failed.
    again, _ = _read_spool(url)
    if again is not None and isinstance(again.get("extra"), dict) \
            and again["extra"].get("container_slot") == value:
        return "restored"
    print(f"   ⚠️ Failed to restore container_slot on spool #{sid}: {why}")
    return "failed"


def migrate_container_slot_to_text():
    """Guarded one-time migration: ensure `spool.container_slot` is `text` type.

    History: setup_fields.py used to call
        create_field("spool", "container_slot", ..., force_reset=True)
    on every deploy. Spoolman's field DELETE wipes the stored value on
    every spool; deploys therefore reset slot assignments unintentionally
    (Item 5 in Feature-Buglist — confirmed 2026-04-26).

    This replacement runs the destructive rebuild ONLY when the field's
    current type is something other than `text`, and snapshots+restores
    every spool's value so the rebuild is value-preserving.

    Idempotent on subsequent deploys (no-op when type is already `text`).

    The template for any type migration (Group 54.4). FCC is still running
    while update.sh runs this, so:
      0. read the field list without ever raising (`_read_field_definition`):
         one that can't be read skips the migration with nothing written, and
         says so, so the rest of setup_fields still runs (review R3-3);
      1. snapshot every spool, archived ones too (the list leaves them out
         unless asked), with where each one is;
      2. put every value in the new type's wire form (`_as_text_wire`) before
         anything is deleted;
      3. delete and re-create the field (this drops the value on every record);
      4. restore each spool through a fresh read and a write of its whole
         `extra` (`_restore_container_slot`), leaving alone a spool that
         changed since;
      5. print the counts, and every value not restored for a failure, so it
         can be put back by hand (the deploy's Spoolman backup is the other way
         back).
    Plain `requests` only: importing the inventory-hub spoolman_api module would
    pull in Flask and FCC's state.
    """
    print("\n--- Container Slot Type Migration ---")
    field, why = _read_field_definition("spool", "container_slot")

    if why:
        # Nothing read, nothing written: the next deploy checks again (review R3-3).
        print(f"   ⚠️ Couldn't read Spoolman's spool field list ({why}); skipping the"
              f" container_slot migration this run, with nothing changed.")
        _problem(f"container_slot's type wasn't checked: Spoolman's spool field list couldn't be read "
                 f"({why}). Nothing was changed; the next update checks again.")
        return

    if field is None:
        # Field doesn't exist yet — the regular create_field call below
        # will set it up correctly. Nothing to migrate.
        print("   ℹ️ container_slot field not present yet; skipping migration.")
        return

    current_type = field.get("field_type")
    if current_type == "text":
        print("   ✅ container_slot already type=text; no migration needed.")
        return

    print(f"   ⚠️ container_slot is type={current_type!r}; running value-preserving rebuild.")

    # 1. Snapshot every spool's value, archived spools included, each already in
    #    the new type's wire form (2), with where the spool was.
    snapshot = {}  # sid -> {"value": text wire form, "location": place}
    try:
        resp = requests.get(f"{SPOOLMAN_IP}/api/v1/spool", params={"allow_archived": "true"}, timeout=15)
        if resp.status_code != 200:
            print(f"   ❌ Could not list spools for snapshot ({resp.status_code}); aborting migration.")
            _problem(f"container_slot is still type {current_type!r}: its migration couldn't list the spools "
                     f"(HTTP {resp.status_code}), so it changed nothing.")
            return
        rows = resp.json()
    except (requests.RequestException, ValueError) as e:
        print(f"   ❌ Snapshot failed: {e}; aborting migration.")
        _problem(f"container_slot is still type {current_type!r}: its migration couldn't list the spools "
                 f"({_short(e)}), so it changed nothing.")
        return
    if not isinstance(rows, list):
        print("   ❌ Spoolman's spool list wasn't a list; aborting migration.")
        _problem(f"container_slot is still type {current_type!r}: Spoolman's spool list wasn't a list, "
                 f"so its migration changed nothing.")
        return
    for sp in rows:
        if not isinstance(sp, dict) or sp.get("id") is None:
            continue
        extra = sp.get("extra")
        if not isinstance(extra, dict):
            continue
        value = _as_text_wire(extra.get("container_slot"))
        if value is not None:
            snapshot[sp["id"]] = {"value": value, "location": _spool_place(sp)}
    print(f"   📸 Snapshotted {len(snapshot)} spool container_slot values (archived spools too), each as text.")

    # 3. Force-reset the field schema (this wipes values on Spoolman's side).
    try:
        create_field("spool", "container_slot", "Container / MMU Slot", "text",
                     force_reset=True, error_check=True)
    except Exception as e:
        print(f"   ❌ Field rebuild failed: {e}")
        after, why = _read_field_definition("spool", "container_slot")
        if why:
            print(f"   ⚠️ Couldn't read Spoolman's spool field list again ({why}).")
        if after is not None and after.get("field_type") == current_type:
            print("   ℹ️ The old field is still there, so every value is still in Spoolman; nothing to put back.")
        elif snapshot:
            print("   ❌ Spoolman may no longer hold these values, and none was restored. Put them back by hand,"
                  " or restore the Spoolman backup the deploy took:")
            _print_slot_values(snapshot, list(snapshot))
            _problem(f"container_slot's rebuild failed, and Spoolman may no longer hold {len(snapshot)} "
                     f"spools' slot values: they are listed above, to put back by hand or from the backup "
                     f"the update took.")
        return

    # 4. Restore each snapshotted value through a fresh read-merge-write.
    counts = {"restored": 0, "kept": 0, "gone": 0, "failed": 0}
    failed = []
    for sid, snap in snapshot.items():
        outcome = _restore_container_slot(sid, snap)
        counts[outcome] += 1
        if outcome == "failed":
            failed.append(sid)
    mark = "⚠️" if failed else "✅"
    print(f"   {mark} Migration complete: {counts['restored']} restored, {counts['kept']} kept, "
          f"{counts['gone']} gone, {counts['failed']} failed.")
    # 5. Every value a failure kept from coming back.
    if failed:
        print("   ❌ Spoolman no longer holds these values. Put them back by hand, or restore the"
              " Spoolman backup the deploy took:")
        _print_slot_values(snapshot, failed)
        _problem(f"container_slot's migration couldn't put back {len(failed)} spools' slot values: they are "
                 f"listed above, to put back by hand or from the backup the update took.")


# --- CHOICE EXTRACTOR ---
def get_clean_choices(csv_path, column_name):
    choices = set()
    if not csv_path or not os.path.exists(csv_path): return list(choices)
    try:
        with open(csv_path, 'r', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            for row in reader:
                val = row.get(column_name)
                if isinstance(val, str) and val.strip():
                    for p in val.split(','):
                        clean = p.strip()
                        if clean: choices.add(clean)
    except Exception as e: print(f"⚠️ Error reading {csv_path}: {e}")
    return list(choices)

# ==========================================
# MAIN EXECUTION
# ==========================================

LISTS_CSV = find_file(LISTS_FILENAME)
FILAMENT_CSV = find_file(FILAMENT_FILENAME)

print("\n--- Gathering Choices ---")
# Filament Attributes
attrs = set()
attrs.update(get_clean_choices(LISTS_CSV, "Filament Attributes"))
attrs.update(get_clean_choices(FILAMENT_CSV, "Filament Attributes"))
generated_attrs = ["Carbon Fiber", "Glass Fiber", "Glitter", "Marble", "Glow", "Gradient"]
attrs.update(generated_attrs)

# L37 fix (2026-06-05): never SEED a choice that the app's startup cleanup
# (spoolman_api.ensure_filament_attributes_cleaned) is configured to DELETE.
# create_field() below MERGES the requested choices with the field's EXISTING
# choices and POSTs the union, so re-seeding a delete-target makes the deploy
# (which re-adds it) and the next boot (which strips it) fight on every single
# deploy — the "🧹 removed ['Wood'] (180 restored)" line Derek saw on every boot,
# plus a full DELETE+recreate+restore of all filaments each time. Stripping here
# guards ALL seed sources at once: generated_attrs above AND the two source CSVs
# (lines 286-287, which aren't in the repo). KEEP IN SYNC with
# spoolman_api.FILAMENT_ATTRIBUTES_DELETE_CHOICES (the canonical remover — do not
# delete from that set instead, it must stay to self-heal any stray re-seed).
RETIRED_FILAMENT_ATTRS = {"Carbon-Fiber", "Tran", "Transparent; High-Speed", "Wood", "F"}
attrs -= RETIRED_FILAMENT_ATTRS

# Shore Hardness & Profiles
shores = set()
shores.update(get_clean_choices(LISTS_CSV, "TPU Shore"))
shores.update(get_clean_choices(FILAMENT_CSV, "TPU Shore"))

profiles = set()
profiles.update(get_clean_choices(LISTS_CSV, "Filament Profile"))
profiles.update(get_clean_choices(FILAMENT_CSV, "Filament Profile"))

# Spool Types (NEW)
spool_types = set()
spool_types.update(get_clean_choices(FILAMENT_CSV, "Spool Type"))

# ==========================================
# 1. SETUP SPOOL FIELDS
# ==========================================
print("\n--- Setting up SPOOL Fields ---")
create_field("spool", "physical_source", "Physical Source", "text")
# [ALEX FIX] Register the new Ghost Slot field
create_field("spool", "physical_source_slot", "Physical Source Slot", "text")
# Breadcrumb planted by spoolman_api._auto_archive_on_empty so a later refill
# can restore the spool to its pre-archive location. System-managed; never
# user-editable. See spoolman_api.SYSTEM_MANAGED_EXTRAS.
create_field("spool", "fcc_pre_archive_location", "Pre-Archive Location (system)", "text")
# Note planted by an audit's park (logic.park_audit_missing) when a spool
# expected at an audited location wasn't found and the person said Yes to
# moving it to the virtual UNKNOWN bucket: <PLACE>:<slot>@<YYYY-MM-DD>, the slot
# possibly empty.
# System-managed; see spoolman_api.SYSTEM_MANAGED_EXTRAS. App startup self-heals
# via ensure_required_extras() too, so this entry is the canonical-rebuild path.
create_field("spool", "fcc_pre_audit_location", "Pre-Audit Location (system)", "text")
# Group 42.6: where a spool sat before it went into a single-slot box (a
# PolyDryer), so ejecting it out of the box puts it back there. System-managed
# (spoolman_api.SYSTEM_MANAGED_EXTRAS); app startup self-heals it too
# (ensure_required_extras).
create_field("spool", "fcc_pre_box_location", "Pre-Box Location (system)", "text")
create_field("spool", "needs_label_print", "Needs Label Print", "boolean")
create_field("spool", "is_refill", "Is Refill", "boolean")
create_field("spool", "spool_temp", "Temp Resistance", "text")
create_field("spool", "product_url", "Product Page Link", "text") # [ALEX FIX] New custom field
create_field("spool", "purchase_url", "Purchase Link", "text") # Spool-level purchase/re-order link

# --- FIELDS FCC RETIRED (Group 68.11: no update deletes a field any more) ---
note_retired_fields()

# --- CONTAINER SLOT (idempotent) ---
# Steady-state behavior: just ensure the field exists as `text`. The
# previous `force_reset=True` call here was the smoking gun for the
# 2026-04-26 deployment-triggered slot-loss bug — Spoolman wipes the
# stored value on every spool when a field schema is deleted. The
# migration below handles the rare type-change case in a value-
# preserving way; the create call below leaves existing values alone.
migrate_container_slot_to_text()
create_field("spool", "container_slot", "Container / MMU Slot", "text")

# Choice field for Spool Type
create_field("spool", "spool_type", "Spool Type", "choice", choices=list(spool_types), multi=False)


# ==========================================
# 2. SETUP FILAMENT FIELDS
# ==========================================
print("\n--- Setting up FILAMENT Fields ---")
create_field("filament", "filament_attributes", "Filament Attributes", "choice", choices=list(attrs), multi=True)
create_field("filament", "shore_hardness", "Shore Hardness", "choice", choices=list(shores), multi=False)
create_field("filament", "slicer_profile", "Slicer Profile", "choice", choices=list(profiles), multi=False)

filament_standards = [
    ("needs_label_print", "Needs Label Print", "boolean"),
    ("sample_printed", "Sample Printed", "boolean"),
    ("product_url", "Product Page Link", "text"),
    ("purchase_url", "Purchase Link", "text"),
    ("sheet_link", "Sheet Row Link", "text"),
    ("price_total", "Price (w/ Tax)", "text"),
    ("original_color", "Original Color", "text"),
    ("drying_temp", "Drying Temp", "text"),
    ("drying_time", "Drying Time", "text"),
    ("flush_multiplier", "Flush Multiplier", "text"),
    # Max-temp companions to Spoolman's native min/recommended nozzle+bed
    # fields. Added 2026-04-23 with the Edit Filament Wave 4 Specs tab so
    # prod/new-install deploys create them automatically and the UI's
    # number inputs have a schema to write into.
    ("nozzle_temp_max", "Nozzle Temp Max", "text"),
    ("bed_temp_max", "Bed Temp Max", "text"),
    # Multi-color filaments need to know the gradient direction.
    # Values: 'longitudinal' (length-wise) | 'coaxial' (radial).
    ("multi_color_direction", "Multi-Color Direction", "text"),
    # Excluded from Low and Out (2026-10-20): set from the ⚠️ Low stock list's 🔕
    # (stock_report.py). App startup self-heals them too
    # (spoolman_api.REQUIRED_FILAMENT_EXTRAS).
    ("fcc_stock_excluded", "Excluded From Low Stock", "text"),
    ("fcc_stock_excluded_note", "Excluded From Low Stock: Note", "text"),
    ("fcc_stock_excluded_at", "Excluded From Low Stock: Since", "text"),
]

for key, name, ftype in filament_standards:
    create_field("filament", key, name, ftype)


# ==========================================
# 3. SETUP VENDOR FIELDS
# ==========================================
print("\n--- Setting up VENDOR Fields ---")
# First vendor extras registration in the codebase. Backs the
# Manufacturer/Vendor Edit modal V1 (Group 6 — Edit Modal new panels).
# Stored as `vendor.extra.website`; surfaced in the modal as a plain text
# input. Handled the same way as the spool/filament `*_url` extras
# (text-typed, JSON-string-wrapped on the wire — see JSON_STRING_FIELDS in
# spoolman_api.py).
create_field("vendor", "website", "Vendor Website", "text")

_note_lists_unread()
_settle_unset_problems()

if not PROBLEMS:
    print("\n🎉 All Fields Configured Successfully!")
else:
    _count = "1 problem" if len(PROBLEMS) == 1 else f"{len(PROBLEMS)} problems"
    print(f"\n❌ Field setup finished with {_count}:")
    for _what in PROBLEMS:
        print(f"   - {_what}")
    if _NOT_SET_UP:
        print("   Every save that uses a field that isn't set up fails. FCC's next start says in its Activity Log"
              " which of its fields aren't set up in Spoolman.")
    if _NOT_UPDATED:
        print("   A field that couldn't be updated keeps what Spoolman had: FCC's start checks that each of its"
              " fields is there, never its type or its choices, so a new choice or type it refused is named"
              " only here.")
    # Loaded under another name (the tests), it says so and goes on; run as a script (update.sh), the
    # status tells the deploy.
    if __name__ == "__main__":
        sys.exit(1)
