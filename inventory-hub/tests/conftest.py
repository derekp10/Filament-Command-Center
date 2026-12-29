"""
Shared pytest fixtures for the Filament Command Center test suite.

Usage:
- `page` (from pytest-playwright) is enhanced with a 1600x1300 viewport.
- `api_base_url` / `page_base_url` resolve from INVENTORY_HUB_URL env
  (default: http://localhost:8000) so tests can run against any environment.
- `seed_dryer_box`, `snapshot`, `scan` cover common setup/teardown patterns
  used across the E2E suite.
- Every page a test gets from the `context` fixture has a scan buffer of its
  own that starts empty (Group 68.7), so it never reads or writes dev's shared
  one unless the test is marked `shared_buffer`; a context a test makes itself
  calls `own_the_buffer` (tests/test_shared_buffer_68_7.py holds every test to
  both), and since the check of the end check's fixes every context is owned
  at its birth all the same (`_own_every_context_at_birth`), so a page that
  check can't see is owned too, a request a test sends that would write
  dev's buffer is refused unsent (`DevBufferWrite`), and a route handler that
  passes its page's buffer request on to dev reaches the page's own buffer
  instead, and fails its test (`_no_buffer_request_passed_on`).

Fixtures keep existing tests working unchanged — they only take effect when
imported or requested explicitly.
"""
from __future__ import annotations

import datetime
import os
import subprocess
import sys
import time
import typing
import uuid
import warnings
from urllib.parse import urlsplit

import pytest
import requests

# Make the inventory-hub app modules importable from tests.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# ---------------------------------------------------------------------------
# Windows console UTF-8 (Group 26.2)
# ---------------------------------------------------------------------------
# The app's Activity-Log lines carry emoji (state.add_log_entry → logger via a
# `StreamHandler(sys.stdout)`; see state.py). On Windows the console defaults to
# cp1252, and under pytest's fd-level capture sys.stdout stays the real cp1252
# TextIOWrapper — so those emoji raise UnicodeEncodeError during logging emit
# and spew multi-line tracebacks that bury real test output. Reconfigure the std
# streams to UTF-8 HERE, at conftest import (before any test imports state.py, so
# its StreamHandler captures the reconfigured stream). No-op where reconfigure is
# unavailable (older streams) or the stream is already UTF-8.
for _utf8_stream in (sys.stdout, sys.stderr):
    try:
        _utf8_stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError, OSError):
        pass

# ---------------------------------------------------------------------------
# Host test runs get their own data folder (Group 45.9)
# ---------------------------------------------------------------------------
# locations_db fixes its data folder once, when it is first imported: 'data',
# relative to the working directory. app.py runs the startup migrations and the
# .bak prune against it at import (app.py:153-157), and about 140 test files
# import app, so collection alone opened dev's LIVE inventory-hub/data/
# locations.json from the host. It would have rewritten that file the day a
# branch carried a migration the container hadn't run, and deleted its oldest
# backup the day there were six. The four JSON stores and attr_migration keep
# their files in the same folder (by their module's own path), so the import
# also read dev's pending print reviews into this process's Activity Log, and a
# store write a test forgot to patch landed in dev's live files. Run from the
# repo root, the import read a stray repo-root data/ instead.
#
# FCC_DATA_DIR hands the backend a folder made for this run, outside
# inventory-hub/ (the container never sees it): a copy of dev's locations.json
# with every row's printer_creds dropped (no printer login sits in a temp
# folder, and a test that forgets to patch a printer probe can't reach a real
# printer), and no store files (nothing is re-surfaced). Dev's container and
# prod never set the variable.
#
# Set HERE, above `import state` and every other backend import. pytest imports
# this file as an initial conftest, before pytest_configure and before
# collection imports any test module, however it starts: from inventory-hub/ or
# the repo root; a directory, a file or a node id; --offline, --run-integration,
# --reset-dev, --co, --fixtures. Only a `-p` plugin or PYTEST_PLUGINS runs
# sooner (refused below when it imported the backend), and --noconftest skips
# this file altogether.
import atexit  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402

_HUB_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# Dev's live file. A test that reads it on purpose reads it by this path; no
# test writes it (the container and reset_dev.py do).
DEV_LOCATIONS_FILE = os.path.join(_HUB_DIR, "data", "locations.json")
# The backend modules that read FCC_DATA_DIR when they are imported (app, logic,
# spoolman_api and every route module import locations_db). A module that starts
# reading it goes here too.
_READS_FCC_DATA_DIR = ("locations_db", "cancel_fetch_store", "cancel_review_store",
                       "print_deduct_ledger", "print_tracker_store", "attr_migration",
                       "archive_takeoff", "weigh_stamps", "print_queue_store", "label_jobs")
_DATA_DIR_ROOT = os.path.join(tempfile.gettempdir(), "fcc-pytest-data")
_DATA_DIR_MAX_AGE_S = 24 * 3600
# What a dev locations.json that won't parse is copied as: JSON that won't parse
# either, so host code reads the copy as corrupt, as it would dev's file, and
# holding none of dev's bytes, so no login rides along.
_UNPARSEABLE_COPY = (b'["tests/conftest.py: dev data/locations.json did not parse, '
                     b'so neither does this copy"\n')


def path_is_inside(path, folder):
    """True when `path` is `folder` or anything under it. Drive-safe: never
    os.path.commonpath, which raises ValueError for paths on two Windows drives
    (Derek's TEMP is on C:, the repo on D:)."""
    p = os.path.normcase(os.path.realpath(path))
    f = os.path.normcase(os.path.realpath(folder))
    return p == f or p.startswith(f.rstrip("\\/") + os.sep)


def _prune_stale_data_dirs(root=_DATA_DIR_ROOT, max_age=_DATA_DIR_MAX_AGE_S, now=None):
    """Delete the run-* folders that killed runs left behind (their atexit never
    ran). By age alone: no run lasts a day, so a run going on beside this one
    (another chat's) is never touched. There is no process check, because on
    Windows os.kill(pid, 0) ends that process."""
    now = time.time() if now is None else now
    try:
        names = os.listdir(root)
    except OSError:
        return
    for name in names:
        path = os.path.join(root, name)
        try:
            if name.startswith("run-") and now - os.path.getmtime(path) > max_age:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


def _read_dev_locations(path=DEV_LOCATIONS_FILE, tries=5, pause_s=0.2):
    """Dev's live locations.json, parsed: ("ok", value), ("missing", None) when
    there is none (a fresh checkout, a worktree), or ("unparseable", None). A
    read that fails or doesn't parse is tried again (the container may be saving
    it). A file that can't be read at all stops the run rather than start it on
    an empty copy."""
    err = None
    for attempt in range(tries):
        try:
            with open(path, "rb") as f:
                data = f.read()
        except FileNotFoundError:
            return "missing", None
        except OSError as e:  # held by the container's os.replace this instant
            err = e
        else:
            err = None
            try:
                return "ok", json.loads(data.decode("utf-8"))  # as locations_db reads it
            except ValueError:  # a UnicodeDecodeError is one too
                pass
        if attempt + 1 < tries:
            time.sleep(pause_s)
    if err is not None:
        raise RuntimeError(f"Couldn't read {path} to copy it for this test run: {err}")
    return "unparseable", None


def seed_session_locations(data_dir, source=DEV_LOCATIONS_FILE):
    """Write the run's locations.json from dev's live file with every row's
    printer_creds dropped (locations_db.PRINTER_CREDS_KEY, named here because
    locations_db can't be imported yet). Returns what it wrote: "copied";
    "missing", `[]`, which reads as no locations, as a missing file did;
    "unparseable", JSON that won't parse either; "not a list", `[]`, which is
    how locations_db reads a root that isn't a list. Never left missing: then
    locations_db would MOVE a locations.json, or convert and rename a
    '3D Print Supplies - Locations.csv', from the folder above into this one,
    which atexit deletes."""
    kind, value = _read_dev_locations(source)
    if kind == "ok" and isinstance(value, list):
        rows = [{k: v for k, v in r.items() if k != "printer_creds"} if isinstance(r, dict) else r
                for r in value]
        body, kind = json.dumps(rows, indent=4).encode("utf-8"), "copied"
    elif kind == "ok":
        body, kind = b"[]\n", "not a list"
    elif kind == "missing":
        body = b"[]\n"
    else:
        body = _UNPARSEABLE_COPY
    path = os.path.join(data_dir, "locations.json")
    with open(path + ".tmp", "wb") as f:
        f.write(body)
    os.replace(path + ".tmp", path)
    return kind


def _make_session_data_dir():
    if path_is_inside(_DATA_DIR_ROOT, _HUB_DIR):
        raise RuntimeError(
            f"The temp folder ({tempfile.gettempdir()}) is inside {_HUB_DIR}, the folder dev's "
            "container mounts, so this run's copy of the locations data would sit where the "
            "container sees it. Point TEMP (or TMPDIR) somewhere outside inventory-hub/.")
    os.makedirs(_DATA_DIR_ROOT, exist_ok=True)
    _prune_stale_data_dirs()
    path = tempfile.mkdtemp(prefix=f"run-{os.getpid()}-", dir=_DATA_DIR_ROOT)
    # atexit, not pytest_unconfigure: it also runs after a usage error, --help,
    # a collection error, pytest.exit and Ctrl+C. A hard kill skips it, and a
    # later run's prune takes the folder.
    atexit.register(shutil.rmtree, path, ignore_errors=True)
    seed_session_locations(path)
    return path


def env_without_test_data_dir(**extra):
    """os.environ for a child process that must find its data folder its own
    way: reset_dev.py writes dev's real locations.json by absolute path and must
    never be handed this run's copy."""
    env = {k: v for k, v in os.environ.items() if k != "FCC_DATA_DIR"}
    env.update(extra)
    return env


_inherited = os.environ.get("FCC_DATA_DIR", "")
if (os.path.basename(_inherited).startswith(f"run-{os.getpid()}-")
        and os.path.isdir(_inherited)):
    # This file imported a second time in one process: the backend already
    # holds this folder, so keep it.
    FCC_TEST_DATA_DIR = _inherited
    SESSION_DATA_DIR_STARTED_WITH = None
else:
    _early = [m for m in _READS_FCC_DATA_DIR if m in sys.modules]
    if _early:
        if "app" in sys.modules:
            # app's import has already run the startup migrations and the backup
            # prune: the harm may be done by now, not merely ahead.
            _harm = ("and so was app, whose import runs the startup migrations and the backup "
                     "prune, so this run may already have migrated")
        else:
            _harm = "so this run would read and migrate"
        raise RuntimeError(
            f"{', '.join(_early)} was imported before tests/conftest.py could set "
            f"FCC_DATA_DIR (a -p plugin, or PYTEST_PLUGINS?), {_harm} whatever "
            "data/locations.json the working directory holds (from inventory-hub/: dev's "
            "live file). Import the backend inside the plugin's hooks, not at its top.")
    # Always this run's own folder: an FCC_DATA_DIR left in the shell (one naming
    # dev's real data/, say) never decides where a test run writes. A child pytest
    # (another PID) makes its own.
    FCC_TEST_DATA_DIR = _make_session_data_dir()
    os.environ["FCC_DATA_DIR"] = FCC_TEST_DATA_DIR
    # What the folder held as the run began: the copy alone, no store file.
    SESSION_DATA_DIR_STARTED_WITH = sorted(os.listdir(FCC_TEST_DATA_DIR))

# A host shell's FCC switches never reach the backend under test (the check of
# Group 68's review fixes, its critic's suspicion). The containers set FCC_DEV
# (Group 68.4) and FCC_PRINT_FILE_DOWNLOADS (68.6) in docker-compose.yml; a host
# run means neither, and a test of either sets it itself (monkeypatch.setenv).
# Left in a shell, FCC_PRINT_FILE_DOWNLOADS=off turned every print-end charge test
# red, and FCC_DEV=1 with no config.json (FCC's defaults name prod's port) made
# every get_api_urls a test doesn't stand in refuse. Taken out here, before any
# backend module reads them (both are read at each call), so a child process the
# run starts goes without them too; the run's summary says what was taken out.
HOST_SWITCHES = ("FCC_DEV", "FCC_PRINT_FILE_DOWNLOADS")
HOST_SWITCHES_TAKEN_OUT = {name: os.environ.pop(name) for name in HOST_SWITCHES
                           if name in os.environ}


def host_switch_lines(taken_out) -> list:
    """The summary's line for the switches this run took out of its shell, if any."""
    if not taken_out:
        return []
    said = ", ".join(f"{name}={value!r}" for name, value in taken_out.items())
    return [f"ℹ️ This shell set {said}: the run went without "
            f"{'it' if len(taken_out) == 1 else 'them'}. Only FCC's containers set "
            f"these, and a test of one sets it itself."]

# ---------------------------------------------------------------------------
# The host never writes the container's hub.log (Group 45, review test-infra-1)
# ---------------------------------------------------------------------------
# state.py's RotatingFileHandler('hub.log') is relative to the working
# directory, which from inventory-hub/ (the canonical run) is the dev
# container's own bind-mounted log. Before Group 45.9 it opened the file at
# import, so pytest held it open for the whole run: Windows can't rename a file
# another process holds, so the container's rollover (then at 1 MB) failed and Python's
# handler DROPPED the container's records until the host happened to rotate
# (dev's hub.log.1 and .5 with no .2-.4 between them are what those failed
# rollovers leave). Since 45.9 it opens nothing until its first log line
# (delay=True). It is still detached here, before any test module imports
# state, so host unit-test lines ("DATA LOSS in remove_choice('Doomed')") never
# land in the container's log or starve the request log's timeout count. Host
# log lines still reach stdout.
import state as _fcc_state  # noqa: E402

if _fcc_state.f_handler in _fcc_state.logger.handlers:
    _fcc_state.logger.removeHandler(_fcc_state.f_handler)
_fcc_state.f_handler.close()


DEFAULT_BASE_URL = os.environ.get("INVENTORY_HUB_URL", "http://localhost:8000")
DEFAULT_DEV_SPOOLMAN = os.environ.get("DEV_SPOOLMAN_URL", "http://192.168.1.29:7913")
BASELINE_VIEWPORT = {"width": 1600, "height": 1300}

# ---------------------------------------------------------------------------
# Never prod (Group 45 round 3; one guard since Group 68.4)
# ---------------------------------------------------------------------------
# What prod is lives in inventory-hub/prod_guard.py, which the by-hand scripts,
# the dev tools and dev's FCC ask too, loaded by its path. pytest_configure
# refuses, before collection:
#   - a DEV_SPOOLMAN_URL that names prod Spoolman: the suite writes to the
#     Spoolman that variable names (the throwaway records, the integration
#     tests, --reset-dev's reconcile), and since dev's 2026-11-13 refresh from
#     prod the two hold the same ids;
#   - an INVENTORY_HUB_URL that names prod FCC or isn't this PC: the browser
#     tests drive the FCC it names, and a test that writes goes to its data.
#     Dev's FCC is on port 8000 too, so the host must be this PC;
#   - outside --offline, a config.json whose Spoolman names prod (a missing one
#     included: FCC's defaults are prod's port). The host code under test reads
#     Spoolman's address from it, so a test that forgot a patch would write there.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _load_prod_guard():
    path = os.path.join(REPO_ROOT, "inventory-hub", "prod_guard.py")
    mod = sys.modules.get("prod_guard")
    if mod is not None and os.path.normcase(os.path.abspath(getattr(mod, "__file__", None) or "")) \
            == os.path.normcase(path):
        return mod
    import importlib.util
    spec = importlib.util.spec_from_file_location("prod_guard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sys.modules["prod_guard"] = mod
    return mod


prod_guard = _load_prod_guard()
PROD_SPOOLMAN_PORT = prod_guard.PROD_SPOOLMAN_PORT


def names_prod_spoolman(url) -> bool:
    """True when `url` names prod Spoolman, whatever the host or its spelling (a
    zero-padded port, a host name for the NAS), and when its port can't be read
    (prod_guard.names_prod_spoolman: one rule with the scripts and the dev tools)."""
    return bool(prod_guard.names_prod_spoolman(url))


def inventory_hub_url_refusal(url):
    """Why the suite won't drive the FCC at `url`, or None: it names prod FCC, or
    its host isn't this PC (localhost, 127.0.0.1, ::1)."""
    why = prod_guard.names_prod_fcc(url)
    if why:
        return "it names prod FCC (%s)" % why
    if not prod_guard.names_this_pc(url):
        return "its host isn't this PC"
    return None


def config_spoolman_url():
    """(path, Spoolman URL) as FCC's host code would read them now: the file
    config_loader.get_config_path() names, read with json.load (never
    load_config(), which writes .config_mtime), its rolling backup when the file
    won't parse, and load_config()'s defaults under both, the URL built as
    get_api_urls builds it."""
    import json as _json
    import config_loader
    cfg = {"server_ip": "127.0.0.1", "spoolman_port": 7912}
    path, _mode = config_loader.get_config_path()
    for candidate in (path, config_loader.get_config_backup_path()):
        if not os.path.exists(candidate):
            if candidate == path:
                break                      # no file: load_config() runs on its defaults
            continue
        try:
            with open(candidate, "r", encoding="utf-8") as fh:
                loaded = _json.load(fh)
        except (OSError, ValueError):
            continue                       # load_config() tries the backup next
        if isinstance(loaded, dict):
            cfg.update(loaded)
            break
    return path, "http://%s:%s" % (cfg.get("server_ip"), cfg.get("spoolman_port"))


def config_spoolman_refusal():
    """Why the suite won't run against the Spoolman config.json names, or None."""
    path, url = config_spoolman_url()
    why = prod_guard.names_prod_spoolman(url)
    if not why:
        return None
    if not os.path.exists(path):
        return ("there is no %s, so FCC's host code would use its defaults, %s (%s)"
                % (path, url, why))
    return "%s names %s for Spoolman (%s)" % (path, url, why)


# ---------------------------------------------------------------------------
# A host test never writes dev's real config.json (Group 68.9)
# ---------------------------------------------------------------------------
# config_loader.save_config writes the file config_loader.get_config_path()
# names, which on this PC is the repo root's config.json (or config.dev.json):
# dev's real, bind-mounted config. Its writer, _write_merged_config, writes the
# rolling config.json.bak beside the file first, then the file; it is the only
# path that writes either. So a test that saves without patching get_config_path
# to a temp file (as tests/test_config_save.py does) fails here, before anything
# is written: pytest.fail raises an exception no `except Exception` swallows.
REAL_CONFIG_PATHS = (os.path.join(REPO_ROOT, "config.json"),
                     os.path.join(REPO_ROOT, "config.dev.json"))


def _same_path(a, b):
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    except (TypeError, ValueError, OSError):
        return False


def real_config_write_refusal(path):
    """Why a host test may not write the config file at `path`, or None: it is
    dev's real one (REAL_CONFIG_PATHS, read at the call)."""
    for real in REAL_CONFIG_PATHS:
        if _same_path(path, real):
            return (f"this test would write {path}, dev's real config file (and its .bak beside "
                    f"it): patch config_loader.get_config_path to a temp file first, as "
                    f"tests/test_config_save.py does")
    return None


@pytest.fixture(autouse=True, scope="session")
def _never_write_the_real_config():
    """config_loader._write_merged_config, wrapped on its defining module (where
    save_config looks it up at the call): it refuses dev's real config file. A
    test that patches the writer itself gets the guard back at its teardown."""
    import config_loader
    real_writer = config_loader._write_merged_config

    def _write_merged_config_guarded(*args, **kwargs):
        path, _mode = config_loader.get_config_path()
        why = real_config_write_refusal(path)
        if why:
            pytest.fail(f"Refused (Group 68.9): {why}. Nothing was written.", pytrace=False)
        return real_writer(*args, **kwargs)

    config_loader._write_merged_config = _write_merged_config_guarded
    try:
        yield
    finally:
        config_loader._write_merged_config = real_writer

# Prefix used by every record the integration suite creates. The orphan-cleanup
# fixture relies on this exact prefix to identify records left behind by
# previous interrupted runs and the per-test teardown looks for it before
# deleting. Don't change without updating both sides.
TEST_RECORD_PREFIX = "__fcc_test_"


# ---------------------------------------------------------------------------
# Integration-test gating
# ---------------------------------------------------------------------------

def pytest_addoption(parser):
    """Add --run-integration so default `pytest` runs stay fast.

    Integration tests hit the real dev Spoolman at 192.168.1.29:7913 (or
    whatever DEV_SPOOLMAN_URL points at). Without this flag set, anything
    decorated `@pytest.mark.integration` is skipped at collection time.
    Setting RUN_INTEGRATION=1 in the environment is equivalent.
    """
    parser.addoption(
        "--run-integration",
        action="store_true",
        default=False,
        help="Run @pytest.mark.integration tests against the real dev Spoolman.",
    )
    # Group 19.1 — opt-in dev reset before a sweep. OFF by default so a
    # single-test run never triggers a docker restart / Spoolman reconcile.
    # For a FULL sweep, `pytest --reset-dev` first restores dev to the local
    # reset-dev snapshot (setup-and-rebuild/seeds/local/, made by
    # reset_dev.py --capture; setup-and-rebuild/seeds/README.md) so cross-test
    # contamination can't accumulate. See setup-and-rebuild/reset_dev.py +
    # docs/agent_docs/tasks/19-*.md.
    # 2026-08-03 — a genuinely hermetic run. The plain `pytest` invocation was
    # documented as "the offline sweep" but never was one: --run-integration
    # gates only the dev-SPOOLMAN tests, while ~55 E2E files reach the local FCC
    # container via `require_server` (which skips only when it is DOWN) and
    # mutate real dev inventory on every routine verification. Use --offline
    # when you want a fast check that provably cannot touch Derek's data.
    parser.addoption(
        "--offline",
        action="store_true",
        default=False,
        help="Skip every test that touches the live FCC dev container, for a "
             "hermetic run that cannot mutate dev inventory. Equivalent env: "
             "FCC_OFFLINE=1.",
    )
    parser.addoption(
        "--reset-dev",
        action="store_true",
        default=False,
        help="Restore dev to the local reset-dev snapshot "
             "(setup-and-rebuild/seeds/local/, made by reset_dev.py --capture; "
             "setup-and-rebuild/seeds/README.md), NON-destructive, before the "
             "session. Use for full sweeps. Equivalent env: "
             "RESET_DEV_BEFORE_SWEEP=1.",
    )
    parser.addoption(
        "--reset-dev-prune",
        action="store_true",
        default=False,
        help="Like --reset-dev but ALSO deletes sweep-created records "
             "(DESTRUCTIVE; agent-invoked with explicit OK — Derek never runs "
             "this). Equivalent env: RESET_DEV_PRUNE=1.",
    )


# Fixtures that imply "this test drives the live FCC dev container". Requesting
# any of them means the test cannot run in --offline mode. `page` is the
# important one: a Playwright test can take it WITHOUT require_server and still
# launch a browser against localhost:8000.
CONTAINER_FIXTURES = frozenset({
    "page", "context", "browser", "browser_context_args",
    "require_server", "api_base_url",
    "seed_dryer_box", "seed_via_ui",
    "snapshot", "scan", "borrow_box_bindings",
    "dev_spoolman_url", "throwaway_filament", "throwaway_spool",
})
# NOT in the set, deliberately: `playwright` and `isolated_page`. A test may run
# a browser under --offline only through `isolated_page`, whose browser has no
# route to any network (HTTP, WebSockets, frames and workers included), so it
# can render set_content markup but can never reach the container (pinned by
# test_offline_mode.py::TestIsolatedBrowser).


def _offline_mode(config) -> bool:
    """True when the caller asked for a genuinely hermetic run.

    `--offline` (or FCC_OFFLINE=1) skips every test that touches the live FCC
    dev container, so a verification run cannot write to Derek's real dev
    inventory. This exists because the plain `pytest` run was widely believed to
    be "the offline sweep" and never was: --run-integration gates only the tests
    that hit the dev SPOOLMAN on the NAS, while ~55 E2E files reach the local
    container through `require_server`, which skips only when that container is
    DOWN. Default behaviour is deliberately unchanged — this is opt-in.
    """
    try:
        flag = config.getoption("--offline")
    except (ValueError, AttributeError):  # option not registered (sub-config)
        flag = False
    return bool(flag) or os.environ.get("FCC_OFFLINE", "").lower() in (
        "1", "true", "yes",
    )


def pytest_collection_modifyitems(config, items):
    """Skip @pytest.mark.integration tests unless explicitly opted in.

    Two opt-in switches: the --run-integration CLI flag OR RUN_INTEGRATION=1
    in the environment. If neither is set, every integration item gets a
    skip marker added so the rest of the suite still runs.
    """
    # --offline first: deselect at COLLECTION time, not inside a fixture.
    # Gating only `require_server` isn't enough — a test can take the Playwright
    # `page` fixture without requesting require_server, and would still launch a
    # browser and drive the live container. Skipping by fixture name here also
    # keeps the run genuinely fast (no browser ever starts).
    if _offline_mode(config):
        offline_skip = pytest.mark.skip(
            reason="offline mode (--offline / FCC_OFFLINE=1): touches the live dev container"
        )
        for item in items:
            names = set(getattr(item, "fixturenames", ()))
            if names & CONTAINER_FIXTURES:
                item.add_marker(offline_skip)

    import own_desktop
    if sys.platform == "win32" and any(os.path.basename(str(getattr(item, "path", ""))) in own_desktop.NEEDED_BY for item in items):
        own_desktop.end_with_this()     # the helpers it starts, when it is cut off before its tests can end them
        own_desktop.forget_cut_off_runs()
        if own_desktop.THERE not in os.environ:
            warnings.warn(pytest.PytestWarning(
                "This run starts the real label helper on your own desktop, where it takes the keyboard for a moment each "
                "time. Run it through tests/own_desktop.py instead: python tests/own_desktop.py -m pytest <the same>"))

    opted_in = config.getoption("--run-integration") or os.environ.get(
        "RUN_INTEGRATION", ""
    ).lower() in ("1", "true", "yes")
    if opted_in:
        return
    skip_marker = pytest.mark.skip(
        reason="integration test skipped (opt-in: --run-integration or RUN_INTEGRATION=1)"
    )
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip_marker)


