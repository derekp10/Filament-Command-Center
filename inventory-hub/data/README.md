# `inventory-hub/data/` — runtime state

Everything in this directory (except this README and `locations.json.example`)
is **runtime state owned by a live install**. Files here are written by the
running app and must never be committed to the repo.

## Why this exists

During feature development, contributors kept accidentally committing
updated `locations.json` files into the repo. Every `git pull` on a
production install then overwrote the live bindings, occasionally clobbered
`container_slot` values on real spools, and caused cascading "dryerbox
weirdness" reports. The containing repo is a single source tree shared
between dev and prod, so there's no second mount point protecting prod.

Moving runtime state under `data/` lets one `.gitignore` rule blanket-ignore
everything here except the intentional seed + this doc, which is a stronger
guarantee than trying to remember to ignore individual files.

## Files you'll see here at runtime

| File | What it holds | Written by |
|---|---|---|
| `locations.json` | Every location: each Dryer Box's `extra.slot_targets` (which head each slot feeds) and slot order, and each Printer's `toolheads` | `locations_db.py`, whenever a location is added, edited or deleted, or a box's feeds or slot order change |
| `locations.json.pre-*-migration-<date>-<time>.bak` | A copy of `locations.json` from just before a start-up migration changed it; the newest 5 `locations.json.pre-*.bak` are kept | `startup_migrations.py` |
| `pending_cancel_deducts.json` | The 🛑 print reviews waiting for an answer | `cancel_review_store.py` |
| `pending_cancel_fetches.json` | Prints whose file FCC still has to download before it can charge them | `cancel_fetch_store.py` |
| `print_deduct_ledger.json` | The print jobs already charged, so none is charged twice | `print_deduct_ledger.py` |
| `print_tracker_latch.json` | What FCC knows about each printer's current print, kept through a restart | `print_tracker_store.py` |
| `pending_archive_takeoffs.json` | Spools archived at their place that FCC couldn't take off yet | `archive_takeoff.py` |
| `weigh_stamps.json` | FCC's last weighing of each spool, and its recent charges | `weigh_stamps.py` |
| `print_queue.json` | The labels in the 🛒 print queue, the same in every browser and kept through a restart | `print_queue_store.py`, at each change to the queue and each 📄 Send |
| `<store>.unreadable-<time>` (or `-<time>-<n>`) | A store file FCC couldn't read (`weigh_stamps.json`, `pending_archive_takeoffs.json` or `print_queue.json`), set aside before FCC started a new one. What it holds is lost to FCC until a person puts it back by hand: read it, fix it, and copy what is still needed into the new file while FCC is stopped | the store that couldn't read it |
| `attr_hidden_choices.json` | The filament tags hidden in Settings | `attr_migration.py` |
| `attr_recovery_<stamp>.json` | Every filament's tags, saved before a tag rebuild; deleted once it finishes | `attr_migration.py` |
| `config.json.bak` | The last settings that loaded, in the container (where `config.json` is mounted at `/`) | `config_loader.py` |

On dev you may also see backups that a dev tool or a fix made by hand left
(`*.pre-<what>-<date>-<time>.bak`), and the print captures one test reads
(`val_*.gcode`, `tests/test_deduct_accuracy_56.py`).

None of these should ever appear in `git status` as "modified" or "new."
The root `.gitignore` has the pattern:

```
inventory-hub/data/*
!inventory-hub/data/README.md
!inventory-hub/data/locations.json.example
```

If you see one of these files being staged for commit, something went
wrong — probably a .gitignore line got removed. The pre-commit hook
in `.githooks/pre-commit` will also refuse commits under this directory
for the same reason, if you've opted into `core.hooksPath .githooks`.

## Bootstrap / migration

- **Fresh install** (no `locations.json`, no CSV): `load_locations_list()`
  returns `[]`. First location add creates `data/locations.json`.
- **Install with legacy CSV**: `_ensure_json_migration()` reads
  `3D Print Supplies - Locations.csv` and writes `data/locations.json`,
  then renames the CSV to `_BACKUP.csv`.
- **Install upgrading from pre-`data/` layout**: `_ensure_runtime_migration()`
  moves `inventory-hub/locations.json` → `inventory-hub/data/locations.json`
  on first boot after the update. Logs a single "📦 Migrated runtime state"
  line so the operator can confirm.

## Seed file

`locations.json.example` is made-up data: a workshop and an office, with one
row for each location Type the location editor offers (Room, Virtual Room,
Wall Shelf, Row, Section, Shelf, Cart, Sliding Drawer, Storage, Dryer Box,
Printer, Tool Head, MMU Slot and No MMU Direct Load). Every row has its
`parent_id`. Three printers show the three kinds of head: Tool Heads, MMU
Slots and a No MMU Direct Load, each listed in its Printer's `toolheads`
with its position. A four-slot Dryer Box feeds two heads and an MMU slot
through `extra.slot_targets` (its slot 4 is unbound: staging only), and a
one-spool Dryer Box is bound to nothing until its spool is loaded. Each
place's id starts with its parent's (`WORKSHOP-SH1` in `WORKSHOP`, the
heads `PRINTER1-1` and `PRINTER1-2` on `PRINTER1`), as the location editor's
Add-child names them: a place's window lists the spools whose place's id
starts with its own, so a Room shows the spools on its shelves and boxes,
and a Printer those on its heads. It holds no printer logins
(`printer_creds`): add each printer's address and API key in Settings,
under 🔌 Printer Connections. Copy it as `locations.json` to start a fresh
install with a tree to edit, instead of building one up from nothing.
