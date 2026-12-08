"""Group 68.3: the deploy says how each step went (offline).

update.sh is FCC's deploy: a TrueNAS cron job runs it when Derek presses play. Until Group 68.3 it
checked nothing after Spoolman's backup: a failed `git fetch` restarted the old code, and a failed
field setup or app start still ended "✅ COMPLETE!". setup_fields.py printed "🎉 All Fields Configured
Successfully!" after any error, with exit status 0.

These tests run the real update.sh under bash, with stand-ins for git, curl, midclt, python3 (its
`-c` one-liners go to this interpreter) and sleep on its PATH, each writing what it was asked into
files the test reads, so nothing reaches a NAS, GitHub or Spoolman. They check:
  - every step worked: COMPLETE, status 0, no mail;
  - a failed backup, fetch or checkout stops the update there, mailed, with the step's own words;
  - a failed field setup still restarts the app, and the run ends FINISHED WITH ERRORS, status 1,
    with one mail naming each failed step and its last lines (a failed stop or start too);
  - the mail's JSON is valid however its text reads, and a mail TrueNAS refuses is said;
  - the run does what it read at its start even when the checkout rewrites update.sh in place;
  - every script update.sh runs is in the repo, and git stores update.sh as an executable with LF
    line ends (the cron job runs it as a file);
  - setup_fields.py names each field it couldn't set up, ends with a line that says so, and exits 1
    when run as a script.

What they can't see: TrueNAS's own midclt (whether `mail.send` really mails, how `app.stop` and
`app.start` fail), and git replacing update.sh with a new file during a real checkout (the in-place
rewrite here is the harder case). Without bash (on Windows, Git's `bin\\bash.exe`; never System32's
`bash.exe`, which is WSL) the bash tests skip; FCC_TEST_BASH names one to use.
"""
import json
import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

REPO = Path(__file__).resolve().parents[2]
UPDATE_SH = REPO / "update.sh"
SETUP_FIELDS = REPO / "setup-and-rebuild" / "setup_fields.py"


def _find_bash():
    override = os.environ.get("FCC_TEST_BASH")
    if override:
        return override if os.path.isfile(override) else None
    if os.name != "nt":
        return shutil.which("bash")
    # Git for Windows' launcher (Git\bin\bash.exe) puts its own tools (tee, mktemp, find, tail) on
    # the PATH; its usr\bin\bash.exe doesn't, and System32's bash.exe is WSL: never that one.
    candidates = []
    git = shutil.which("git")
    if git:
        for parent in Path(git).resolve().parents:
            candidates.append(parent / "bin" / "bash.exe")
    for var in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(var)
        if base:
            candidates.append(Path(base) / "Git" / "bin" / "bash.exe")
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


BASH = _find_bash()
needs_bash = pytest.mark.skipif(BASH is None, reason="no bash to run update.sh with (Git for Windows' "
                                "bin\\bash.exe, or FCC_TEST_BASH)")