# ---------------------------------------------------------------------------
# Group 45.1(c) — a run labels itself: wall-clock and a load factor
# ---------------------------------------------------------------------------
# A busy desktop, or the run's own traffic (it saturates dev Spoolman: 8,577
# five-second read timeouts in hub.log on 2026-10-13), slows every browser test
# by roughly the same factor, and fixed waits trip all over the suite. So a run
# says how slow it was: each passed browser test's call time against the fastest
# time the same test has taken on this PC in recent runs; the median ratio is the
# run's load factor. A fixed total-time limit would be wrong every time tests are
# added (2,707 -> 2,951 tests in five days). The history is git-ignored at the
# repo root, outside the inventory-hub/ bind mount the container sees.
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TIMING_FILE = os.path.join(_REPO_ROOT, ".test-timings", "browser-call-times.json")
TIMING_KEEP = 8           # recent call times kept per test
LOAD_WARN = 1.25          # a median slowdown at or above this labels the run busy
LOAD_MIN_TESTS = 30       # fewer comparable browser tests: no factor, just the time
SLOW_REQUEST_S = 2.0      # a request slower than this is named on a failure
HUB_LOG = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "hub.log"))
DEV_SPOOLMAN_HOST = "192.168.1.29"
_HUB_LOG_AT = []   # the hub.log dev's container writes, found at its first use (container_hub_log)
_RUN = {"start": None, "browser": {}}


def _times_of(entry):
    """A history entry's numeric times; anything else in the file reads as
    no history (a bare number used to crash the run's summary line)."""
    if not isinstance(entry, list):
        return []
    return [p for p in entry if isinstance(p, (int, float)) and not isinstance(p, bool)]


def load_factor(times, history, min_tests=LOAD_MIN_TESTS):
    """Median of (this run's call time / the test's fastest recorded time) over
    the tests that have a history; None with fewer than `min_tests` of them."""
    ratios = []
    for nodeid, t in times.items():
        past = [p for p in _times_of(history.get(nodeid)) if p > 0]
        if past and t > 0:
            ratios.append(t / min(past))
    if len(ratios) < min_tests:
        return None
    ratios.sort()
    mid = len(ratios) // 2
    return ratios[mid] if len(ratios) % 2 else (ratios[mid - 1] + ratios[mid]) / 2


def update_history(history, times, keep=TIMING_KEEP):
    """Append this run's call times, keeping each test's `keep` most recent."""
    out = dict(history)
    for nodeid, t in times.items():
        past = _times_of(out.get(nodeid))
        out[nodeid] = (past + [round(float(t), 3)])[-keep:]
    return out


def _read_json(path, default):
    try:
        import json as _json
        with open(path, encoding="utf-8") as f:
            data = _json.load(f)
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    try:
        import json as _json
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            _json.dump(data, f, indent=0, sort_keys=True)
        os.replace(tmp, path)
    except OSError:
        pass


