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
  - the mail's JSON is valid however its text reads, and a mail TrueNAS couldn't send is said in
    TrueNAS's own words, read past the progress bar midclt draws first (Group 68's check, G1; the
    bar stays out of the job's output and the mail): update.sh waits for the mail job (`midclt call -job mail.send`; without
    -job midclt answers as soon as the mail is queued, so a failed send was never seen: Group 68's
    review, B2), and a job that answered False (its network settings keep it from mailing) is said;
  - midclt's job option works in both of its forms: TrueNAS 24.10's midclt reads `-j` as taking a
    value, so `-job` is "-j ob" (true), while 25.04's and later read `-j` as a flag, where `-job` is a
    usage error (status 2): the stop, the start and the mail retry with `-j` then;
  - a missing folder or a config.json it can't read stops the run before the backup, mailed, and a
    run with no temp file for setup_fields' lines (mktemp failed) still says how it went (Group 68's
    review, B3: those branches had no test);
  - the run does what it read at its start even when the checkout rewrites update.sh in place;
  - every script update.sh runs is in the repo, and git stores update.sh as an executable with LF
    line ends (the cron job runs it as a file);
  - setup_fields.py names each field it couldn't set up, ends with a line that says so, and exits 1
    when run as a script.

What they can't see: TrueNAS's own midclt (whether `mail.send` really mails, how `app.stop` and
`app.start` fail, and whether a newer midclt refuses `-job` exactly as the stand-in does: the stand-in's
words are argparse's, read from 25.04's code, not from a NAS), and git replacing update.sh with a new file during a real checkout (the in-place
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
# As a job, TrueNAS's midclt draws a progress bar on stderr while it waits (-jp progressbar, its
# default; ProgressBar in truenas_api_client's utils.py): a line end at the job's first update, then
# each draw goes back up a line (terminal escapes and a carriage return) and writes "Status: ..." and
# "Total Progress: [...] 0.00%" with no line end; the last draw, as the call returns or raises, gets
# one. Only then does midclt print the job's answer (stdout), or its error, trace and extra (stderr).
EMPTY='________________________________________'
FULL='########################################'
bar() {    # $1 the job's status, $2 the bar's last percent (0 or 100)
    local fill="$EMPTY" pct='0.00%'
    if [ "$2" = 100 ]; then fill="$FULL"; pct='100.00%'; fi
    printf '\n' >&2
    printf '\033[2K\033[A\033[2K\rStatus: (none)\nTotal Progress: [%s] 0.00%%' "$EMPTY" >&2
    printf '\033[2K\033[A\033[2K\rStatus: %s\nTotal Progress: [%s] %s' "$1" "$fill" "$pct" >&2
    printf '\033[2K\033[A\033[2K\rStatus: %s\nTotal Progress: [%s] %s\n' "$1" "$fill" "$pct" >&2
}
# FAKE_NEW_MIDCLT_FAIL: a 25.04-style midclt, whose -j is a flag: "-job" is argparse's usage error
# (status 2, nothing called), and "-j" is the job form.
if [ "$1" = call ] && [ "${FAKE_NEW_MIDCLT_FAIL:-}" = 1 ]; then
    if [ "$2" = -job ]; then
        echo "usage: midclt call [-h] [-j] [-jp {progressbar,description}] method [method ...]" >&2
        echo "midclt call: error: argument -j/--job: ignored explicit argument 'ob'" >&2
        exit 2
    fi
    if [ "$2" = -j ]; then
        shift 2
        set -- call -job "$@"      # the rest as the 24.10 form below answers it
    fi
fi
if [ "$1" = call ] && [ "$2" = -job ] && [ "$3" = mail.send ]; then
    # As a job, midclt waits for the send: a failed one prints its error, then the job's trace,
    # and exits 1; a send TrueNAS's network settings deny answers False.
    printf 'mail.send\n' >> "$FAKE_CALLS"
    printf '%s\n' "$4" >> "$FAKE_MAILS"
    if [ "${FAKE_MAIL_FAIL:-}" = 1 ]; then
        bar "(none)" 0
        echo "[EFAULT] Failed to send email: [Errno 111] Connection refused" >&2
        echo "Traceback (most recent call last):" >&2
        echo '  File "/usr/lib/python3/dist-packages/middlewared/plugins/mail.py", line 402, in send_raw' >&2
        exit 1
    fi
    if [ "${FAKE_MAIL_GLUED_FAIL:-}" = 1 ]; then
        # midclt draws the bar from a thread of its own (the job's callback), so a draw can land
        # after the bar's last line end, leaving "Total Progress: ..." with no line end, and the
        # error then goes on that line; another can land between the error and its line end.
        bar "(none)" 0
        printf '\033[2K\033[A\033[2K\rStatus: (none)\nTotal Progress: [%s] 0.00%%' "$EMPTY" >&2
        printf '[EFAULT] Failed to send email: [Errno 111] Connection refused' >&2
        printf '\033[2K\033[A\033[2K\rStatus: (none)\nTotal Progress: [%s] 0.00%%\n' "$EMPTY" >&2
        echo "Traceback (most recent call last):" >&2
        exit 1
    fi
    if [ "${FAKE_MAIL_DENIED_FAIL:-}" = 1 ]; then
        bar "(none)" 100
        echo False
        exit 0
    fi
    bar "(none)" 100
    echo True
    exit 0
fi
if [ "$1" = call ] && [ "$2" = mail.send ]; then
    # Not a job: midclt answers with the job's id as soon as the mail is queued, so a send that
    # fails afterwards is never seen.
    printf 'mail.send without -job\n' >> "$FAKE_CALLS"
    printf '%s\n' "$3" >> "$FAKE_MAILS"
    echo 42
    exit 0
fi
if [ "$1" = call ] && [ "$2" = -job ]; then
    printf '%s %s\n' "$3" "$4" >> "$FAKE_CALLS"
    case "$3" in
        app.stop)
            if [ "${FAKE_STOP_FAIL:-}" = 1 ]; then
                bar "Stopping app" 0
                echo "[EFAULT] Failed to stop the app" >&2
                exit 1
            fi
            bar "Stopped app" 100
            echo null
            ;;
        app.start)
            if [ "${FAKE_START_FAIL:-}" = 1 ]; then
                bar "Starting app" 0
                echo "[EFAULT] Failed 'up' action for 'inventory-hub' app." >&2
                echo "Traceback (most recent call last):" >&2
                exit 1
            fi
            bar "Started app" 100
            echo null
            ;;
    esac
    exit 0
