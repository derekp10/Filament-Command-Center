"""Group 68.9: the smaller leftovers, each pinned.

  - the Spoolman fake takes a spool's remaining_weight as Spoolman 0.27.1 does (54's note);
  - a host test run's .config_mtime lands in FCC_DATA_DIR, never the repo root (45.9's gap);
  - a host test that would save dev's real config.json fails before anything is written;
  - an ad-hoc `import app` on Windows with no FCC_DATA_DIR runs no start-up migration;
  - hub.log is written as UTF-8 on this PC too (a log line with an emoji left a 0-byte file);
  - tests/roundtrip_bridge.py reads no argv at import, so pytest collects nothing from it;
  - setup_fields' "kept" line names the slot as a person reads it;
  - a data/ or hub.log that appears at the repo root names the test after which it appeared.

Offline: every request answered here or refused; the subprocesses run in temp folders.
"""
import importlib.util
import json
import os
import subprocess
import sys

import pytest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TESTS = os.path.join(HUB, "tests")
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)

from spoolman_extra_fake import SpoolmanHTTPFake  # noqa: E402

SPOOL_URL = "http://sm.test/api/v1/spool/57"


def _clean_env(*drop):
    """os.environ without this run's own settings (a child pytest makes its own data folder)."""
    prefixes = ("FCC_", "RESET_DEV", "PYTEST_", "RUN_INTEGRATION", "INVENTORY_HUB_URL",
                "DEV_SPOOLMAN_URL") + tuple(drop)
    return {k: v for k, v in os.environ.items() if not k.startswith(prefixes)}


# --- the fake's weights, as Spoolman 0.27.1's spool update takes them ----------------------------

def _fake_with(**spool):
    fake = SpoolmanHTTPFake(version="0.27.1")
    fake.add("filament", 5, weight=750.0)
    fake.add("spool", 57, {}, **spool)
    return fake


def test_a_weight_left_is_stored_as_the_used_weight():
    """RED on 8f663dc5: the fake stored remaining_weight as sent and left used_weight alone."""
    fake = _fake_with(initial_weight=1000.0, used_weight=700.0, remaining_weight=300.0)
    resp = fake.patch(SPOOL_URL, json={"remaining_weight": 512})
    assert resp.status_code == 200, resp.json()
    rec = fake.records["spool"][57]
    assert rec["used_weight"] == 488.0 and rec["remaining_weight"] == 512.0, rec
    assert resp.json()["remaining_weight"] == 512.0


def test_a_weight_left_above_the_total_is_stored_as_nothing_used():
    """Spoolman: used = max(initial - left, 0), so 1012 g left on 1000 g reads back as 1000 g
    left, 0 used (read on dev's 0.27.1 by the Group 54 review's R6 skeptic)."""
    fake = _fake_with(initial_weight=1000.0, used_weight=700.0)
    fake.patch(SPOOL_URL, json={"remaining_weight": 1012})
    rec = fake.records["spool"][57]
    assert rec["used_weight"] == 0 and rec["remaining_weight"] == 1000.0, rec


@pytest.mark.parametrize("body, status, words", [
    ({"remaining_weight": 100, "used_weight": 50}, 400, "Only specify either remaining_weight or used_weight."),
    ({"remaining_weight": -1}, 422, "greater than or equal to 0"),
], ids=["both", "below-0"])
def test_a_weight_left_spoolman_refuses_changes_nothing(body, status, words):
    """RED on 8f663dc5: the fake took both, and a negative weight left."""
    fake = _fake_with(initial_weight=1000.0, used_weight=700.0, location="CR-SHELF")
    before = json.dumps(fake.records["spool"][57], sort_keys=True)
    resp = fake.patch(SPOOL_URL, json={**body, "location": "SHELF-2"})
    assert resp.status_code == status and words in json.dumps(resp.json()), resp.json()
    assert json.dumps(fake.records["spool"][57], sort_keys=True) == before


def test_a_weight_left_on_a_spool_with_no_total_is_refused_whole():
    """RED on 8f663dc5. Spoolman 0.27.1: "remaining_weight can only be used if initial_weight
    is set." The whole PATCH is refused, its other keys too; the filament's weight is no help."""
    fake = SpoolmanHTTPFake(version="0.27.1")
    fake.add("filament", 5, weight=750.0)
    fake.add("spool", 57, {}, initial_weight=None, used_weight=100.0, archived=False,
             filament={"id": 5, "weight": 750.0})
    resp = fake.patch(SPOOL_URL, json={"remaining_weight": 0, "archived": True})
    assert resp.status_code == 400, resp.json()
    assert fake.records["spool"][57]["archived"] is False


