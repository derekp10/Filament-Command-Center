# Filament Command Center (FCC)

FCC keeps track of Derek's 3D-printer filament: which spool is where, what each print used, weights, labels, audits. A Flask backend (`inventory-hub/`), pages in plain JavaScript, Spoolman as the database of spools, PrusaLink to read the printers. A hobby project in a public repo.

**This is the short file. The rules of each part of FCC are in `.claude/rules/`, one file a topic. Before you read or change a part's code, read its file, whole.** Read each with the Read tool, one at a time: two in one `cat` are more than the Bash tool shows, and only the first 2 KB come back. They hold Derek's decisions and bugs already paid for, and most of it can't be seen in the code. A helper (subagent) needs them too: name the files in its prompt. A new rule goes in its topic's file, in as few words as it takes, and the story behind it in `completed-archive.md`; only what holds everywhere goes here.

## Working on it? Read this first

| Working on | Read `.claude/rules/…` | Its code |
|---|---|---|
| Dev's set-up, its copy of prod's data, a deploy and what it says, a script run by hand | `dev-and-prod.md` | `docker-compose.yml`, `prod_guard.py`, `update.sh`, `setup-and-rebuild/`, `utilities/` |
| Writing, running or mending tests | `testing.md` | `tests/`, `conftest.py` |
| One of the five source checks (canaries), when it is red or watches what you add | `testing-canaries.md` | their five test files |
| Moving a spool from the page: a question, the slot picker, a scanned place | `moves.md` | `slot_picker.js`, `inv_cmd.js`, `placement.py`, `routes_scan.py`, `inv_core.js` |
| What a move, an eject, Return or Undo writes | `moves-and-undo-writes.md` | `logic.py`, `routes_bindings.py` |
| The location list and its editor: an ID, a Type, a badge; the locations file; deleting a location | `locations.md` | `locations_db.py`, `routes_locations.py`, `inv_loc_mgr.js`, `type_badges.py`, `inv_type_colors.js` |
| Dryer boxes, what a slot feeds, the Quick-Swap grid | `boxes-and-feeds.md` | `locations_db.py`, `routes_bindings.py`, `inv_loc_mgr.js`, `inv_quickswap.js` |
| An audit's rules, Done, its Undo, Unknown and lost spools | `audit.md` | `logic.py`, `routes_scan.py`, `inv_lost_archive.js` |
| The audit's panel, Find a spool, its report | `audit-page.md` | `inv_cmd.js`, `inv_audit_find.js` |
| Weighing, archiving, refilling, `/api/spool/update` | `weigh-and-archive.md` | `routes_inventory.py`, `archive_takeoff.py`, `weigh_stamps.py`, `inv_weigh_out.js` |
| A box a weight is typed into | `weight-boxes.md` | `weight_entry.js`, `weight_utils.js`, `empty_weight_field.js` |
| The Add / Edit wizard, Edit Filament, the search panel | `wizard-and-edit-filament.md` | `inv_wizard.js`, `inv_details.js`, `inv_search.js` |
| What Edit Spool saves | `edit-spool-save.md` | `routes_inventory.py`, `inv_wizard.js` |
| Prusament QR codes and values, filament densities | `prusament.md` | `routes_scan.py`, `external_parsers.py`, `density_table.py`, `inv_wizard.js` |
| Manufacturers (Spoolman's vendors) | `manufacturers.md` | `inv_vendor_merge.js`, `routes_locations.py`, `routes_inventory.py` |
| What a label says, "needs a new label" and the Label Backlog, the CSV files, a 🖨️ button on any window | `labels.md` | `labels_csv.py`, `routes_print_queue.py`, `inv_backlog.js`, `inv_queue.js` |
| The print queue and its window, a place's labels | `print-queue.md` | `print_queue_store.py`, `label_sets.py`, `inv_print_queue.js`, `inv_place_labels.js`, `inv_label_sets.js` |
| Print jobs, drawing a label, the printer's own commands | `label-printing.md` | `label_jobs.py`, `routes_label_jobs.py`, `label_render.py`, `label_raster.py`, `inv_label_print.js` |
| The label helper on the PC | `label-helper.md` | `label_helper/`, `label_helper_files.py` |
| What a print is charged, how a cancelled one is measured, a toolhead's Position; watching the printers | `print-charges.md` | `print_deduct.py`, `print_monitor.py`, `prusalink_api.py`, `bgcode_decode.py` |
| A spool changed or weighed in the middle of a print, FCC's question about it, a print charged with no card | `mid-print-changes.md` | `print_monitor.py`, `print_deduct.py` |
| The 🛑 print review card | `print-review-card.md` | `cancel_review.js`, `print_deduct.py` |
| Any write to Spoolman | `spoolman-writes.md`, and the write's own section (below) | `spoolman_api.py` |
| FCC's extra fields in Spoolman, attribute tags | `spoolman-fields.md` | `setup_fields.py`, `attr_migration.py`, `routes_config_attrs.py` |
| Low stock | `low-stock.md` | `stock_report.py`, `inv_stock.js` |
| A window, question or confirm; a double click | `overlays-and-questions.md` | `overlay_mount.js`, `inv_core.js` |
| A key, a scan, a shortcut, a window's help, a QR code on the screen, the README and its pictures | `keys-scanner-and-help.md` | `scripts.html`, `shortcuts_registry.js`, `help_texts.js` |
| Colors, contrast, text sizes, the title bar, Printer Status, a browser's own setting | `look-and-text.md` | `global.css`, `inv_printer_status.js`, `titlebar_fit.js`, `text_size.js` |
| A toast, an Activity Log line, a read that can fail, outside text on the page | `log-toasts-and-reads.md` | `state.py`, `ui_builder.js`, `inv_core.js` |
| A new backend module, route, stored file or library; a setting every browser shares (`config.json`); FCC's start | `modules.md` | `app.py`, `startup_migrations.py`, `routes_state_pulse.py`, `config_schema.py`, `config_loader.py` |

Most tasks touch two to four of these. `grep -n "^## " .claude/rules/*.md` lists every section, and `grep -n "^## Writes:" .claude/rules/*.md` every write FCC makes to Spoolman. A file also loads by itself when its code is opened with the Read tool, but not through `cd … && sed`, a pipe or a search, nor in another checkout: don't count on it.

## Never

- **Prod:** never write to it, and read it only on Derek's word. Prod's Spoolman is port 7912, dev's is 7913; prod's FCC dashboard is never opened. `main` is what prod runs: merge to it, or push it, only on his word for that release.
- **Real data:** the repo is public. Nothing from `.captures/`, `setup-and-rebuild/seeds/local/`, `inventory-hub/data/`, `config.json` or `locations.json` is committed, nor a printer's login or key, nor a picture that shows his inventory or Settings: dev's page does. The README's pictures come from `docs/readme-demo/`.
- **Tests:** a plain `pytest` run writes to dev's real inventory. Work with `--offline`. `--reset-dev` only after asking him.
- **A field of Spoolman's** is never deleted or rebuilt (`force_reset`) lightly: it wipes that value on every record (`spoolman-fields.md`).
- **The label helper** really runs on this PC: whatever starts it, or its set-up, sets both `FCC_LABEL_HELPER_UNSEEN=1` and `FCC_LABEL_HELPER_ROOT` (`label-helper.md`).
- **A test server** listens on 127.0.0.1 only.

## Dev and prod

- **Dev** runs in Docker on this PC: FCC at http://localhost:8000/, its Spoolman at http://192.168.1.29:7913/. Give commands in a Docker context (`docker exec`, `docker compose` from `inventory-hub/`). A change to a `.py` file restarts it; one that doesn't parse takes it down.
- Dev's data is a copy of prod's, so a dev id names the copy of one of Derek's real spools. A test makes its own spool (`throwaway_spool`), never uses a fixed id.
- Dev refuses prod's Spoolman (`FCC_DEV=1`) and charges no print (`FCC_PRINT_FILE_DOWNLOADS=off`).
- **Prod** is an app on Derek's TrueNAS server (the stock `python:3.11-slim` image), updated from `main` by `update.sh`. Suggestions must fit TrueNAS.
- Python 3.11 in both: no 3.12+ syntax in the backend. FilaBridge is gone since 2026-06-13; `fb_url` parameters are leftovers.

## Testing

- On this PC, from `inventory-hub/`: `"C:/Python314/python.exe" -m pytest tests/<files> -p no:cacheprovider -q --offline`. Install packages with that same Python (`-m pip`).
- The whole offline suite takes 20 minutes or more: in the background, and with the browser tests on dev before a change to the page is merged.
- A new test must fail on the old code. A red in a BUSY RUN is run again on its own before it is believed.
- Node must be on PATH. Never edit files under a running test's checkout.

## Rules that hold everywhere

**The backend**
- Modules lie flat in `inventory-hub/`; `app.py` only puts them together. Call another module's function by its module (`spoolman_api.update_spool(...)`), never `from spoolman_api import …`: tests replace it there. Nothing starts a thread at import. A route added or removed changes `tests/test_route_table_pin.py`; a file FCC keeps in `data/` takes its folder from `FCC_DATA_DIR`.
- **Every write to Spoolman goes through `spoolman_api`'s helpers.** An extra is merged by them, never sent by hand; it is cleared with `DELETE_EXTRA_SENTINEL`, never by leaving it out. A refused write is said, in `spoolman_api.refusal_words`. A write whose answer was lost may have landed: read it back before calling it failed. A new write is registered in `tests/test_spoolman_write_sites.py` and gets a "Writes:" section in its topic's file. One that changes a spool's weight holds the spool's lock, and archives it at 0 g: `weigh-and-archive.md` first.
- **Read strictly before writing.** A read that failed is "couldn't read", never empty, None or 0, on the page as in the backend. `get_all_spools()`, `get_spools_at_location()` and `load_locations_list()` answer `[]` for one: `spoolman-writes.md` names the strict ones, and what Spoolman does that you wouldn't expect.
- An Activity Log message is HTML: outside text in it goes through `state.esc(...)`.
- **One slot holds one spool.** A spool's place changes only through `logic.py`'s moves. A move takes no spool off a printing toolhead, and loads no box slot's toolhead over a spool from elsewhere, unless the person was asked; on an idle printer a toolhead's own label does swap them.
- A place's list of spools also holds the ones loaded from it onto a toolhead (`is_ghost`) and the ones in places inside it. A write over a place takes only those whose own `location` it is.

**The page**
- A window over another goes through `window.mountOverlay()`, never a `Swal.fire()` inside a Swal; `#confirmModal`, `#safetyModal` and `#actionModal` only through `requestConfirmation`, `promptSafety` and `promptAction`. A question holds scans while it is up (`window.fccHoldScans`), or closes for one.
- **A scanner is a keyboard.** Before acting on an Enter ask `window.enterIsAScan()`, before taking a character `window.scanIsArriving()`; a box a label may be scanned into has `installFieldScanCapture`, a box for a weight the class `fcc-weight-box` instead.
- **A double click's second press** lands on what a closing window uncovers. A window that goes as the press is handled shields it by itself; one that goes once FCC has answered calls `window.fccShieldNextPress()`, and a question's yes waits (`window.armedClick`). A window that opens on a button that prints or writes ignores the key that opened it (`window.fccQuietKey`).
- Outside text goes into HTML through `window.escHtml`, and into an inline handler through `SpoolCardBuilder.jsArg`.
- **A form sends only what the person changed,** and a clear only for a box they emptied. A save with no answer says FCC can't tell, never "not saved".
- A spool's QR on the screen is `window.fccSpoolCardQr(id)`, never `ID:<id>`: that says its printed label was read.
- Every scan's outcome is said in a toast and in the Activity Log. An error's toast stays 7 seconds.
- What the server keeps, a window shows as the server has it, and an older answer never paints over a newer one.

## Derek's standing orders

- **Readable contrast in everything new** (4.5:1, held by `tests/test_contrast_guard.py`). Never restyle FCC to a new look without showing him a sample first.
- **The keyboard works in everything new:** arrows, Enter, Escape, the first box focused; a new shortcut goes through `window.registerShortcut`.
- **Text uses the named sizes** (`--fcc-fs-small`, `--fcc-fs-label`, `--fcc-fs-row`), never one typed by hand; a width or height that holds text is in `rem`.
- **What a user reads has plain words and made-up examples** ("SHELF-1", "#42"), never his own places, printers or spools. US "color".
- **A spool is named with its color swatch, number and name,** never the number alone, wherever FCC names one (`log-toasts-and-reads.md`).
- A control is a real button, never an underlined link in a line of text. A "📷 Scan to …" code sits under its button.
- A question whose yes is hard to undo opens on its safe answer.
- A window with help gets its words changed with its buttons (`help_texts.js`).

## Multi-agent Workflow budget

**Before launching a multi-agent `Workflow`:** state the agent count + rough cost
first. **Batch the verify stage** — never one agent per finding (that is what blew
a usage window on 2026-08-02: 55 findings → 55 verifiers; re-running the same
review at 14 findings/agent cost 710K tokens instead of 4.4M, with zero agent
errors and *more* usable signal). If the fan-out is large and the current usage
window is unknown, ask for quota / reset time / work-headroom before starting.

This subscription is shared with Derek's **paid work** (a separate machine and
workspace — everything in this repo is a hobby project), so an oversized burst
here can block real work. Quality is NOT the thing to cut: keep the effort and
the rigor, shape the fan-out better and defer optional depth to an idle window.
Night/scheduled work must never sit on the critical path, and scheduled agents
start with zero context so they need self-contained instructions. Pay-as-you-go
credits exist but are a **last resort** — propose and discuss, never assume.

