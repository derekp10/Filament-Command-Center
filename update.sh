#!/bin/bash
#
# Filament Command Center's deploy. A TrueNAS cron job runs this file (System, Advanced Settings,
# Cron Jobs: its Command is this file's path, run as a file, so it stays executable in git), only
# when Derek presses its play button. It backs Spoolman up, puts main's code in place, sets up FCC's
# fields in Spoolman and restarts the app.
#
# It says how each step went (Group 68.3). A step that fails is said in the job's output and mailed
# through TrueNAS, and the run ends "COMPLETE" only when every step worked, else "FINISHED WITH
# ERRORS" with exit status 1. A failed backup, fetch or checkout stops the update there: up to the
# checkout nothing has changed, and a checkout that failed may have left the folder part old, part
# new, which a restart would run. A failed field setup still restarts the app: the files are new by
# then. Its mail carries setup_fields' own last lines, which name each field it couldn't set up or
# update (FCC's start names only a field that isn't in Spoolman at all).
#
# Everything runs inside main(), which bash reads whole before it runs any of it: the checkout
# replaces this very file, and a change to it can't change what this run does. A change to this file
# takes effect from the deploy AFTER the one that brings it, since that one is run by the old copy.

# --- CONFIGURATION ---
# 1. Your App Name (CHECK THIS! Must match exactly what is in the UI)
APP_NAME="inventory-hub"

# 2. Your App Folder (FCC_UPDATE_TARGET_DIR is for the tests; the cron job never sets it)
TARGET_DIR="${FCC_UPDATE_TARGET_DIR:-/mnt/LeftBankPool1/App_Data/InventoryHub}"
# ---------------------

PROBLEMS=()

# midclt's own lines, without the progress bar it draws on stderr while it waits for a job (-jp
# progressbar, its default). The bar comes before anything else midclt prints: a line end, then
# "Status: ..." and "Total Progress: [...] 0.00%" lines, each drawn again in place with terminal
# escapes and a carriage return. Read as text, its blank first line hid TrueNAS's reason for a mail
# it couldn't send, and its escapes went into the job's output and the mail (Group 68's check, G1).
# The bar is drawn from a thread of its own, so a draw can share a line with midclt's words: a
# carriage return is read as a line end, and the "Total Progress" text is taken out wherever it is.
without_bar() {
    printf '%s\n' "$1" \
        | sed -e 's/\r/\n/g' -e 's/\x1b\[[0-9;]*[A-Za-z]//g' -e 's/Total Progress: \[[#_]*\] [0-9.]*%//g' \
        | grep -v -e '^[[:space:]]*$' -e '^Status: ' -e '^Failed to update progress bar: '
}

# TrueNAS's reason in a failed job's lines (as without_bar leaves them): its error, whose line starts
# with the error's code ("[EFAULT] Failed to send email: ..."), else midclt's first line. A full stop
# at its end is left off, for the sentence it goes into.
midclt_reason() {
    local reason
    reason=$(printf '%s\n' "$1" | grep -m 1 '^\[E[A-Z0-9_]*\]')
    [ -n "$reason" ] || reason=$(printf '%s\n' "$1" | head -n 1)
    printf '%s' "${reason%.}"
}