def test_a_new_filament_in_the_same_patch_gives_a_spool_with_no_total_its_weight():
    """Spoolman applies filament_id before remaining_weight, and a spool with no initial weight
    takes its new filament's."""
    fake = _fake_with(initial_weight=None, used_weight=0.0)
    resp = fake.patch(SPOOL_URL, json={"filament_id": 5, "remaining_weight": 600})
    assert resp.status_code == 200, resp.json()
    rec = fake.records["spool"][57]
    assert rec["initial_weight"] == 750.0 and rec["used_weight"] == 150.0 and rec["remaining_weight"] == 600.0, rec


def test_a_used_weight_patch_answers_the_weight_left_worked_out():
    """Spoolman never stores a weight left: its answer works it out from the weights."""
    fake = _fake_with(initial_weight=1000.0, used_weight=700.0, remaining_weight=300.0)
    resp = fake.patch(SPOOL_URL, json={"used_weight": 250.0})
    assert resp.json()["remaining_weight"] == 750.0


def test_control_a_patch_naming_no_weight_leaves_a_seeded_weight_left_alone():
    """Control: a record a test seeded with only a weight left keeps it through an extra-only PATCH."""
    fake = _fake_with(remaining_weight=42.0)
    resp = fake.patch(SPOOL_URL, json={"comment": "x"})
    assert resp.status_code == 200 and fake.records["spool"][57]["remaining_weight"] == 42.0


# --- .config_mtime -----------------------------------------------------------------------------------

def test_a_host_runs_config_mtime_goes_in_its_data_folder(tmp_path, monkeypatch):
    """RED on 8f663dc5: load_config wrote <repo root>/.config_mtime whatever FCC_DATA_DIR said."""
    import config_loader
    root = tmp_path / "root"
    root.mkdir()
    (root / "config.json").write_text(json.dumps({"server_ip": "192.168.1.29", "spoolman_port": 7913}),
                                      encoding="utf-8")
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(config_loader, "BASE_DIR", str(root))
    monkeypatch.setenv("FCC_DATA_DIR", str(data))
    config_loader.load_config()
    assert (data / ".config_mtime").is_file()
    assert not (root / ".config_mtime").exists(), os.listdir(root)


def test_control_without_a_data_folder_config_mtime_stays_where_it_was(tmp_path, monkeypatch):
    """Control: the containers set no FCC_DATA_DIR, and their file stays beside BASE_DIR."""
    import config_loader
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(config_loader, "BASE_DIR", str(tmp_path))
    monkeypatch.delenv("FCC_DATA_DIR", raising=False)
    config_loader.load_config()
    assert (tmp_path / ".config_mtime").is_file()


# --- a host test never writes dev's real config.json ----------------------------------------------

def test_the_guard_names_the_repos_real_config_files():
    import conftest
    repo = os.path.dirname(HUB)
    real = {os.path.normcase(os.path.abspath(p)) for p in conftest.REAL_CONFIG_PATHS}
    assert real == {os.path.normcase(os.path.join(repo, "config.json")),
                    os.path.normcase(os.path.join(repo, "config.dev.json"))}


def test_a_save_aimed_at_the_real_config_fails_before_anything_is_written(tmp_path, monkeypatch):
    """RED on 8f663dc5: save_config wrote the file get_config_path named, its .bak first. Here a
    decoy stands for dev's real config.json, so the old code writes only the temp folder."""
    import config_loader
    import conftest
    decoy = tmp_path / "config.json"
    decoy.write_text(json.dumps({"sync_delay": 1.0}), encoding="utf-8")
    before = sorted(os.listdir(tmp_path)), decoy.read_bytes()
    monkeypatch.setattr(conftest, "REAL_CONFIG_PATHS", (str(decoy),), raising=False)
    monkeypatch.setattr(config_loader, "get_config_path", lambda: (str(decoy), "PROD"))
    with pytest.raises(pytest.fail.Exception) as refused:
        config_loader.save_config({"sync_delay": 1.5})
    assert "dev's real config file" in str(refused.value) and "get_config_path" in str(refused.value)
    assert (sorted(os.listdir(tmp_path)), decoy.read_bytes()) == before