## Working Groups (Batched Tasks)

Tasks from `Feature-Buglist.md` are organized into batched working groups for efficient execution. Each group bundles related items that share code surfaces.

- **Index:** `docs/agent_docs/working-groups.md` — status table, recommended order, usage instructions.
- **Task files:** `docs/agent_docs/tasks/<number>-*.md` — self-contained specs per group.
- **Commands:** `/project:work-group <N>` to start a group, `/project:finish-group` to wrap up, `/project:refresh-groups` to re-analyze the buglist after adding new items.
- **Reviews work from `docs/agent_docs/review-checklist.md`** (2026-11-03): the lenses that found real bugs in Groups 50, 57, 58 and 61, so a review from a new chat starts with them. They are: a scanner is a keyboard; a double click's second press; stacked overlays; real runs and old-code proofs; honest reads and writes; ordering and staleness; spools and places; what a person reads; the repo's own rules; a program on a person's PC. Add a lens there when a review finds a new class of bug.
- **Branches: delete at merge (Derek, 2026-10-29).** Whatever merges a branch into `dev` (a group, a bundle, a fix, a hotfix's forward-merge, a sub-branch into its group's branch) deletes it in the same step, here and on GitHub, where it was pushed as a backup: `git push origin dev` first, then `git branch -d <name>` and `git push origin --delete <name>`, each name written out in the command (auto mode refuses a delete whose names it can't see, such as names read from a file). Nothing else is recorded: the merge keeps the branch's commits (`git branch <name> <sha>` brings one back). A branch kept unmerged gets one line under "Branches kept" in `docs/agent_docs/working-groups.md` (why, and until when), and the commit that takes the line out says why it went. `/project:work-group` starts by deleting any work branch that `git branch --merged dev` or `git branch -r --merged origin/dev` still lists. Derek: *"We should probably try and stay more on top of cleaning up git and local when we are done with a branch. So we don't end up spending large amount of time and tokens researching if anything is unresolved"* (35 merged branches had piled up by 2026-10-29, and checking them took two agents).

### ⏸️ The PENDING DEREK section — always surface it

`Feature-Buglist.md` opens with a **`## ⏸️ PENDING DEREK`** section: work that is blocked only on Derek doing something by hand (a hands-on test pass, capturing an artefact, a cleanup decision), never on code. It was carved out on 2026-10-08 so manual testing could stop gating releases — ~100 commits of fixes, several of them data-loss fixes, had been held behind one feature Derek didn't want to test.

**Whenever you read `Feature-Buglist.md` for pending work, what to do next, or what's outstanding, list these items too** — even when the question was about something else. Derek's standing ask (2026-10-08): *"I'd still like to have them come up anytime I have you look at the Feature-Buglist.md for any pending work or what not. I'll eventually get around to doing it. Just don't know when."* `grep "PENDING DEREK" Feature-Buglist.md` finds them.

Two rules that keep the carve-out honest:
- **Nothing in that section may block a release.** If something there turns out to gate shipping, that is a bug in the plan — decouple it (a feature flag is the established move; see `fcc.bulkMove.enabled`) rather than re-blocking the release on Derek.
- **Don't nag.** Surface them as a short list with current state, not a to-do lecture. He knows; he'll get to it.