def container_hub_log(tests_dir=os.path.dirname(os.path.abspath(__file__))):
    """The hub.log dev's container writes. It serves the main checkout's inventory-hub/
    (docker-compose's bind mount), so from a git worktree (Claude's fix branches) that is the
    main checkout's file: the worktree's own inventory-hub/ holds none, and the request log read
    nothing there, every red saying 0 (Group 68's runs). In the main checkout, or where git can't
    say (no git, not a repo), the file beside tests/ (HUB_LOG), as before."""
    own = os.path.abspath(os.path.join(tests_dir, "..", "hub.log"))
    try:
        out = subprocess.run(["git", "rev-parse", "--git-dir", "--git-common-dir"], cwd=tests_dir,
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return own
    found = [ln.strip() for ln in (out.stdout or "").splitlines() if ln.strip()]
    if out.returncode != 0 or len(found) != 2:
        return own
    git_dir, common = (os.path.normcase(os.path.abspath(os.path.join(tests_dir, p))) for p in found)
    if git_dir == common:          # the main checkout itself
        return own
    return os.path.join(os.path.dirname(common), "inventory-hub", "hub.log")


def _hub_log():
    if not _HUB_LOG_AT:
        _HUB_LOG_AT.append(container_hub_log())
    return _HUB_LOG_AT[0]


def hub_log_size(path=None):
    try:
        return os.path.getsize(path or _hub_log())
    except OSError:
        return 0


def _read_from(path, offset):
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def _hub_log_since(offset, path):
    """hub.log's text from byte `offset`. A file now smaller than `offset` rotated
    meanwhile: the rest of the old file is `<path>.1`, and the new one is read from
    its start."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return ""
    if size < offset:
        return _read_from(path + ".1", offset) + _read_from(path, 0)
    return _read_from(path, offset)


def count_spoolman_timeouts(offset, path=None, host=DEV_SPOOLMAN_HOST):
    """Read timeouts to dev Spoolman that FCC logged since byte `offset` of
    hub.log (the one dev's container writes: container_hub_log). Only lines
    naming the dev Spoolman host count: a host process can write a hub.log too
    (state.py's handler logs to 'hub.log' in its working directory; conftest
    detaches it only in this process), with mocked hosts."""
    text = _hub_log_since(offset, path or _hub_log())
    return sum(1 for ln in text.splitlines() if "Read timed out" in ln and host in ln)


def count_spoolman_unreached(offset, path=None, host=DEV_SPOOLMAN_HOST):
    """Connections to dev Spoolman FCC logged it couldn't make since byte
    `offset` of hub.log (requests' "Max retries exceeded", caused by a
    NewConnectionError or a ConnectTimeoutError): dev's Spoolman wasn't there, as
    surely as a read timeout says so. The browser run on 191d0088 had one red, a
    list read it refused, and the request log said "read timeouts: 0" (hub.log
    then held 53 such lines since its last rotation, and no read timeout). A line
    that also says "Read timed out" (a retried read) is a timeout, counted there.
    Not seen: a connection dropped mid-answer ("Connection aborted"), whose words
    name no host."""
    text = _hub_log_since(offset, path or _hub_log())
    return sum(1 for ln in text.splitlines()
               if host in ln and "Read timed out" not in ln
               and ("Max retries exceeded" in ln or "NewConnectionError" in ln
                    or "ConnectTimeoutError" in ln))


def request_start(req):
    """When the browser started `req`, in epoch seconds by its own clock (else
    now). Playwright's sync API dispatches request events only inside a
    Playwright call, so Python's clock at dispatch can be late by however long
    the test spent between calls (a requests.get, a sleep)."""
    try:
        st = (req.timing or {}).get("startTime", -1)
        if st and st > 0:
            return st / 1000.0
    except Exception:
        pass
    return time.time()


def request_duration(req, started, now=None):
    """Seconds a finished request took: the browser's responseEnd (ms after its
    start) when it reported one, else the wall time since `started`."""
    try:
        end = (req.timing or {}).get("responseEnd", -1)
        if end is not None and end >= 0:
            return end / 1000.0
    except Exception:
        pass
    return (time.time() if now is None else now) - started


def format_request_log(net, timeouts, now=None, unreached=0):
    """The section a failed browser test's report gets: its slow requests, the
    ones that never finished, and FCC's dev-Spoolman timeouts and the connections
    to it FCC couldn't make during the test. It answers "was this red load
    noise?" without a re-run. `net["pending"]` maps each in-flight request to
    (method, url, start time in epoch seconds)."""
    now = time.time() if now is None else now
    lines = []
    for method, url, took in net.get("slow", []):
        lines.append(f"  slow ({took:.1f} s): {method} {url}")
    for method, url, started in list(net.get("pending", {}).values()):
        lines.append(f"  never finished ({now - started:.1f} s so far): {method} {url}")
    if not lines:
        lines.append(f"  no request took over {SLOW_REQUEST_S:.0f} s")
    lines.append(f"  dev Spoolman read timeouts FCC logged during this test: {timeouts}")
    lines.append(f"  connections to dev Spoolman FCC couldn't make during this test: {unreached}")
    return "\n".join(lines)


def _short_url(url):
    """Path + query only: the host is always the container."""
    try:
        from urllib.parse import urlsplit as _urlsplit
        parts = _urlsplit(url)
        return parts.path + (("?" + parts.query) if parts.query else "")
    except ValueError:
        return url


# Group 45.1(b): Playwright's `expect` waits 5 s by default, which a loaded
# desktop misses on checks that only say "this eventually shows". An expect
# passes the moment its condition holds, so a longer default slows only a red.
# An explicit `timeout=` still wins; those are triaged site by site (45.1(a)).
EXPECT_TIMEOUT_MS = 10_000


def _reset_dev_wanted(config):
    """(want, prune): whether --reset-dev / --reset-dev-prune, or their env
    forms RESET_DEV_BEFORE_SWEEP=1 / RESET_DEV_PRUNE=1, asked for a reset. One
    reading for the reset fixture and the --offline refusal."""
    def _flag(name):
        try:
            return bool(config.getoption(name))
        except (ValueError, AttributeError):  # option not registered (sub-config)
            return False

    truthy = ("1", "true", "yes")
    prune = _flag("--reset-dev-prune") or os.environ.get("RESET_DEV_PRUNE", "").lower() in truthy
    want = (prune or _flag("--reset-dev")
            or os.environ.get("RESET_DEV_BEFORE_SWEEP", "").lower() in truthy)
    return want, prune


def pytest_configure(config):
    # Group 45 (round 3): never against prod Spoolman. The tests that reach
    # Spoolman, and the reset_dev.py run --reset-dev starts, use DEV_SPOOLMAN_URL.
    why = prod_guard.names_prod_spoolman(DEFAULT_DEV_SPOOLMAN)
    if why:
        raise pytest.UsageError(
            f"DEV_SPOOLMAN_URL ({DEFAULT_DEV_SPOOLMAN}) names prod Spoolman: {why}. "
            "The tests write to the Spoolman it names (throwaway records, the "
            "integration tests, --reset-dev's reconcile), so they never run against prod. Point "
            "it at dev Spoolman (http://192.168.1.29:7913) or unset it.")
    # Group 68.4: the browser tests drive the FCC INVENTORY_HUB_URL names, and two
    # tests read the variable themselves, so it is read here, before collection.
    hub = os.environ.get("INVENTORY_HUB_URL")
    if hub is not None:
        why = inventory_hub_url_refusal(hub)
        if why:
            raise pytest.UsageError(
                f"INVENTORY_HUB_URL ({hub}) is refused: {why}. The suite drives the FCC on "
                "this PC (http://localhost:8000), never prod's or another machine's. Unset "
                "it, or point it at this PC.")
    # Group 45.9: --offline promises that nothing touches dev, and a reset
    # rewrites dev's locations.json, reconciles dev's Spoolman and restarts the
    # container (_reset_dev_baseline runs at the first test whatever --offline
    # says). Refused here, before collection, so neither runs.
    if _offline_mode(config) and _reset_dev_wanted(config)[0]:
        raise pytest.UsageError(
            "--offline (or FCC_OFFLINE=1) can't be combined with --reset-dev / "
            "--reset-dev-prune (or RESET_DEV_BEFORE_SWEEP=1 / RESET_DEV_PRUNE=1): --offline "
            "promises that nothing touches dev, and a reset rewrites dev's locations.json "
            "and Spoolman and restarts its container. Drop one of them.")
    # Group 68.4: outside --offline (whose socket guard blocks 7912 anyway), the
    # Spoolman config.json names must not be prod's.
    if not _offline_mode(config):
        why = config_spoolman_refusal()
        if why:
            raise pytest.UsageError(
                f"Refused: {why}. FCC's host code under test reads Spoolman's address "
                "from that file, so a test that forgot a patch would write there. Point its "
                "server_ip / spoolman_port at dev Spoolman (192.168.1.29 / 7913), or run with "
                "--offline.")
    try:
        from playwright.sync_api import expect as _expect
    except ImportError:
        return
    _expect.set_options(timeout=EXPECT_TIMEOUT_MS)


def pytest_sessionstart(session):
    _RUN["start"] = time.time()
    _ROOT_STRAYS["at_start"] = {name for name in ROOT_STRAYS
                                 if os.path.exists(os.path.join(REPO_ROOT, name))}


# A stray data/ or hub.log at the repo root names the test that made it (Group
# 68.9). A backend import from the repo root with no FCC_DATA_DIR makes them (its
# first log line opens hub.log, its first locations read makes data/): one of each
# appeared on 2026-11-13 and nothing said which run made it. A root __pycache__
# comes from collecting a root file, before any test runs, so it is left out.
ROOT_STRAYS = ("data", "hub.log")
_ROOT_STRAYS = {"at_start": None, "said": set()}


def new_root_strays(root, at_start, said):
    """The ROOT_STRAYS names present under `root` now that were present neither at
    the run's start (`at_start`) nor in an earlier warning (`said`)."""
    return [name for name in ROOT_STRAYS
            if name not in at_start and name not in said and os.path.exists(os.path.join(root, name))]


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    """The test whose marks judge each browser context made from here to its end
    (`owns_its_buffer`), set before any of its fixtures is."""
    _BUFFER_TEST[0] = item


def pytest_runtest_logfinish(nodeid, location):
    _BUFFER_TEST[0] = None


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown(item, nextitem):
    at_start = _ROOT_STRAYS["at_start"]
    if at_start is None:
        return
    new = new_root_strays(REPO_ROOT, at_start, _ROOT_STRAYS["said"])
    if new:
        _ROOT_STRAYS["said"].update(new)
        warnings.warn(pytest.PytestWarning(
            f"{' and '.join(new)} appeared at the repo root ({REPO_ROOT}) by the end of "
            f"{item.nodeid}, and wasn't there when the run began: something imported FCC's "
            f"backend with the repo root as its working folder and no FCC_DATA_DIR (Group 68.9). "
            f"Find it, then delete the stray."))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    net = getattr(item, "_fcc_net", None)
    if rep.when == "call" and rep.passed and "page" in getattr(item, "fixturenames", ()):
        _RUN["browser"][item.nodeid] = rep.duration
    if rep.failed and net is not None and rep.when in ("setup", "call"):
        page = getattr(item, "_fcc_page", None)
        if page is not None:
            try:
                # Let queued request events dispatch first: a request that
                # finished after the last Playwright call isn't still in flight.
                page.wait_for_timeout(1)
            except Exception:
                pass
        try:
            offset = getattr(item, "_fcc_hub_offset", 0)
            timeouts = count_spoolman_timeouts(offset)
            unreached = count_spoolman_unreached(offset)
            rep.sections.append(("FCC request log (Group 45.1)",
                                 format_request_log(net, timeouts, unreached=unreached)))
        except Exception:  # diagnostics must never turn a red into an error
            pass


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """One line at the end of every run: how long it took and, for a run with
    browser tests, how loaded the machine was against this PC's usual times.
    Above it, what the test-record sweep did (Group 68.8), when it did anything,
    and the FCC switches the run took out of its shell, when it took any."""
    for line in sweep_summary_lines(_SWEEP["results"]):
        terminalreporter.write_line(line)
    for line in host_switch_lines(HOST_SWITCHES_TAKEN_OUT):
        terminalreporter.write_line(line)
    if _RUN["start"] is None:
        return
    elapsed = int(time.time() - _RUN["start"])
    stats = terminalreporter.stats
    ran = sum(len(stats.get(k, [])) for k in ("passed", "failed", "error"))
    msg = f"⏱️ {elapsed // 60}:{elapsed % 60:02d} for {ran} tests"
    times = dict(_RUN["browser"])
    if times:
        history = _read_json(TIMING_FILE, {})
        factor = load_factor(times, history)
        msg += f" ({len(times)} browser tests passed)"
        if factor is None:
            msg += " · load: no baseline yet for enough of these tests on this PC"
        elif factor >= LOAD_WARN:
            msg += (f" · BUSY RUN: browser tests took {factor:.2f}x their usual time here; "
                    f"re-check any red on its own before believing it")
        else:
            msg += f" · load {factor:.2f}x usual"
        _write_json(TIMING_FILE, update_history(history, times))
    terminalreporter.write_sep("=", msg)


# ---------------------------------------------------------------------------
# Base URL / context overrides
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def base_url() -> str:
    return DEFAULT_BASE_URL


@pytest.fixture(scope="session")
def api_base_url(base_url: str) -> str:
    return base_url.rstrip("/")


@pytest.fixture
def browser_context_args(browser_context_args):
    """Override pytest-playwright's default context args to use our baseline viewport."""
    return {
        **browser_context_args,
        "viewport": BASELINE_VIEWPORT,
    }


@pytest.fixture
def context(context, request):
    """pytest-playwright's context, holding a scan buffer of the test's own
    (Group 68.7). The dashboard saves its whole buffer to the server on any
    render the server didn't cause, and the server's buffer is shared: every
    page loads it, and a blind slot-label scan loads its first spool. So a
    browser test that put a spool in the page's buffer, or emptied it, wrote
    dev's. The context answers /api/state/buffer in the browser instead, from a
    buffer that starts empty and follows the page's own saves (`own_the_buffer`,
    kept as `request.node._fcc_buffer`), installed before any page exists: the
    oldest route on the context, asked after every page route and after every
    context route a test adds later, so a test's own `own_the_buffer(page,
    initial)` and a harness that answers the buffer on the context itself both
    still win. A route handler that passes a request on uses `route.fallback()`,
    which reaches this one; `route.continue_()` and `route.fetch()` would send it
    to dev past it (tests/test_shared_buffer_68_7.py holds every handler that could
    see the buffer to that, and conftest answers such a continue_() or fetch()
    from this buffer instead, failing the test: N9). A test that means dev's
    buffer carries `@pytest.mark.shared_buffer`, reads dev's buffer first and leaves it as it
    found it. The server's own buffer (state.GLOBAL_BUFFER) is still dev's: a
    test whose scan the server answers from it answers that scan in the page.
    pytest-playwright made this context through Browser.new_context, which owns
    it at its birth too (`_own_every_context_at_birth`); this buffer is newer,
    so it is the one that answers, and the one kept."""
    if request.node.get_closest_marker("shared_buffer") is None:
        request.node._fcc_buffer = own_the_buffer(context, [])
    # And a print queue of its own (Group 70's review: FCC keeps the queue), kept as
    # request.node._fcc_queue for a test that reads what its page queued.
    request.node._fcc_queue = own_the_queue(context)
    yield context


def _abort_quietly(route):
    """A request a page sends after its test ended, under --screenshot: aborted,
    never sent on to dev. It raises nothing, since the context may be closing."""
    try:
        route.abort()
    except Exception:
        pass


@pytest.fixture
def page(page, request):
    """pytest-playwright's page, logging its network for the failure report
    (Group 45.1(c)): requests slower than SLOW_REQUEST_S and requests still in
    flight when the test fails, plus where hub.log stood when the test began.
    Listeners only append to lists, so a passing test pays nothing visible.

    Teardown closes the page, then takes every route the test put on off
    without waiting for a handler still running, as Playwright advises.
    - Closed first (Group 45, round 3): un-routed while still open, the page's
      2 s buffer poll or a buffer save could reach dev's real server before
      pytest-playwright closed it. From the close on, a request a route would
      take is held, never sent. A page the test closed itself is fine. A run
      that asks pytest-playwright for screenshots (--screenshot) keeps the page
      open, since they are taken from it as its context closes: a catch-all on
      the context that aborts every request goes on first (the page's own
      routes still answer before it until they come off; it is asked before
      any route already on the context), so nothing the page sends once its
      routes are off reaches dev (Group 68.9: left open and un-routed until
      the context closed, 9 requests of a 20 ms tick reached dev's FCC).
    - Routes off, errors ignored: a route handler still in route.fetch() when
      its test ended (fixed_title_counts' heartbeat) raised TargetClosedError
      at the NEXT test's setup: the 57.3 sweep's ERROR at setup of an
      unrelated test. Reproduced 3 of 3 with a slow server, and 0 of 3 with
      this. On a closed page unroute_all marks the handlers before its update
      of the page fails, so the context's close still raises nothing."""
    net = {"slow": [], "pending": {}}

    def _started(req):
        net["pending"][req] = (req.method, _short_url(req.url), request_start(req))

    def _ended(req):
        entry = net["pending"].pop(req, None)
        if entry:
            took = request_duration(req, entry[2])
            if took > SLOW_REQUEST_S:
                net["slow"].append((entry[0], entry[1], took))

    page.on("request", _started)
    page.on("requestfinished", _ended)
    page.on("requestfailed", _ended)
    # Group 62.3: a question's answers take no click for 700 ms after it opens (a
    # double click's second press must answer nothing). The tests press them at once,
    # so the page's own value is 0 here; a test about the arming takes it away
    # (`delete window.fccQuestionArmMs` in an init script of its own, added after this).
    page.add_init_script("window.fccQuestionArmMs = 0;")
    # Group 70d: the print queue window takes no press for 400 ms on what came under it by itself
    # (inv_print_queue.js, noteSpots). The tests press at once, so that is 0 here too; a
    # test about it deletes it on its page.
    page.add_init_script("window.fccSlidMs = 0;")
    request.node._fcc_net = net
    request.node._fcc_page = page
    request.node._fcc_hub_offset = hub_log_size()
    yield page
    if request.config.getoption("--screenshot", "off") == "off":
        try:
            page.close()
        except Exception:
            pass    # the browser went away; a page already closed raises nothing
    else:
        try:
            page.context.route("**/*", _abort_quietly)
        except Exception:
            pass    # the browser went away
    try:
        page.unroute_all(behavior="ignoreErrors")
    except Exception:
        pass    # a closed page: its handlers were marked before this failed


# ---------------------------------------------------------------------------
# Buffer helpers
# ---------------------------------------------------------------------------

# JS that defensively unwinds DOM state pollution between sweep tests.
# Use after `page.goto(...)` and before the first interaction. The JS is
# safe to run on a fresh page (everything is best-effort). Group 14
# observed several distinct pollution profiles, each handled below:
#   - Open offcanvas/modal not properly closed by the prior test → its
#     children (selects, buttons) intercept clicks on later-rendered cards.
#   - Orphan .offcanvas-backdrop / .modal-backdrop left at z-index 1040
#     after a hide that didn't run the bootstrap cleanup path.
#   - mountOverlay element (data-overlay-mount="1") left in DOM from a
#     test that crashed before cleanup().
#   - SweetAlert popup not closed.
#   - <select> with non-default selectedIndex keeping its option dropdown
#     open / hit-testable underneath the offcanvas (search material filter
#     was the documented culprit).
#   - Focused element from prior interaction trapping keyboard events.
RESET_DOM_STATE_JS = """() => {
    document.querySelectorAll('.offcanvas.show').forEach((el) => {
        try { bootstrap.Offcanvas.getOrCreateInstance(el).hide(); } catch (_) { /* noop */ }
    });
    document.querySelectorAll('.modal.show').forEach((el) => {
        try { bootstrap.Modal.getOrCreateInstance(el).hide(); } catch (_) { /* noop */ }
    });
    document.querySelectorAll('.offcanvas-backdrop, .modal-backdrop').forEach((bd) => {
        try { bd.remove(); } catch (_) { /* noop */ }
    });
    document.querySelectorAll('[data-overlay-mount="1"]').forEach((el) => {
        try { el.remove(); } catch (_) { /* noop */ }
    });
    if (window.Swal && typeof window.Swal.close === 'function') {
        try { window.Swal.close(); } catch (_) { /* noop */ }
    }
    document.querySelectorAll('select').forEach((s) => {
        try { s.selectedIndex = 0; s.blur(); } catch (_) { /* noop */ }
    });
    if (document.activeElement && document.activeElement.blur) {
        try { document.activeElement.blur(); } catch (_) { /* noop */ }
    }
}"""


@pytest.fixture(scope="session")
def reset_dom_state_js() -> str:
    """The defensive cross-test pollution-teardown JS as a string. Tests run
    it via `page.evaluate(reset_dom_state_js)` after `page.goto(...)`. See
    RESET_DOM_STATE_JS for the per-line pollution patterns it handles."""
    return RESET_DOM_STATE_JS


@pytest.fixture
def open_manage_modal(page, base_url):
    """Open the Location Manager modal for ``loc_id`` with the right
    readiness waits baked in.

    Consolidates the ``_open_manage`` helper that was duplicated across 10+
    e2e tests (Group 16.2, 2026-05-12). The crucial bit is the
    ``state.allLocations.length > 0`` wait — ``window.openManage`` looks up
    that array synchronously and silently no-ops when it's still empty, so
    tests that opened the modal too early would flake whenever sweep order
    pushed the locations fetch out past the fixed sleep (Group 14.4).

    Usage::

        def test_x(open_manage_modal):
            open_manage_modal("XL-1")
            ...
    """
    from playwright.sync_api import expect as _expect

    def _open(loc_id: str) -> None:
        page.goto(base_url)
        page.wait_for_selector("#command-buffer, #buffer-zone", timeout=10000)
        # Wait for state.allLocations to populate so openManage doesn't no-op.
        page.wait_for_function(
            "() => typeof state === 'object' "
            "&& Array.isArray(state.allLocations) "
            "&& state.allLocations.length > 0",
            timeout=10000,
        )
        page.evaluate(f"window.openManage({loc_id!r})")
        _expect(page.locator("#manageModal")).to_be_visible(timeout=8000)
        page.wait_for_timeout(600)

    return _open


# ---------------------------------------------------------------------------
# Bootstrap modal transitions (Group 45.8)
# ---------------------------------------------------------------------------
# Bootstrap 5.3's Modal.hide() returns silently while the modal's show
# transition is still running (its `_isTransitioning` flag; see CLAUDE.md on
# the gating dialogs). A test that opens the wizard and hides it inside that
# ~0.5 s loses the hide and fails on "still visible". Two files were fixed
# before: Group 26.7 retries the hide, and 38.6b waits for the public
# shown.bs.modal event when it opens the wizard (the better fix where a test
# controls the open). Once the dashboard stopped its per-tick fan-out (45.8)
# the page got fast enough that eleven wizard tests in four other files hit it
# in one sweep. This waits out the transition at close time instead.
MODAL_SETTLED_JS = """(id) => {
    const el = document.getElementById(id);
    const m = (el && window.bootstrap) ? bootstrap.Modal.getInstance(el) : null;
    return !m || !m._isTransitioning;
}"""


def wait_modal_settled(page, modal_id: str, timeout: int = 5_000) -> None:
    """Block until Bootstrap modal `modal_id` is not mid-transition, so a
    scripted hide() (or show()) isn't silently dropped."""
    page.wait_for_function(MODAL_SETTLED_JS, arg=modal_id, timeout=timeout)


def close_wizard(page, timeout: int = 5_000) -> None:
    """Close the add/edit wizard past its unsaved-changes guard, once its show
    transition is over, and wait until it is gone."""
    from playwright.sync_api import expect as _expect
    wait_modal_settled(page, "wizardModal", timeout)
    page.evaluate("""
        const m = bootstrap.Modal.getInstance(document.getElementById('wizardModal'));
        if (m) {
            // wizardState is script-scoped, not on window: reference it by name.
            try { wizardState.isDirty = false; } catch (_) {}
            m.hide();
        }
    """)
    _expect(page.locator("#wizardModal")).not_to_be_visible(timeout=timeout)


def own_the_buffer(page, initial):
    """Give `page` (a page, or a browser context) its own buffer endpoint (Group
    45.8, family D). A test that injects spools into state.heldSpools otherwise
    talks to dev's SHARED server buffer: the page's 2 s poll overwrites the
    injected spool once its 3 s grace lapses, and renderBuffer's persist (or the
    grace path's) POSTs the test's spools, real or made-up (#99, #8001, #99999),
    into dev's buffer, where every later page loads them. /api/state/buffer then
    starts as `initial` and follows the page's own persists. Install before
    page.goto. Returns the stored dict. Since Group 68.7 every browser context
    starts with one of these, empty (the `context` fixture); a test calls it
    itself for a buffer that starts with spools in it, or to show its intent."""
    import json as _json
    held = {"buffer": list(initial)}

    def handle(route):
        if route.request.method == "POST":
            try:
                held["buffer"] = (route.request.post_data_json or {}).get("buffer", [])
            except ValueError:
                pass
            route.fulfill(status=200, content_type="application/json", body='{"success": true}')
        else:
            route.fulfill(status=200, content_type="application/json",
                          body=_json.dumps(held["buffer"]))
    page.route("**/api/state/buffer", handle)
    return held


# What the copies answers say of a label no print job holds (label_jobs.printing_info).
_NO_JOB = {"printing": 0, "printing_way": "", "printing_follows": False, "printing_state": None,
           "printing_helper": 0}


def own_the_queue(page, initial=()):
    """Give `page` (a page, or a browser context) a label print queue of its own (Group
    70's review). FCC keeps the print queue since the review (print_queue_store.py, its
    file data/print_queue.json), where each browser used to keep its own in localStorage,
    so a browser test's queue would be dev's: a label one test queued would show in the
    next test's count and list, and stay in dev's queue for Derek to find. The page's
    /api/state/queue (its 2 s read, and an older page's whole-list POST) and its add,
    remove and clear are answered in the browser instead, from a queue that starts as
    `initial`, by FCC's own rule for a label (print_queue_store._clean: {id, type,
    display}, and `copies` when more than one, one per "<type>:<id>"; a label's copies
    are set and added as /api/state/queue/copies sets and adds them, Group 70b.6) and
    with FCC's answers:
    the same keys, a revision
    "<owner>:<n>" that grows at each change, and X-FCC-Queue-Kept "yes" (FCC keeps the
    queue, so a page hands over no copy of its own). Every context owns one from its birth
    (_own_at_birth), as it owns its scan buffer, so no test reaches dev's queue unless a
    route handler of its own passes the request on with continue_() or fetch(). A test
    calls this itself for a queue that starts with labels in it, before page.goto.
    Returns the held dict ({"queue": [...], "rev": n}). Not covered: 📄 Send
    (/api/print_batch_csv) still goes to dev, whose queue doesn't hold this page's labels,
    so a send writes them as not queued; a test that sends answers the send in the page.
    Group 70c: a location's 🖨️ press (an add with `mode`), the − and + on one label of its set
    (copies with `member`), GET /api/state/queue/sets and the `sets` every answer carries are
    answered by FCC's own logic too (label_sets.press_change, step_change and views, and
    print_queue_store.apply_location_change), run on this queue, the sets read from the run's
    copy of dev's locations file."""
    import json as _json
    import uuid as _uuid
    import label_sets as _ls
    import print_queue_store as _pqs

    held = {"queue": [], "rev": 0}
    owner = "test-" + _uuid.uuid4().hex[:8]

    def key(item):
        return f"{item.get('type') or 'spool'}:{item.get('id')}"

    def add(items):
        added, already, refused = [], [], 0
        have = {key(i) for i in held["queue"]}
        for raw in items:
            clean = _pqs._clean(raw)
            if clean is None:
                refused += 1
                continue
            k = f"{clean['type']}:{clean['id']}"
            if k in have:
                already.append(k)
                continue
            if len(held["queue"]) >= _pqs.MAX_ITEMS:
                refused += 1
                continue
            clean.pop("counts", None)          # a set's counts are the queue's own (Group 70c)
            have.add(k)
            held["queue"].append(clean)
            added.append(k)
        if added:
            held["rev"] += 1
        return added, already, refused

    add(list(initial))
    held["rev"] = 0

    def rev():
        return f"{owner}:{held['rev']}"

    def reply(route, body, status=200, headers=None):
        route.fulfill(status=status, content_type="application/json", body=_json.dumps(body),
                      headers=headers)

    def sets_of(queue):
        views = _ls.views(queue)
        if isinstance(views.get("unread"), str):
            return {}, views["unread"]
        return views, None

    def answer(route, **more):
        body = {"success": True, "queue": list(held["queue"]), "rev": rev()}
        body["sets"], unread = sets_of(held["queue"])
        if unread:
            body["sets_unread"] = unread
        body.update(more)
        reply(route, body)

    def change_location(k, change):
        queue, what, entry = _pqs.apply_location_change(held["queue"], k, change)
        if queue is not None:
            held["queue"] = queue
            held["rev"] += 1
        return what, entry

    def press_refusal(item):
        lid = item.get("id")
        if item.get("mode") not in _ls.MODES:
            return "A location's print button says mode 'label' or 'set'."
        if not isinstance(lid, str) or not lid.strip() or len(lid) > _pqs.MAX_ID:
            return "Name the location to print."
        return None

    def plan_refusal(lid, what):
        # routes_state_pulse._plan_refusal's answers (Group 70d.3): (body, status) or None.
        if what == "queued":
            return {"success": False, "error": "queued_meanwhile",
                    "msg": f"{lid} is in the print queue already (added from another window), so nothing was "
                           f"added. Open it from 🛒 Queue to change its labels."}, 409
        if what == "gone":
            return {"success": False, "error": "gone",
                    "msg": f"{lid} isn't in the locations file any more, so nothing was added."}, 404
        if what == "nothing":
            return {"success": False, "error": "nothing",
                    "msg": f"Every one of {lid}'s labels is at ×0, so nothing was added."}, 400
        return None

    def no_such_label(route, lid, what=None, member=None):
        # routes_state_pulse._no_such_label.
        if what == "gone":
            error, msg = "gone", f"{lid} isn't in the locations file any more, so none of its labels print."
        elif member is not None:
            error, msg = "not_queued", f"{_ls.member_word(member)} isn't one of {lid}'s labels any more."
        else:
            error, msg = "not_queued", f"{lid} isn't in the print queue any more."
        reply(route, {"success": False, "error": error, "msg": msg, "queue": list(held["queue"]), "rev": rev()},
              status=404)

    def set_step(route, k, entry, member, more, n):
        # routes_state_pulse._set_step, on this queue.
        most = _pqs.MAX_COPIES
        if n is not None:
            if member is None:
                reply(route, {"success": False, "error": "stale_page",
                              "msg": "This page is older than FCC: reload it (Ctrl+F5) to change how many of a "
                                     "location's labels print.", "queue": list(held["queue"]), "rev": rev()},
                      status=409)
                return
            reply(route, {"success": False, "error": "bad_copies",
                          "msg": "Send add (how many more) for one of a location's labels."}, status=400)
            return
        if isinstance(more, bool) or not isinstance(more, int) or not -most <= more <= most or more == 0:
            reply(route, {"success": False, "error": "bad_copies",
                          "msg": f"Add is a whole number from -{most} to {most}, never 0."}, status=400)
            return
        lid = k.partition(":")[2]
        if member is None:
            member = _ls.loc_member(lid)
        if not isinstance(member, str) or _ls.parse_member(member) is None:
            reply(route, {"success": False, "error": "bad_member",
                          "msg": "Name the label to change: location:SHELF-1 or slot:BOX-1:2."},
                  status=400)
            return
        if entry is None:
            reply(route, {"success": False, "error": "not_queued",
                          "msg": "That location isn't in the print queue any more.",
                          "queue": list(held["queue"]), "rev": rev()}, status=404)
            return
        try:
            tree, sett = _ls.read()
        except _ls.Unread as e:
            reply(route, {"success": False, "error": "locations_unread", "msg": e.words}, status=503)
            return
        built = _ls.step_change(lid, member, more, tree, sett)
        what = None
        if built is not None:
            change, got = built
            what, _entry = change_location(k, change)
        if what is None:
            no_such_label(route, lid, "gone" if tree.row(lid) is None else None, member)
            return
        before, now = got["v"]
        answer(route, member=member, count=now, at_most=more > 0 and before >= most,
               at_least=more < 0 and before + more < 0, **_NO_JOB)

    def body_of(route):
        try:
            data = route.request.post_data_json
        except Exception:  # noqa: BLE001 - a body that isn't JSON reads as none, as Flask's silent read
            return None
        return data if isinstance(data, dict) else None

    def handle(route):
        request = route.request
        path = urlsplit(request.url).path.rstrip("/")
        method = str(request.method).upper()
        if path.endswith("/api/state/queue"):
            if method == "GET":
                reply(route, list(held["queue"]),
                      headers={"X-FCC-Queue-Rev": rev(), "X-FCC-Queue-Kept": "yes"})
            elif method == "POST":
                items = (body_of(route) or {}).get("queue", [])
                if not isinstance(items, list):
                    reply(route, {"error": "queue must be a list"}, status=400)
                    return
                held["queue"] = list(items)
                held["rev"] += 1
                reply(route, {"success": True})
            else:
                route.fallback()
            return
        if path.endswith("/api/state/queue/sets") and method == "GET":
            views, unread = sets_of(held["queue"])
            if unread:
                reply(route, {"success": False, "error": "locations_unread", "msg": unread, "rev": rev()},
                      status=503)
            else:
                reply(route, {"success": True, "sets": views, "rev": rev()})
            return
        if method != "POST":
            route.fallback()
            return
        data = body_of(route)
        if path.endswith("/api/state/queue/add"):
            items = data.get("items") if data is not None else None
            if not isinstance(items, list):
                reply(route, {"success": False, "error": "items must be a list"}, status=400)
                return
            # routes_state_pulse.api_state_queue_add, on this queue (Group 70c's presses).
            presses = [i for i in items if isinstance(i, dict) and (i.get("type") or "spool") == "location"
                       and i.get("mode") is not None]
            plain = [i for i in items if not any(i is p for p in presses)]
            for p in presses:
                why = press_refusal(p)
                if why:
                    reply(route, {"success": False, "error": "bad_mode", "msg": why}, status=400)
                    return
            # Group 70d.3: a place's window's plan, whole, before the rest of the request.
            plans = [p for p in presses if "counts" in p]
            presses = [p for p in presses if "counts" not in p]
            planned = []
            for p in plans:
                if p.get("mode") != "set":
                    reply(route, {"success": False, "error": "bad_mode", "msg": "A place's plan says mode 'set'."},
                          status=400)
                    return
                try:
                    tree, sett = _ls.read()
                    change, got = _ls.plan_change(p["id"], str(p.get("display") or ""), p.get("counts"), tree, sett)
                except _ls.Unread as e:
                    reply(route, {"success": False, "error": "locations_unread", "msg": e.words}, status=503)
                    return
                except ValueError:
                    reply(route, {"success": False, "error": "bad_counts",
                                  "msg": f"Each count is a whole number from 0 to {_pqs.MAX_COPIES}."}, status=400)
                    return
                what, _entry = change_location(f"location:{p['id']}", change)
                refusal = plan_refusal(p["id"], what)
                if refusal:
                    reply(route, refusal[0], status=refusal[1])
                    return
                planned.append({"key": f"location:{p['id']}", "what": what, "prints": got.get("prints")})
            added, already, refused = add(plain) if plain else ([], [], 0)
            for pl in planned:
                if pl["what"] == "added":
                    added.append(pl["key"])
                else:
                    refused += 1
            pressed = []
            for p in presses:
                try:
                    tree_setting = _ls.read()
                except _ls.Unread:
                    tree_setting = None
                change, result = _ls.press_change(p["id"], str(p.get("display") or ""), p["mode"], tree_setting)
                try:
                    what, entry = change_location(f"location:{p['id']}", change)
                except _ls.Unread as e:
                    reply(route, {"success": False, "error": "locations_unread", "msg": e.words,
                                  "added": added, "pressed": pressed}, status=503)
                    return
                got = _ls.press_answer(what, entry, p["id"], tree_setting, result)
                k = f"location:{p['id']}"
                if got["what"] is None:
                    refused += 1
                    continue
                (added if got["what"] == "added" else already).append(k)
                pressed.append({"key": k, "what": got["what"], "prints": got["prints"], "added": got["added"]})
            answer(route, added=added, already=already, refused=refused, pressed=pressed, planned=planned)
        elif path.endswith("/api/state/queue/counts"):
            # routes_state_pulse.api_state_queue_counts (Group 70d.2), on this queue.
            k = data.get("key") if data is not None else None
            wanted = data.get("counts") if data is not None else None
            lid = k.partition(":")[2] if isinstance(k, str) and k.startswith("location:") else ""
            if not lid.strip() or len(lid) > _pqs.MAX_ID:
                reply(route, {"success": False, "error": "bad_key", "msg": "Name the place: location:SHELF-1."},
                      status=400)
                return
            if not isinstance(wanted, dict) or not wanted:
                reply(route, {"success": False, "error": "bad_counts",
                              "msg": "Say which labels to set: {member: count}."}, status=400)
                return
            try:
                tree, sett = _ls.read()
                change, got = _ls.counts_change(lid, wanted, tree, sett)
            except _ls.Unread as e:
                reply(route, {"success": False, "error": "locations_unread", "msg": e.words}, status=503)
                return
            except ValueError:
                reply(route, {"success": False, "error": "bad_counts",
                              "msg": f"Each count is a whole number from 0 to {_pqs.MAX_COPIES}."}, status=400)
                return
            what, _entry = change_location(k, change)
            if what is None or what == "gone":
                no_such_label(route, lid, what)
                return
            answer(route, key=k, what=what, prints=got.get("prints"),
                   changed={m: dict(_NO_JOB, count=c) for m, c in (got.get("changed") or {}).items()})
        elif path.endswith("/api/state/queue/remove"):
            keys = data.get("keys") if data is not None else None
            if not isinstance(keys, list):
                reply(route, {"success": False, "error": "keys must be a list"}, status=400)
                return
            wanted = {str(k) for k in keys if isinstance(k, (str, int)) and not isinstance(k, bool)}
            kept = [i for i in held["queue"] if key(i) not in wanted]
            gone = [key(i) for i in held["queue"] if key(i) in wanted]
            if gone:
                held["queue"] = kept
                held["rev"] += 1
            answer(route, removed=gone)
        elif path.endswith("/api/state/queue/clear"):
            cleared = len(held["queue"])
            held["queue"] = []
            held["rev"] += 1
            answer(route, cleared=cleared)
        elif path.endswith("/api/state/queue/copies"):
            k = data.get("key") if data is not None else None
            n = data.get("copies") if data is not None else None
            more = data.get("add") if data is not None else None
            most = _pqs.MAX_COPIES
            if not isinstance(k, str) or not k.strip():
                reply(route, {"success": False, "error": "bad_key", "msg": "Name the queued label to change."},
                      status=400)
                return
            member = data.get("member")
            entry = next((dict(i) for i in held["queue"]
                          if isinstance(i, dict) and (i.get("type") or "spool") == "location"
                          and f"location:{i.get('id')}" == k), None) if k.startswith("location:") else None
            if member is not None or (entry is not None and _ls.mode_of(entry)):
                set_step(route, k, entry, member, more, n)
                return
            if more is not None:
                # A card's 🖨️ pressed again adds one to what is held, at most `most` (Group
                # 70b.6), and the queue window's − and + step it by one, never below 1 (Group
                # 70b.7: -(most - 1) to `most`, never 0).
                if n is not None:
                    reply(route, {"success": False, "error": "bad_copies",
                                  "msg": "Send copies (how many print) or add (how many more), not both."},
                          status=400)
                    return
                if isinstance(more, bool) or not isinstance(more, int) or not -(most - 1) <= more <= most \
                        or more == 0:
                    reply(route, {"success": False, "error": "bad_copies",
                                  "msg": f"Add is a whole number from -{most - 1} to {most}, never 0."}, status=400)
                    return
                at = next((i for i, item in enumerate(held["queue"]) if key(item) == k), None)
                if at is None:
                    reply(route, {"success": False, "error": "not_queued",
                                  "msg": "That label isn't in the print queue any more.",
                                  "queue": list(held["queue"]), "rev": rev()}, status=404)
                    return
                item = held["queue"][at]
                before = _pqs.copies_of(item)
                now = max(1, min(before + more, most))
                if now != before:
                    new = {f: v for f, v in item.items() if f != "copies"}
                    if now > 1:
                        new["copies"] = now
                    held["queue"] = held["queue"][:at] + [new] + held["queue"][at + 1:]
                    held["rev"] += 1
                # A test's own queue has no print job holding a label (`printing`, the review
                # of Group 70b: label_jobs.printing_info), so an older page's set is never
                # refused as stale here either (Group 70b.7).
                answer(route, copies=now, at_most=more > 0 and before >= most,
                       at_least=more < 0 and before + more < 1, **_NO_JOB)
                return
            if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= most:
                reply(route, {"success": False, "error": "bad_copies",
                              "msg": f"Copies is a whole number from 1 to {most}."}, status=400)
                return
            at = next((i for i, item in enumerate(held["queue"]) if key(item) == k), None)
            if at is None:
                reply(route, {"success": False, "error": "not_queued",
                              "msg": "That label isn't in the print queue any more.",
                              "queue": list(held["queue"]), "rev": rev()}, status=404)
                return
            item = held["queue"][at]
            if _pqs.copies_of(item) != n:
                new = {f: v for f, v in item.items() if f != "copies"}
                if n > 1:
                    new["copies"] = n
                held["queue"] = held["queue"][:at] + [new] + held["queue"][at + 1:]
                held["rev"] += 1
            answer(route, copies=n, **_NO_JOB)
        else:
            route.fallback()

    page.route("**/api/state/queue", handle)
    page.route("**/api/state/queue/*", handle)
    return held


# The check of the end check's fixes (N6, N7, N12, N13): tests/test_shared_buffer_68_7.py
# reads where a test owns a context it makes itself, and a page it couldn't name (a second
# tab, `page.context.new_page()`, a sibling a helper makes, a persistent context's page held
# through an `if` or a loop), an abort that stops one request (`times=1`), or an
# own_the_buffer that runs later than it is written (in a handler, a branch, a later lap, or
# on a name bound again to a second context) passed while its dashboard read dev's buffer.
# So every context owns a buffer from its birth: Browser.new_context, Browser.new_page and
# BrowserType.launch_persistent_context give the context they make a buffer of its own,
# empty, before they hand it back, in every test but one marked `shared_buffer` (which means
# dev's buffer), and outside any test. It is the context's oldest route, so the `context`
# fixture's buffer, a test's own and a harness's all answer first, and `route.fallback()`
# reaches it. Not covered: the async API (no test uses it), a browser reached through
# connect_over_cdp (its contexts are made elsewhere), and a test that takes the route off
# again (`context.unroute_all()`) before a page of it loads.
_BUFFER_TEST = [None]   # the test being set up, run or torn down (pytest_runtest_setup)


def owns_its_buffer(item) -> bool:
    """Whether a context made while `item` runs gets a buffer of its own at its birth:
    yes, but in a test marked `shared_buffer`, and outside a test (None) too."""
    return item is None or item.get_closest_marker("shared_buffer") is None


def _own_at_birth(make, page):
    """`make`, a Playwright method that makes a context (or, `page`, a page in a context
    of its own), giving that context a buffer of its own before it hands it back."""
    import functools

    @functools.wraps(make)
    def made(self, *args, **kwargs):
        out = make(self, *args, **kwargs)
        if owns_its_buffer(_BUFFER_TEST[0]):
            own_the_buffer(out.context if page else out, [])
        # FCC keeps the label print queue since Group 70's review: every context gets one
        # of its own too, a shared_buffer test's included (no test means dev's queue).
        own_the_queue(out.context if page else out)
        return out
    made.fcc_owns_its_buffer = True
    return made


BIRTH_OWNERS = (("Browser", "new_context", False), ("Browser", "new_page", True),
                ("BrowserType", "launch_persistent_context", False))


def _own_every_context_at_birth() -> None:
    try:
        import playwright.sync_api as sync_api
    except ImportError:   # no Playwright here, so no browser to own
        return
    for cls_name, name, page in BIRTH_OWNERS:
        cls = getattr(sync_api, cls_name)
        current = getattr(cls, name)
        if not getattr(current, "fcc_owns_its_buffer", False):
            setattr(cls, name, _own_at_birth(current, page))


_own_every_context_at_birth()


# The full dev run of 2026-12-18 (Group 70b) left a made-up spool in dev's shared scan buffer:
# a page's buffer save, sent as its test closed the page, went past every route to dev. Once
# page.close() is called, Playwright's client holds each request of that page a route would
# see (BrowserContext._on_route returns at once for a page whose close was called), and its
# server keeps it as a route in flight; when a teardown then takes the context's last route
# off (`page.context.unroute_all(...)`, in nine e2e files), the server drops the context's
# route interceptor and each such route goes on to the network (server/browserContext.js:
# removeRequestInterceptor, then Route.removeHandler, then continue). So Page.close first
# takes the page to about:blank and makes one round trip with the browser: every request the
# page sent is answered by its routes while it is still open (once the blank page commits,
# its scripts are gone and it sends nothing more), and none is held for an unroute to let
# through. A close that runs the page's beforeunload (`run_before_unload=True`) is left as
# asked. Pinned by tests/test_closing_page_sends_nothing_70b.py. Not covered: a page closed
# any other way (its context's close, which lets nothing through, or the page's own
# window.close()).
def _leave_before_close(close):
    """`close`, Page.close, taking the page to about:blank and making one round trip with
    the browser before it closes, so nothing the page sent is held when its routes come off."""
    import functools

    @functools.wraps(close)
    def leave_then_close(self, *args, **kwargs):
        if not kwargs.get("run_before_unload") and not self.is_closed():
            try:
                self.goto("about:blank", wait_until="commit", timeout=5_000)
                self.evaluate("0")   # the round trip: the routes answer what it sent first
            except Exception:
                pass    # a page that won't leave (it crashed, a dialog holds it) closes as it is
        return close(self, *args, **kwargs)
    leave_then_close.fcc_leaves_before_close = True
    return leave_then_close


def _leave_every_page_before_it_closes() -> None:
    try:
        from playwright.sync_api import Page
    except ImportError:   # no Playwright here, so no page to close
        return
    if not getattr(Page.close, "fcc_leaves_before_close", False):
        Page.close = _leave_before_close(Page.close)


_leave_every_page_before_it_closes()


# The check of the end check's fixes (N8): tests/test_shared_buffer_68_7.py reads an address
# a test writes out, so one put together at run time (a `%` or a `.format()`, a
# PurePosixPath, a name holding part of it, a urljoin of a base it can't read) passed. So
# each request a test sends through requests (each redirect's hop too) or a Playwright
# request context is judged as it goes, and one that would write dev FCC's shared scan
# buffer is refused unsent (DevBufferWrite): anything to /api/buffer/clear, from any test,
# and a POST of /api/state/buffer from a test not marked `shared_buffer`, at this run's FCC
# port on any host, at an address with no host (a Playwright context's base URL), or at one
# whose host or port can't be read, the path read as Werkzeug reads it (its escapes
# decoded, runs of '/' made one, its dot segments resolved; in any case). Outside a test
# nothing is refused. Not covered: urllib, http.client, a raw socket, a subprocess, and a
# page's own fetch (its buffer is its context's own, and no page sends /api/buffer/clear).
class DevBufferWrite(AssertionError):
    """A request a test sent that would write dev FCC's shared scan buffer, refused unsent."""


_FCC_PORT = (prod_guard.addr(DEFAULT_BASE_URL) or ("", 8000))[1]


def devs_buffer_write(method, url, item, page=False):
    """What `method url`, sent while `item` (the running test, or None) runs, would do to
    dev FCC's shared scan buffer ("empties", "replaces"), or None. A page's own request
    that a route handler passes on (`page`) reads it too ("reads"): the page's buffer is
    its context's own (N9)."""
    import posixpath
    import re
    from urllib.parse import unquote

    if item is None:
        return None
    text = url.decode("utf-8", "replace") if isinstance(url, (bytes, bytearray)) else str(url)
    parts = urlsplit(text)
    path = posixpath.normpath(re.sub(r"/{2,}", "/", "/" + unquote(parts.path))).rstrip("/").lower()
    verb = str(method or "GET").upper()
    if path == "/api/buffer/clear":
        what = "empties"
    elif path == "/api/state/buffer" and owns_its_buffer(item) and (verb == "POST" or page):
        what = "replaces" if verb == "POST" else "reads"
    else:
        return None
    if parts.netloc:
        at = prod_guard.addr(text)
        if at is not None and at[1] != _FCC_PORT:
            return None
    return what


def _refuse_buffer_write(method, url) -> None:
    item = _BUFFER_TEST[0]
    what = devs_buffer_write(method, url, item)
    if what:
        raise DevBufferWrite(
            f"{item.nodeid} sent {str(method).upper()} {url}, which {what} the scan buffer every "
            f"dashboard on dev shares, so conftest refused it unsent (the check of the end check's "
            f"fixes, N8). A browser test's page has a buffer of its own (conftest's context "
            f"fixture); a test of the route itself uses the app's test client; a test that means "
            f"dev's buffer is marked shared_buffer, reads it first, puts it back and never clears it.")


def _checked_request(call, verb):
    """`call`, a Playwright request context's method, refusing a write of dev's buffer."""
    import functools

    @functools.wraps(call)
    def checked(self, url_or_request, *args, **kwargs):
        method = verb or kwargs.get("method") or getattr(url_or_request, "method", None) or "GET"
        _refuse_buffer_write(method, getattr(url_or_request, "url", url_or_request))
        return call(self, url_or_request, *args, **kwargs)
    checked.fcc_refuses_buffer_writes = True
    return checked


def _refuse_devs_buffer_writes() -> None:
    import functools

    try:
        import requests
    except ImportError:   # no requests here: nothing of it to check
        requests = None
    if requests is not None and not getattr(requests.Session.send, "fcc_refuses_buffer_writes", False):
        send = requests.Session.send

        @functools.wraps(send)
        def send_checked(self, request, **kwargs):
            _refuse_buffer_write(request.method, request.url)
            return send(self, request, **kwargs)
        send_checked.fcc_refuses_buffer_writes = True
        requests.Session.send = send_checked
    try:
        from playwright.sync_api import APIRequestContext, Route
    except ImportError:
        return
    for name, verb in (("fetch", None), ("get", "GET"), ("post", "POST"), ("put", "PUT"),
                       ("patch", "PATCH"), ("delete", "DELETE"), ("head", "HEAD")):
        call = getattr(APIRequestContext, name)
        if not getattr(call, "fcc_refuses_buffer_writes", False):
            setattr(APIRequestContext, name, _checked_request(call, verb))
    for name in ("continue_", "fetch"):
        call = getattr(Route, name)
        if not getattr(call, "fcc_refuses_buffer_writes", False):
            setattr(Route, name, _guarded_pass(call, name))
    for name in ("fulfill", "abort", "fallback"):
        call = getattr(Route, name)
        if not getattr(call, "fcc_refuses_buffer_writes", False):
            setattr(Route, name, _unless_settled(call))


# The check of the end check's fixes (N9): tests/test_shared_buffer_68_7.py follows a route
# handler to each function it hands the route to, and a hand-on it can't follow (a route taken
# out of *args or **kw by a subscript, a factory's decorated inner handler) passed while the
# handler sent the page's buffer request past the page's own buffer to dev. So Route.continue_
# and Route.fetch are judged as they go: the page's request for dev FCC's shared scan buffer (a
# read or a save of it, in a test not marked shared_buffer, or a clear, in any) is never passed
# on. Either falls back instead, so the page's own buffer answers it as route.fallback() would;
# a fetch() hands its handler an empty answer that sent nothing (_RefusedFetch), and what that
# handler call does with the route after it does nothing (the next handler, the page's own
# buffer, gets the route as Playwright hands it on); and either fails the test at its end,
# naming the request (_no_buffer_request_passed_on). Never an exception in the handler: one
# there closes Playwright's whole connection, the session's browser with it.
_REFUSED_PASSES = []


class _RefusedFetch:
    """What a refused route.fetch() hands its handler: an empty JSON answer that sent
    nothing (the page's own buffer answered the page). The test fails at its end, so what the
    handler makes of it doesn't matter."""
    status = 200
    status_text = "OK"
    ok = True
    headers = {"content-type": "application/json"}
    headers_array = [{"name": "content-type", "value": "application/json"}]

    def __init__(self, route, kwargs):
        try:
            self.url = kwargs.get("url") or route.request.url
        except Exception:  # noqa: BLE001 - a route Playwright can't describe
            self.url = kwargs.get("url") or ""

    def body(self):
        return b"[]"

    def text(self):
        return "[]"

    def json(self):
        return []

    def dispose(self):
        return None


def _route_pass(route, how, kwargs):
    """Why `route.<how>(**kwargs)`, called by a test's route handler, would pass the page's
    request for dev's buffer on to dev (and the record of it), or None."""
    item = _BUFFER_TEST[0]
    try:
        request = route.request
        method = kwargs.get("method") or request.method
        url = kwargs.get("url") or request.url
    except Exception:  # noqa: BLE001 - a route Playwright can't describe: nothing to judge
        return None
    what = devs_buffer_write(method, url, item, page=True)
    if not what:
        return None
    why = (f"{item.nodeid}: a route handler passed the page's {str(method).upper()} {url} on with "
           f"route.{how}(), which {what} the scan buffer every dashboard on dev shares")
    _REFUSED_PASSES.append(why)
    return why


def _handler_call():
    """The route handler call running now: the sync API runs each in a greenlet of its own."""
    try:
        import greenlet
    except ImportError:   # no sync API here
        return None
    return greenlet.getcurrent()


def _answered_here(route):
    """Whether conftest answered `route` itself in the handler call running now. Playwright
    hands the same route to the next handler once one falls back, so the mark holds in that
    call only: the next handler (the page's own buffer) answers it as usual."""
    mark = getattr(route, "_fcc_answered_in", None)
    return mark is not None and mark is _handler_call()


def _guarded_pass(call, how):
    """`call` (Route.continue_ or Route.fetch), never passing the page's buffer request on."""
    import functools

    @functools.wraps(call)
    def passed(self, *args, **kwargs):
        if _answered_here(self):
            return _RefusedFetch(self, kwargs) if how == "fetch" else None
        why = _route_pass(self, how, kwargs)
        if not why:
            return call(self, *args, **kwargs)
        try:
            self.fallback(**{k: v for k, v in kwargs.items() if k in ("url", "method", "headers", "post_data")})
        except Exception:  # noqa: BLE001 - a route already handled: the test fails at its end anyway
            pass
        self._fcc_answered_in = _handler_call()
        return _RefusedFetch(self, kwargs) if how == "fetch" else None
    passed.fcc_refuses_buffer_writes = True
    return passed


def _unless_settled(call):
    """`call` (Route.fulfill, .abort or .fallback), doing nothing in a handler call whose
    route conftest answered itself (_guarded_pass): it goes on as if its fetch() had answered."""
    import functools

    @functools.wraps(call)
    def unless(self, *args, **kwargs):
        if _answered_here(self):
            return None
        return call(self, *args, **kwargs)
    unless.fcc_refuses_buffer_writes = True
    return unless


@pytest.fixture(autouse=True)
def _no_buffer_request_passed_on():
    """N9: a test whose route handler passed its page's request for dev's scan buffer on fails
    at its end, naming each; conftest answered each continue_() and fetch() from the page's own
    buffer instead, so nothing reached dev."""
    del _REFUSED_PASSES[:]
    yield
    say_refused_passes()


def say_refused_passes():
    """Raise DevBufferWrite naming each pass recorded since the test began, once each, and
    forget them (what _no_buffer_request_passed_on runs at a test's end)."""
    refused = list(dict.fromkeys(_REFUSED_PASSES))
    del _REFUSED_PASSES[:]
    if refused:
        raise DevBufferWrite(
            "\n".join(refused) + "\nconftest answered each from the page's own buffer instead, so "
            "nothing reached dev (the check of the end check's fixes, N9). Pass the page's request on "
            "with route.fallback(), which reaches its own buffer, or answer it in the handler.")


_refuse_devs_buffer_writes()


def quiet_heartbeat(page) -> None:
    """Abort the dashboard's own status polls (the cold /api/logs fetch and
    the /api/dashboard_pulse heartbeat) for a test that injects state those
    polls own: a synthetic log row, a local audit flag. A real answer landing
    between the injection and the assertion repaints that state, and is right
    to (Group 38's lesson); in one sweep it took a 🛑 Review row and closed
    the audit panel (Group 45.8). Install before page.goto."""
    page.route("**/api/dashboard_pulse*", lambda route: route.abort())
    page.route("**/api/logs*", lambda route: route.abort())


# A made-up printer fleet for visual snapshots (readability review,
# 2026-10-21). Once the snapshot comparator compared colours, a capture of the
# live Printer Status (dev's printers, their states, the spools on their heads
# and the grams left) could match its baseline only until the next print.
# Every source the widget reads answers this fixed fleet instead: the
# heartbeat's printer_status section (the heartbeat carries only that and fixed
# ⚠️ Low stock and 🏷️ Backlog counts, VISUAL_LOW_STOCK and VISUAL_BACKLOG, so the
# log, the Queue and the rest of the page stay as loaded) and the
# fan-out's printer map, slot bindings and head contents (which keeps the
# heartbeat's states, as PrusaLink reports them). Each head: (id, bound to a
# box slot, the spool on it).
VISUAL_FLEET = {
    "ZZ Visual XL": {"state": {"state": "PRINTING", "is_active": True}, "heads": [
        ("ZV-1", True, {"id": 9101, "color": "E0A030", "color_direction": "longitudinal", "remaining_weight": 811,
                        "initial_weight": 1000, "display": "#9101 Visual Gold PLA", "material": "PLA"}),
        ("ZV-2", True, None),
        ("ZV-3", True, {"id": 9103, "color": "7B2CBF", "color_direction": "longitudinal", "remaining_weight": 432,
                        "initial_weight": 1000, "display": "#9103 Visual Purple PETG", "material": "PETG"}),
    ]},
    "ZZ Visual INDX": {"state": {"state": "IDLE", "is_active": False}, "heads": [("ZW-1", False, None), ("ZW-2", False, None)]},
}


# The ⚠️ Low stock count the visual fleet's heartbeat carries (Group 57.2), so a
# snapshot shows a real count, the same on every run (Group 57 review: without
# it the button showed its "–" placeholder, the state before any heartbeat).
VISUAL_LOW_STOCK = {"read_ok": True, "count": 7, "low": 3, "out": 4, "threshold_g": 250.0}
# And the 🏷️ Backlog count, which the page shows as "(–)" until its first
# answer (Group 57 review, round 3; it read a made-up "(0)" before).
VISUAL_BACKLOG = {"read_ok": True, "count": 0, "spools": 0, "filaments": 0}


def fixed_title_counts(page, backlog=53, queue=0, low=1, out=11) -> None:
    """The title bar's three counts, the same on every run (Group 57 review): the
    bar's room depends on their width, so a test that measures it must not read
    dev's live numbers (a Queue reaching 10 changed the answer). The heartbeat
    is read from dev and its label_backlog / low_stock sections are rewritten
    in this page; the queue answers `queue` made-up items. Install before
    page.goto, after any catch-all route (this one must win)."""
    import json as _json

    def pulse(route):
        resp = route.fetch()
        try:
            body = resp.json()
        except Exception:
            route.fulfill(response=resp)
            return
        if isinstance(body, dict):
            if "label_backlog" in body:
                body["label_backlog"] = {"read_ok": True, "count": backlog, "spools": backlog, "filaments": 0}
            if "low_stock" in body:
                body["low_stock"] = {"read_ok": True, "count": low + out, "low": low, "out": out,
                                     "threshold_g": 250.0}
        route.fulfill(response=resp, body=_json.dumps(body))

    def queue_items(route):
        # FCC keeps the queue since Group 70's review: a change goes to its add, remove
        # or clear, whose answer is the queue as FCC holds it (here, always these items).
        items = [{"id": 990000 + i, "type": "spool", "display": f"#{990000 + i}"} for i in range(queue)]
        if route.request.method == "GET":
            route.fulfill(status=200, content_type="application/json", body=_json.dumps(items))
        else:
            route.fulfill(status=200, content_type="application/json",
                          body=_json.dumps({"success": True, "queue": items, "rev": None}))

    page.route("**/api/dashboard_pulse*", pulse)
    page.route("**/api/state/queue", queue_items)
    page.route("**/api/state/queue/*", queue_items)


def stub_printer_fleet(page, fleet=None) -> None:
    """Answer every source of the Printer Status widget with `fleet`
    (VISUAL_FLEET by default) for this page, so a snapshot that shows the
    widget is the same on every run. Install before page.goto; GETs for
    anything else fall through to earlier routes and the network."""
    import json as _json
    from urllib.parse import parse_qs, unquote, urlsplit
    fleet = fleet or VISUAL_FLEET
    rows, pmap, items, bound = {}, {}, {}, {}
    for name, printer in fleet.items():
        heads = printer["heads"]
        rows[name] = {"state": printer["state"], "toolheads": [
            {"id": hid, "position": i, "unbound": not is_bound, "item": item, "loaded_count": 1 if item else 0}
            for i, (hid, is_bound, item) in enumerate(heads)]}
        pmap[name] = [{"location_id": hid, "position": i} for i, (hid, _b, _item) in enumerate(heads)]
        bound[name] = {hid: [{"box": "ZV-BOX", "slot": str(i + 1)}]
                       for i, (hid, is_bound, _item) in enumerate(heads) if is_bound}
        items.update({hid: item for (hid, _b, item) in heads})

    def handle(route):
        url = urlsplit(route.request.url)
        if url.path.startswith("/api/dashboard_pulse"):
            body = {"printer_status": rows, "low_stock": VISUAL_LOW_STOCK, "label_backlog": VISUAL_BACKLOG}
        elif url.path == "/api/printer_map":
            body = {"printers": pmap}
        elif url.path.startswith("/api/machine/") and url.path.endswith("/toolhead_slots"):
            name = unquote(url.path[len("/api/machine/"):-len("/toolhead_slots")])
            body = {"toolheads": bound.get(name, {}), "printer_pool": []}
        elif url.path == "/api/get_contents" and (parse_qs(url.query).get("id") or [""])[0].upper() in items:
            item = items[(parse_qs(url.query).get("id") or [""])[0].upper()]
            body = [item] if item else []
        else:
            route.fallback()
            return
        route.fulfill(status=200, content_type="application/json", body=_json.dumps(body))
    page.route("**/api/**", handle)


# ---------------------------------------------------------------------------
# Dryer box seeders (API + UI flavors)
# ---------------------------------------------------------------------------

@pytest.fixture
def seed_dryer_box(api_base_url: str):
    """API-path seeder: PUT bindings onto a Dryer Box via the new API.

    Signature: seed_dryer_box(box_id, slot_targets={'1': 'XL-1', '2': None, ...})

    Gracefully skips when the bindings endpoint isn't deployed yet (Phase 2
    hasn't shipped) — lets M0 baseline tests run without the new API.
    """
    def _seed(box_id: str, slot_targets: typing.Optional[dict] = None) -> dict:
        if slot_targets is None:
            slot_targets = {}
        try:
            r = requests.put(
                f"{api_base_url}/api/dryer_box/{box_id}/bindings",
                json={"slot_targets": slot_targets},
                timeout=5,
            )
        except requests.RequestException as exc:
            pytest.skip(f"Bindings endpoint unreachable: {exc}")
        if r.status_code == 404:
            pytest.skip("Bindings endpoint not deployed yet (expected before M3)")
        r.raise_for_status()
        return r.json()

    return _seed


@pytest.fixture
def seed_via_ui(api_base_url: str):
    """UI-path seeder: click through Location Manager to set per-slot bindings.

    Exists so every API-seeded test has a UI-path twin. Returns a callable that
    receives a Playwright Page plus the same args as `seed_dryer_box`.

    Phase 2 UI ships with M4 — until then this fixture skips.
    """
    def _seed(page, box_id: str, slot_targets: typing.Optional[dict] = None) -> None:
        pytest.skip("UI bindings path ships with M4; use seed_dryer_box until then.")

    return _seed


# ---------------------------------------------------------------------------
# Borrowing a real dev Dryer Box's slot bindings (2026-09-13 sweep triage, item 3)
# ---------------------------------------------------------------------------
#
# Many E2E tests need a binding such as PM-DB-1 slot 1 -> XL-1. They used to
# snapshot the box's slot_targets at setup and PUT that snapshot back at
# teardown. That restores whatever was OBSERVED, so one run interrupted before
# teardown turns its temporary binding into dev state that every later run
# faithfully restores (dev carried a stale PM-DB-1 slot 1 -> XL-1 until
# 2026-09-13). Borrowing now works against a FIXED baseline instead:
#   - before the first write, the box must hold exactly its baseline, or the
#     test fails loudly WITHOUT touching anything (the leftover might be
#     deliberate hand-made dev state, so it is never silently overwritten);
#   - teardown always PUTs the baseline back, never an observed snapshot.
#
# Why a baseline and not a test-only box: the tests need a single-slot box that
# already exists in dev AND the reset-dev snapshot (a new row would change every
# location list and visual baseline that renders locations). The PolyMaker boxes
# fit, and they are unbound in the snapshot, so the baseline is simply "no bindings".
#
# Keep this in step with the local reset-dev snapshot's
# setup-and-rebuild/seeds/local/locations-seed.json so `pytest --reset-dev`
# restores exactly this state (pinned by tests/test_box_binding_loans.py on a PC
# that has the snapshot). Borrowing a box that isn't listed fails.
DEV_BOX_BINDING_BASELINES: typing.Dict[str, typing.Dict[str, str]] = {
    "PM-DB-1": {},
    "PM-DB-2": {},
    "PM-DB-4": {},
    "PM-DB-5": {},
    # Group 45.5: the 6-slot test box (Quick-Swap overlays, the printer pool,
    # the multi-slot Feeds save). Its old seed binding {"1": "PRINTER:XL"} was
    # a leftover, not dev state anyone wanted (Derek, 2026-10-13).
    "TST-MDB-1": {},
}


def _normalized_slot_targets(slot_targets) -> typing.Dict[str, str]:
    """Slot keys as strings; unbound slots (None / blank) dropped, the way
    storage drops them (absence == unassigned)."""
    if not isinstance(slot_targets, dict):
        return {}
    return {
        str(k): str(v) for k, v in slot_targets.items()
        if v is not None and str(v).strip() != ""
    }


class BoxBindingLoans:
    """Tracks the dev Dryer Boxes one test has borrowed; see the section note.

    `http` is injectable so the precondition and restore rules can be unit
    tested without a container (tests/test_box_binding_loans.py).
    """

    def __init__(self, api_base_url: str, http=None,
                 baselines: typing.Optional[typing.Dict[str, dict]] = None):
        self.api = api_base_url.rstrip("/")
        self.http = http if http is not None else requests
        self.baselines = DEV_BOX_BINDING_BASELINES if baselines is None else baselines
        self.borrowed: typing.List[str] = []

    def _url(self, box: str) -> str:
        return f"{self.api}/api/dryer_box/{box}/bindings"

    def _current(self, box: str) -> typing.Dict[str, str]:
        try:
            r = self.http.get(self._url(box), timeout=5)
        except requests.RequestException as exc:
            pytest.fail(f"borrow_box_bindings: could not read {box}'s bindings: {exc}",
                        pytrace=False)
        if r.status_code != 200:
            pytest.fail(
                f"borrow_box_bindings: GET {self._url(box)} answered {r.status_code} "
                f"({r.text[:200]!r}). Is {box} still a Dryer Box in dev?",
                pytrace=False,
            )
        return _normalized_slot_targets((r.json() or {}).get("slot_targets"))

    def _put(self, box: str, slot_targets: dict) -> typing.Optional[str]:
        """PUT `slot_targets`; return None on success, else what went wrong."""
        try:
            r = self.http.put(self._url(box), json={"slot_targets": slot_targets}, timeout=5)
        except requests.RequestException as exc:
            return f"{exc}"
        if r.status_code != 200:
            return f"HTTP {r.status_code}: {r.text[:300]}"
        return None

    def borrow(self, box: str, slot_targets: typing.Optional[dict] = None) -> dict:
        """Claim `box` for this test, optionally writing `slot_targets` to it.

        Returns the box's baseline. The first borrow of a box in a test checks
        that it holds exactly its baseline; later borrows of the same box just
        write (the test already owns it).
        """
        if box not in self.baselines:
            pytest.fail(
                f"borrow_box_bindings: {box} has no fixed baseline. Add it to "
                f"conftest.DEV_BOX_BINDING_BASELINES (matching the local reset-dev "
                f"snapshot, setup-and-rebuild/seeds/local/locations-seed.json) before a "
                f"test may borrow it.",
                pytrace=False,
            )
        baseline = _normalized_slot_targets(self.baselines[box])
        if box not in self.borrowed:
            observed = self._current(box)
            if observed != baseline:
                pytest.fail(
                    f"borrow_box_bindings: {box} is not at its test baseline, so "
                    f"this test did not touch it.\n"
                    f"  expected slot_targets: {baseline!r}\n"
                    f"  found slot_targets:    {observed!r}\n"
                    f"This is usually a binding left behind by an earlier run that "
                    f"was interrupted before teardown (the old fixtures restored "
                    f"whatever they found, so a leftover became permanent). If "
                    f"nobody set it on purpose, put {box} back: Location Manager -> "
                    f"{box} -> Slot -> Toolhead Feeds -> clear every slot -> Save, "
                    f"or PUT {{\"slot_targets\": {baseline!r}}} to "
                    f"/api/dryer_box/{box}/bindings. If it IS deliberate dev "
                    f"state, leave it and point the test at another box.",
                    pytrace=False,
                )
            # Registered BEFORE the write, so a write that half-lands is still
            # put back at teardown.
            self.borrowed.append(box)
        if slot_targets is not None:
            problem = self._put(box, slot_targets)
            if problem:
                pytest.fail(
                    f"borrow_box_bindings: could not set {box} slot_targets to "
                    f"{slot_targets!r}: {problem}",
                    pytrace=False,
                )
        return dict(baseline)

    def restore_all(self) -> None:
        """PUT every borrowed box back to its baseline (latest borrow first).
        Tries every box, then fails loudly naming any that could not be restored."""
        problems = []
        for box in reversed(self.borrowed):
            baseline = _normalized_slot_targets(self.baselines[box])
            problem = self._put(box, baseline)
            if problem:
                problems.append(f"  {box} -> {baseline!r}: {problem}")
        self.borrowed.clear()
        if problems:
            pytest.fail(
                "borrow_box_bindings: teardown could NOT restore these dev boxes to "
                "their baseline; the next run that borrows them will refuse to "
                "start until they are put back:\n" + "\n".join(problems),
                pytrace=False,
            )


@pytest.fixture
def borrow_box_bindings(api_base_url: str):
    """Factory: borrow a dev Dryer Box's slot bindings for one test.

        def test_x(borrow_box_bindings):
            borrow_box_bindings("PM-DB-1", {"1": "XL-1"})   # check baseline, then bind
            borrow_box_bindings("PM-DB-5")                   # check baseline only

    Fails loudly (and changes nothing) when the box isn't at its fixed baseline
    in DEV_BOX_BINDING_BASELINES; teardown always restores that baseline, even
    when the test (or a fixture built on this one) fails or skips.
    """
    loans = BoxBindingLoans(api_base_url)
    yield loans.borrow
    loans.restore_all()


# ---------------------------------------------------------------------------
# Quick-Swap overlay fixture (Group 26.3)
# ---------------------------------------------------------------------------

# The Quick-Swap overlay tests' slot (Group 45.5). TST-MDB-1 is a dev TEST box
# (6 slots, no bindings at its baseline). Its slot 1 holds #123, dev's copy of
# one of Derek's real spools: since dev's 2026-11-13 refresh its Spoolman is a
# copy of prod's, so no dev spool is made up any more. The refresh's fixtures
# phase put it there, and `setup-and-rebuild/refresh_dev_from_prod.py fixtures
# --apply` puts it back. The fixture used to take the first loaded slot in ANY
# dryer box, which on dev meant Derek's real boxes (CR-MDB-1, then LR-MDB-1),
# and it put back whatever binding it had found there.
QUICKSWAP_TEST_BOX = "TST-MDB-1"
QUICKSWAP_TEST_SLOT = "1"
QUICKSWAP_TEST_TOOLHEAD = "XL-1"


@pytest.fixture
def bound_loaded_slot(api_base_url, borrow_box_bindings):
    """A fixed bound + loaded Quick-Swap slot for overlay/confirm tests.

    The Quick-Swap confirm overlay + bind-picker only render for a slot that is
    (a) bound to a REAL toolhead and (b) actually holds a spool. This borrows
    QUICKSWAP_TEST_BOX through `borrow_box_bindings` (so it must be at its
    fixed baseline, and teardown always restores that baseline) and binds
    QUICKSWAP_TEST_SLOT to QUICKSWAP_TEST_TOOLHEAD. No spool is ever moved.
    Yields ``{"box", "slot", "toolhead", "spool_id"}``.

    Fails, rather than skips, when the slot holds no spool or the toolhead has
    left the fleet: either is dev data drifting under the tests, and a skip
    would hide every test built on this fixture.
    """
    box, slot, toolhead = QUICKSWAP_TEST_BOX, QUICKSWAP_TEST_SLOT, QUICKSWAP_TEST_TOOLHEAD
    pm = requests.get(f"{api_base_url}/api/printer_map", timeout=8).json().get("printers", {})
    toolheads = {
        str(e.get("location_id", "")).strip().upper()
        for entries in pm.values() for e in (entries or [])
    }
    if toolhead not in toolheads:
        pytest.fail(f"bound_loaded_slot: {toolhead} is no longer a toolhead in dev's "
                    f"printer_map; point QUICKSWAP_TEST_TOOLHEAD at one that is.", pytrace=False)
    contents = requests.get(f"{api_base_url}/api/get_contents?id={box}", timeout=8).json() or []
    spool_id = next((it.get("id") for it in contents
                     if str(it.get("slot", "")).replace('"', '').strip() == slot), None)
    if spool_id is None:
        pytest.fail(f"bound_loaded_slot: {box} slot {slot} holds no spool, and the Quick-Swap "
                    f"overlays only open on a loaded slot. It held #123, dev's copy of a real "
                    f"spool, which `setup-and-rebuild/refresh_dev_from_prod.py fixtures --apply` "
                    f"puts back (run it without --apply first to see what it would do).",
                    pytrace=False)
    borrow_box_bindings(box, {slot: toolhead})
    yield {"box": box, "slot": slot, "toolhead": toolhead, "spool_id": spool_id}


@pytest.fixture
def real_toolhead(api_base_url):
    """A pure (non-dual-role) toolhead location id for the bind-slot picker.

    The bind-slot picker's single-toolhead branch only renders for a location
    row typed 'Tool Head' / 'MMU Slot' / 'No MMU Direct Load'. A dual-role
    Printer row (e.g. CORE1, whose sole toolhead is named after the printer
    rather than `<printer>-N`) makes the picker's printer-branch option list
    empty, so it never mounts — which is why `bound_loaded_slot` (which can
    yield CORE1) is wrong for the bind-picker test. Skips when the fleet has no
    pure toolhead.
    """
    pm = requests.get(f"{api_base_url}/api/printer_map", timeout=5).json().get("printers", {})
    toolhead_ids = [
        str(e.get("location_id", "")).strip().upper()
        for entries in pm.values() for e in (entries or [])
        if str(e.get("location_id", "")).strip()
    ]
    locs = requests.get(f"{api_base_url}/api/locations", timeout=8).json()
    rows = locs.get("locations") if isinstance(locs, dict) else locs
    types = {
        str(r.get("LocationID", "")).upper(): str(r.get("Type", ""))
        for r in (rows or [])
    }
    for tid in toolhead_ids:
        t = types.get(tid, "")
        if t and t != "Printer":
            return tid
    pytest.skip("No pure (non-Printer) toolhead in the fleet for the bind picker.")


# ---------------------------------------------------------------------------
# Snapshot / scan helpers
# ---------------------------------------------------------------------------

BASELINE_DIR = os.path.join(os.path.dirname(__file__), "__screenshots__", "chromium-1600x1300")
_UPDATE_BASELINES = os.environ.get("UPDATE_VISUAL_BASELINES", "").lower() in ("1", "true", "yes")

# Per-channel RGB delta a pixel may drift (sub-pixel AA, hinting) and still match.
SNAPSHOT_PIXEL_THRESHOLD = 15


def compare_screenshot(baseline_path: str, actual_bytes: bytes, *,
                       max_diff_pixel_ratio: float = 0.01) -> typing.Optional[str]:
    """Compare a screenshot with its baseline file: None if they match, else
    a human-readable summary (and `<name>.actual.png` / `<name>.diff.png`
    written next to the baseline).

    The images are compared in RGB. Pillow's getbbox() on an RGBA image looks
    at the alpha band only (its `alpha_only` default), and two opaque
    screenshots differ in no alpha at all, so every pair of the same size
    "matched" and only a size change could ever fail (readability review,
    2026-10-21: a solid green image matched confirm-qr-row.png)."""
    from PIL import Image, ImageChops
    import io

    baseline_img = Image.open(baseline_path).convert("RGB")
    actual_img = Image.open(io.BytesIO(actual_bytes)).convert("RGB")

    if baseline_img.size != actual_img.size:
        # Sub-pixel rounding diffs (±1 px in either dimension) routinely
        # appear between isolation runs and the full sweep depending on
        # what else is in the DOM at capture time. Allow ±1 px and let
        # the per-pixel comparison decide via its 1% tolerance. Group 14.4.
        bw, bh = baseline_img.size
        aw, ah = actual_img.size
        if abs(bw - aw) > 1 or abs(bh - ah) > 1:
            actual_path = baseline_path.replace(".png", ".actual.png")
            actual_img.save(actual_path)
            return (
                f"size mismatch: baseline={baseline_img.size} actual={actual_img.size}. See {actual_path}"
            )
        # Resize the smaller image to the larger image's dimensions so the
        # per-pixel diff has matching shapes. NEAREST avoids introducing
        # interpolation artefacts that would themselves count as drift.
        target_size = (max(bw, aw), max(bh, ah))
        if baseline_img.size != target_size:
            baseline_img = baseline_img.resize(target_size, Image.NEAREST)
        if actual_img.size != target_size:
            actual_img = actual_img.resize(target_size, Image.NEAREST)

    diff = ImageChops.difference(baseline_img, actual_img)
    if diff.getbbox() is None:
        return None

    # Count pixels that differ beyond a small per-channel threshold to
    # tolerate font/hinting noise.
    threshold = SNAPSHOT_PIXEL_THRESHOLD
    total_pixels = baseline_img.size[0] * baseline_img.size[1]
    worst = diff.point(lambda p: 255 if p > threshold else 0)
    r, g, b = worst.split()
    over = ImageChops.lighter(ImageChops.lighter(r, g), b)
    diff_pixels = over.histogram()[255]
    ratio = diff_pixels / total_pixels
    if ratio <= max_diff_pixel_ratio:
        return None

    # Write diff artifacts for debugging.
    actual_path = baseline_path.replace(".png", ".actual.png")
    diff_path = baseline_path.replace(".png", ".diff.png")
    actual_img.save(actual_path)
    # Amplify diff so it's visible.
    amplified = diff.point(lambda p: min(255, p * 10))
    amplified.save(diff_path)
    return (
        f"{diff_pixels}/{total_pixels} pixels differ "
        f"(ratio={ratio:.4f}, max allowed={max_diff_pixel_ratio}). "
        f"See {actual_path} and {diff_path}"
    )


@pytest.fixture
def snapshot(pytestconfig, request):
    """Visual regression snapshot helper.

    Usage:
        def test_something(page, snapshot):
            page.goto("/")
            snapshot(page, "dashboard-default")

    Behavior:
    - If the baseline file does not exist, it is created from the current
      screenshot and the test passes (with a captured note on `request.node`).
    - If the baseline exists, the current screenshot is diffed against it.
      Mismatches raise AssertionError with a diff image written next to the
      baseline as `<name>.actual.png` and `<name>.diff.png`.
    - Set env UPDATE_VISUAL_BASELINES=1 to force re-capture (overwrite).

    Tolerance defaults to 1% of pixels allowed to differ. The per-pixel
    threshold accepts tiny RGB drift (sub-pixel AA, hint diffs) without
    marking them as a mismatch.
    """
    from playwright.sync_api import Page, Locator

    def _save(screenshot_bytes: bytes, path: str) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(screenshot_bytes)

    def _capture_locator(locator, screenshot_kwargs=None) -> bytes:
        """Screenshot a locator, expanding the viewport first if the
        element is taller/wider than the current window so content
        that would normally require scrolling inside the modal actually
        lands in the image.

        ``screenshot_kwargs`` are forwarded to ``locator.screenshot`` — use
        ``mask=[locator, ...]`` to blank intentionally-nondeterministic regions
        (e.g. QR codes whose payload embeds a per-render session id) so they
        can't drift the pixel diff. Masked regions are painted a solid color by
        Playwright, so the surrounding layout is still pinned.
        """
        page = locator.page
        # Measure the full scrollable dimensions of the locator (not just
        # the visible portion).
        size = locator.evaluate(
            "el => ({w: Math.max(el.scrollWidth, el.getBoundingClientRect().width),"
            "       h: Math.max(el.scrollHeight, el.getBoundingClientRect().height)})"
        )
        w, h = int(size.get("w", 0)) or BASELINE_VIEWPORT["width"], \
               int(size.get("h", 0)) or BASELINE_VIEWPORT["height"]
        # Pad a little so borders/shadows survive the crop.
        desired = {"width": max(w + 40, BASELINE_VIEWPORT["width"]),
                   "height": max(h + 80, BASELINE_VIEWPORT["height"])}
        try:
            page.set_viewport_size(desired)
            # Scroll the element into view so fixed-position overlays render
            # with their full body visible.
            locator.scroll_into_view_if_needed()
            return locator.screenshot(**(screenshot_kwargs or {}))
        finally:
            page.set_viewport_size(BASELINE_VIEWPORT)

    def _capture_page(page, screenshot_kwargs=None) -> bytes:
        """Full-page screenshot with the viewport expanded to the document
        height so Bootstrap fixed-position elements (navbar, modals) and
        tall scrollable content both end up captured. ``screenshot_kwargs``
        go to ``page.screenshot`` (``mask=[...]`` blanks live regions).
        """
        doc_h = page.evaluate(
            "() => Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)"
        )
        desired = {"width": BASELINE_VIEWPORT["width"],
                   "height": max(int(doc_h or 0), BASELINE_VIEWPORT["height"])}
        try:
            page.set_viewport_size(desired)
            return page.screenshot(full_page=True, **(screenshot_kwargs or {}))
        finally:
            page.set_viewport_size(BASELINE_VIEWPORT)

    def _snap(page_or_locator, name: str, *, max_diff_pixel_ratio: float = 0.01, full_page: bool = True, **kwargs) -> None:
        filename = name if name.endswith(".png") else f"{name}.png"
        baseline_path = os.path.join(BASELINE_DIR, filename)

        # Capture current screenshot as bytes (don't write yet).
        if isinstance(page_or_locator, Locator):
            try:
                actual = _capture_locator(page_or_locator, kwargs)
            except Exception:
                # Fallback: plain locator screenshot if viewport resize
                # isn't supported (e.g. headless context quirk).
                actual = page_or_locator.screenshot(**kwargs)
        else:
            try:
                actual = _capture_page(page_or_locator, kwargs)
            except Exception:
                actual = page_or_locator.screenshot(full_page=full_page, **kwargs)

        baseline_exists = os.path.isfile(baseline_path)
        if _UPDATE_BASELINES or not baseline_exists:
            _save(actual, baseline_path)
            # Tag for reporter; not a failure.
            if not hasattr(request.node, "_visual_baselines_created"):
                request.node._visual_baselines_created = []
            request.node._visual_baselines_created.append(filename)
            return

        diff_msg = compare_screenshot(baseline_path, actual, max_diff_pixel_ratio=max_diff_pixel_ratio)
        if diff_msg is not None:
            raise AssertionError(f"Visual regression for {filename}: {diff_msg}")

    return _snap


@pytest.fixture
def scan(api_base_url: str):
    """Synthetic scan helper — posts directly to /api/identify_scan.

    This is the fast API-path variant. UI-path tests should type into the
    scan input on the dashboard instead of using this fixture.
    """
    def _scan(text: str, source: str = "test") -> dict:
        # `confirmed_fed_heads` as a current page sends it (Group 40.0c): a slot
        # scan whose head runs a spool from elsewhere then asks (head_fed)
        # instead of answering the stale-page "reload" refusal.
        r = requests.post(
            f"{api_base_url}/api/identify_scan",
            json={"text": text, "source": source, "confirmed_fed_heads": []},
            timeout=10,
        )
        r.raise_for_status()
        return r.json()

    return _scan


# ---------------------------------------------------------------------------
# Group 19.1 — opt-in dev-baseline reset before a sweep
# ---------------------------------------------------------------------------

# The local reset-dev snapshot: the two files reset_dev.py restores dev from (its
# LOCATIONS_SEED and SPOOLMAN_SEED; tests/test_host_data_dir_45_9.py pins them
# equal). Git-ignored since 2026-11-13, because they copy the real inventory and
# the repo is public, so a clone has none until `reset_dev.py --capture` makes
# them (setup-and-rebuild/seeds/README.md).
_SNAPSHOT_DIR = os.path.abspath(os.path.join(_HUB_DIR, "..", "setup-and-rebuild", "seeds", "local"))
RESET_DEV_SNAPSHOT = (os.path.join(_SNAPSHOT_DIR, "locations-seed.json"),
                      os.path.join(_SNAPSHOT_DIR, "spoolman-dev-seed.json"))


def _reset_dev_said(out, err, lines: int = 40) -> str:
    """The end of what reset_dev.py printed, for a pytest.exit message: pytest
    shows no captured output when a run exits from a fixture."""
    text = "\n".join((t.decode("utf-8", "replace") if isinstance(t, bytes) else t).rstrip()
                     for t in (out, err) if t).strip()
    if not text:
        return " reset_dev.py printed nothing."
    return "\nreset_dev.py said:\n" + "\n".join("  " + ln for ln in text.splitlines()[-lines:])


def _wait_for_server(base_url: str, timeout: int = 60) -> None:
    """Poll until the FCC app answers (reset_dev.py docker-restarts it)."""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            r = requests.get(base_url, timeout=3)
            if r.status_code < 500:
                return
            last = r.status_code
        except requests.RequestException as exc:
            last = exc
        time.sleep(1.5)
    pytest.exit(
        f"reset-dev: server at {base_url} did not come back within {timeout}s "
        f"(last: {last}).",
        returncode=3,
    )


@pytest.fixture(scope="session", autouse=True)
def _reset_dev_baseline(request):
    """Restore dev to the local reset-dev snapshot (setup-and-rebuild/seeds/local/,
    made by reset_dev.py --capture; setup-and-rebuild/seeds/README.md) before
    the session — OPT-IN.

    No-op unless `--reset-dev` / `--reset-dev-prune` (or RESET_DEV_BEFORE_SWEEP=1
    / RESET_DEV_PRUNE=1) is set, so a normal single-test run never triggers a
    docker restart or Spoolman reconcile. Intended for FULL sweeps: it runs the
    host `reset_dev.py` (non-destructive restore by default; `--prune` deletes
    sweep-created records too) and waits for the container to come back before
    any test executes. If the reset fails, the session aborts rather than run
    on a dirty baseline, and the message ends with what reset_dev.py said. A PC
    with no snapshot (a fresh clone) stops before reset_dev.py starts.

    Agent-invoked: Derek doesn't run pytest with these flags himself — Claude
    does, on his behalf, and only opts into `--reset-dev-prune` (destructive)
    with Derek's explicit OK. See setup-and-rebuild/reset_dev.py.

    --offline with a reset is refused before collection (pytest_configure), and
    so is a DEV_SPOOLMAN_URL on prod's port.
    """
    want, prune = _reset_dev_wanted(request.config)
    if not want:
        yield
        return

    script = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..",
                     "setup-and-rebuild", "reset_dev.py")
    )
    if not os.path.exists(script):
        pytest.exit(f"reset-dev requested but {script} not found.", returncode=3)
    missing = [p for p in RESET_DEV_SNAPSHOT if not os.path.exists(p)]
    if missing:
        pytest.exit(
            "reset-dev: the reset-dev snapshot is missing on this PC, so nothing was reset and no "
            f"test ran. Missing: {', '.join(missing)}. It is kept only on the PC that made it (git-ignored "
            "since 2026-11-13; setup-and-rebuild/seeds/README.md). Make one from a known-good dev "
            "with `python setup-and-rebuild/reset_dev.py --capture`, then run again.",
            returncode=3,
        )
    cmd = [sys.executable, script] + (["--prune"] if prune else [])
    print(f"\n[reset-dev] restoring dev baseline before session: {' '.join(cmd)}")
    try:
        # reset_dev.py writes dev's REAL locations.json by absolute path: it is
        # never handed this run's copy (Group 45.9). Its output is kept for the
        # message below, and printed after a reset that worked.
        proc = subprocess.run(cmd, timeout=300, capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              env=env_without_test_data_dir(PYTHONIOENCODING="utf-8"))
    except Exception as exc:  # noqa: BLE001  (it didn't start, or ran past the timeout)
        pytest.exit(
            f"reset-dev failed before sweep ({exc}); aborting so tests don't run on a dirty "
            f"baseline.{_reset_dev_said(getattr(exc, 'stdout', None), getattr(exc, 'stderr', None))}",
            returncode=3,
        )
    if proc.returncode != 0:
        pytest.exit(
            f"reset-dev failed before sweep (reset_dev.py exited {proc.returncode}); aborting so "
            f"tests don't run on a dirty baseline.{_reset_dev_said(proc.stdout, proc.stderr)}",
            returncode=3,
        )
    sys.stdout.write(proc.stdout or "")
    sys.stderr.write(proc.stderr or "")
    # reset_dev.py docker-restarts inventory_hub — wait for it to answer again.
    _wait_for_server(DEFAULT_BASE_URL)
    # This run's copy was taken at conftest import, before the reset (which runs
    # at the first test, after collection). Take it again from the baseline the
    # container has just restored, so host code reads what the reset put there.
    seed_session_locations(FCC_TEST_DATA_DIR)
    yield