# The stand-ins. Each writes one line per call to $FAKE_CALLS; a FAKE_* variable makes its step fail.
STUBS = {
    "curl": r'''#!/bin/bash
printf 'curl %s\n' "$*" >> "$FAKE_CALLS"
if [ "${FAKE_CURL_FAIL:-}" = 1 ]; then
    echo "curl: (7) Failed to connect to 192.0.2.1 port 7913: Connection refused" >&2
    exit 7
fi
echo '{"path": "/data/backups/spoolman.db"}'
''',
    "git": r'''#!/bin/bash
printf 'git %s\n' "$1" >> "$FAKE_CALLS"
case "$1" in
    fetch)
        if [ "${FAKE_FETCH_FAIL:-}" = 1 ]; then
            echo "fatal: unable to access 'https://github.com/example/fcc.git/': Could not resolve host: github.com" >&2
            exit 128
        fi
        echo "From https://github.com/example/fcc" >&2
        ;;
    reset)
        if [ "${FAKE_RESET_FAIL:-}" = 1 ]; then
            echo "error: unable to unlink old 'inventory-hub/app.py': Permission denied" >&2
            echo "fatal: Could not reset index file to revision 'origin/main'." >&2
            exit 128
        fi
        if [ -n "${FAKE_REWRITE_SCRIPT:-}" ]; then
            cat "$FAKE_REWRITE_SCRIPT" > update.sh    # the same file, rewritten where it stands
        fi
        echo "HEAD is now at abc1234 the new code"
        ;;
    rev-parse)
        echo "abc1234"
        ;;
esac
exit 0
''',
    "python3": r'''#!/bin/bash
if [ "$1" = "-c" ]; then
    case "$2" in
        *json.dumps*) [ "${FAKE_JSON_FAIL:-}" = 1 ] && exit 1 ;;
    esac
    "$REAL_PYTHON" "$@" | tr -d '\r'
    exit "${PIPESTATUS[0]}"
fi
if [ "$1" = "-u" ] && [ "$2" = "setup-and-rebuild/setup_fields.py" ]; then
    printf 'setup_fields %s\n' "$*" >> "$FAKE_CALLS"
    echo "🔧 Processing spool field: Spool Type (spool_type)..."
    if [ "${FAKE_SETUP_FAIL:-}" = 1 ]; then
        echo '   ❌ Error 400: {"message":"Cannot remove choices"}'
        echo "❌ Field setup finished with 1 problem:"
        exit 1
    fi
    echo "🎉 All Fields Configured Successfully!"
    exit 0
fi
echo "update.sh ran python3 in a way this test doesn't know: $*" >&2
exit 99
''',
    "midclt": r'''#!/bin/bash
if [ "$1" = call ] && [ "$2" = mail.send ]; then
    printf 'mail.send\n' >> "$FAKE_CALLS"
    printf '%s\n' "$3" >> "$FAKE_MAILS"
    [ "${FAKE_MAIL_FAIL:-}" = 1 ] && { echo "[ENOMETHOD] mail isn't set up" >&2; exit 1; }
    echo 42
    exit 0
fi
if [ "$1" = call ] && [ "$2" = -job ]; then
    printf '%s %s\n' "$3" "$4" >> "$FAKE_CALLS"
    case "$3" in
        app.stop)
            [ "${FAKE_STOP_FAIL:-}" = 1 ] && { echo "[EFAULT] Failed to stop the app" >&2; exit 1; }
            echo "Status: Stopped"
            ;;
        app.start)
            [ "${FAKE_START_FAIL:-}" = 1 ] && { echo "[EFAULT] Failed 'up' action for 'inventory-hub' app" >&2; exit 1; }
            echo "Status: Started"
            ;;
    esac
    exit 0
fi
printf 'midclt %s\n' "$*" >> "$FAKE_CALLS"
''',
    "sleep": "#!/bin/bash\nexit 0\n",
}

HIJACK = "#!/bin/bash\n" + "".join(f'echo "HIJACKED line {i}: the new update.sh ran inside the old one"; exit 99\n'
                                   for i in range(400))


class Run:
    def __init__(self, code, out, calls, mails):
        self.code, self.out, self.calls, self.mails = code, out, calls, mails

    @property
    def steps(self):
        """The calls, by name: 'curl', 'git fetch', 'setup_fields', 'app.start', 'mail.send'..."""
        return [line.split(" ")[0] if line.startswith(("curl", "setup_fields")) else line.strip()
                for line in self.calls]


