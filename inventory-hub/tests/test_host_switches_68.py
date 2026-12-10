"""A host shell's FCC switches never reach the backend under test (the check of
Group 68's review fixes, its critic's suspicion).

The containers set FCC_DEV (dev's refusal of prod's Spoolman, Group 68.4) and
FCC_PRINT_FILE_DOWNLOADS (dev's download switch, 68.6) in docker-compose.yml. A
host test run means neither, and a test of either sets it itself
(monkeypatch.setenv). Left in a shell, FCC_PRINT_FILE_DOWNLOADS=off turned every
print-end charge test red, and FCC_DEV=1 with no config.json (FCC's defaults name
prod's port) made every get_api_urls a test doesn't stand in refuse.
tests/conftest.py takes both out at its import, before any backend module reads
them, and the run's summary names what it took out.
"""
import os
import subprocess
import sys

import config_loader
import conftest
import prusalink_api

HUB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INNER = "tests/test_host_switches_68.py::test_the_backend_under_test_sees_no_shell_switch"


def test_the_backend_under_test_sees_no_shell_switch():
    assert "FCC_DEV" not in os.environ
    assert "FCC_PRINT_FILE_DOWNLOADS" not in os.environ
    assert prusalink_api.print_file_downloads_on() is True
    assert config_loader.dev_mode() is False


def test_a_run_from_a_shell_with_the_switches_set_goes_without_them_and_says_so():
    env = conftest.env_without_test_data_dir(FCC_DEV="1", FCC_PRINT_FILE_DOWNLOADS="off",
                                             PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-m", "pytest", INNER, "-p", "no:cacheprovider",
                        "-q", "--offline"],
                       cwd=HUB, env=env, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=600)
    out = r.stdout + r.stderr
    assert r.returncode == 0 and "1 passed" in out, (
        f"exit status {r.returncode}: the inner test saw a switch from its shell\n{out}")
    assert ("This shell set FCC_DEV='1', FCC_PRINT_FILE_DOWNLOADS='off': the run went "
            "without them") in out, f"the summary didn't say what it took out\n{out}"


def test_the_summary_says_nothing_when_the_shell_set_no_switch():
    assert conftest.host_switch_lines({}) == []
    assert conftest.host_switch_lines({"FCC_DEV": "1"}) == [
        "ℹ️ This shell set FCC_DEV='1': the run went without it. Only FCC's containers "
        "set these, and a test of one sets it itself."]