def test_control_a_save_to_a_temp_config_is_written(tmp_path, monkeypatch):
    """Control: the guard refuses only the real files."""
    import config_loader
    target = tmp_path / "config.json"
    target.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(config_loader, "get_config_path", lambda: (str(target), "PROD"))
    result = config_loader.save_config({"sync_delay": 1.5})
    assert result["ok"] is True, result
    assert json.loads(target.read_text(encoding="utf-8"))["sync_delay"] == 1.5


# --- an ad-hoc `import app` on Windows ------------------------------------------------------------

_IMPORT_APP = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
import config_loader
config_loader.BASE_DIR = sys.argv[2]   # a temp folder: never the repo root's config or .config_mtime
import state
state.logger.removeHandler(state.f_handler)
state.f_handler.close()
import app
print("@@imported")
"""


@pytest.mark.skipif(os.name != "nt", reason="the guard is for a Windows host; FCC's containers run Linux")
def test_an_adhoc_import_of_app_on_windows_leaves_the_working_folders_data_alone(tmp_path):
    """RED on 8f663dc5: with no FCC_DATA_DIR, the start-up migrations and the backup prune ran on
    the working folder's data/ (from inventory-hub/, dev's live folder). Here a decoy data/ holds
    rows the migrations have work on (tests/test_host_data_dir_45_9.py's)."""
    from test_host_data_dir_45_9 import _FIXTURE_ROWS, _snapshot
    cwd = tmp_path / "cwd"
    decoy = cwd / "data"
    decoy.mkdir(parents=True)
    (decoy / "locations.json").write_text(json.dumps(_FIXTURE_ROWS), encoding="utf-8")
    root = tmp_path / "root"
    root.mkdir()
    before = _snapshot(decoy)
    proc = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", _IMPORT_APP, HUB, str(root)],
                          cwd=str(cwd), env=_clean_env(), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)
    assert proc.returncode == 0 and "@@imported" in proc.stdout, (
        f"exit status {proc.returncode}\nstdout:\n{proc.stdout[-3000:]}\nstderr:\n{proc.stderr[-3000:]}")
    assert "skips the start-up migrations" in proc.stdout, proc.stdout[-3000:]
    assert _snapshot(decoy) == before, sorted(os.listdir(decoy))
    assert sorted(os.listdir(cwd)) == ["data"], os.listdir(cwd)


def test_the_guard_is_only_for_an_import_with_no_data_folder():
    """Read from app.py: `python app.py` (__main__) and a host test run (FCC_DATA_DIR) still run
    the start-up calls, and the containers aren't Windows."""
    src = open(os.path.join(HUB, "app.py"), encoding="utf-8").read()
    assert ("return os.name == 'nt' and not os.environ.get('FCC_DATA_DIR') and __name__ != '__main__'"
            in src)
    assert "    startup_migrations.run_startup_migrations()\n" in src.replace("\r\n", "\n")


# --- hub.log in UTF-8 ------------------------------------------------------------------------------

def test_the_log_handler_opens_its_file_as_utf8():
    """RED on 8f663dc5 (encoding None: the system code page, cp1252 on this PC)."""
    import state
    assert state.f_handler.encoding == "utf-8"