# ---------------------------------------------------------------------------
# Utility: skip everything if the dev server isn't reachable
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session", autouse=False)
def require_server(api_base_url: str, pytestconfig):
    """Opt-in fixture for tests that need the live server.

    Kept autouse=False so unit tests don't hit the network. Request it
    explicitly from E2E tests if you want a friendly skip instead of a
    connection error.

    ⚠️ This is NOT gated by --run-integration. That flag guards the real dev
    SPOOLMAN on the NAS; this fixture guards the local FCC container, and the
    two are different services. So whenever the container is UP, ~55 E2E files
    requesting this fixture run — and mutate real dev inventory — even on a
    plain `pytest` run. That surprised everyone (2026-08-03) because the build
    cadence called the plain run "the offline sweep", which it never was.

    `--offline` / FCC_OFFLINE=1 makes that promise real: it skips everything
    that touches the container, giving a genuinely hermetic sweep that cannot
    write to Derek's dev data. Default behaviour is unchanged.
    """
    if _offline_mode(pytestconfig):
        pytest.skip(
            "offline mode (--offline / FCC_OFFLINE=1): skipping tests that "
            "touch the live dev container"
        )
    try:
        r = requests.get(api_base_url, timeout=3)
        if r.status_code >= 500:
            pytest.skip(f"Dev server at {api_base_url} returned {r.status_code}")
    except requests.RequestException as exc:
        pytest.skip(f"Dev server unreachable at {api_base_url}: {exc}")
    return api_base_url