# A TrueNAS job through midclt, waiting for it: its output (both streams, the progress bar taken out)
# is printed, its status is returned. TrueNAS 24.10's midclt reads -j as taking a value, so "-job" is
# "-j ob", true; 25.04's and later read -j as a flag, where "-job" is argparse's usage error (status
# 2, nothing called), so the call is made again with -j then.
midclt_job() {
    local out status
    out=$(midclt call -job "$@" 2>&1)
    status=$?
    if [ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -q "usage:"; then
        out=$(midclt call -j "$@" 2>&1)
        status=$?
    fi
    out=$(without_bar "$out")
    [ -n "$out" ] && printf '%s\n' "$out"
    return "$status"
}

# The last 40 lines of a step's own output, for a mail.
last_lines() {
    printf '%s\n' "$1" | tail -n 40
}

# Mail $1 (the subject) and $2 (the text) through TrueNAS, as the backup's failure always was.
# python3 writes the JSON, so a quote or a line break in the text can't break it. mail.send is a
# TrueNAS job: midclt_job waits for the send, as for app.stop and app.start below (without that wait
# midclt answers as soon as the mail is queued, so a send that failed was never seen: Group 68's
# review, B2). A failed send is said with TrueNAS's reason (midclt_reason; its trace follows on the
# lines after), and so is a send that answered False, which mail.send does when TrueNAS's network
# settings don't allow mail.
send_mail() {
    local json out reason
    json=$(python3 -c 'import json, sys; print(json.dumps({"subject": sys.argv[1], "text": sys.argv[2]}))' "$1" "$2" 2>/dev/null)
    if [ -z "$json" ]; then
        json='{"subject": "Filament Command Center update: a step failed", "text": "A step of the Filament Command Center update failed, and the details could not be put in this mail. The output of the cron job has them."}'
    fi
    if ! out=$(midclt_job mail.send "$json"); then
        reason=$(midclt_reason "$out")
        echo "   ⚠️ TrueNAS couldn't send the mail about it${reason:+: $reason}."
    elif [ "$(printf '%s\n' "$out" | tail -n 1)" = "False" ]; then
        echo "   ⚠️ TrueNAS didn't send the mail about it: it answered False, as it does when its network settings don't allow mail (Network, Global Configuration, Outbound Network)."
    fi
}

# A step whose failure stops the update: say it, mail it, end the run.
# $1 the mail's subject, $2 what happened, $3 the step's own output (may be empty).
stop_update() {
    echo "❌ $2"
    echo "🛑 STOPPED: the update didn't finish."
    local text="$2"
    if [ -n "$3" ]; then
        text="$text

Its last lines:
$(last_lines "$3")"
    fi
    send_mail "$1" "$text"
    exit 1
}

# A step that failed while the update goes on: said now, mailed with any others at the end.
# $1 what happened, $2 the step's own output (may be empty).
problem() {
    echo "❌ $1"
    local entry="$1"
    if [ -n "$2" ]; then
        entry="$entry
Its last lines:
$(last_lines "$2")"
    fi
    PROBLEMS+=("$entry")
}

main() {
    local out status log commit where reason

    echo "🚀 STARTED: Auto-Update Sequence"

    # 1. Go to folder
    if [ ! -d "$TARGET_DIR" ] || ! cd "$TARGET_DIR"; then
        stop_update "⚠️ Filament Command Center update FAILED: its folder wasn't there" \
            "Error: Could not find $TARGET_DIR, so the update did nothing."
    fi

    # 2. Parse config.json for Spoolman URL
    echo "🔍 Reading configuration..."
    SPOOLMAN_IP=$(python3 -c "import json; print(json.load(open('config.json')).get('server_ip', '127.0.0.1'))" 2>/dev/null)
    SPOOLMAN_PORT=$(python3 -c "import json; print(json.load(open('config.json')).get('spoolman_port', '7912'))" 2>/dev/null)

    if [ -z "$SPOOLMAN_IP" ] || [ -z "$SPOOLMAN_PORT" ]; then
        stop_update "⚠️ Filament Command Center update FAILED: couldn't read config.json" \
            "Error: Could not determine Spoolman IP/Port from config.json, so Spoolman wasn't backed up and the update did nothing."
    fi

    SPOOLMAN_URL="http://${SPOOLMAN_IP}:${SPOOLMAN_PORT}"
    echo "   🔗 Target Spoolman: $SPOOLMAN_URL"

    # 3. Trigger Spoolman DB Backup
    echo "💾 Triggering Spoolman Database Backup via API..."
    # -s silent, -S its error shown, -f an answer that isn't 2xx is a failure; it gives up after 5 minutes.
    if ! out=$(curl -sSf --connect-timeout 15 --max-time 300 -X POST "${SPOOLMAN_URL}/api/v1/backup" 2>&1 >/dev/null); then
        [ -n "$out" ] && echo "$out"
        echo "❌ CRITICAL ERROR: Spoolman database backup failed!"
        echo "   Aborting the update process to protect your data."
        stop_update "⚠️ CRITICAL: Filament Command Center Update FAILED" \
            "The automated cron job update for Filament Command Center was aborted because the Spoolman database backup via API failed. Please check the Spoolman container logs and verify it is running before attempting to update again." \
            "$out"
    fi
    echo "✅ Backup Successful!"

    # 4. Git Pull
    echo "⬇️  Pulling Code..."
    if ! out=$(git fetch origin main 2>&1); then
        [ -n "$out" ] && echo "$out"
        stop_update "⚠️ Filament Command Center update FAILED: couldn't fetch the new code" \
            "git fetch origin main failed, so the update stopped after Spoolman's backup: nothing else was changed, and FCC still runs the code it had. Check that the NAS can reach GitHub, then run the update again." \
            "$out"
    fi
    [ -n "$out" ] && echo "$out"
    if ! out=$(git reset --hard origin/main 2>&1); then
        [ -n "$out" ] && echo "$out"
        stop_update "⚠️ Filament Command Center update FAILED: couldn't put the new code in place" \
            "git reset --hard origin/main failed, so FCC's folder ($TARGET_DIR) may hold some old files and some new ones. The update stopped there and didn't restart the app, which still runs the code it loaded at its last start: a restart could run the mix. Check the folder (git status there), then run the update again." \
            "$out"
    fi
    [ -n "$out" ] && echo "$out"
    commit=$(git rev-parse --short HEAD 2>/dev/null)

    # 5. Cleanup Python cache. A failure here is said, not counted: Python doesn't use a .pyc
    #    that is older than its source.
    status=0
    find . -name "*.pyc" -delete || status=1
    find . -name "__pycache__" -delete || status=1
    if [ "$status" -ne 0 ]; then
        echo "   ⚠️ Couldn't delete every cached .pyc file (Python doesn't use one older than its source)."
    fi

    # 6. Run Database Schema Setup & Migrations
    echo "🏗️  Applying Database Configurations..."
    # Every line here runs at EVERY deploy, so a migration added here must do nothing once its work is done.
    log=$(mktemp 2>/dev/null) || log=""
    if [ -n "$log" ]; then
        python3 -u setup-and-rebuild/setup_fields.py 2>&1 | tee "$log"
        status=${PIPESTATUS[0]}
    else
        python3 -u setup-and-rebuild/setup_fields.py
        status=$?
    fi
    if [ "$status" -ne 0 ]; then
        # Its own last lines name each field it couldn't set up or update and why (Group 68's review,
        # X2: this pointed at FCC's next start, which names only a field that isn't in Spoolman at all).
        out=""
        where="its own lines in the cron job's output say what went wrong"
        if [ -n "$log" ]; then
            out=$(cat "$log")
            where="its last lines say what went wrong"
        fi
        problem "Setting up FCC's fields in Spoolman failed (setup-and-rebuild/setup_fields.py ended with status $status): $where. A save that uses a field that isn't set up, or a choice or type a field couldn't be given, fails." \
            "$out"
    fi
    [ -n "$log" ] && rm -f "$log"

    # 7. The Magic: Restart the App (TrueNAS Electric Eel / 24.10+)
    echo "♻️  Restarting '$APP_NAME'..."

    # STOP the app (waits for it to finish)
    echo "   ... Stopping"
    if ! out=$(midclt_job app.stop "$APP_NAME"); then
        [ -n "$out" ] && echo "$out"
        reason=$(midclt_reason "$out")
        problem "Stopping the app ($APP_NAME) failed${reason:+ (TrueNAS said: $reason)}; the update tried to start it anyway." "$out"
    else
        [ -n "$out" ] && echo "$out"
    fi

    sleep 5

    # START the app
    echo "   ... Starting"
    if ! out=$(midclt_job app.start "$APP_NAME"); then
        [ -n "$out" ] && echo "$out"
        reason=$(midclt_reason "$out")
        problem "Starting the app ($APP_NAME) failed${reason:+ (TrueNAS said: $reason)}, so FCC may be down: start it in TrueNAS, under Apps." "$out"
    else
        [ -n "$out" ] && echo "$out"
    fi

    if [ "${#PROBLEMS[@]}" -eq 0 ]; then
        echo "✅ COMPLETE! Update applied successfully and the App has been rebooted."
        return 0
    fi

    local count="${#PROBLEMS[@]} steps"
    [ "${#PROBLEMS[@]}" -eq 1 ] && count="1 step"
    local text="The Filament Command Center update put the new code in place${commit:+ ($commit)}, but $count failed:" p
    for p in "${PROBLEMS[@]}"; do
        text="$text

- $p"
    done
    send_mail "⚠️ Filament Command Center update finished with errors" "$text"
    echo "❌ FINISHED WITH ERRORS: $count failed, each said above and in the mail."
    return 1
}

main "$@"; exit $?