fi
printf 'midclt %s\n' "$*" >> "$FAKE_CALLS"
''',
    "sleep": "#!/bin/bash\nexit 0\n",
    # mktemp fails when FAKE_MKTEMP_FAIL is set, else the system's own makes the file.
    "mktemp": r'''#!/bin/bash
if [ "${FAKE_MKTEMP_FAIL:-}" = 1 ]; then
    echo "mktemp: failed to create file via template '/tmp/tmp.XXXXXXXXXX': No space left on device" >&2
    exit 1
fi
for real in /usr/bin/mktemp /bin/mktemp; do
    [ -x "$real" ] && exec "$real" "$@"
done
echo "no mktemp to stand in for" >&2
exit 1
''',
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

    def run(rewrite_in_place=False, target=None, **faults):
        calls.write_text("", encoding="utf-8")
        mails.write_text("", encoding="utf-8")
        env = dict(os.environ)
        env.update({
            "FCC_UPDATE_TARGET_DIR": (target or app).as_posix(),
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

    run.app = app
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
    # Group 68's review (X2): setup_fields' own last lines say which fields and why (FCC's next start
    # names only a field that isn't in Spoolman at all), and the mail carries them.
    assert "ended with status 1): its last lines say what went wrong." in mail["text"]
    assert "FCC's next start" not in mail["text"]
    assert 'Cannot remove choices' in mail["text"]               # its last lines, in the mail


@needs_bash
def test_a_failed_app_start_says_fcc_may_be_down(deploy):
    """The mail's sentence carries TrueNAS's reason, whose line comes first in midclt's output, so a
    long trace after it (the mail keeps the last 40 lines) can't cut it. RED on d8f91436 (the
    sentence had no reason)."""
    r = deploy(start=True)
    assert r.code == 1, r.out
    assert "COMPLETE" not in r.out and "❌ FINISHED WITH ERRORS: 1 step failed" in r.out
    (mail,) = r.mails
    assert ("Starting the app (inventory-hub) failed (TrueNAS said: [EFAULT] Failed 'up' action for "
            "'inventory-hub' app), so FCC may be down: start it in TrueNAS, under Apps.") in mail["text"]


@needs_bash
def test_a_failed_app_stop_still_tries_the_start(deploy):
    r = deploy(stop=True)
    assert r.code == 1, r.out
    assert r.steps == ALL_STEPS + ["mail.send"], r.out
    (mail,) = r.mails
    assert ("Stopping the app (inventory-hub) failed (TrueNAS said: [EFAULT] Failed to stop the app); "
            "the update tried to start it anyway.") in mail["text"]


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
def test_the_mail_waits_for_truenas_to_send_it(deploy):
    """Group 68's review (B2): mail.send is a TrueNAS job. Without -job, midclt answers as soon as
    the mail is queued, so a send that failed (no mail server, no administrator's address) was
    never seen. RED on a71a3371: every mail went out as 'mail.send without -job'."""
    r = deploy(fetch=True)
    assert r.code == 1, r.out
    assert "mail.send without -job" not in r.steps, r.steps
    assert r.steps.count("mail.send") == 1, r.steps


@needs_bash
def test_a_mail_truenas_couldnt_send_is_said_in_its_words(deploy):
    """A failed send is said with TrueNAS's own reason, never its trace. RED on a71a3371; and on
    d8f91436 (Group 68's check, G1), whose stand-in drew no progress bar: midclt draws one before
    its error, so the output's first line, the one the run said, was the bar's blank line."""
    r = deploy(stop=True, mail=True)
    assert r.code == 1, r.out
    assert "⚠️ TrueNAS couldn't send the mail about it: [EFAULT] Failed to send email: [Errno 111] Connection refused." in r.out
    assert "Traceback" not in r.out.split("couldn't send the mail about it", 1)[1]
    assert "❌ FINISHED WITH ERRORS" in r.out


@needs_bash
def test_a_mail_truenas_couldnt_send_is_said_with_the_bar_drawn_over_its_words(deploy):
    """midclt draws its bar from a thread of its own, so a draw can share a line with its error.
    The reason is still read whole. RED on d8f91436."""
    r = deploy(stop=True, mail_glued=True)
    assert r.code == 1, r.out
    assert "⚠️ TrueNAS couldn't send the mail about it: [EFAULT] Failed to send email: [Errno 111] Connection refused." in r.out


@needs_bash
@pytest.mark.parametrize("faults", [{}, {"stop": True, "start": True}], ids=["worked", "stop-and-start-failed"])
def test_midclts_progress_bar_stays_out_of_the_output_and_the_mail(deploy, faults):
    """The bar is drawn for a terminal: its escapes and its Status and Total Progress lines are no
    words for the cron job's output or the mail. Its answer and its error stay. RED on d8f91436."""
    r = deploy(**faults)
    for text in [r.out] + [m["text"] for m in r.mails]:
        assert "\x1b" not in text and "\r" not in text, repr(text)
        assert "Total Progress" not in text and "Status: " not in text, text
    if faults:
        assert "[EFAULT] Failed to stop the app" in r.out
        assert "[EFAULT] Failed 'up' action for 'inventory-hub' app." in r.mails[0]["text"]
    else:
        assert r.out.count("\nnull\n") == 2, r.out           # the stop's and the start's answers


@needs_bash
def test_a_mail_truenas_answered_false_is_said(deploy):
    """mail.send answers False, and sends nothing, when TrueNAS's network settings deny it mail.
    RED on a71a3371 (the answer wasn't read)."""
    r = deploy(start=True, mail_denied=True)
    assert r.code == 1, r.out
    assert ("⚠️ TrueNAS didn't send the mail about it: it answered False, as it does when its network "
            "settings don't allow mail (Network, Global Configuration, Outbound Network).") in r.out


@needs_bash
def test_a_newer_truenas_whose_midclt_takes_j_as_a_flag_still_restarts_the_app(deploy):
    """TrueNAS 25.04 and later read midclt's -j as a flag, so the 24.10 form `-job` is a usage error
    (status 2) and nothing is called: the stop, the start and the mail all failed there. Each now
    tries `-j` after such an error. RED on 71d2e0f7."""
    r = deploy(new_midclt=True)
    assert r.code == 0, r.out
    assert "✅ COMPLETE!" in r.out
    assert r.steps == ALL_STEPS, r.steps
    assert "usage:" not in r.out


@needs_bash
def test_a_newer_truenas_still_gets_the_mail(deploy):
    """RED on 71d2e0f7: the mail's -job was a usage error there, so nothing was mailed."""
    r = deploy(fetch=True, new_midclt=True)
    assert r.code == 1, r.out
    assert r.steps == ["curl", "git fetch", "mail.send"], r.steps
    (mail,) = r.mails
    assert "couldn't fetch the new code" in mail["subject"]


@needs_bash
def test_a_missing_folder_stops_before_anything_and_is_mailed(deploy, tmp_path):
    """Group 68's review (B3): the folder check had no test. RED on a71a3371 only through the mail
    (sent without -job)."""
    r = deploy(target=tmp_path / "not-here")
    assert r.code == 1, r.out
    assert "🛑 STOPPED" in r.out and "COMPLETE" not in r.out
    assert r.steps == ["mail.send"], r.steps                       # no backup, no git, no restart
    (mail,) = r.mails
    assert "its folder wasn't there" in mail["subject"]
    assert "not-here, so the update did nothing." in mail["text"]


@needs_bash
@pytest.mark.parametrize("config", [None, "{not json", '{"server_ip": ""}'])
def test_a_config_json_it_cant_read_stops_before_the_backup_and_is_mailed(deploy, config):
    """Group 68's review (B3): no config.json, one that isn't JSON, or one with no address stops
    the run before the backup. RED on a71a3371 only through the mail (sent without -job)."""
    cfg = deploy.app / "config.json"
    if config is None:
        cfg.unlink()
    else:
        cfg.write_text(config, encoding="utf-8")
    r = deploy()
    assert r.code == 1, r.out
    assert "🛑 STOPPED" in r.out and "COMPLETE" not in r.out
    assert r.steps == ["mail.send"], r.steps                       # no curl: Spoolman wasn't asked
    (mail,) = r.mails
    assert "couldn't read config.json" in mail["subject"]
    assert "Spoolman wasn't backed up and the update did nothing" in mail["text"]


@needs_bash
def test_without_a_temp_file_a_failed_field_setup_still_ends_with_errors(deploy):
    """Group 68's review (B3): with no temp file (mktemp failed) setup_fields' lines can't go into
    the mail, which says where they are instead. RED on a71a3371: the mail pointed at FCC's next
    start."""
    r = deploy(setup=True, mktemp=True)
    assert r.code == 1, r.out
    assert "❌ FINISHED WITH ERRORS: 1 step failed" in r.out
    assert r.steps == ALL_STEPS + ["mail.send"], r.steps            # the app was still restarted
    assert "Cannot remove choices" in r.out                        # its lines, in the job's output
    (mail,) = r.mails
    assert "setup_fields.py ended with status 1" in mail["text"]
    assert "its own lines in the cron job's output say what went wrong" in mail["text"]
    assert "Its last lines:" not in mail["text"]


@needs_bash
def test_without_a_temp_file_every_step_working_says_complete(deploy):
    """Passes on a71a3371 by design: mktemp's failure alone is no failed step."""
    r = deploy(mktemp=True)
    assert r.code == 0, r.out
    assert "✅ COMPLETE!" in r.out
    assert r.steps == ALL_STEPS, r.steps
    assert r.mails == []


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
    assert ("Every save that uses a field that isn't set up fails. FCC's next start says in its Activity Log "
            "which of its fields aren't set up in Spoolman.") in out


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