# ---------------------------------------------------------------------------
# Dev Spoolman fixtures (integration tests)
# ---------------------------------------------------------------------------
#
# Centralizes `http://192.168.1.29:7913` so test files don't keep
# duplicating the constant + a `_sm_ok()` helper. The two existing
# integration test files (test_backfill_spool_weights.py,
# test_large_spool_weight_tracking.py) can be migrated to these as a
# follow-up; for now they keep their inline copies to minimize churn.

@pytest.fixture(scope="session")
def dev_spoolman_url() -> str:
    """The URL of the dev Spoolman instance used for integration tests."""
    return DEFAULT_DEV_SPOOLMAN.rstrip("/")


@pytest.fixture(scope="session")
def require_spoolman(dev_spoolman_url: str) -> str:
    """Skip the test if the dev Spoolman isn't reachable.

    Pings `<spoolman>/api/v1/health`. Mirrors the shape of
    `require_server` so opt-in is consistent across the suite.
    """
    try:
        r = requests.get(f"{dev_spoolman_url}/api/v1/health", timeout=3)
    except requests.RequestException as exc:
        pytest.skip(f"Dev Spoolman unreachable at {dev_spoolman_url}: {exc}")
    if not r.ok:
        pytest.skip(f"Dev Spoolman at {dev_spoolman_url} returned {r.status_code}")
    return dev_spoolman_url


# ---------------------------------------------------------------------------
# Throwaway record fixtures (Spoolman integration tests)
# ---------------------------------------------------------------------------
#
# Each integration test creates a uniquely-named filament + spool, exercises
# the path under test, then deletes both in teardown. Names start with
# TEST_RECORD_PREFIX so the orphan-cleanup hook can pick up anything left
# behind by an interrupted run.

def _make_test_name(label: str) -> str:
    """Generate a unique test record name with the canonical prefix."""
    return f"{TEST_RECORD_PREFIX}{label}_{uuid.uuid4().hex[:8]}"


def _delete_answer(spoolman_url: str, entity: str, eid) -> typing.Tuple[bool, str]:
    """Delete one Spoolman record. (True, "") once it is gone: deleted now, or
    Spoolman's 404 (gone already, as after a test that deleted its own record).
    Else (False, why): Spoolman's status and the start of its answer, or what the
    request raised. Never raises."""
    try:
        r = requests.delete(f"{spoolman_url}/api/v1/{entity}/{eid}", timeout=10)
    except requests.RequestException as exc:
        return False, f"no answer ({type(exc).__name__})"
    if r.ok or r.status_code == 404:
        return True, ""
    return False, f"HTTP {r.status_code}: {(r.text or '')[:200]}"


def _looks_like_a_test_record(rec, entity: str) -> bool:
    """A record the prefix marks as a test's: a filament's or a vendor's name
    starting with it, a spool's comment holding it or its filament's name
    starting with it (the sweep's match)."""
    if not isinstance(rec, dict):
        return False
    if entity == "spool":
        comment = rec.get("comment") if isinstance(rec.get("comment"), str) else ""
        fil = rec.get("filament") if isinstance(rec.get("filament"), dict) else {}
        name = fil.get("name")
        return TEST_RECORD_PREFIX in comment or (isinstance(name, str) and name.startswith(TEST_RECORD_PREFIX))
    name = rec.get("name")
    return isinstance(name, str) and name.startswith(TEST_RECORD_PREFIX)


def _record_now(spoolman_url: str, entity: str, eid):
    """Spoolman's record under the id now: ("record", rec), ("gone", None) for
    its 404, or ("unread", why). Never raises."""
    try:
        r = requests.get(f"{spoolman_url}/api/v1/{entity}/{eid}", timeout=10)
    except requests.RequestException as exc:
        return "unread", f"no answer ({type(exc).__name__})"
    if r.status_code == 404:
        return "gone", None
    if not r.ok:
        return "unread", f"HTTP {r.status_code}: {(r.text or '')[:200]}"
    try:
        rec = r.json()
    except ValueError:
        return "unread", "an answer that wasn't JSON"
    if not isinstance(rec, dict) or str(rec.get("id")) != str(eid):
        return "unread", "an answer that wasn't the record"
    return "record", rec