def test_a_log_line_with_an_emoji_reaches_hub_log_without_utf8_mode(tmp_path):
    """RED on 8f663dc5 on Windows: Python opened hub.log in cp1252, the line couldn't be written,
    and a 0-byte hub.log was left. Run with neither -X utf8 nor PYTHONUTF8, as an ad-hoc script is."""
    script = ("import sys; sys.path.insert(0, sys.argv[1]); import state; "
              "state.logger.warning('\\u2705 r\\u00e9ussi 68.9'); state.f_handler.flush(); print('@@done')")
    env = _clean_env("PYTHONUTF8")
    env["PYTHONIOENCODING"] = "utf-8"   # the console's stream only; files keep the system default
    proc = subprocess.run([sys.executable, "-B", "-c", script, HUB], cwd=str(tmp_path), env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert proc.returncode == 0 and "@@done" in proc.stdout, (
        f"exit status {proc.returncode}\nstdout:\n{proc.stdout[-2000:]}\nstderr:\n{proc.stderr[-2000:]}")
    assert "✅ réussi 68.9".encode("utf-8") in (tmp_path / "hub.log").read_bytes(), proc.stderr[-2000:]


# --- roundtrip_bridge.py ---------------------------------------------------------------------------

def test_importing_the_bridge_reads_no_argv_and_imports_no_app():
    """RED on 8f663dc5: it read sys.argv[1] and [2] at import (here pytest's own arguments)."""
    spec = importlib.util.spec_from_file_location("roundtrip_bridge_68_9",
                                                  os.path.join(TESTS, "roundtrip_bridge.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.HUB is None and mod.app_module is None and callable(mod.main)


def test_pytest_collects_nothing_from_the_bridge_and_errors_on_nothing():
    """RED on 8f663dc5: `pytest tests/roundtrip_bridge.py` errored in collection."""
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "--co", "-q", "-p", "no:cacheprovider", "--offline",
         os.path.join("tests", "roundtrip_bridge.py")],
        cwd=HUB, env=_clean_env(), capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=300)
    out = proc.stdout + proc.stderr
    assert proc.returncode == pytest.ExitCode.NO_TESTS_COLLECTED, f"exit status {proc.returncode}:\n{out[-3000:]}"
    assert "ERROR" not in out and "Interrupted" not in out, out[-3000:]


# --- setup_fields' "kept" line ---------------------------------------------------------------------

@pytest.mark.parametrize("now, words", [('"4"', "(4); kept that one."), ('""', "(blank); kept that one.")],
                         ids=["a-slot", "a-blank"])
def test_the_kept_line_names_the_slot_as_a_person_reads_it(now, words, capsys):
    """RED on 8f663dc5: it printed the wire form, ('"4"') and ('""')."""
    from test_setup_fields_idempotent import _load_setup_fields
    from test_setup_fields_migration_54_4 import SLOT, _fake, _run
    mod = _load_setup_fields()
    fake = _fake()
    fake.add("spool", 1, location="LR-MDB-1", extra={SLOT: '"2"'})
    fake.on_post = lambda f: f.records["spool"][1]["extra"].__setitem__(SLOT, now)
    out = _run(mod, fake, capsys)
    assert "was given a slot value since the rebuild " + words in out, out


# --- a deleted record, checked by id and name -----------------------------------------------------

class _Answer:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


@pytest.mark.parametrize("answer, gone", [
    (_Answer(404, {"message": "No vendor with ID 41 found."}), True),
    (_Answer(200, {"id": 41, "name": "__fcc_test_g66_9 Acme 1234abcd"}), False),
    (_Answer(200, {"id": 41, "name": "Another run's vendor"}), True),
], ids=["404", "same-name", "id-reused"])
def test_a_deleted_check_by_id_also_checks_the_name(answer, gone, monkeypatch):
    """RED on 8f663dc5 for the id-reused case: dev's Spoolman gives a deleted highest id to the
    next record made (Group 54's note), and the check read any answer but a 404 as still there."""
    import test_vendor_merge_real_66_9 as real
    monkeypatch.setitem(getattr(real, "_NAMES", {}), ("vendor", 41), "__fcc_test_g66_9 Acme 1234abcd")
    monkeypatch.setattr(real.requests, "get", lambda url, timeout=None: answer)
    assert real._gone("http://sm.test", "vendor", 41) is gone


# --- a stray at the repo root ---------------------------------------------------------------------

def test_a_new_stray_at_the_repo_root_is_named_once(tmp_path):
    """RED on 8f663dc5 (no check)."""
    import conftest
    root = str(tmp_path)
    assert conftest.new_root_strays(root, set(), set()) == []
    (tmp_path / "hub.log").write_text("", encoding="utf-8")
    assert conftest.new_root_strays(root, set(), set()) == ["hub.log"]
    assert conftest.new_root_strays(root, {"hub.log"}, set()) == []     # there when the run began
    assert conftest.new_root_strays(root, set(), {"hub.log"}) == []     # said already
    (tmp_path / "data").mkdir()
    assert conftest.new_root_strays(root, set(), {"hub.log"}) == ["data"]


def test_the_stray_check_runs_after_each_test():
    import conftest
    assert callable(getattr(conftest, "pytest_runtest_teardown", None))
    assert conftest._ROOT_STRAYS["at_start"] is not None, "pytest_sessionstart didn't note the repo root"