@pytest.fixture
def deploy(tmp_path):
    """run(**faults) runs update.sh from inside a stand-in app folder and answers a Run."""
    app = tmp_path / "app"
    app.mkdir()
    (app / "config.json").write_text(json.dumps({"server_ip": "192.0.2.1", "spoolman_port": "7913"}),
                                     encoding="utf-8")
    script = app / "update.sh"
    script.write_bytes(UPDATE_SH.read_bytes().replace(b"\r\n", b"\n"))   # what git checks out on the NAS
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, body in STUBS.items():
        (stubs / name).write_bytes(body.encode("utf-8"))
        os.chmod(stubs / name, 0o755)
    hijack = tmp_path / "hijack.sh"
    hijack.write_bytes(HIJACK.encode("utf-8"))
    calls, mails = tmp_path / "calls.log", tmp_path / "mails.log"

    def run(rewrite_in_place=False, **faults):
        calls.write_text("", encoding="utf-8")
        mails.write_text("", encoding="utf-8")
        env = dict(os.environ)
        env.update({
            "FCC_UPDATE_TARGET_DIR": app.as_posix(),
            "FAKE_BIN": stubs.as_posix(),
            "FAKE_SCRIPT": script.as_posix(),
            "FAKE_CALLS": calls.as_posix(),
            "FAKE_MAILS": mails.as_posix(),
            "REAL_PYTHON": Path(sys.executable).as_posix(),
            "LANG": "C.UTF-8",
            "MSYS_NO_PATHCONV": "1",
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
        })
        for k in [k for k in env if k.startswith("FAKE_") and k.endswith("_FAIL")]:
            del env[k]
        env.pop("FAKE_REWRITE_SCRIPT", None)
        for name, on in faults.items():
            if on:
                env[f"FAKE_{name.upper()}_FAIL"] = "1"
        if rewrite_in_place:
            env["FAKE_REWRITE_SCRIPT"] = hijack.as_posix()
        # The stand-ins go first on the PATH (the launcher puts Git's own folders first).
        cmd = ('S="$FAKE_BIN"; command -v cygpath >/dev/null 2>&1 && S=$(cygpath -u "$S"); '
               'export PATH="$S:$PATH"; exec bash "$FAKE_SCRIPT"')
        r = subprocess.run([BASH, "-c", cmd], cwd=str(tmp_path), env=env, capture_output=True, timeout=180)
        out = (r.stdout + r.stderr).decode("utf-8", errors="replace")
        call_lines = [ln for ln in calls.read_text(encoding="utf-8").splitlines() if ln.strip()]
        mail_list = [json.loads(ln) for ln in mails.read_text(encoding="utf-8").splitlines() if ln.strip()]
        return Run(r.returncode, out, call_lines, mail_list)

    return run


ALL_STEPS = ["curl", "git fetch", "git reset", "git rev-parse", "setup_fields",
             "app.stop inventory-hub", "app.start inventory-hub"]


@needs_bash
def test_every_step_worked_says_complete_and_mails_nothing(deploy):
    r = deploy()
    assert r.code == 0, r.out
    assert "✅ COMPLETE!" in r.out
    assert "FINISHED WITH ERRORS" not in r.out and "STOPPED" not in r.out
    assert r.steps == ALL_STEPS, r.out
    assert r.mails == []
    # The backup asks with a time limit, so a Spoolman that never answers can't hang the deploy.
    assert "--max-time" in r.calls[0]
    assert "HEAD is now at abc1234" in r.out     # the line that proves the update, still shown


@needs_bash
def test_a_failed_backup_stops_the_update_and_is_mailed_with_curls_words(deploy):
    r = deploy(curl=True)
    assert r.code == 1, r.out
    assert "🛑 STOPPED" in r.out and "COMPLETE" not in r.out
    assert r.steps == ["curl", "mail.send"], r.out
    (mail,) = r.mails
    assert "CRITICAL" in mail["subject"]
    assert "backup via API failed" in mail["text"]
    assert "Connection refused" in mail["text"]


@needs_bash
def test_a_failed_fetch_stops_before_anything_changes_and_is_mailed(deploy):
    r = deploy(fetch=True)
    assert r.code == 1, r.out
    assert "🛑 STOPPED" in r.out and "COMPLETE" not in r.out
    assert r.steps == ["curl", "git fetch", "mail.send"], r.out      # no checkout, no setup, no restart
    (mail,) = r.mails
    assert "couldn't fetch the new code" in mail["subject"]
    assert "still runs the code it had" in mail["text"]
    assert "Could not resolve host: github.com" in mail["text"]


@needs_bash
def test_a_failed_checkout_stops_without_restarting_the_app(deploy):
    r = deploy(reset=True)
    assert r.code == 1, r.out
    assert "🛑 STOPPED" in r.out and "COMPLETE" not in r.out
    assert r.steps == ["curl", "git fetch", "git reset", "mail.send"], r.out
    (mail,) = r.mails
    assert "couldn't put the new code in place" in mail["subject"]
    assert "didn't restart the app" in mail["text"]
    assert "Permission denied" in mail["text"]