def _filaments_on_vendor(spoolman_url: str, vid):
    """The filaments on vendor `vid` now: (list, None), or (None, why) when
    Spoolman's list can't be read. Listed by `?vendor.id=` and kept only where a
    filament's own vendor is this one (a Spoolman that doesn't know the
    parameter answers every filament). Never raises."""
    try:
        r = requests.get(f"{spoolman_url}/api/v1/filament?vendor.id={vid}", timeout=15)
    except requests.RequestException as exc:
        return None, f"no answer ({type(exc).__name__})"
    if not r.ok:
        return None, f"HTTP {r.status_code}"
    try:
        body = r.json()
    except ValueError:
        return None, "an answer that wasn't JSON"
    if not isinstance(body, list):
        return None, "an answer that wasn't a list"
    return [f for f in body if isinstance(f, dict) and isinstance(f.get("vendor"), dict)
            and str(f["vendor"].get("id")) == str(vid)], None


def _records_on_it(kind: str, ids, names, verbs=("is", "are"), tail="on it") -> str:
    """'filament #30 ('Silk Gold') is on it', 'filaments #30 ('A') and #31 ('B') are on
    it'; past three, 'and N more'. A record with no name in `names` is its number."""
    named = [f"#{x} ({names[x]!r})" if names.get(x) else f"#{x}" for x in ids[:3]]
    if len(ids) > 3:
        named.append(f"{len(ids) - 3} more")
    if len(named) == 1:
        return f"{kind} {named[0]} {verbs[0]} {tail}"
    return f"{kind}s " + ", ".join(named[:-1]) + " and " + named[-1] + f" {verbs[1]} {tail}"


def _vendor_left_why(spoolman_url: str, vid) -> typing.Optional[str]:
    """Read right before a test's vendor is deleted at a teardown: None while no
    filament is on it, else the words of a PytestWarning saying why it stays.
    Spoolman deletes a vendor that still has filaments and clears their
    manufacturer, and a teardown deleted a test's vendor without looking (the
    review of Group 68's check, L1). Never raises."""
    on_it, why = _filaments_on_vendor(spoolman_url, vid)
    later = ("A later run's sweep deletes it, after the test filaments on it, once it is an hour "
             "old and no other filament is on it.")
    if on_it is None:
        return (f"Left the throwaway vendor #{vid} on {spoolman_url}: couldn't read its filaments "
                f"({why}), and deleting a vendor clears the manufacturer of every filament on it. "
                + later)
    if not on_it:
        return None
    named = [f"#{_record_id(f)} ({f.get('name')!r})" for f in on_it[:3]]
    if len(on_it) > 3:
        named.append(f"{len(on_it) - 3} more")
    if len(on_it) == 1:
        which, whose = f"filament {named[0]} is", "its"
    else:
        which, whose = "filaments " + ", ".join(named[:-1]) + " and " + named[-1] + " are", "their"
    return (f"Left the throwaway vendor #{vid} on {spoolman_url}: {which} on it, and deleting the "
            f"vendor would clear {whose} manufacturer. " + later)


def _delete_record(spoolman_url: str, entity: str, eid, made: typing.Optional[dict] = None) -> None:
    """Delete a throwaway record at a test's teardown. Never raises. A delete
    Spoolman refused or didn't answer is a PytestWarning naming the record
    (Group 68.8: it passed in silence, and the record stayed on dev with no word
    of it); a later run's sweep deletes it by its prefix.

    It reads the record first and deletes it only while it is still the one the
    test made (the review of Group 68, E2): dev's Spoolman gives a deleted
    highest id to the next record made, so after a test that deleted its own
    record, the id can name someone else's by teardown. `made` is the record as
    Spoolman answered its POST: the record now must have the same `registered`,
    and either still carry the prefix or have the same name (a spool's
    comment). With no `made`, the record must carry the prefix. One gone
    already is fine, and one whose `registered` differs is another record now,
    left in silence (the test's own is gone). One FCC can't read, and one with
    the test's `registered` that lost the prefix (a test that renamed it, or,
    as `registered` is kept to the second, a record made in the same second
    under the number), is left with a PytestWarning. A vendor is deleted only
    while no filament is on it (the review of Group 68's check, L1: Spoolman
    deletes a vendor that still has filaments and clears their manufacturer);
    one with a filament on it, or whose filaments FCC can't read, is left with
    a PytestWarning (_vendor_left_why)."""
    state, rec = _record_now(spoolman_url, entity, eid)
    if state == "gone":
        return
    if state == "unread":
        warnings.warn(pytest.PytestWarning(
            f"Couldn't read the throwaway {entity} #{eid} on {spoolman_url} before deleting it: "
            f"{rec}. It stays on dev until a later run's sweep deletes it (once it is an hour old)."))
        return
    if made is not None:
        if not _same_registered(rec, made):
            return
        key = "comment" if entity == "spool" else "name"
        if not (_looks_like_a_test_record(rec, entity) or rec.get(key) == made.get(key)):
            warnings.warn(pytest.PytestWarning(
                f"Left the throwaway {entity} #{eid} on {spoolman_url}: it no longer carries the "
                f"test prefix, so FCC can't tell it from a record made in the same second under "
                f"its number. Delete it by hand if it is the test's; no sweep will."))
            return
    elif not _looks_like_a_test_record(rec, entity):
        return
    if entity == "vendor":
        held = _vendor_left_why(spoolman_url, eid)
        if held:
            warnings.warn(pytest.PytestWarning(held))
            return
    ok, why = _delete_answer(spoolman_url, entity, eid)
    if not ok:
        warnings.warn(pytest.PytestWarning(
            f"Couldn't delete the throwaway {entity} #{eid} on {spoolman_url}: {why}. "
            f"It stays on dev until a later run's sweep deletes it (once it is an hour old)."))


def _ensure_test_vendor(spoolman_url: str) -> typing.Optional[int]:
    """Find or create a vendor named `__fcc_test_vendor__` to attach test
    filaments to. Returns the vendor ID or None if Spoolman is unreachable
    (the integration tests are gated by `require_spoolman`, so this is
    purely defensive)."""
    vendor_name = f"{TEST_RECORD_PREFIX}vendor__"
    try:
        r = requests.get(f"{spoolman_url}/api/v1/vendor", timeout=5)
        if r.ok:
            for v in r.json() or []:
                if v.get("name") == vendor_name:
                    return v.get("id")
        c = requests.post(
            f"{spoolman_url}/api/v1/vendor",
            json={"name": vendor_name, "comment": "Auto-created by FCC integration tests"},
            timeout=5,
        )
        if c.ok:
            return (c.json() or {}).get("id")
    except requests.RequestException:
        return None
    return None


@pytest.fixture
def throwaway_filament(require_spoolman: str):
    """Function-scope: create a fresh filament on dev Spoolman.

    Yields the filament dict (parsed from Spoolman's POST response). Hard-
    deletes the record in teardown via DELETE /api/v1/filament/<id>.

    The filament is attached to a long-lived `__fcc_test_vendor__` vendor
    that's auto-created on first use. Vendor records are cheap and rarely
    cause Spoolman validation issues, so we don't recreate them per-test.
    """
    spoolman_url = require_spoolman
    vendor_id = _ensure_test_vendor(spoolman_url)
    name = _make_test_name("filament")
    payload = {
        "name": name,
        "material": "PLA",
        "color_hex": "AABBCC",
        "spool_weight": 250,
        "weight": 1000,
        "density": 1.24,
        "diameter": 1.75,
    }
    if vendor_id is not None:
        payload["vendor_id"] = vendor_id
    r = requests.post(f"{spoolman_url}/api/v1/filament", json=payload, timeout=10)
    if not r.ok:
        pytest.skip(f"Could not create throwaway filament: {r.status_code} {r.text}")
    fil = r.json()
    fid = fil.get("id")
    try:
        yield fil
    finally:
        if fid is not None:
            _delete_record(spoolman_url, "filament", fid, made=fil)


@pytest.fixture
def throwaway_spool(throwaway_filament, require_spoolman: str):
    """Function-scope: create a fresh spool attached to a fresh filament.

    The default 1000g initial weight matches the parent filament's weight
    so weight-related logic (auto-archive on zero, used_weight cap) doesn't
    fire by accident.
    """
    spoolman_url = require_spoolman
    payload = {
        "filament_id": throwaway_filament.get("id"),
        "initial_weight": 1000,
        "used_weight": 0,
        "first_used": None,
        "last_used": None,
        "comment": f"Created by FCC integration test ({_make_test_name('spool')})",
    }
    r = requests.post(f"{spoolman_url}/api/v1/spool", json=payload, timeout=10)
    if not r.ok:
        pytest.skip(f"Could not create throwaway spool: {r.status_code} {r.text}")
    spool = r.json()
    sid = spool.get("id")
    try:
        yield spool
    finally:
        if sid is not None:
            _delete_record(spoolman_url, "spool", sid, made=spool)


def _extras_spool_payload(filament_id, extras: typing.Optional[dict] = None, **kwargs) -> dict:
    """The POST body of throwaway_spool_with_extras: a 1000 g spool on the
    throwaway filament, each extra as Spoolman's wire form (a JSON string; a
    bool as "true" / "false"), and the prefix in its comment unless the test
    sends its own (Group 68.8: with no comment, the sweep's old comment-only
    match never found such a spool). The test's own keys win."""
    import json as _json
    wire_extras: dict = {}
    for k, v in (extras or {}).items():
        if isinstance(v, bool):
            wire_extras[k] = "true" if v else "false"
        else:
            wire_extras[k] = _json.dumps(v)
    payload = {
        "filament_id": filament_id,
        "initial_weight": 1000,
        "used_weight": 0,
        "extra": wire_extras,
        "comment": f"Created by FCC integration test ({_make_test_name('spool')})",
    }
    payload.update(kwargs)
    return payload


@pytest.fixture
def throwaway_spool_with_extras(throwaway_filament, require_spoolman: str):
    """Factory fixture: create a spool with a pre-seeded `extra` dict.

    Usage:
        def test_x(throwaway_spool_with_extras):
            spool = throwaway_spool_with_extras({
                "container_slot": "1",
                "physical_source": "PM-DB-XL-L",
            })

    The factory wraps each value via json.dumps because Spoolman stores
    extras as JSON-encoded strings on the wire (see
    `inventory-hub/spoolman_api.py` `JSON_STRING_FIELDS` for context).
    Cleanup runs in fixture teardown for every spool created during the
    test.
    """
    spoolman_url = require_spoolman
    created: list = []

    def _make(extras: typing.Optional[dict] = None, **kwargs) -> dict:
        payload = _extras_spool_payload(throwaway_filament.get("id"), extras, **kwargs)
        r = requests.post(f"{spoolman_url}/api/v1/spool", json=payload, timeout=10)
        if not r.ok:
            pytest.skip(
                f"Could not create throwaway spool with extras: {r.status_code} {r.text}"
            )
        spool = r.json()
        if spool.get("id") is not None:
            created.append(spool)
        return spool

    try:
        yield _make
    finally:
        for spool in created:
            _delete_record(spoolman_url, "spool", spool["id"], made=spool)


# ---------------------------------------------------------------------------
# The sweep of throwaway records (Group 68.8)
# ---------------------------------------------------------------------------
#
# A test's throwaway records are deleted at its teardown. A killed run, or a
# delete Spoolman refused or didn't answer, leaves them on dev. The sweep finds
# them by the prefix, at the start and at the end of every run that isn't
# --offline and whose dev Spoolman answers its ping. It reads DEFAULT_DEV_SPOOLMAN
# only, which pytest_configure has already refused when it names prod. It deletes,
# in this order:
#   - spools, archived ones too, whose comment holds the prefix or whose filament's
#     name starts with it;
#   - filaments whose name starts with it, once no spool is left on them (Spoolman
#     refuses to delete a filament that has spools);
#   - manufacturers (vendors) whose name starts with it, except the shared
#     __fcc_test_vendor__, once no filament is left on them. Spoolman deletes a
#     vendor that still has filaments and clears their manufacturer, so a real
#     filament filed under a test vendor would lose its own.
# Only records registered an hour or more before the sweep, so another run going
# at the same time (another chat's) keeps its live records. A record whose time
# can't be read stays too, and nothing without the prefix is ever matched. Each
# record is read again right before its delete and deleted only while it is
# still the one the list named (the same `registered`, still prefixed), and a
# vendor only while every filament on it now is one the sweep deleted (the
# review of Group 68, E2: dev's Spoolman gives a deleted highest id to the next
# record made). The run's summary lists what the sweep deleted, what Spoolman
# refused, the young records it left and, with why, the ones it kept (E6).
#
# It used to run only with RUN_INTEGRATION, after the first test, listing spools
# without archived ones and matching them by comment alone, and it skipped
# vendors, so a plain run's leftovers stayed.

SWEEP_MIN_AGE_S = 3600
SHARED_TEST_VENDOR = f"{TEST_RECORD_PREFIX}vendor__"
_SWEEP = {"results": []}


def _registered_at(rec) -> typing.Optional[datetime.datetime]:
    """Spoolman's `registered` ("2026-12-08T10:40:12Z", UTC) as an aware
    datetime, or None when the record has none FCC can read."""
    raw = rec.get("registered") if isinstance(rec, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        at = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=datetime.timezone.utc)
    return at


def _same_registered(a, b) -> bool:
    """Whether two records were registered at the same time, to the second:
    Spoolman keeps `registered` to the second (dev's 0.27.1 writes
    "2026-02-11T04:07:24Z"), and a POST's answer and a later read could spell
    one time differently. Two times FCC can't read are compared as written;
    one it can read and one it can't are not the same."""
    ta, tb = _registered_at(a), _registered_at(b)
    if ta is None or tb is None:
        def raw(rec):
            return rec.get("registered") if isinstance(rec, dict) else None
        return ta is None and tb is None and raw(a) == raw(b)
    return ta.replace(microsecond=0) == tb.replace(microsecond=0)


def _record_id(rec) -> typing.Optional[int]:
    """A record's id when it is a whole number (never a bool), else None."""
    eid = rec.get("id") if isinstance(rec, dict) else None
    return eid if isinstance(eid, int) and not isinstance(eid, bool) else None


def plan_test_record_sweep(spools, filaments, vendors, now) -> dict:
    """What the sweep deletes, from Spoolman's spool list (archived ones
    included), filament list and vendor list, at `now` (an aware datetime):
    {"spool": [...], "filament": [...], "vendor": [...], "young": n, "kept":
    [...]}. Each entry to delete is {"id", "name", "registered", "after"}:
    "after" holds the ids of the spools (for a filament) or filaments (for a
    vendor) that must be deleted first, and "registered" the time the list gave,
    which the record must still have when it is deleted. "young" counts the
    prefixed records left because they are less than an hour old, or because
    only such records are on them: a later sweep deletes them. "kept" names,
    each with why, the prefixed records no sweep deletes as they are (the
    review of Group 68, E6: they were counted young, or nowhere): Spoolman gave
    no time FCC can read for it, a record without the prefix is on it, or one
    of those is."""
    prefix = TEST_RECORD_PREFIX

    def named(text):
        return isinstance(text, str) and text.startswith(prefix)

    def age(rec):
        """'old', 'young', or 'no time'."""
        at = _registered_at(rec)
        if at is None:
            return "no time"
        return "old" if (now - at).total_seconds() >= SWEEP_MIN_AGE_S else "young"

    def label(entity, rid, name):
        return f"{entity} #{rid} ({name!r})"

    plan = {"spool": [], "filament": [], "vendor": [], "young": 0, "kept": []}
    # Each record the sweep would take, by id: 'going', 'young' or 'kept'; one
    # without the prefix is 'foreign'.
    spool_fate, filament_fate = {}, {}
    filament_names = {}

    def held(entity, rid, name, rec, on_it, fates, what_on_it, names_on=None):
        """A prefixed filament or vendor: its fate from its own age, then what is
        on it. Adds it to the plan, young or kept as it goes. A record without the
        prefix on it is named (the end check of Group 68, C1: "a filament without
        the prefix is on it", and the summary's "delete any that are a test's by
        hand" cleared that filament's manufacturer)."""
        when = age(rec)
        fate_on = [fates.get(x, "foreign") for x in on_it]
        foreign = [x for x, fate in zip(on_it, fate_on) if fate == "foreign"]
        real = (_records_on_it(what_on_it, foreign, names_on or {}) + ", without the prefix") if foreign else ""
        if when == "no time":
            plan["kept"].append(f"{label(entity, rid, name)}: Spoolman gave no time FCC can read for it"
                                + (f", and {real}" if real else ""))
            return "kept"
        if foreign:
            plan["kept"].append(f"{label(entity, rid, name)}: {real}")
            return "kept"
        if "kept" in fate_on:
            plan["kept"].append(f"{label(entity, rid, name)}: a {what_on_it} on it is kept")
            return "kept"
        if when == "young" or "young" in fate_on:
            plan["young"] += 1
            return "young"
        plan[entity].append({"id": rid, "name": name, "registered": rec.get("registered"),
                             "after": list(on_it)})
        return "going"

    spools_on = {}
    for spool in spools or []:
        sid = _record_id(spool)
        if sid is None:
            continue
        fil = spool.get("filament") if isinstance(spool.get("filament"), dict) else {}
        fid = _record_id(fil)
        if fid is not None:
            spools_on.setdefault(fid, []).append(sid)
        comment = spool.get("comment") if isinstance(spool.get("comment"), str) else ""
        if not (prefix in comment or named(fil.get("name"))):
            continue
        name = fil.get("name") or comment
        when = age(spool)
        if when == "no time":
            plan["kept"].append(f"{label('spool', sid, name)}: Spoolman gave no time FCC can read for it")
            spool_fate[sid] = "kept"
        elif when == "young":
            plan["young"] += 1
            spool_fate[sid] = "young"
        else:
            plan["spool"].append({"id": sid, "name": name, "registered": spool.get("registered"),
                                  "after": []})
            spool_fate[sid] = "going"

    filaments_on = {}
    for fil in filaments or []:
        fid = _record_id(fil)
        if fid is None:
            continue
        vendor = fil.get("vendor") if isinstance(fil.get("vendor"), dict) else {}
        vid = _record_id(vendor)
        if vid is not None:
            filaments_on.setdefault(vid, []).append(fid)
        filament_names[fid] = fil.get("name") if isinstance(fil.get("name"), str) else None
        if not named(fil.get("name")):
            continue
        filament_fate[fid] = held("filament", fid, fil.get("name"), fil, spools_on.get(fid, []),
                                  spool_fate, "spool")

    for vendor in vendors or []:
        vid = _record_id(vendor)
        name = vendor.get("name") if isinstance(vendor, dict) else None
        if vid is None or not named(name) or name == SHARED_TEST_VENDOR:
            continue
        held("vendor", vid, name, vendor, filaments_on.get(vid, []), filament_fate, "filament",
             filament_names)
    return plan


def _sweep_recheck(spoolman_url: str, entity: str, entry: dict):
    """Right before a planned delete, the record is read again (the review of
    Group 68, E2: dev's Spoolman gives a deleted highest id to the next record
    made, so the number the list gave can name a record made since). It is
    deleted only while it is still the one planned: the same `registered`, and
    still carrying the prefix. A vendor, only while no filament is on it:
    Spoolman deletes a vendor that has filaments and clears their manufacturer,
    and every filament the list put on it was deleted or found gone before its
    check, so one there now came after the list (the check of the review, L1:
    read by number, a person's filament made under it took the number the
    sweep had just freed, and read as one the sweep deleted). Answers "go",
    "gone" (Spoolman's 404, or another `registered` under the number: the
    planned record was deleted meanwhile, so nothing is said and its parent
    goes on to its own check; L2: it was "kept", and the summary named another
    run's live record for a person to delete), ("kept", why) or ("unread",
    why). One GET and its DELETE still leave a moment between them."""
    state, rec = _record_now(spoolman_url, entity, entry["id"])
    if state == "gone":
        return "gone"
    if state == "unread":
        return "unread", f"couldn't read it again before deleting it ({rec})"
    if not _same_registered(rec, entry):
        return "gone"
    if not _looks_like_a_test_record(rec, entity):
        return "kept", "it no longer carries the prefix"
    if entity == "vendor":
        on_it, why = _filaments_on_vendor(spoolman_url, entry["id"])
        if on_it is None:
            return "unread", f"couldn't read its filaments again before deleting it ({why})"
        if on_it:
            ids = [_record_id(f) for f in on_it]
            names = {_record_id(f): f.get("name") if isinstance(f.get("name"), str) else None for f in on_it}
            return "kept", _records_on_it("filament", ids, names, ("was", "were"),
                                          "put on it after the sweep read the list")
    return "go"


def run_test_record_sweep(spoolman_url: str, now=None) -> dict:
    """Read the three lists and delete what plan_test_record_sweep names, in
    its order, each record read again right before its delete
    (_sweep_recheck). A filament or vendor is tried only once everything on it
    was deleted, or found gone. Answers {"deleted": [...], "refused": [...],
    "young": n, "kept": [...]}, each entry a sentence naming the record, or
    {"unread": why} with nothing deleted when a list couldn't be read. Never
    raises."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    lists = {}
    for key, path in (("spool", "spool?allow_archived=true"),
                      ("filament", "filament"), ("vendor", "vendor")):
        try:
            r = requests.get(f"{spoolman_url}/api/v1/{path}", timeout=15)
        except requests.RequestException as exc:
            return {"unread": f"its {key} list didn't answer ({type(exc).__name__})"}
        if not r.ok:
            return {"unread": f"its {key} list answered HTTP {r.status_code}"}
        try:
            body = r.json()
        except ValueError:
            return {"unread": f"its {key} list wasn't JSON"}
        if not isinstance(body, list):
            return {"unread": f"its {key} list wasn't a list"}
        lists[key] = body
    plan = plan_test_record_sweep(lists["spool"], lists["filament"], lists["vendor"], now)
    out = {"deleted": [], "refused": [], "young": plan["young"], "kept": list(plan["kept"])}
    gone = {"spool": set(), "filament": set()}
    for entity, under in (("spool", None), ("filament", "spool"), ("vendor", "filament")):
        for rec in plan[entity]:
            label = f"{entity} #{rec['id']} ({rec['name']!r})"
            if under and any(child not in gone[under] for child in rec["after"]):
                out["refused"].append(f"{label}: not tried, since a {under} on it is still there")
                continue
            check = _sweep_recheck(spoolman_url, entity, rec)
            if check == "gone":
                if entity in gone:
                    gone[entity].add(rec["id"])
                continue
            if check != "go":
                (out["kept"] if check[0] == "kept" else out["refused"]).append(f"{label}: {check[1]}")
                continue
            ok, why = _delete_answer(spoolman_url, entity, rec["id"])
            if ok:
                out["deleted"].append(label)
                if entity in gone:
                    gone[entity].add(rec["id"])
            else:
                out["refused"].append(f"{label}: {why}")
    return out


def _sweep_dev_spoolman(when: str, url: typing.Optional[str] = None) -> None:
    """One sweep, if dev's Spoolman answers its ping; its outcome goes into
    _SWEEP for the run's summary. Never raises."""
    url = (url or DEFAULT_DEV_SPOOLMAN).rstrip("/")
    try:
        ping = requests.get(f"{url}/api/v1/health", timeout=3)
    except requests.RequestException:
        return
    if not ping.ok:
        return
    _SWEEP["results"].append((when, run_test_record_sweep(url)))


def sweep_summary_lines(results) -> typing.List[str]:
    """The run's summary lines for the sweeps' outcomes: one per sweep that
    deleted, was refused, couldn't read, left young records or kept some; none
    for a sweep that found nothing."""
    lines = []
    for when, res in results:
        at = f"at the {when} of the run"
        if "unread" in res:
            lines.append(f"🧹 The test-record sweep {at} couldn't read dev's Spoolman "
                         f"({res['unread']}), so it deleted nothing.")
            continue
        if res.get("deleted"):
            lines.append(f"🧹 The test-record sweep {at} deleted {len(res['deleted'])} "
                         f"left-over record(s): " + "; ".join(res["deleted"]) + ".")
        if res.get("refused"):
            lines.append(f"🧹 The test-record sweep {at} couldn't delete "
                         f"{len(res['refused'])}: " + "; ".join(res["refused"]) + ".")
        if res.get("young"):
            lines.append(f"🧹 The test-record sweep {at} left {res['young']} test record(s) less "
                         f"than an hour old (a live run's, maybe this one's): a later run's "
                         f"sweep deletes them if they are still there.")
        if res.get("kept"):
            lines.append(f"🧹 The test-record sweep {at} kept {len(res['kept'])} record(s) that no "
                         f"sweep deletes as they are: " + "; ".join(res["kept"]) + ". Look at them in "
                         f"dev's Spoolman, and delete any that are a test's by hand, but a vendor only "
                         f"once no filament is on it: Spoolman deletes a vendor that still has filaments "
                         f"and clears their manufacturer, so move a filament that isn't a test's to its "
                         f"own manufacturer first.")
    return lines


@pytest.fixture(scope="session", autouse=True)
def _sweep_test_records(request):
    """The sweep (above), at the start of the run (the first test's setup) and at
    its end (the last test's teardown, before the summary). Not under --offline,
    whose promise is that nothing touches dev."""
    if _offline_mode(request.config):
        yield
        return
    _sweep_dev_spoolman("start")
    yield
    _sweep_dev_spoolman("end")


