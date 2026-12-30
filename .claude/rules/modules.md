---
paths:
  - "inventory-hub/app.py"
  - "inventory-hub/app_core.py"
  - "inventory-hub/startup_migrations.py"
  - "inventory-hub/routes_state_pulse.py"
---
# The backend's modules

What each backend module owns, and what a new one needs. The ones with a topic of their own are in that topic's file.

## Adding a module, a route, a stored file, a setting, a library

- **A module** lies flat in `inventory-hub/`, and starts nothing at import.
- **A route** goes into `tests/test_route_table_pin.py`.
- **A file FCC keeps** goes in `data/`, its folder read from `FCC_DATA_DIR` once at import (as `weigh_stamps.py`'s `_STORE_PATH`), or a host test run writes dev's live file; `tests/test_host_data_dir_45_9.py` lists the stores by name, so add it there. It is written through `atomic_store.replace_with_retry`, and one that can't be read is never read as empty and written over.
- **A setting every browser shares** goes in `config_schema.py` and is saved through `config_loader`. Settings' Save sends only the ones changed in that window (Group 73: sent whole, a value another browser had changed meanwhile went back). One worked out from the value it replaces (an entry of a list or a dict) hands `_write_merged_config` a function, so two changes made at once both stay (`type_badges.set_color`).
- **A library** goes in `inventory-hub/requirements.txt`: prod installs from it each time it starts. One the tests need too is in `requirements-dev.txt` at the same version.

## How app.py is put together

`app.py` (7,429 lines pre-carve) was split into flat modules at the `inventory-hub/` root. `app.py` (~370 lines) is now the orchestrator + compatibility namespace: build-version machinery + the `/` dashboard route, the startup-migration calls, one import per module (which registers its routes), a re-export block per module (so `app.<name>` keeps working for tests and cross-module callers), and the `__main__` launch block.

## app_core.py

| `app_core.py` |

The Flask `app` object + the Cache-Control after_request hook. Route modules do `from app_core import app`.

## startup_migrations.py

| `startup_migrations.py` |

The six idempotent locations.json migrations + backup prune + the re-surfaces at boot (a pending cancel review, an unfinished attribute migration's recovery snapshots, a stuck take-off's listed line, `archive_takeoff.resurface`), called from app.py at import.

## routes_locations.py

| `routes_locations.py` |

`/api/locations` synthesizer, location save/delete, spool/filament delete, merge, Merge manufacturer (Group 66.9: `GET /api/vendors/<id>/merge_options` and `POST /api/vendors/<src>/merge_into/<dst>`), undo, contents/details, the read-only `/api/loose_spools` (Group 58.4; its rule is `locations_db.loose_place_ids`, its page `inv_loose.js`), and `POST /api/unknown/archive` (Group 69.1: the Unknown list's 📦 Archive lost spools…, whose work is `logic.archive_lost_spools`; its page `inv_lost_archive.js`).

## routes_inventory.py

| `routes_inventory.py` |

Vendor CRUD (one manufacturer per name, and a vendor list FCC couldn't read answered as such: Group 66.1), read proxies, FIELD_ORDER schema cluster, wizard create/edit, `/api/spool/update`, external + global search.

## routes_scan.py

| `routes_scan.py` |

`api_identify_scan` dispatcher, buffer/clear, manage_contents, update_filament + edit-log formatter, the Prusament cluster + apply_weights + the read-only `GET /api/prusament/linked_spools` (Group 66.3: the spools a Prusament QR is linked to, by the dashboard scan's own rule, `_prusament_needles` / `_spools_linked_to`; 400 for a link that isn't a Prusament spool's, 502 with words for a spool list FCC couldn't read), the read-only `GET /api/spool/prusament_weights` (Group 66.10: the dashboard scan's weight diff for a spool as Spoolman has it now, for Edit Spool's list; 404 / 502 with words, never an empty offer), the audit's `/api/audit/park`, `/api/audit/found`, `/api/audit/needs_label`, `/api/audit/needs_label_undo` and `GET /api/audit/report`.

## routes_bindings.py

| `routes_bindings.py` |

Dryer-box bindings/slot-order, printer state/map/creds, Quick-Swap, machine toolhead_slots, and `POST /api/print_change` (Group 72: a person's answer about a spool changed mid-print; it writes only the running print's own record, `print_monitor.answer_head_change`, and a 409 says in words why nothing was recorded).

## routes_config_attrs.py

| `routes_config_attrs.py` |

L18 config GET/PUT/export/import + the location badges' colors (`/api/type_badges`, Group 71.5) + the L58 filament-attributes manager.

## routes_state_pulse.py

| `routes_state_pulse.py` |

audit_session + the audit-idle watchdog's def (`logic.check_audit_idle_timeout` does the work, the scan gate needs it too) + `/api/logs`, persistence routes (the print queue's since Group 70's review: GET `/api/state/queue` answers the list, its revision and whether FCC keeps a queue file in the `X-FCC-Queue-Rev` / `X-FCC-Queue-Kept` headers, and POST `/api/state/queue/add`, `/remove`, `/clear` and `/copies` each answer `{success, queue, rev}`; `/copies` `{key, copies}` sets how many of one queued label print, 1 to 10, a 400 in words for a count it can't take and a 404 `not_queued` with the queue for a label it doesn't hold (Group 70b.6), and `{key, add}` steps what FCC holds instead (a one-label 🖨️ pressed again adds 1: at most 10, `at_most` when it held 10 already; Group 70b.7: the queue window's − and + send -1 and 1, from -9 to 10, never 0, never below 1, `at_least` when a step down stopped there; an older page's `{key, copies}` is refused 409 `stale_page` while a job its printer took, or one FCC is unsure of, holds the label; each answer says `printing`, `printing_way`, `printing_follows`, `printing_state` and `printing_helper`: label_jobs.printing_info); the whole-list POST is an older page's; Group 70c: every queue answer carries `sets`, each queued location's view (`label_sets.views`, `sets_unread` while the locations file can't be read), `GET /api/state/queue/sets` answers them alone (503 `locations_unread`), an add whose location item names a `mode` is that location's 🖨️ press (`pressed: [{key, what, prints, added}]`), and `/copies` with `member` steps one label of a set from 0 to 10, answering `member` and `count`; since the review of the 70 series a count change on a place queued with no mode, an older page's entry that prints whole, waits while a print job holds it whole (409 `printing_whole`), and a press on a place the locations file doesn't hold is refused, 404 `gone`), pulse sections, `/api/dashboard_pulse`.

Every spool-reading section (locations, manage, printer_status, label_backlog, low_stock) shares ONE spool-list read per heartbeat (`spoolman_api.SpoolListRead`, passed as `spools=`; Group 52.1a), and the tick says how that read went in a sibling `spool_read` key (reads-1). label_backlog and low_stock share one filament-list read the same way (`spoolman_api.FilamentListRead`, `filaments=`; Group 57.2), and the buffer cards' `spools_refresh` answers from the spool list a section already read (one GET only for a spool it lacks; `logic.get_live_spools_data(ids, spools=)`, Group 57.5).

## placement.py

| `placement.py` |

Group 40.1: the slot picker's read model, `build_placement_options` (box / printer / return modes) behind `GET /api/placement_options` (registered in `routes_bindings.py`). One strict Spoolman read (`spoolman_api.get_all_spools_strict`; a blip answers `read_ok: false`), residents by exact location, no printer probe. Its ⭐ calls the engine's own `logic.recommend_box_slot` / `box_slot_claims` / `slot_would_prompt`, so it is the slot a slotless move takes, except that it never stars a slot the picker greys out (the only free one: a slot bound to something that isn't a toolhead, which a slotless move still fills, with a warning). Each slot carries `occupant_state`, `blocked` (Group 40.2: the engine's ghost-guard refusals, worded for a tile) and `stores_only` (the engine's store_only rule; in return mode every slot, since Return never loads: its tile says "Stored only", Group 51.2). No routes of its own.