@needs_bash
def test_a_failed_field_setup_still_restarts_the_app_and_ends_with_errors(deploy):
    r = deploy(setup=True)
    assert r.code == 1, r.out
    assert "COMPLETE" not in r.out
    assert "❌ FINISHED WITH ERRORS: 1 step failed" in r.out
    assert r.steps == ALL_STEPS + ["mail.send"], r.out           # the app was still restarted
    assert "Cannot remove choices" in r.out                      # setup_fields' own lines still shown
    (mail,) = r.mails
    assert mail["subject"] == "⚠️ Filament Command Center update finished with errors"
    assert "put the new code in place (abc1234), but 1 step failed" in mail["text"]
    assert "setup_fields.py ended with status 1" in mail["text"]
    assert "FCC's next start says in its Activity Log which aren't set up" in mail["text"]
    assert 'Cannot remove choices' in mail["text"]               # its last lines, in the mail


@needs_bash
def test_a_failed_app_start_says_fcc_may_be_down(deploy):
    r = deploy(start=True)
    assert r.code == 1, r.out
    assert "COMPLETE" not in r.out and "❌ FINISHED WITH ERRORS: 1 step failed" in r.out
    (mail,) = r.mails
    assert "FCC may be down" in mail["text"]
    assert "Failed 'up' action" in mail["text"]


@needs_bash
def test_a_failed_app_stop_still_tries_the_start(deploy):
    r = deploy(stop=True)
    assert r.code == 1, r.out
    assert r.steps == ALL_STEPS + ["mail.send"], r.out
    (mail,) = r.mails
    assert "Stopping the app (inventory-hub) failed; the update tried to start it anyway." in mail["text"]


@needs_bash
def test_two_failures_are_one_mail_naming_both(deploy):
    r = deploy(setup=True, start=True)
    assert r.code == 1, r.out
    assert "❌ FINISHED WITH ERRORS: 2 steps failed" in r.out
    (mail,) = r.mails
    assert "but 2 steps failed" in mail["text"]
    assert "setup_fields.py ended with status 1" in mail["text"] and "FCC may be down" in mail["text"]


@needs_bash
def test_the_mail_is_json_even_when_python_cant_write_it(deploy):
    r = deploy(fetch=True, json=True)
    assert r.code == 1, r.out
    (mail,) = r.mails                       # the fallback, hand-written JSON: parsed by the fixture
    assert "a step failed" in mail["subject"]
    assert "output of the cron job has them" in mail["text"]


@needs_bash
def test_a_mail_truenas_refuses_is_said(deploy):
    r = deploy(start=True, mail=True)
    assert r.code == 1, r.out
    assert "TrueNAS wouldn't send the mail about it." in r.out
    assert "❌ FINISHED WITH ERRORS" in r.out


@needs_bash
def test_the_run_does_what_it_read_at_its_start_when_the_checkout_rewrites_it(deploy):
    """bash reads a script as it goes. A checkout that rewrote update.sh where it stands would
    hand the rest of the run the new file's text, from the old file's offset. main() is read
    whole before any of it runs, so the run does what it read at its start."""
    r = deploy(rewrite_in_place=True)
    assert "HIJACKED" not in r.out, r.out
    assert r.code == 0, r.out
    assert r.steps == ALL_STEPS, r.out
    assert "✅ COMPLETE!" in r.out


def test_every_script_update_sh_runs_is_in_the_repo():
    text = UPDATE_SH.read_text(encoding="utf-8")
    import re
    runs = set()
    for line in text.splitlines():
        code = line.split("#", 1)[0] if not line.lstrip().startswith("#!") else ""
        runs.update(re.findall(r"[\w.-]+(?:/[\w.-]+)+\.(?:py|sh)\b", code))
    assert "setup-and-rebuild/setup_fields.py" in runs, runs
    missing = sorted(p for p in runs if not (REPO / p).is_file())
    assert not missing, (f"update.sh runs {missing}, which isn't in the repo: the deploy would print "
                         f"\"can't open file\" and carry on.")