# ---------------------------------------------------------------------------
# Contrast guard
# ---------------------------------------------------------------------------
#
# Gray-on-gray text has been a recurring whack-a-mole: every round of UI
# work has at some point dropped a Bootstrap `text-muted` onto a dark
# surface and produced an unreadable element. A visual snapshot only
# catches the specific placements it happens to capture; this fixture
# catches ANY low-contrast text inside a given root element.
#
# Usage:
#     def test_something(page, assert_contrast):
#         page.goto(...)
#         assert_contrast(page.locator("#fcc-bind-picker-overlay"))

# Background compositing (2026-09-13 sweep triage, item 1). The guard used to
# take the FIRST ancestor background with alpha > 0.01 and use its RGB as if it
# were solid. A translucent tint therefore read as the full-strength colour: the
# printer-status PRINTING chip (#4ade80 text on rgba(16,185,129,0.18)) scored
# 1.46:1 although it renders at ~9.7:1 over the black dashboard, so both
# printer-status contrast tests went red whenever a sweep overlapped a real
# print. PAUSED, ATTENTION and IDLE were false reds too; only OFFLINE passed.
# Now every translucent layer is painted source-over, bottom up, onto the
# nearest opaque ancestor background (then the <html> background, then a default
# dark ground), and the ratio is taken against that composite.
#
# The FOREGROUND is composited too (Group 45.3): translucent text is painted
# source-over onto that composited background and scored as painted. Until then
# it scored at full strength, so white text at 25% on a white 8% tint over black
# (rgb(79,79,79) on rgb(20,20,20), 2.24:1) read as 18.36:1 and passed. The fix
# landed with the OFFLINE chip's text alpha raised 0.45 -> 0.50 in global.css
# (4.41:1 -> 5.28:1 as the guard measures it); the chip stays dimmer than IDLE's 0.6.
#
# Only `background-color` is read. Gradients / images (e.g. .fcc-ps-widget's
# linear-gradient) count as transparent and the walk continues past them.
#
# A computed `filter: brightness(n)` was read first (Group 58's review: a tile's only
# hover change is one, so the guard scored a white-on-white tile as if it were
# unlit). Since Group 68.10 every element from <html> down to the text is drawn as
# a browser draws a group: its own background, then what it holds over that, then
# its filter functions in order, then its `opacity`, which takes the whole group's
# alpha down, backgrounds and text alike. So an opaque background inside a dimmed
# group lets what is behind the group through, and nested groups multiply. Each
# filter function is the Filter Effects spec's formula, in sRGB as Chromium applies
# it, clamped at each step: brightness(), contrast(), grayscale(), hue-rotate(),
# invert(), opacity(), saturate() and sepia() (held to Chromium's own pixels in
# tests/test_contrast_guard_compositing.py). A filter on a descendant never reaches
# a background behind it. The text's pixel and the background's beside it are each
# painted through the whole chain onto the default ground. Text whose groups dim it
# to under 5% (their opacity and opacity() multiplied) isn't drawn to be read (a
# Bootstrap .fade without .show) and is skipped.
#
# A look on its way is read where it ends. Before it reads a style, the guard lets
# what is about to settle settle (Group 68's review, F1 / F2): each running
# transition or animation on the root, inside it or on one of its ancestors that
# ends within 2 s (every one FCC's pages run but an endless one, such as a
# spinner: the longest is the log pill's 0.7 s flash), whatever it changes, is
# waited out, for up to four rounds, since one ending can start another: after
# each ending one task goes by before the guard looks again, so a step a page
# starts from transitionend or animationend (Bootstrap's way) is running by then,
# as one started from the finished promise is (the check of the review, L4: such
# a chain was read between its steps). The ending needn't change
# what is read: Bootstrap's window fires shown.bs.modal at the end of its dialog's
# transform, and a step started there was read before it ran while only an
# opacity, colour, background colour or filter ending was waited for (the end
# check of Group 68, C2). A step started later, by a timer of the page's own,
# isn't waited for. The page is then read as it is.
# So a window fading in is scored as it will be drawn, never at the moment a test
# reads it (the container suite caught four at opacity 0.44), and a hovered or
# focused button (Bootstrap changes its colours over 0.15 s) in its end colours,
# a child that keeps its own colour included: read as the hover started, that
# child's colour equalled the button's resting one, was taken as inherited, and
# an icon of the button's own colour passed at 1:1. What still runs after the wait
# (endless, paused, or ending later) is read at the frame it ends on only where
# that frame is sure: a transition's last (it ends on its element's own look), an
# animation's last (its first, played backwards) only when its fill keeps that
# frame, its keyframes name it and nothing moves its end off it: no
# iterationStart, no end cut short (a negative endDelay; going back, a negative
# delay), only easings that end where they start and finish (the keywords,
# cubic-bezier() and steps(); going back, no steps() that jump at the start; a
# linear() is read as it is), and every frame replacing what is under it, never
# added to it (the check of the review, L3: each of those left a "sure" frame
# Chromium never draws), and on the document's timeline: one a scroll or a view
# drives is drawn at the frame the scroll puts it on, which no wait changes, so it
# is read as it is (the end check of Group 68, C3). An animation that doesn't
# keep its end goes back to its element's own look, which may not be its last
# frame (a blink-out read at its last frame was counted as not drawn), so
# anything else is read as it is now, and text that inherits the colour of an ancestor still changing then
# takes that ancestor's end colour. That last read guesses inheritance from the
# two colours being equal at that moment, so past the 2 s wait a child of its own
# colour equal to its ancestor's at that moment is still misread (a limit no FCC
# surface meets). The wait uses the page's own setTimeout: a test that pauses
# Playwright's clock waits for the animations themselves, which run on regardless.
# A root taken off the page during the wait is read once more, as the locator then
# finds it, and named in the failure if it is gone again.
#
# A disabled control keeps its own dimming out of the score of its own text (WCAG
# exempts an inactive control, and Bootstrap draws one at 0.65): text belongs to
# the nearest control around it (a button, input, select, textarea, option, a link
# with an href, or an element with a control's role: button, link, option, tab, a
# menu item, checkbox, radio or switch), and when that control is :disabled or
# aria-disabled="true", sits inside an aria-disabled element (ARIA: that covers the
# controls it holds) or is an option of a disabled select, its opacity and that of
# the disabled containers around it are left out. Any other text keeps every
# opacity in its score (the review, F3: a
# disabled fieldset's legend and paragraphs, or a paragraph in an aria-disabled
# pane, were exempted with it). The control's colours are still held to the line,
# and its opacity still counts toward the 5% skip.
#
# A root with text and nothing drawn to be read (every piece of it under the 5%
# skip: a window still to be shown) fails `check_contrast`, saying so, where it
# passed with nothing scored. Not modelled, and named in the failure when an
# offender's score left them out: blur(), drop-shadow() and url() filters. Not read
# at all: backdrop-filter, mix-blend-mode, text-shadow, and what isn't an ancestor
# (a sibling or a positioned element drawn behind the text).
CONTRAST_GUARD_JS = r"""
async (root, opts) => {
    const { minRatio, skipEmpty } = opts;
    if (!root) return { error: 'root_not_found' };
    const settleMs = Number.isFinite(opts.settleMs) ? opts.settleMs : 2000;

    const relLum = (r, g, b) => {
        const srgb = [r, g, b].map(v => {
            v = v / 255;
            return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
        });
        return 0.2126 * srgb[0] + 0.7152 * srgb[1] + 0.0722 * srgb[2];
    };
    const ratio = (l1, l2) => {
        const a = Math.max(l1, l2), b = Math.min(l1, l2);
        return (a + 0.05) / (b + 0.05);
    };
    const parseColor = (str) => {
        const m = String(str).match(/rgba?\(([^)]+)\)/);
        if (!m) return null;
        const parts = m[1].split(',').map(s => parseFloat(s.trim()));
        return { r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1 };
    };
    const OPAQUE = 0.999;
    // Colours below are 0..1 and unpremultiplied, alpha included.
    const NONE = { r: 0, g: 0, b: 0, a: 0 };
    const DEFAULT_GROUND = { r: 18 / 255, g: 18 / 255, b: 18 / 255, a: 1 };
    const unit = (c) => ({ r: c.r / 255, g: c.g / 255, b: c.b / 255, a: c.a });
    const rgb = (c) => `rgb(${Math.round(c.r * 255)}, ${Math.round(c.g * 255)}, ${Math.round(c.b * 255)})`;
    // Source-over: `top` painted onto `bottom`, either of them translucent.
    const over = (top, bottom) => {
        const a = top.a + bottom.a * (1 - top.a);
        if (a <= 0) return NONE;
        const mix = (t, b) => (t * top.a + b * bottom.a * (1 - top.a)) / a;
        return { r: mix(top.r, bottom.r), g: mix(top.g, bottom.g), b: mix(top.b, bottom.b), a };
    };
    const clamp01 = (v) => Math.min(1, Math.max(0, v));
    // A filter function's amount (a number or a percentage) and angle; null: unreadable.
    const amountOf = (args, dflt) => {
        if (!args) return dflt;
        const m = /^(-?[\d.]+(?:e[-+]?\d+)?)(%?)$/i.exec(args);
        return m ? parseFloat(m[1]) / (m[2] ? 100 : 1) : null;
    };
    const angleOf = (args) => {
        if (!args) return 0;
        const m = /^(-?[\d.]+(?:e[-+]?\d+)?)(deg|rad|grad|turn)?$/i.exec(args);
        if (!m) return null;
        const v = parseFloat(m[1]);
        const u = (m[2] || 'deg').toLowerCase();
        return u === 'deg' ? v * Math.PI / 180 : u === 'rad' ? v : u === 'grad' ? v * Math.PI / 200 : v * 2 * Math.PI;
    };
    const matrix = (c, m) => ({
        r: clamp01(m[0] * c.r + m[1] * c.g + m[2] * c.b),
        g: clamp01(m[3] * c.r + m[4] * c.g + m[5] * c.b),
        b: clamp01(m[6] * c.r + m[7] * c.g + m[8] * c.b),
        a: c.a,
    });
    const each = (c, f) => ({ r: clamp01(f(c.r)), g: clamp01(f(c.g)), b: clamp01(f(c.b)), a: c.a });
    // One filter function on a colour, by the Filter Effects spec's shorthand formulas.
    const FILTERS = {
        brightness: (c, k) => each(c, (v) => v * k),
        contrast: (c, k) => each(c, (v) => v * k - 0.5 * k + 0.5),
        invert: (c, k) => { const s = clamp01(k); return each(c, (v) => s + v * (1 - 2 * s)); },
        opacity: (c, k) => ({ r: c.r, g: c.g, b: c.b, a: c.a * clamp01(k) }),
        grayscale: (c, k) => { const s = 1 - clamp01(k); return matrix(c, [
            0.2126 + 0.7874 * s, 0.7152 - 0.7152 * s, 0.0722 - 0.0722 * s,
            0.2126 - 0.2126 * s, 0.7152 + 0.2848 * s, 0.0722 - 0.0722 * s,
            0.2126 - 0.2126 * s, 0.7152 - 0.7152 * s, 0.0722 + 0.9278 * s]); },
        sepia: (c, k) => { const s = 1 - clamp01(k); return matrix(c, [
            0.393 + 0.607 * s, 0.769 - 0.769 * s, 0.189 - 0.189 * s,
            0.349 - 0.349 * s, 0.686 + 0.314 * s, 0.168 - 0.168 * s,
            0.272 - 0.272 * s, 0.534 - 0.534 * s, 0.131 + 0.869 * s]); },
        saturate: (c, k) => { const s = Math.max(0, k); return matrix(c, [
            0.213 + 0.787 * s, 0.715 - 0.715 * s, 0.072 - 0.072 * s,
            0.213 - 0.213 * s, 0.715 + 0.285 * s, 0.072 - 0.072 * s,
            0.213 - 0.213 * s, 0.715 - 0.715 * s, 0.072 + 0.928 * s]); },
        'hue-rotate': (c, t) => { const cs = Math.cos(t), sn = Math.sin(t); return matrix(c, [
            0.213 + cs * 0.787 - sn * 0.213, 0.715 - cs * 0.715 - sn * 0.715, 0.072 - cs * 0.072 + sn * 0.928,
            0.213 - cs * 0.213 + sn * 0.143, 0.715 + cs * 0.285 + sn * 0.140, 0.072 - cs * 0.072 - sn * 0.283,
            0.213 - cs * 0.213 - sn * 0.787, 0.715 - cs * 0.715 + sn * 0.715, 0.072 + cs * 0.928 + sn * 0.072]); },
    };
    // A computed `filter`, one entry per function in order: its name, its argument
    // read (k: null when the guard can't model it) and its text.
    const filterList = (s) => {
        const out = [];
        if (!s || s === 'none') return out;
        let i = 0;
        while (i < s.length) {
            const m = /^\s*([a-z-]+)\(/i.exec(s.slice(i));
            if (!m) break;
            let depth = 1;
            let j = i + m[0].length;
            while (j < s.length && depth) { if (s[j] === '(') depth++; else if (s[j] === ')') depth--; j++; }
            const name = m[1].toLowerCase();
            const args = s.slice(i + m[0].length, j - 1).trim();
            const k = !FILTERS[name] ? null : name === 'hue-rotate' ? angleOf(args) : amountOf(args, 1);
            out.push({ name, k, text: s.slice(i, j).trim() });
            i = j;
        }
        return out;
    };
    const label = (n) => n.tagName.toLowerCase() + (n.id ? '#' + n.id : '')
        + (typeof n.className === 'string' && n.className.trim() ? '.' + n.className.trim().split(/\s+/).join('.') : '');
    // The keyframe a transition or animation still running after the wait ends on,
    // where that is sure, or null for one read as it is. A transition ends on its
    // element's own look, its last frame. An animation ends on its last frame going
    // forward (its first going back, its direction and iterations counted) only
    // when its fill keeps that frame and its keyframes name it (offset 1 going
    // forward, 0 going back), and nothing moves its end off that frame (below);
    // without such a fill it goes back to its element's own look, which may be no
    // frame of it (a blink-out, a dim, a WAAPI end left out).
    const isTransition = (a) => typeof CSSTransition !== 'undefined' && a instanceof CSSTransition;
    // An easing whose output is 1 at 1 (toEnd) or 0 at 0: the keywords and
    // cubic-bezier() always; steps() at 1, and at 0 unless they jump at the start.
    // A linear() (its points may end anywhere) and anything else: no.
    const EASE_KEYWORDS = new Set(['linear', 'ease', 'ease-in', 'ease-out', 'ease-in-out']);
    const easingKeeps = (e, toEnd) => {
        const s = String(e === undefined || e === null ? 'linear' : e).trim().toLowerCase();
        if (EASE_KEYWORDS.has(s) || s.startsWith('cubic-bezier(')) return true;
        if (s === 'step-start' || s === 'step-end' || s.startsWith('steps(')) return toEnd || !/start|both/.test(s);
        return false;
    };
    const replaces = (c) => c === undefined || c === null || c === 'replace' || c === 'auto';
    // Only an animation on the document's own timeline moves with the page's time: a
    // scroll- or view-driven one is drawn where the scroll puts it (C3), and one on no
    // timeline is held at its start, its finished never coming (the check of the end
    // check's fixes, P3: it was read at its last frame, after a 2 s wait, held for good
    // under a paused clock). Neither is read at its end, nor waited for.
    const onDocumentTimeline = (a) => !!a.timeline
        && (typeof DocumentTimeline === 'undefined' || a.timeline instanceof DocumentTimeline);
    const endFrame = (a) => {
        if (a.playState !== 'running') return null;
        if (!onDocumentTimeline(a)) return null;
        const effect = a.effect;
        if (!effect || typeof effect.getKeyframes !== 'function' || typeof effect.getTiming !== 'function') return null;
        const frames = effect.getKeyframes();
        if (!frames.length) return null;
        if (isTransition(a)) return frames[frames.length - 1];
        const t = effect.getTiming();
        const n = t.iterations === undefined ? 1 : t.iterations;
        const rate = a.playbackRate;
        if (!rate || (rate > 0 && (!Number.isInteger(n) || n < 1))) return null;
        const fill = t.fill || 'auto';
        if (fill !== 'both' && fill !== (rate > 0 ? 'forwards' : 'backwards')) return null;
        const dir = t.direction || 'normal';
        const turnForward = (i) => dir === 'reverse' ? false
            : dir === 'alternate' ? i % 2 === 0
            : dir === 'alternate-reverse' ? i % 2 === 1
            : true;
        // Forward, it ends where its last turn ends; backward, where its first begins.
        const onLast = rate > 0 ? turnForward(n - 1) : !turnForward(0);
        // Nothing may move that end off the frame (the check of the review, L3): a
        // start part-way through a turn, an end cut short (forward a negative
        // endDelay, back a negative delay), an easing that doesn't end where the
        // frame is (the whole effect's, or a keyframe's), or frames added to what is
        // under them.
        if ((t.iterationStart || 0) !== 0) return null;
        if ((rate > 0 ? t.endDelay : t.delay) < 0) return null;
        if (!easingKeeps(t.easing, onLast)) return null;
        if (!replaces(effect.composite) || !replaces(effect.iterationComposite)) return null;
        if (frames.some((f) => !replaces(f.composite) || !easingKeeps(f.easing, onLast))) return null;
        const frame = onLast ? frames[frames.length - 1] : frames[0];
        return frame.computedOffset === (onLast ? 1 : 0) ? frame : null;
    };
    // An element's look, with what still runs after the wait read at the frame it
    // ends on (endFrame); `moving` names the properties such a frame changes.
    const SETTLED = {
        opacity: (v) => Number.isFinite(parseFloat(v)),
        color: (v) => !!parseColor(v),
        backgroundColor: (v) => !!parseColor(v),
        filter: (v) => v === 'none' || (/^\s*[a-z-]+\(/i.test(v) && !/var\(/i.test(v)),
    };
    const settled = (node, cs) => {
        const out = { opacity: cs.opacity, color: cs.color, backgroundColor: cs.backgroundColor,
                      filter: cs.filter, moving: {} };
        if (typeof node.getAnimations !== 'function') return out;
        for (const a of node.getAnimations()) {
            const frame = endFrame(a);
            if (!frame) continue;
            for (const p of Object.keys(SETTLED)) {
                if (frame[p] === undefined || frame[p] === null) continue;
                const v = String(frame[p]);
                if (!SETTLED[p](v)) continue;
                out[p] = v;
                out.moving[p] = true;
            }
        }
        return out;
    };
    // What one element does to what it holds, read once per element: its background,
    // its filter functions and its opacity (shown), all as they will settle; how much
    // its filter's opacity() dims (byFilter) and how much of it is drawn at all
    // (seen); and its text's colour, as it is now and as it will settle.
    const layers = new Map();
    const layerOf = (node) => {
        let L = layers.get(node);
        if (L) return L;
        const cs = getComputedStyle(node);
        const end = settled(node, cs);
        const bg = parseColor(end.backgroundColor);
        const fns = filterList(String(end.filter || 'none'));
        const read = parseFloat(end.opacity || '1');
        const shown = Number.isFinite(read) ? read : 1;
        const byFilter = fns.reduce((k, f) => k * (f.name === 'opacity' && f.k !== null ? clamp01(f.k) : 1), 1);
        L = { node, bg: bg && bg.a > 0.01 ? unit(bg) : null, fns, shown, byFilter,
              seen: shown * byFilter,
              color: end.color, colorNow: cs.color, colorMoving: !!end.moving.color };
        layers.set(node, L);
        return L;
    };
    // WCAG exempts an inactive control: the opacities its own text's score leaves
    // out. Text belongs to its nearest control, which is inactive when it is
    // :disabled or aria-disabled itself, when an element around it is aria-disabled
    // (ARIA: that covers the controls it holds), or, for an option, when its select
    // is disabled; then that control's opacity and those of the disabled containers
    // around it are left out. Other text (a legend, a paragraph, a label) keeps all.
    const CONTROL = 'button, input, select, textarea, option, a[href], [role="button"], [role="link"], '
        + '[role="option"], [role="tab"], [role="menuitem"], [role="menuitemcheckbox"], '
        + '[role="menuitemradio"], [role="checkbox"], [role="radio"], [role="switch"]';
    const INACTIVE = ':disabled, [aria-disabled="true"]';
    const exemptFor = (el) => {
        const out = new Set();
        const control = el.closest(CONTROL);
        if (!control) return out;
        const around = control.parentElement;
        const inactive = control.matches(INACTIVE)
            || !!(around && around.closest('[aria-disabled="true"], select:disabled'));
        if (!inactive) return out;
        out.add(control);
        for (let n = around; n; n = n.parentElement) if (n.matches(INACTIVE)) out.add(n);
        return out;
    };
    // One pixel as painted: `inner` (the text's colour, or nothing) in the innermost
    // group, each group from the text's element out to <html>, then the ground, each
    // group's opacity as `opacityOf` scores it.
    const paint = (chain, inner, opacityOf) => {
        let c = inner;
        for (let i = chain.length - 1; i >= 0; i--) {
            const L = chain[i];
            if (L.bg) c = over(c, L.bg);
            for (const f of L.fns) if (f.k !== null) c = FILTERS[f.name](c, f.k);
            const o = opacityOf(L);
            if (o < 1) c = { r: c.r, g: c.g, b: c.b, a: c.a * o };
        }
        return over(c, DEFAULT_GROUND);
    };

    // First let what is about to settle settle: each running transition or animation
    // on the root, inside it or on an ancestor that ends within settleMs, whatever it
    // changes (a step can start at the end of a transform: C2), is waited out (one
    // ending can start another), and the page is then read as it is. Only what still
    // runs is read by its end frame.
    // A finished promise settles before the browser sends transitionend and
    // animationend, so after each ending one task goes by before the next look:
    // a next step a page starts from those events is running by then (the check of
    // the review, L4). A MessageChannel's task, since a test may pause Playwright's
    // clock, which holds every setTimeout; the animations run on regardless. (A page that
    // pauses an animation the guard waits for, under a paused clock, still holds the wait:
    // its way out is a setTimeout.)
    const nextTask = () => new Promise((resolve) => {
        const channel = new MessageChannel();
        channel.port1.onmessage = () => { channel.port1.close(); resolve(); };
        channel.port2.postMessage(0);
    });
    // A ::before or ::after counts as its element: a step a page starts from its
    // transitionend or animationend is waited out too (the check of the end check's
    // fixes, P4). Only the wait reads it: an element's look (settled) is its own.
    const inReach = (a) => {
        const effect = a.effect;
        const target = effect && effect.target;
        if (!target) return false;
        return target === root || root.contains(target) || target.contains(root);
    };
    const msLeft = (a) => {
        if (a.playState !== 'running' || !onDocumentTimeline(a)) return null;
        const effect = a.effect;
        if (!effect || typeof effect.getComputedTiming !== 'function') return null;
        const timing = effect.getComputedTiming();
        const now = Number(timing.localTime);
        const rate = a.playbackRate;
        if (!Number.isFinite(timing.endTime) || !Number.isFinite(now) || !rate) return null;
        return rate > 0 ? Math.max(0, (timing.endTime - now) / rate) : Math.max(0, now / -rate);
    };
    if (typeof document.getAnimations === 'function') {
        const began = performance.now();
        for (let round = 0; round < 4; round++) {
            const left = settleMs - (performance.now() - began);
            if (left <= 0) break;
            const ending = document.getAnimations().filter((a) => {
                if (!inReach(a)) return false;
                const ms = msLeft(a);
                return ms !== null && ms <= left;
            });
            if (!ending.length) break;
            await Promise.race([
                Promise.allSettled(ending.map((a) => a.finished)),
                new Promise((resolve) => setTimeout(resolve, left + 50)),
            ]);
            await nextTask();
        }
    }
    if (!root.isConnected) return { error: 'root_gone' };

    const offenders = [];
    let scored = 0, unseen = 0;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
    let el;
    while ((el = walker.nextNode())) {
        const cs = getComputedStyle(el);
        if (cs.display === 'none' || cs.visibility === 'hidden') continue;
        const hasDirectText = Array.from(el.childNodes).some(n =>
            n.nodeType === Node.TEXT_NODE && n.textContent.trim().length > 0
        );
        if (!hasDirectText) continue;
        if (skipEmpty && !el.innerText.trim()) continue;

        const chain = [];
        for (let cur = el; cur; cur = cur.parentElement) chain.unshift(layerOf(cur));
        // Text its groups dim to almost nothing isn't drawn to be read (a .fade
        // without .show, or one fading out).
        if (chain.reduce((k, L) => k * L.seen, 1) < 0.05) { unseen++; continue; }
        // The text's colour as it will settle: its own element's, or, while it
        // inherits the colour of an ancestor whose colour is changing, that one's.
        let fgText = chain[chain.length - 1].color;
        for (let i = chain.length - 1; i >= 0; i--) {
            if (chain[i].colorMoving) { fgText = chain[i].color; break; }
            if (i === 0 || chain[i].colorNow !== chain[i - 1].colorNow) break;
        }
        const fg = parseColor(fgText);
        if (!fg) continue;
        const exempt = exemptFor(el);
        const opacityOf = (L) => (exempt.has(L.node) ? 1 : L.shown);
        const bg = paint(chain, NONE, opacityOf);
        const fgPaint = paint(chain, unit(fg), opacityOf);
        const r = ratio(relLum(fgPaint.r * 255, fgPaint.g * 255, fgPaint.b * 255),
                        relLum(bg.r * 255, bg.g * 255, bg.b * 255));
        scored++;
        if (r < minRatio) {
            let bgLayers = 0;   // translucent backgrounds between the text and the nearest opaque one
            for (let i = chain.length - 1; i >= 0; i--) {
                const b = chain[i].bg;
                if (!b) continue;
                if (b.a >= OPAQUE) break;
                bgLayers++;
            }
            offenders.push({
                tag: el.tagName.toLowerCase(),
                id: el.id || null,
                className: el.className || null,
                text: (el.innerText || '').trim().slice(0, 80),
                fg: rgb(fgPaint),
                fgAlpha: fg.a >= OPAQUE ? null : fg.a,
                bg: rgb(bg),
                bgLayers,
                dimmed: chain.filter((L) => opacityOf(L) * L.byFilter < OPAQUE)
                    .map((L) => `opacity ${Number((opacityOf(L) * L.byFilter).toFixed(3))} on ${label(L.node)}`),
                unmodelled: chain.flatMap((L) => L.fns.filter((f) => f.k === null)
                    .map((f) => `${f.text} on ${label(L.node)}`)),
                ratio: Number(r.toFixed(2)),
            });
        }
    }
    return { offenders, scored, unseen };
}
"""