def _git(*args):
    try:
        r = subprocess.run(["git", *args], cwd=str(REPO), capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def test_git_stores_update_sh_as_an_executable_with_lf_line_ends():
    """The cron job runs update.sh as a file: without the executable bit the deploy can't start,
    and a CR at a line's end breaks bash."""
    if _git("rev-parse", "--is-inside-work-tree") is None:
        pytest.skip("not a git checkout")
    stage = _git("ls-files", "-s", "update.sh")
    eol = _git("ls-files", "--eol", "update.sh")
    assert stage and stage.split()[0] == "100755", stage
    assert eol and eol.split()[0] == "i/lf", eol


# --- setup_fields.py's own ending ---------------------------------------------------------------

def _answer(status=200, body=None, text=""):
    resp = MagicMock(status_code=status, ok=200 <= status < 300)
    resp.json.return_value = [] if body is None else body
    resp.text = text
    return resp


def _run_setup_fields(run_name, refuse_key=None):
    """Run setup_fields.py over stand-in requests that answer every field write, refusing
    refuse_key's POST, with a made-up Spoolman address (nothing leaves the test)."""
    sys.path.insert(0, str(REPO / "inventory-hub"))
    import config_loader

    def post(url, *a, **kw):
        if refuse_key and url.endswith(f"/{refuse_key}"):
            return _answer(400, text='{"message":"Cannot remove choices"}')
        return _answer(200)

    with patch.object(config_loader, "get_api_urls", return_value=("http://spoolman.test", "")), \
         patch("requests.get", return_value=_answer(200, body=[])), \
         patch("requests.post", side_effect=post), \
         patch("requests.delete", return_value=_answer(404)), \
         patch("requests.patch", return_value=_answer(200)):
        return runpy.run_path(str(SETUP_FIELDS), run_name=run_name)


def test_setup_fields_that_set_up_everything_says_so(capsys):
    ns = _run_setup_fields("setup_fields_under_test")
    out = capsys.readouterr().out
    assert ns["PROBLEMS"] == []
    assert out.rstrip().endswith("🎉 All Fields Configured Successfully!")


def test_setup_fields_names_a_field_it_couldnt_set_up_and_exits_1(capsys):
    with pytest.raises(SystemExit) as stopped:
        _run_setup_fields("__main__", refuse_key="spool_type")
    assert stopped.value.code == 1
    out = capsys.readouterr().out
    assert "🎉" not in out
    assert "❌ Field setup finished with 1 problem:" in out
    assert ("spool field spool_type (“Spool Type”) isn't set up: Spoolman answered HTTP 400: "
            '{"message":"Cannot remove choices"}') in out
    assert "FCC's next start says in its Activity Log which of its fields aren't set up" in out


def test_setup_fields_loaded_by_a_test_says_how_it_went_without_exiting(capsys):
    ns = _run_setup_fields("setup_fields_under_test", refuse_key="spool_type")
    out = capsys.readouterr().out
    assert len(ns["PROBLEMS"]) == 1
    assert "❌ Field setup finished with 1 problem:" in out


def test_setup_fields_counts_a_field_spoolman_didnt_answer_for(capsys):
    import requests as real_requests

    sys.path.insert(0, str(REPO / "inventory-hub"))
    import config_loader

    def post(url, *a, **kw):
        if url.endswith("/website"):
            raise real_requests.ConnectionError("Connection refused")
        if url.endswith("/spool_temp"):
            return _answer(500, text="database is locked")
        return _answer(200)

    deletes = []
    with patch.object(config_loader, "get_api_urls", return_value=("http://spoolman.test", "")), \
         patch("requests.get", return_value=_answer(200, body=[])), \
         patch("requests.post", side_effect=post), \
         patch("requests.delete", side_effect=lambda *a, **k: deletes.append(a) or _answer(200)), \
         patch("requests.patch", return_value=_answer(200)):
        ns = runpy.run_path(str(SETUP_FIELDS), run_name="setup_fields_under_test")
    out = capsys.readouterr().out
    problems = ns["PROBLEMS"]
    # A field Spoolman refused (500) and the vendor website (no answer). Group 68.11: no update
    # deletes a field any more (every deploy retired three, the failures this test counted).
    assert len(problems) == 2, problems
    assert "❌ Field setup finished with 2 problems:" in out
    assert any("vendor field website" in p and "didn't answer" in p for p in problems)
    assert any("spool field spool_temp" in p and "HTTP 500: database is locked" in p for p in problems)
    assert deletes == []