def contrast_offenders(root_locator, min_ratio: float = 4.5, skip_empty: bool = True) -> list:
    """Every visible text element under `root_locator` whose contrast against
    its composited background is below `min_ratio`, as dicts (tag, id,
    className, text, fg, fgAlpha, bg, bgLayers, dimmed, unmodelled, ratio): `fg`
    and `bg` as painted, `dimmed` what took the text's group's alpha down
    ("opacity 0.7 on button.btn-buffer-x"), `unmodelled` the filter functions its
    score left out. Uses locator.evaluate so Playwright hands the real element to
    the JS; no selector-string extraction."""
    return _contrast_result(root_locator, min_ratio, skip_empty).get('offenders') or []


def _contrast_result(root_locator, min_ratio: float, skip_empty: bool) -> dict:
    """The guard's whole answer: `offenders`, and how many pieces of text it
    `scored` and left out as not drawn to be read (`unseen`). The guard waits out
    the transitions and animations about to end first (up to 2 s); a root the page
    replaced meanwhile is read once more, as the locator then finds it."""
    for _ in range(2):
        result = root_locator.evaluate(
            CONTRAST_GUARD_JS,
            {"minRatio": min_ratio, "skipEmpty": skip_empty},
        )
        if not isinstance(result, dict) or result.get('error') != 'root_gone':
            break
    if not isinstance(result, dict) or result.get('error') == 'root_not_found':
        raise AssertionError(f"assert_contrast: could not evaluate on locator {root_locator!r}")
    if result.get('error') == 'root_gone':
        raise AssertionError(
            f"assert_contrast: {root_locator!r} was taken off the page while the guard waited for its "
            "transitions and animations to end, twice, so nothing was scored.")
    return result


def check_contrast(root_locator, min_ratio: float = 4.5, skip_empty: bool = True) -> None:
    """Raise AssertionError naming every offender (see `contrast_offenders`), or,
    when the root has text and none of it is drawn to be read yet (all of it
    dimmed to under 5%: a window still to be shown), saying so: it would
    otherwise pass with nothing scored (Group 68.10)."""
    result = _contrast_result(root_locator, min_ratio, skip_empty)
    offenders = result.get('offenders') or []
    if not offenders and not result.get('scored') and result.get('unseen'):
        raise AssertionError(
            f"Nothing under {root_locator!r} is drawn to be read yet: its {result['unseen']} piece(s) of "
            "text are dimmed to under 5% (a window or pane still to be shown: a Bootstrap .fade without "
            ".show), so the guard scored none of it. Wait for it to be shown before scoring it.")
    if offenders:
        msg_lines = [f"Contrast < {min_ratio}:1 for {len(offenders)} element(s):"]
        for o in offenders:
            label = f"<{o['tag']}"
            if o.get('id'):
                label += f" id={o['id']!r}"
            if o.get('className'):
                label += f" class={o['className']!r}"
            label += ">"
            bg_note = ""
            if o.get('bgLayers'):
                bg_note = f" (composited from {o['bgLayers']} translucent layer(s))"
            fg_note = ""
            if o.get('fgAlpha') is not None:
                fg_note = f" (text at alpha {o['fgAlpha']}, as painted)"
            dim_note = ""
            if o.get('dimmed'):
                dim_note = f"  dimmed by {', '.join(o['dimmed'])}"
            left_note = ""
            if o.get('unmodelled'):
                left_note = f"  (the guard can't model {', '.join(o['unmodelled'])}, so its score leaves it out)"
            msg_lines.append(
                f"  {label} ratio={o['ratio']}:1  fg={o['fg']}{fg_note}  bg={o['bg']}{bg_note}"
                f"{dim_note}{left_note}  text={o['text']!r}"
            )
        raise AssertionError("\n".join(msg_lines))


@pytest.fixture
def assert_contrast():
    """Playwright-driven contrast check against WCAG AA thresholds.

    Walks every text-bearing element under `root_locator`, paints its text
    and the background beside it as a browser does (every ancestor a group:
    its background, its filter functions, its opacity), computes the WCAG
    relative-luminance contrast ratio, and asserts every visible piece of
    text meets `min_ratio` (default 4.5:1, AA for normal text).

    The AssertionError names exactly which elements violated and by how much,
    or says that nothing under the root is drawn to be read yet.
    """
    return check_contrast


# ---------------------------------------------------------------------------
# Text size guard (readability rule, Derek 2026-10-21)
# ---------------------------------------------------------------------------
# Text you read is never under 13.6 px; a label inside a pill or box never under
# 12.8 px (DESIGN.md "Typography"). An element counts as a LABEL when it, or an
# ancestor, is sized with the label name: an inline style that uses
# `--fcc-fs-label`, or a same-origin CSS rule whose font-size (or Bootstrap's
# --bs-badge-font-size) uses it — read from the page's own stylesheets, so a new
# label style needs no list here. Unlike the contrast walker, the ROOT itself is
# judged too, and so is every visible input, select and textarea, by its own
# font size (the text in a form control is no text node of its own). Measured at
# the browser's default size (16 px root): the floors are the Standard text size.
TEXT_FLOOR_PX = 13.6
LABEL_FLOOR_PX = 12.8

TEXT_SIZE_GUARD_JS = r"""
(root, args) => {
    if (!root) return { error: 'root_not_found' };
    const labelSels = ['[style*="--fcc-fs-label"]'];
    const visit = (rules) => {
        for (const r of Array.from(rules || [])) {
            if (r.cssRules && !r.selectorText) { visit(r.cssRules); continue; }   // @media, @supports
            if (!r.style || !r.selectorText) continue;
            const v = (r.style.getPropertyValue('font-size') || '') + ' '
                + (r.style.getPropertyValue('--bs-badge-font-size') || '');
            if (v.indexOf('--fcc-fs-label') !== -1) labelSels.push(r.selectorText);
        }
    };
    for (const sh of Array.from(document.styleSheets)) {
        try { visit(sh.cssRules); } catch (e) { /* a cross-origin sheet (Bootstrap's CDN) */ }
    }
    const usable = labelSels.filter((s) => { try { document.documentElement.matches(s); return true; } catch (e) { return false; } });
    const isLabel = (el) => usable.some((s) => { try { return !!el.closest(s); } catch (e) { return false; } });
    const vis = (el) => {
        try { return el.checkVisibility({ opacityProperty: true, visibilityProperty: true }); }
        catch (e) { return true; }
    };
    const where = (el) => {
        const out = [];
        for (let a = el; a && a.nodeType === 1 && out.length < 4; a = a.parentElement) {
            out.push(a.tagName.toLowerCase() + (a.id ? '#' + a.id : '')
                + ((typeof a.className === 'string' && a.className.trim())
                    ? '.' + a.className.trim().split(/\s+/).slice(0, 2).join('.') : ''));
            if (a.id) break;
        }
        return out.reverse().join(' > ');
    };
    // A form control's text (what was typed, its placeholder, a select's
    // shown choice) is no text node of its own: it is judged by the control's
    // own font size (readability review, 2026-10-21).
    const NO_TEXT_INPUT = /^(checkbox|radio|color|range|hidden|file|image)$/i;
    const isControl = (el) => (el.tagName === 'SELECT' || el.tagName === 'TEXTAREA'
        || (el.tagName === 'INPUT' && !NO_TEXT_INPUT.test(el.type || '')));
    const controlText = (el) => (el.tagName === 'SELECT'
        ? ((el.options[el.selectedIndex] || {}).text || '') : (el.value || el.placeholder || ''));
    const offenders = [];
    let checked = 0;
    let smallest = null;
    for (const el of [root, ...root.querySelectorAll('*')]) {
        if (['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE'].includes(el.tagName)) continue;
        const control = isControl(el);
        const own = control || Array.from(el.childNodes).some((n) => n.nodeType === 3 && n.textContent.trim());
        if (!own || !el.getClientRects().length || !vis(el)) continue;
        const r = el.getBoundingClientRect();
        if (r.width * r.height < 4) continue;                    // .visually-hidden and friends
        let op = 1;
        for (let a = el; a && a.nodeType === 1; a = a.parentElement) op *= parseFloat(getComputedStyle(a).opacity || '1');
        if (op < 0.05) continue;                                 // a faded-out layer is not on screen
        const px = parseFloat(getComputedStyle(el).fontSize);
        checked += 1;
        if (smallest === null || px < smallest) smallest = px;
        const label = isLabel(el);
        const floor = label ? args.labelFloor : args.textFloor;
        if (px < floor - 0.05) {
            const text = control ? '[' + el.tagName.toLowerCase() + '] ' + controlText(el)
                : Array.from(el.childNodes).filter((n) => n.nodeType === 3)
                    .map((n) => n.textContent).join(' ').replace(/\s+/g, ' ').trim();
            offenders.push({ px: Math.round(px * 100) / 100, floor, label, text: text.slice(0, 60), where: where(el) });
        }
    }
    return { offenders, checked, smallest };
}
"""


def text_size_offenders(root_locator, text_floor: float = TEXT_FLOOR_PX,
                        label_floor: float = LABEL_FLOOR_PX) -> list:
    """Every visible text element under (and including) `root_locator` whose
    font size is under its floor: 13.6 px for text you read, 12.8 px for a
    label sized with --fcc-fs-label. Dicts: px, floor, label, text, where.
    Raises when the root isn't on the page or no text was checked at all (a
    guard that checked nothing must not pass)."""
    result = root_locator.evaluate(TEXT_SIZE_GUARD_JS, {"textFloor": text_floor, "labelFloor": label_floor})
    if not isinstance(result, dict) or result.get("error"):
        raise AssertionError(f"assert_text_size: could not evaluate on locator {root_locator!r}")
    if not result.get("checked"):
        raise AssertionError(f"assert_text_size: no visible text under {root_locator!r}")
    return result.get("offenders") or []


def check_text_size(root_locator, text_floor: float = TEXT_FLOOR_PX,
                    label_floor: float = LABEL_FLOOR_PX) -> None:
    """Raise AssertionError naming every element under its floor."""
    offenders = text_size_offenders(root_locator, text_floor, label_floor)
    if offenders:
        lines = [f"Text under the size floor ({text_floor} px text, {label_floor} px labels) "
                 f"in {len(offenders)} element(s):"]
        for o in offenders:
            kind = "label" if o["label"] else "text"
            lines.append(f"  {o['px']} px < {o['floor']} ({kind})  {o['where']}  text={o['text']!r}")
        raise AssertionError("\n".join(lines))


@pytest.fixture
def assert_text_size():
    """Playwright-driven text-size check (DESIGN.md "Typography"): every
    visible text under the root is at least 13.6 px, or 12.8 px when it is a
    label sized with --fcc-fs-label. The AssertionError names each offender."""
    return check_text_size


# ---------------------------------------------------------------------------
# A browser that cannot reach anything (for hermetic, --offline browser tests)
# ---------------------------------------------------------------------------

# The browser-wide network block behind `isolated_page`. `context.route` sees
# HTTP(S) only: a WebSocket skips it, whether a page, a frame or a worker opens
# it (review 2026-09-13; a scratch probe had all three reach a local listener).
# `context.route_web_socket` does not close the hole: it mocks page and frame
# sockets, but a worker's still connects, and a handler that calls `ws.close()`
# deadlocks the sync API. So the browser itself is given nowhere to connect:
# every connection must go through a proxy whose hostname can never resolve,
# and the resolver rule fails every hostname inside chromium, so not even a DNS
# query leaves the machine. Loopback goes through the proxy too, which is what
# covers 127.0.0.1:8000 (TestIsolatedBrowser probes a 127.0.0.1 listener).
ISOLATED_PROXY = {"server": "http://fcc-offline-proxy.invalid:9"}
ISOLATED_BROWSER_ARGS = ("--host-resolver-rules=MAP * ~NOTFOUND",)


@pytest.fixture(scope="session")
def _isolated_chromium(playwright):
    """One private headless chromium for the whole session, with no network.

    Reuses pytest-playwright's session `playwright` instance: starting a second
    sync_playwright() while the E2E `page` fixture's instance is running fails.
    Skips (does not fail) when chromium isn't installed on this machine.
    """
    try:
        browser = playwright.chromium.launch(
            headless=True, proxy=ISOLATED_PROXY, args=list(ISOLATED_BROWSER_ARGS))
    except Exception as exc:  # noqa: BLE001 - playwright raises its own Error type
        pytest.skip(
            f"isolated_page: chromium could not launch ({exc}). Install it with "
            f"\"C:/Python314/python.exe\" -m playwright install chromium"
        )
    yield browser
    browser.close()


@pytest.fixture
def isolated_page(_isolated_chromium):
    """A fresh page that cannot reach any network. Build it with
    `page.set_content(...)`; nothing it references, no `goto`, and no fetch,
    WebSocket, frame or worker it starts can reach the FCC container, Spoolman
    or anything else.

    Two layers: the context aborts every HTTP(S) request (an immediate
    net::ERR_FAILED), and `_isolated_chromium`'s dead proxy stops every other
    kind of connection, WebSockets included, and would stop HTTP on its own.

    This is the only sanctioned way to use a browser under --offline: the
    socket guard below polices Python sockets only, not the browser process, so
    the isolation has to live in the browser itself.
    """
    context = _isolated_chromium.new_context(viewport=BASELINE_VIEWPORT)
    context.route("**/*", lambda route: route.abort())
    # Group 62.3: a question's answers wait 700 ms for a click; the tests press them at
    # once (see the `page` fixture). A test about the arming deletes it. The same goes for
    # the print queue window's 400 ms for what came under a press by itself (Group 70d).
    context.add_init_script("window.fccQuestionArmMs = 0; window.fccSlidMs = 0;")
    page = context.new_page()
    try:
        yield page
    finally:
        context.close()


@pytest.fixture(autouse=True)
def _isolate_attr_migration_state(tmp_path, monkeypatch):
    """Keep Group-36 recovery snapshots + the hidden-choice list out of `data/`.

    `attr_migration` writes a recovery snapshot to `inventory-hub/data/` BEFORE
    every destructive schema migration and only deletes it when the migration
    fully succeeds. Unit tests that deliberately drive a restore FAILURE would
    therefore leave a real `attr_recovery_*.json` behind in the repo — which the
    boot re-surface then reports as unresolved data loss on every subsequent
    container start. Same for the hidden-choice list: a test hiding a choice
    must not hide it in Derek's actual dev UI.

    Autouse and repo-wide on purpose: the failure mode is a test silently
    mutating real state, which is exactly the class of problem the `--offline`
    work exists to prevent. Redirecting both paths to `tmp_path` makes it
    structurally impossible rather than a convention each test must remember.

    Host-side only, so it has no effect on the E2E tests driving the container.
    """
    try:
        import attr_migration  # type: ignore
    except ImportError:  # pragma: no cover - backend not importable in this env
        return
    monkeypatch.setattr(attr_migration, "_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(
        attr_migration, "_HIDDEN_PATH", str(tmp_path / "attr_hidden_choices.json")
    )


@pytest.fixture(autouse=True)
def _isolate_archive_takeoff_store(tmp_path, monkeypatch):
    """Group 63.2: each test gets its own store of spools a weigh archived in place
    that FCC couldn't take off (archive_takeoff). A test that drives a failed
    take-off writes one down, and logic.perform_smart_move tries every spool written
    down at a move's target first, so a record left in the run's shared folder would
    reach later tests' moves. Host-side only, as above."""
    try:
        import archive_takeoff  # type: ignore
    except ImportError:  # pragma: no cover - backend not importable in this env
        return
    monkeypatch.setattr(archive_takeoff, "_STORE_PATH", str(tmp_path / "pending_archive_takeoffs.json"))
    # Its in-memory next tries and said-once marks too (Group 63 review, round 3:
    # module-level, they carried over from one test to the next).
    monkeypatch.setattr(archive_takeoff, "_NEXT_AT_MEM", {})
    monkeypatch.setattr(archive_takeoff, "_STORE_FAIL_SAID", set())


@pytest.fixture(autouse=True)
def _isolate_weigh_stamps_store(tmp_path, monkeypatch):
    """Group 64 review (S1): each test gets its own store of FCC's weighings and
    charges (weigh_stamps). Every print charge notes its grams there, and a print's
    Decision 1 check takes the charges made after its end read off the change it
    sees, so a charge left in the run's shared folder by one test would reach a
    later test whose end read is set in the past. Host-side only, as above."""
    try:
        import weigh_stamps  # type: ignore
    except ImportError:  # pragma: no cover - backend not importable in this env
        return
    monkeypatch.setattr(weigh_stamps, "_STORE_PATH", str(tmp_path / "weigh_stamps.json"))
    if hasattr(weigh_stamps, "_UNREADABLE_SAID"):
        # Group 66.10 review (A4): a store it couldn't read is said once per process.
        monkeypatch.setattr(weigh_stamps, "_UNREADABLE_SAID", set())


@pytest.fixture(autouse=True)
def _isolate_label_jobs_store(tmp_path, monkeypatch):
    """Group 70b.3: each test gets its own label printers and print jobs (label_jobs),
    both files in its own tmp_path and nothing in memory, so a printer or job one test
    makes never reaches the next. Host-side only, as above."""
    try:
        import label_jobs  # type: ignore
    except ImportError:  # pragma: no cover - backend not importable in this env
        return
    monkeypatch.setattr(label_jobs, "_PRINTERS_PATH", str(tmp_path / "label_printers.json"))
    monkeypatch.setattr(label_jobs, "_JOBS_PATH", str(tmp_path / "label_jobs.json"))
    monkeypatch.setattr(label_jobs, "_UNREADABLE", {})
    monkeypatch.setattr(label_jobs, "_SAID", set())
    monkeypatch.setattr(label_jobs, "_SEEN", {})
    monkeypatch.setattr(label_jobs, "_GAVE_BACK", {})
    monkeypatch.setattr(label_jobs, "_HELPER_SAYS", {})
    monkeypatch.setattr(label_jobs, "_HELD_SAID", {})
    monkeypatch.setattr(label_jobs, "_PAGES_SAID", set())   # Group 70b.7
    monkeypatch.setattr(label_jobs, "_PRINTERS", [])
    monkeypatch.setattr(label_jobs, "_JOBS", [])


@pytest.fixture(autouse=True)
def _fresh_read_log_limiter():
    """Group 67.1 (C2): spoolman_api's read helpers write their hub.log line about one
    spool or filament at most once a minute, from a process-wide record. Each test
    starts with none, so a line one test caused can't silence the same id's line in
    the next. Host-side only, as above.

    Group 67.6: and each test starts with no read noted on this thread. pytest runs
    every test on one thread, so a failed locations read one test caused
    (locations_db.last_read_failed, which a save now refuses after) or a read
    outcome it left (spoolman_api.read_outcome) would reach the next; and the
    skipped-row line (locations_db.usable_rows, once every 10 minutes) is said
    afresh."""
    try:
        import spoolman_api  # type: ignore
        import locations_db  # type: ignore
    except ImportError:  # pragma: no cover - backend not importable in this env
        yield
        return
    lines = getattr(spoolman_api, "_READ_LINES", None)

    def _fresh():
        if isinstance(lines, dict):
            lines.clear()
        if hasattr(spoolman_api, "forget_read_outcomes"):
            spoolman_api.forget_read_outcomes()
        # Review of 67.1 (tests-T2): and no write's leftovers on this thread either,
        # update_spool's read of a spool before its write (archived_before_write)
        # and a lost answer's verdict (take_unanswered).
        for slot in ("_before_write_slot", "_unanswered_slot"):
            if callable(getattr(spoolman_api, slot, None)):
                getattr(spoolman_api, slot)().clear()
        if hasattr(locations_db, "forget_read_failure"):
            locations_db.forget_read_failure()
        if hasattr(locations_db, "_bad_rows_said_at"):
            locations_db._bad_rows_said_at = None
        # Group 67's D1: the red line for a save refused for a field Spoolman doesn't know
        # is said once every 10 minutes per field, and it wakes the fields' re-check.
        said = getattr(spoolman_api, "_UNKNOWN_FIELD_SAID", None)
        if isinstance(said, dict):
            said.clear()
        wake = getattr(spoolman_api, "_FIELD_RECHECK_WAKE", None)
        if wake is not None:
            wake.clear()
        # ...and the re-check starts each test with nothing to check, not started (the
        # review of D1: a test that ran FCC's start left every field for the next one's).
        recheck = getattr(spoolman_api, "_FIELD_RECHECK", None)
        if isinstance(recheck, dict):
            recheck.update({"started": False, "unchecked": [], "missing": []})
        # Group 69.3: Undo's count of reads in a row with no answer is per thread, and
        # pytest runs every test on one: a test that stopped at the cutoff mustn't leave
        # the next one's Undo reading nothing. (Each Undo step starts it afresh too.)
        _logic = sys.modules.get("logic")
        if _logic is not None and callable(getattr(_logic, "_undo_reads_begin", None)):
            _logic._undo_reads_begin()

    _fresh()
    yield
    _fresh()


# --- Group 38.7 — make `--offline` structurally airtight ---------------------
#
# The collection-time gate skips by FIXTURE NAME, which is the right primary
# mechanism (it stops a browser ever launching, which is where the ~27min ->
# ~42s win comes from). But it is only as complete as CONTAINER_FIXTURES: a
# test that reaches the container with a literal URL and takes none of those
# fixtures still runs, and still writes to Derek's real dev inventory. That is
# the whole failure mode `--offline` exists to prevent, so "offline" needs to
# be enforced, not merely intended.
#
# A lint on the string "localhost:8000" was the other option and is strictly
# weaker — it cannot see an f-string, a value read from an env var, or a URL
# built in a helper. Blocking at the socket layer catches every spelling.
#
# Ports, not hosts: 8000 is the FCC dev container, 7913 dev Spoolman, 7912 PROD
# Spoolman. Matching on port covers localhost / 127.0.0.1 / ::1 / the NAS IP
# uniformly (verified: an IPv6 `('::1', 8000, 0, 0)` tuple still exposes the
# port at index 1).
_OFFLINE_BLOCKED_PORTS = frozenset({8000, 7912, 7913})


class OfflineNetworkAccess(requests.exceptions.ConnectionError):
    """Raised when an --offline test tries to reach the container or Spoolman.

    Subclasses `requests.exceptions.ConnectionError` deliberately. Several
    tests already wrap a container call in
    `except requests.RequestException: pytest.skip("Container not responding")`
    — and under `--offline` the container IS unreachable, by policy rather than
    by accident. Inheriting makes those guards do the right thing untouched,
    instead of every one of them needing to learn about a new exception type.

    A test with NO such guard still fails loudly with the message below, which
    is the outcome we want: the leak stays visible rather than being silently
    swallowed.
    """


@pytest.fixture(autouse=True, scope="session")
def _offline_socket_guard(request):
    """Under --offline, refuse any TCP connect to the container / Spoolman.

    Session-scoped and autouse so there is nothing for a test author to
    remember. Outside offline mode this is a no-op, so normal and
    RUN_INTEGRATION runs are completely unaffected.
    """
    if not _offline_mode(request.config):
        yield
        return

    import socket as _socket

    real_connect = _socket.socket.connect

    def _guarded_connect(self, address, *args, **kwargs):
        try:
            port = address[1]
        except (TypeError, IndexError, KeyError):
            # A UNIX socket or anything not (host, port) — not our concern.
            return real_connect(self, address, *args, **kwargs)
        if port in _OFFLINE_BLOCKED_PORTS:
            raise OfflineNetworkAccess(
                f"offline mode blocked a connection to {address!r}. This test "
                f"reaches the live dev container or Spoolman without requesting "
                f"any of CONTAINER_FIXTURES, so the collection-time gate could "
                f"not see it. Either request a gated fixture (e.g. "
                f"`require_server`/`api_base_url`) so it skips offline, or mock "
                f"the call."
            )
        return real_connect(self, address, *args, **kwargs)

    _socket.socket.connect = _guarded_connect
    try:
        yield
    finally:
        _socket.socket.connect = real_connect
