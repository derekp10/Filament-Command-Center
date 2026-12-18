"""FCC's label helper (label-helper/fcc-label-helper.ps1, Groups 70b.4 and 70b.5): how it sends a
job and waits for it.

With the printer's own commands it sends one label at a time, as Brother's manual does (its
Raster Command Reference, 5.4, buffered printing over USB): a label's commands, then the
printer's word that it printed it and is waiting to receive again, then the next label. On
2026-12-17 a job of four, written all at once, printed all four, and the helper heard the
printer say only two had. After each label FCC hears how far the job has got, so a long job
never turns unsure while it prints (label_jobs.progress). Through Windows' driver a job Windows
is printing is waited for, where every job used to be cancelled after two minutes, and FCC hears
every minute how far it has got. The helper never cancels a Windows job by itself (Derek,
2026-12-17: "canceling a print that came from windows might be a bad idea ... letting them know
theres a pending print and let them decide"): when Windows holds one, FCC hears why, and a
person's Cancel there comes back as FCC's answer, which the helper carries out.

Hermetic: Windows PowerShell runs the helper's own functions, taken out of the script by
PowerShell's parser, against stand-ins: for the printer's USB device a C# class of the same
name, FccUsbPrint, that answers as a PT-P710BT does (after each label's print command, its phase
change to printing, "printing completed" and its phase change to waiting to receive) and keeps
only six of its words while nobody reads, as the print of 2026-12-17 showed; for Windows' print
queue a job whose state moves on a timeline; and for FCC, Invoke-Fcc. The waits are shortened
(the helper's own variables, set by the harness). Skipped where there is no Windows PowerShell.
Nothing is printed, and nothing reaches FCC or Spoolman.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess

import pytest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HELPER = os.path.join(os.path.dirname(HUB), "label-helper", "fcc-label-helper.ps1")
POWERSHELL = shutil.which("powershell") or shutil.which("powershell.exe")

pytestmark = pytest.mark.skipif(not POWERSHELL, reason="Windows PowerShell isn't on this machine")

# The printer's word after each label, as the manual's flow chart has it.
SAID = "printing,printed,ready"
PAGES = [300, 200, 250, 220]

HARNESS = r'''param([string]$Helper, [string]$Scenarios)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Threading;
// A PT-P710BT on USB, as far as the helper can tell: it takes a job's bytes, and after each
// page's print command it says what it is doing (32-byte statuses, its Raster Command
// Reference, 4.4). It keeps only Buffer of them while nobody reads: the rest are lost.
public static class FccUsbPrint {
  public static long[] PageEnds = new long[0];
  public static string[] Scripts = new string[0];
  public static int Buffer = 6;
  public static long StallAt = -1;
  public static long Received = 0;
  public static int PagesIn = 0;
  public static int Lost = 0;
  public static int StatusesRead = 0;
  public static List<string> Log = new List<string>();
  static List<KeyValuePair<DateTime, byte[]>> outq = new List<KeyValuePair<DateTime, byte[]>>();

  public static void Reset(long[] ends, string[] scripts, int buffer, long stallAt) {
    PageEnds = ends; Scripts = scripts; Buffer = buffer; StallAt = stallAt;
    Received = 0; PagesIn = 0; Lost = 0; StatusesRead = 0;
    Log = new List<string>(); outq = new List<KeyValuePair<DateTime, byte[]>>();
  }

  static byte[] Status(int type, int phase, int err1, int err2) {
    var r = new byte[32];
    r[0] = 0x80; r[1] = 0x20; r[2] = 0x42; r[3] = 0x30; r[4] = 0x76; r[5] = 0x30;
    r[8] = (byte)err1; r[9] = (byte)err2; r[10] = 24; r[11] = 1;
    r[18] = (byte)type; r[19] = (byte)phase; r[24] = 1; r[25] = 8;
    return r;
  }

  static void Say(int page) {
    DateTime t = DateTime.UtcNow;
    foreach (string tok in Scripts[page].Split(new char[] { ',' }, StringSplitOptions.RemoveEmptyEntries)) {
      if (tok.StartsWith("delay:")) { t = t.AddMilliseconds(int.Parse(tok.Substring(6))); continue; }
      byte[] s;
      switch (tok) {
        case "printing": s = Status(6, 1, 0, 0); break;     // phase change: printing
        case "printed": s = Status(1, 0, 0, 0); break;      // printing completed
        case "printed-weak": s = Status(1, 0, 0x08, 0); break;  // printing completed, the battery weak
        case "ready": s = Status(6, 0, 0, 0); break;        // phase change: waiting to receive
        case "notice": s = Status(5, 0, 0, 0); break;       // a notification
        case "off": s = Status(4, 0, 0, 0); break;          // turned off
        case "tape-end": s = Status(2, 0, 0, 0x01); break;  // error: the tape needs changing
        case "cover": s = Status(2, 0, 0, 0x10); break;     // error: the cover is open
        default: throw new ArgumentException("unknown status " + tok);
      }
      if (outq.Count >= Buffer) { Lost++; continue; }
      outq.Add(new KeyValuePair<DateTime, byte[]>(t, s));
    }
  }

  public static int Write(object h, byte[] data, int timeoutMs) {
    long take = data.Length;
    if (StallAt >= 0) take = Math.Max(0, Math.Min(take, StallAt - Received));
    Log.Add("write " + data.Length + " took " + take + " after " + StatusesRead);
    Received += take;
    while (PagesIn < PageEnds.Length && Received >= PageEnds[PagesIn]) { Say(PagesIn); PagesIn++; }
    return (int)take;
  }

  public static byte[] Read(object h, int size, int timeoutMs) {
    DateTime until = DateTime.UtcNow.AddMilliseconds(Math.Min(timeoutMs, 50));
    while (true) {
      if (outq.Count > 0 && outq[0].Key <= DateTime.UtcNow) {
        byte[] s = outq[0].Value;
        outq.RemoveAt(0);
        StatusesRead++;
        Log.Add("read " + s[18] + "/" + s[19]);
        return s;
      }
      if (DateTime.UtcNow >= until) return new byte[0];
      Thread.Sleep(5);
    }
  }
}
"@

# The helper's own functions, as its script defines them.
$errs = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Helper, [ref]$null, [ref]$errs)
if ($errs.Count) { throw ("the helper doesn't parse: " + (($errs | ForEach-Object { $_.ToString() }) -join '; ')) }
$wanted = @('ConvertTo-Hex', 'Send-Progress', 'Send-Commands', 'Wait-Printed', 'Get-QueueProblem', 'Get-HeldWhy',
  'Stop-WindowsJob')
$found = @()
foreach ($f in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
  if ($wanted -contains $f.Name) { . ([scriptblock]::Create($f.Extent.Text)); $found += $f.Name }
}
Write-Output (@{ name = '_loaded'; found = @($found) } | ConvertTo-Json -Compress)

# FCC and the helper's own words, as stand-ins.
$said = New-Object System.Collections.ArrayList
$fccCalls = New-Object System.Collections.ArrayList
$fccMode = 'ok'
$fccRefusal = ''
$fccRefusalCode = 'not_taken'
# The stand-ins name the harness's own variables by their scope: a helper function's local of the
# same name would be found first.
function Say([string]$words) { [void]$script:said.Add($words) }
function Invoke-Fcc([string]$path, $body, [int]$timeoutS = 60) {
  [void]$script:fccCalls.Add(@{ path = $path; body = $body; timeoutS = $timeoutS })
  if ($script:fccMode -eq 'down') { throw "FCC didn't answer at http://fcc.test (no answer)" }
  $script:fccError = ''
  if ($script:fccMode -eq 'refuse' -and $path -like '*/progress') { $script:fccError = $script:fccRefusalCode; throw $script:fccRefusal }
  # A person presses Cancel once the job list shows Windows holding the job.
  if ($script:fccMode -eq 'cancel' -and $path -like '*/progress' -and $body.held) { return [pscustomobject]@{ success = $true; cancel = $true } }
  return [pscustomobject]@{ success = $true; cancel = $false }
}
# Windows' print queue and its job, as a scenario's timeline sets them ("Q.<name>": the queue's).
function Set-Timeline {
  $ms = ((Get-Date) - $script:t0).TotalMilliseconds
  foreach ($step in $script:timeline) {
    if ([double]$step.at -le $ms) {
      foreach ($p in $step.set.PSObject.Properties) {
        if ($p.Name.StartsWith('Q.')) { $script:queue.($p.Name.Substring(2)) = $p.Value } else { $script:winJob.($p.Name) = $p.Value }
      }
    }
  }
}

foreach ($s in (Get-Content -Raw -Encoding UTF8 $Scenarios | ConvertFrom-Json)) {
  $said.Clear(); $fccCalls.Clear()
  $fccMode = if ($s.fcc) { $s.fcc } else { 'ok' }
  $fccRefusal = [string]$s.refusal
  $fccRefusalCode = if ($s.refusal_code) { [string]$s.refusal_code } else { 'not_taken' }
  $DryRun = [bool]$s.dry_run
  $labelWaitS = 1.0; $readyWaitS = 0.3; $heldAfterS = 1.0; $slowAfterS = 1.0; $progressEveryS = 0.4; $heldEveryS = 0.2
  if ($null -ne $s.waits) { foreach ($p in $s.waits.PSObject.Properties) { Set-Variable -Name $p.Name -Value ([double]$p.Value) } }
  $t0 = Get-Date
  $out = @{ name = $s.name }
  if ($s.kind -eq 'commands') {
    $ends = New-Object System.Collections.Generic.List[long]
    $acc = 0
    $pieces = @()
    $i = 0
    foreach ($n in $s.pages) {
      $acc += [long]$n; $ends.Add($acc)
      $b = New-Object byte[] ([int]$n)
      for ($k = 0; $k -lt $b.Length; $k++) { $b[$k] = [byte](($i * 37 + $k) % 251) }
      $pieces += [Convert]::ToBase64String($b)
      $i++
    }
    [FccUsbPrint]::Reset($ends.ToArray(), [string[]]@($s.scripts), [int]$s.buffer, [long]$s.stall_at)
    $answer = [pscustomobject]@{
      job = [pscustomobject]@{ id = 'lj-test'; attempt = 3 }
      labels = @($s.pages | ForEach-Object { [pscustomobject]@{ key = 'spool:1' } })
      raster_pages = $(if ($s.no_pages) { $null } else { $pieces })
    }
    $out.result = Send-Commands $null $answer
    $out.log = @([FccUsbPrint]::Log)
    $out.lost = [FccUsbPrint]::Lost
  } elseif ($s.kind -eq 'stand-in') {
    # The stand-in itself, written to all at once and read afterwards, as the helper did before.
    $acc = 0
    $ends = New-Object System.Collections.Generic.List[long]
    foreach ($n in $s.pages) { $acc += [long]$n; $ends.Add($acc) }
    [FccUsbPrint]::Reset($ends.ToArray(), [string[]]@($s.scripts), [int]$s.buffer, -1)
    [void][FccUsbPrint]::Write($null, (New-Object byte[] ([int]$acc)), 30000)
    $types = @()
    while ($true) { $r = [FccUsbPrint]::Read($null, 32, 100); if ($r.Length -lt 32) { break }; $types += [int]$r[18] }
    $out.types = $types
    $out.lost = [FccUsbPrint]::Lost
  } else {
    # Windows' print queue: one job, whose state moves on the scenario's timeline.
    $timeline = @($s.timeline)
    $goneAt = $s.gone_at
    $cancelled = 0
    $cancelFails = [bool]$s.cancel_fails
    $winJob = [pscustomobject]@{ IsPrinting = $false; IsSpooling = $false; NumberOfPagesPrinted = 0; IsInError = $false
      IsPaperOut = $false; IsOffline = $false; IsBlocked = $false; IsUserInterventionRequired = $false; IsDeleted = $false
      IsPrinted = $false; IsCompleted = $false; IsPaused = $false; IsDeleting = $false; PositionInPrintQueue = 1
      JobStatus = 'None' }
    $winJob | Add-Member -MemberType ScriptMethod -Name Refresh -Value { Set-Timeline }
    $winJob | Add-Member -MemberType ScriptMethod -Name Cancel -Value {
      if ($script:cancelFails) { throw 'Access is denied.' }
      $script:cancelled++
    }
    $queue = [pscustomobject]@{ IsOffline = $false; IsNotAvailable = $false; IsPaused = $false; IsOutOfPaper = $false
      IsPaperJammed = $false; HasPaperProblem = $false; IsDoorOpened = $false; IsInError = $false; QueueStatus = 'None'
      NumberOfJobs = 1 }
    $queue | Add-Member -MemberType ScriptMethod -Name Refresh -Value { Set-Timeline }
    $queue | Add-Member -MemberType ScriptMethod -Name GetJob -Value {
      param($id)
      $ms = ((Get-Date) - $t0).TotalMilliseconds
      if ($script:cancelled -or ($null -ne $goneAt -and $ms -ge [double]$goneAt)) { throw 'no such job' }
      return $winJob
    }
    $fccJob = [pscustomobject]@{ id = 'lj-test'; attempt = 2 }
    $out.result = Wait-Printed 7 $fccJob ([int]$s.before) ([int]$s.total) ([int]$s.count)
    $out.cancelled = $cancelled
  }
  $out.ms = [int]((Get-Date) - $t0).TotalMilliseconds
  $out.fcc = @($fccCalls)
  $out.said = @($said)
  Write-Output ($out | ConvertTo-Json -Compress -Depth 8)
}
'''


def _steps(*steps):
    return [{"at": at, "set": props} for at, props in steps]


SCENARIOS = [
    # --- the printer's own commands, one label at a time
    {"name": "four", "kind": "commands", "pages": PAGES, "scripts": [SAID] * 4, "buffer": 6, "stall_at": -1},
    {"name": "stand-in", "kind": "stand-in", "pages": PAGES, "scripts": [SAID] * 4, "buffer": 6},
    {"name": "no-ready", "kind": "commands", "pages": PAGES[:3], "scripts": ["printing,printed"] * 3, "buffer": 6,
     "stall_at": -1},
    {"name": "tape-end", "kind": "commands", "pages": PAGES, "buffer": 6, "stall_at": -1,
     "scripts": [SAID, SAID, "printing,tape-end", SAID]},
    {"name": "cover-first", "kind": "commands", "pages": PAGES, "buffer": 6, "stall_at": -1,
     "scripts": ["printing,cover", SAID, SAID, SAID]},
    {"name": "quiet", "kind": "commands", "pages": PAGES, "buffer": 6, "stall_at": -1,
     "scripts": [SAID, "printing", SAID, SAID]},
    {"name": "off-second", "kind": "commands", "pages": PAGES, "buffer": 6, "stall_at": -1,
     "scripts": [SAID, "printing,off", SAID, SAID]},
    {"name": "off-first", "kind": "commands", "pages": PAGES, "buffer": 6, "stall_at": -1,
     "scripts": ["off", SAID, SAID, SAID]},
    {"name": "stall", "kind": "commands", "pages": PAGES, "scripts": [SAID] * 4, "buffer": 6, "stall_at": 400},
    {"name": "stall-none", "kind": "commands", "pages": PAGES, "scripts": [SAID] * 4, "buffer": 6, "stall_at": 0},
    {"name": "fcc-refuses", "kind": "commands", "pages": PAGES, "scripts": [SAID] * 4, "buffer": 6, "stall_at": -1,
     "fcc": "refuse", "refusal": "That job is printed already, so FCC changed nothing: the helper sends no more of it."},
    {"name": "fcc-down", "kind": "commands", "pages": PAGES, "scripts": [SAID] * 4, "buffer": 6, "stall_at": -1,
     "fcc": "down"},
    # FCC turns the word away for another reason (the label printer's token made again): the
    # job isn't the helper's to stop.
    {"name": "fcc-turns-away", "kind": "commands", "pages": PAGES, "scripts": [SAID] * 4, "buffer": 6,
     "stall_at": -1, "fcc": "refuse", "refusal_code": "bad_token",
     "refusal": "FCC doesn't know this helper's token."},
    # The printer says it printed a label with an error bit set (a weak battery).
    {"name": "printed-weak", "kind": "commands", "pages": PAGES[:2], "buffer": 6, "stall_at": -1,
     "scripts": ["printing,printed-weak,ready", SAID]},
    # The last label: it waits for the printer to be ready again (feeding and cutting) before
    # the job is done.
    {"name": "last-ready", "kind": "commands", "pages": PAGES[:2], "buffer": 6, "stall_at": -1,
     "scripts": [SAID, "printing,printed,delay:150,ready"]},
    {"name": "error-after-last", "kind": "commands", "pages": PAGES[:2], "buffer": 6, "stall_at": -1,
     "scripts": [SAID, "printing,printed,cover"]},
    {"name": "one", "kind": "commands", "pages": PAGES[:1], "scripts": [SAID], "buffer": 6, "stall_at": -1},
    {"name": "slow", "kind": "commands", "pages": PAGES[:2], "buffer": 6, "stall_at": -1,
     "scripts": [SAID, "printing,delay:700,notice,delay:700,printed,ready"]},
    {"name": "dry-run", "kind": "commands", "pages": PAGES[:2], "scripts": [SAID] * 2, "buffer": 6, "stall_at": -1,
     "dry_run": True},
    {"name": "no-pages", "kind": "commands", "pages": PAGES[:2], "scripts": [SAID] * 2, "buffer": 6, "stall_at": -1,
     "no_pages": True},
    # --- Windows' driver: the wait for Windows to print a job
    {"name": "win-long", "kind": "driver", "count": 4, "total": 4, "before": 0, "gone_at": 2300,
     "timeline": _steps((0, {"IsPrinting": True}), (500, {"NumberOfPagesPrinted": 1}),
                        (1000, {"NumberOfPagesPrinted": 2}), (1500, {"NumberOfPagesPrinted": 3}),
                        (2000, {"NumberOfPagesPrinted": 4}))},
    # Windows holds it: a person's Cancel in FCC, a printer back, a cancel in Windows' own queue.
    {"name": "win-held", "kind": "driver", "count": 4, "total": 4, "before": 0, "gone_at": None, "fcc": "cancel",
     "timeline": _steps((0, {"IsPaused": True}))},
    {"name": "win-quiet", "kind": "driver", "count": 4, "total": 4, "before": 0, "gone_at": 2600,
     "timeline": _steps((0, {"JobStatus": "Spooled"}))},
    {"name": "win-stopped", "kind": "driver", "count": 4, "total": 4, "before": 0, "gone_at": None, "fcc": "cancel",
     "timeline": _steps((0, {"IsPrinting": True}), (300, {"NumberOfPagesPrinted": 1}), (600, {"IsPrinting": False}))},
    {"name": "win-tape-out", "kind": "driver", "count": 4, "total": 4, "before": 0, "gone_at": 1900,
     "timeline": _steps((0, {"IsPrinting": True}), (400, {"IsPaperOut": True}),
                        (1500, {"IsPaperOut": False, "NumberOfPagesPrinted": 4}))},
    {"name": "win-offline-first", "kind": "driver", "count": 4, "total": 4, "before": 0, "gone_at": None, "fcc": "cancel",
     "timeline": _steps((0, {"Q.IsOffline": True}))},
    # Windows deletes it for a while before it is gone: long enough for a poll (every 500 ms) to see.
    {"name": "win-cancelled-there", "kind": "driver", "count": 4, "total": 4, "before": 0, "gone_at": 1600,
     "timeline": _steps((0, {"IsPaperOut": True}), (600, {"IsDeleting": True}))},
    {"name": "win-cancelled-there-printing", "kind": "driver", "count": 4, "total": 4, "before": 0, "gone_at": 1600,
     "timeline": _steps((0, {"IsPrinting": True}), (300, {"NumberOfPagesPrinted": 1}), (600, {"IsDeleting": True}))},
    {"name": "win-behind", "kind": "driver", "count": 2, "total": 2, "before": 0, "gone_at": 1300,
     "timeline": _steps((0, {"PositionInPrintQueue": 2}), (800, {"PositionInPrintQueue": 1, "IsPrinting": True}),
                        (1100, {"NumberOfPagesPrinted": 2}))},
    {"name": "win-cancel-refused", "kind": "driver", "count": 4, "total": 4, "before": 0, "gone_at": None,
     "fcc": "cancel", "cancel_fails": True, "timeline": _steps((0, {"IsPaused": True}))},
    {"name": "win-fcc-refuses", "kind": "driver", "count": 4, "total": 6, "before": 2, "gone_at": None, "fcc": "refuse",
     "refusal": "That job is waiting already, so FCC changed nothing: the helper sends no more of it.",
     "timeline": _steps((0, {"IsPrinting": True}))},
    {"name": "win-fcc-turns-away", "kind": "driver", "count": 2, "total": 2, "before": 0, "gone_at": 1400,
     "fcc": "refuse", "refusal_code": "bad_token", "refusal": "FCC doesn't know this helper's token.",
     "timeline": _steps((0, {"IsPrinting": True}), (500, {"NumberOfPagesPrinted": 1}),
                        (1000, {"NumberOfPagesPrinted": 2}))},
    {"name": "win-too-long", "kind": "driver", "count": 1, "total": 1, "before": 0, "gone_at": 2600,
     "waits": {"labelWaitS": 0.5},
     "timeline": _steps((0, {"IsPrinting": True}), *[(200 * k, {"NumberOfPagesPrinted": k}) for k in range(1, 30)])},
    {"name": "win-gone", "kind": "driver", "count": 4, "total": 4, "before": 0, "gone_at": 0, "timeline": []},
    {"name": "win-fcc-down", "kind": "driver", "count": 2, "total": 2, "before": 0, "gone_at": 1500, "fcc": "down",
     "timeline": _steps((0, {"IsPrinting": True}), (700, {"NumberOfPagesPrinted": 1}))},
]


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """Every scenario run once in one Windows PowerShell, by name."""
    d = tmp_path_factory.mktemp("label_helper")
    harness = d / "harness.ps1"
    harness.write_text(HARNESS, encoding="utf-8-sig")      # with its BOM, PowerShell 5.1 reads UTF-8
    scenarios = d / "scenarios.json"
    scenarios.write_text(json.dumps(SCENARIOS), encoding="utf-8")
    p = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                        str(harness), "-Helper", HELPER, "-Scenarios", str(scenarios)],
                       capture_output=True, timeout=600)
    text = p.stdout.decode("utf-8", "replace")
    problem = p.stderr.decode("utf-8", "replace")
    assert p.returncode == 0, "the harness failed:\n" + problem + "\n" + text
    got = {}
    for line in text.splitlines():
        line = line.strip().lstrip("﻿")
        if line.startswith("{"):
            row = json.loads(line)
            got[row["name"]] = row
    return got


def _writes(run):
    return [int(e.split()[1]) for e in run["log"] if e.startswith("write ")]


def _progress(run):
    return [(c["body"]["printed"], c["body"]["of"], c["body"]["attempt"]) for c in run["fcc"]
            if c["path"].endswith("/progress")]


def test_the_harness_runs_the_helpers_own_functions(runs):
    assert sorted(runs["_loaded"]["found"]) == ["ConvertTo-Hex", "Get-HeldWhy", "Get-QueueProblem", "Send-Commands",
                                                "Send-Progress", "Stop-WindowsJob", "Wait-Printed"]


def _held(run):
    return [c["body"]["held"] for c in run["fcc"] if c["path"].endswith("/progress")]


# --- the printer's own commands --------------------------------------------------------------

def test_a_job_goes_one_label_at_a_time_and_fcc_hears_each_label_printed(runs):
    """Each label is sent once the printer has said the one before printed and it is waiting to
    receive (three words a label), so nothing it says is lost, and FCC hears after each label
    how far the job has got."""
    run = runs["four"]
    assert run["result"] == {"printed": True}
    assert _writes(run) == PAGES, "one label a write, never the whole job"
    writes = [e for e in run["log"] if e.startswith("write ")]
    assert [int(e.split()[-1]) for e in writes] == [0, 3, 6, 9], \
        "each label waits for the three words about the label before it"
    assert run["lost"] == 0
    assert _progress(run) == [(1, 4, 3), (2, 4, 3), (3, 4, 3)], "after each label but the last"
    assert {c["timeoutS"] for c in run["fcc"]} == {5}, "a word of progress never holds the printing up long"


def test_the_stand_in_loses_what_the_printer_says_while_nobody_reads(runs):
    """What the stand-in models, as the print of 2026-12-17 showed: a job of four written all at
    once, its words read only afterwards, is heard to have printed only two."""
    run = runs["stand-in"]
    assert run["types"].count(1) == 2 and run["lost"] == 6


def test_a_printer_that_never_says_it_is_ready_still_gets_the_next_label(runs):
    run = runs["no-ready"]
    assert run["result"] == {"printed": True}
    assert _writes(run) == PAGES[:3]
    assert run["ms"] >= 2 * 300, "it waits readyWaitS for the word, then sends the next anyway"


def test_an_error_mid_job_stops_it_and_says_how_many_printed_in_the_printers_words(runs):
    run = runs["tape-end"]
    assert run["result"]["printed"] is None
    assert run["result"]["words"] == "it stopped after printing 2 of 4 labels"
    status = bytes.fromhex(run["result"]["printer_status"])
    assert status[18] == 2 and status[9] == 0x01, "the printer's own status goes to FCC, which words it"
    assert _writes(run) == PAGES[:3], "no label is sent after the error"
    assert _progress(run) == [(1, 4, 3), (2, 4, 3)]


def test_an_error_on_the_first_label_is_a_job_that_didnt_print(runs):
    run = runs["cover-first"]
    assert run["result"]["printed"] is False
    assert run["result"]["words"] == "it stopped before a label printed"
    assert bytes.fromhex(run["result"]["printer_status"])[9] == 0x10
    assert _writes(run) == PAGES[:1] and _progress(run) == []


def test_a_label_the_printer_never_says_printed_is_one_fcc_cant_tell_about(runs):
    run = runs["quiet"]
    assert run["result"] == {"printed": None,
                             "words": "the printer took label 2 of 4 and didn't say it printed it (the 1 before it printed)"}
    assert _writes(run) == PAGES[:2]
    assert run["ms"] >= 1000, "it waits labelWaitS after the printer's last word"


def test_a_printer_turned_off_stops_the_job(runs):
    assert runs["off-second"]["result"] == {"printed": None,
                                            "words": "the printer was turned off after printing 1 of 4 labels"}
    assert _writes(runs["off-second"]) == PAGES[:2]
    assert runs["off-first"]["result"] == {"printed": False,
                                           "words": "the printer was turned off before a label printed"}


def test_a_printer_that_stops_taking_a_label_stops_the_job(runs):
    assert runs["stall"]["result"] == {"printed": None,
                                       "words": "the printer stopped taking label 2 of 4 part-way, after printing 1"}
    assert runs["stall-none"]["result"] == {"printed": False,
                                            "words": "the printer took none of the job, so nothing was printed"}


def test_fcc_refusing_its_word_stops_the_job(runs):
    """A person said the job printed, or printed it again, while it printed: the helper sends
    no more of it, so nothing prints twice."""
    run = runs["fcc-refuses"]
    assert run["result"] == {"printed": None, "words": (
        "FCC stopped the job after 1 of 4 labels printed: That job is printed already, so FCC changed "
        "nothing: the helper sends no more of it.")}
    assert _writes(run) == PAGES[:1]


def test_fcc_not_answering_its_word_never_stops_the_printing(runs):
    run = runs["fcc-down"]
    assert run["result"] == {"printed": True}
    assert _writes(run) == PAGES and len(_progress(run)) == 3


def test_fcc_turning_its_word_away_for_another_reason_never_stops_the_job(runs):
    """The review of Group 70b: any refusal stopped the job. Only FCC saying the job is no
    longer the helper's does; another (its token made again) stops the words, not the labels."""
    run = runs["fcc-turns-away"]
    assert run["result"] == {"printed": True}
    assert _writes(run) == PAGES
    assert len(_progress(run)) == 1, "no more words once FCC turned one away"
    assert any("sends no more of them and prints the rest" in s for s in run["said"])


def test_a_label_the_printer_says_printed_counts_whatever_error_bit_it_carries(runs):
    run = runs["printed-weak"]
    assert run["result"] == {"printed": True}
    assert _writes(run) == PAGES[:2]


def test_the_last_label_waits_for_the_printer_to_be_ready_again(runs):
    """The review of Group 70b: the job ended at the last label's "printed", and the next
    round wrote its status request while the printer still fed and cut."""
    run = runs["last-ready"]
    assert run["result"] == {"printed": True}
    assert run["log"][-1] == "read 6/0", run["log"]


def test_an_error_after_the_last_label_printed_is_a_job_that_printed(runs):
    run = runs["error-after-last"]
    assert run["result"] == {"printed": True}


def test_one_label_needs_no_word_of_progress(runs):
    run = runs["one"]
    assert run["result"] == {"printed": True} and _writes(run) == PAGES[:1] and run["fcc"] == []


def test_every_word_from_the_printer_starts_the_wait_again(runs):
    """A label that takes longer than labelWaitS from its first word to its last still prints,
    while the printer keeps talking."""
    run = runs["slow"]
    assert run["result"] == {"printed": True}
    assert run["ms"] >= 1400


def test_a_dry_run_sends_nothing(runs):
    run = runs["dry-run"]
    assert run["result"] == {"printed": False, "words": "a dry run of the helper, so nothing was printed"}
    assert run["log"] == []
    assert run["said"] == ["Dry run: 2 label(s) as 500 bytes of the printer's own commands, not sent."]


def test_a_job_without_the_printers_own_commands_isnt_printed(runs):
    run = runs["no-pages"]
    assert run["result"] == {"printed": False, "words": (
        "FCC sent the job without the printer's own commands, so nothing was printed")}
    assert run["log"] == []


# --- Windows' driver -------------------------------------------------------------------------

def test_a_long_job_windows_is_printing_is_waited_for_and_fcc_hears_how_far_it_has_got(runs):
    """Before, every job was cancelled after two minutes, so one of about 20 labels or more
    could be cut off while it printed."""
    run = runs["win-long"]
    assert run["result"] == {"printed": True}
    assert run["cancelled"] == 0
    assert run["ms"] >= 2000, "past heldWaitS, while Windows printed it"
    words = _progress(run)
    assert len(words) >= 3
    assert all(of == 4 and attempt == 2 for _p, of, attempt in words)
    assert [p for p, _of, _a in words] == sorted(p for p, _of, _a in words) and words[-1][0] >= 3


def test_a_job_windows_holds_is_said_at_once_and_a_persons_cancel_in_fcc_cancels_it(runs):
    """Derek, 2026-12-17: "letting them know theres a pending print and let them decide". FCC
    hears why at once (Windows said why), and the person's Cancel comes back as FCC's answer: the
    helper cancels it in Windows' print queue, and nothing printed."""
    run = runs["win-held"]
    assert _held(run)[0] == "the job is paused in Windows' print queue"
    assert run["result"] == {"printed": False, "words": (
        "you cancelled it in FCC, so the helper cancelled it in Windows' print queue before it printed")}
    assert run["cancelled"] == 1
    assert run["ms"] < 1000, "Windows said why, so FCC heard it at once"
    assert run["said"][0] == ("Job lj-test: Windows is holding it: the job is paused in Windows' print queue. It "
                              "prints once the printer is ready; to cancel it, press Cancel on it in FCC's print "
                              "queue window, or cancel it in Windows' print queue.")


def test_the_helper_never_cancels_a_held_job_by_itself(runs):
    """A job Windows sits on, saying nothing of why: FCC hears so after heldAfterS, and again
    every heldEveryS while it waits for a person; the helper waits. Before, it cancelled the job
    after two minutes. Gone from the queue while held and never seen printing (a person cancelled
    it there?), it is one FCC asks about."""
    run = runs["win-quiet"]
    assert run["cancelled"] == 0
    held = [h for h in _held(run) if h]
    assert held and set(held) == {"Windows hasn't started printing it, and doesn't say why"}
    assert _held(run)[-1] == held[-1], "held until it left the queue"
    assert len(held) >= 4, "said again every heldEveryS, so a Cancel in FCC reaches the helper soon"
    assert run["result"] == {"printed": None, "words": (
        "the job left Windows' print queue while Windows was holding it, and Windows didn't say it printed it: "
        "a person may have cancelled it there")}
    assert run["ms"] >= 2600


def test_a_job_windows_stops_printing_is_said_and_a_cancel_says_some_may_have_printed(runs):
    run = runs["win-stopped"]
    assert _held(run)[-1] == "Windows stopped printing it after 1 of its 4 labels, and doesn't say why"
    assert run["result"] == {"printed": None, "words": (
        "you cancelled it in FCC while Windows was printing it, so the helper cancelled it in Windows' print "
        "queue: some of its labels may have printed")}
    assert run["cancelled"] == 1


def test_a_printer_out_of_tape_waits_and_prints_once_it_is_back(runs):
    """Out of tape mid-job, the helper waits (it cancelled the job before): FCC hears why, then
    that Windows isn't holding it any more, and the job prints."""
    run = runs["win-tape-out"]
    assert run["result"] == {"printed": True} and run["cancelled"] == 0
    held = _held(run)
    assert "the printer is out of tape" in held and held[-1] == ""
    assert "Job lj-test: Windows isn't holding it any more." in run["said"]


def test_a_printer_windows_says_is_off_is_said_as_the_printers(runs):
    run = runs["win-offline-first"]
    assert _held(run)[0] == "the printer is off or unplugged"
    assert run["result"]["printed"] is False and run["cancelled"] == 1


def test_a_job_cancelled_in_windows_own_print_queue_is_heard_as_such(runs):
    """A person decided in Windows' print queue: before a label printed it didn't print, after
    one it may have printed some. Before, a job that left the queue read as printed."""
    assert runs["win-cancelled-there"]["result"] == {"printed": False, "words": (
        "the job was cancelled in Windows' print queue before it printed")}
    assert runs["win-cancelled-there"]["cancelled"] == 0
    assert runs["win-cancelled-there-printing"]["result"] == {"printed": None, "words": (
        "the job was cancelled in Windows' print queue while Windows was printing it: some of its labels may "
        "have printed")}


def test_a_job_behind_another_is_said_and_prints_in_its_turn(runs):
    run = runs["win-behind"]
    assert run["result"] == {"printed": True} and run["cancelled"] == 0
    assert _held(run)[0] == "another print job is ahead of it in Windows' print queue"


def test_a_cancel_windows_refuses_is_one_fcc_cant_tell_about(runs):
    run = runs["win-cancel-refused"]
    assert run["result"] == {"printed": None, "words": (
        "you cancelled it in FCC, but Windows didn't let the helper cancel it in its print queue (Access is "
        "denied.): it may still print, so check there")}


def test_fcc_refusing_its_word_cancels_the_windows_job(runs):
    run = runs["win-fcc-refuses"]
    assert run["result"] == {"printed": None, "words": (
        "FCC stopped the job while Windows was printing it, so it was cancelled: That job is waiting already, "
        "so FCC changed nothing: the helper sends no more of it.")}
    assert run["cancelled"] == 1
    assert _progress(run) == [(2, 6, 2)], "the labels its earlier sizes printed count"


def test_fcc_turning_its_word_away_for_another_reason_never_cancels_the_windows_job(runs):
    """The review of Group 70b: a token made again cancelled a print Windows was making."""
    run = runs["win-fcc-turns-away"]
    assert run["result"] == {"printed": True} and run["cancelled"] == 0
    assert len(_progress(run)) == 1
    assert any("lets Windows finish it" in s for s in run["said"])


def test_a_job_still_printing_past_its_labels_time_is_said_and_never_cancelled(runs):
    run = runs["win-too-long"]
    assert run["result"] == {"printed": True} and run["cancelled"] == 0
    assert "Windows has been printing it for longer than one label should take" in _held(run)


def test_a_job_gone_from_windows_queue_printed(runs):
    run = runs["win-gone"]
    assert run["result"] == {"printed": True} and run["fcc"] == [] and run["cancelled"] == 0


def test_fcc_not_answering_never_cancels_a_windows_job(runs):
    run = runs["win-fcc-down"]
    assert run["result"] == {"printed": True} and run["cancelled"] == 0
    assert len(_progress(run)) >= 2


def test_the_helpers_own_csharp_compiles_under_windows_powershell(tmp_path):
    """The review of Group 70b: the harness stands in for the helper's C# (its GDI printing and
    its USB device), so no test compiled the real code, and a mistake in it would be found on
    the printer's PC. Each Add-Type of the helper, as it is written there, compiles here."""
    text = open(HELPER, encoding="utf-8").read()
    lines = text.splitlines()
    blocks, i = [], 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("Add-Type") and line.rstrip().endswith('@"'):
            j = i + 1
            while lines[j] != '"@':
                j += 1
            blocks.append("\n".join(lines[i:j + 1]))
            i = j + 1
            continue
        i += 1
    assert len(blocks) == 2, "the helper's GDI printing and its USB device"
    script = tmp_path / "compile.ps1"
    script.write_text("$ErrorActionPreference = 'Stop'\n"
                      "Add-Type -AssemblyName System.Printing\nAdd-Type -AssemblyName ReachFramework\n"
                      "Add-Type -AssemblyName System.Drawing\n" + "\n".join(blocks)
                      + "\nWrite-Output ([FccUsbPrint].Name + ' ' + [FccLabelGdi].Name)\n", encoding="utf-8-sig")
    p = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                        str(script)], capture_output=True, timeout=180)
    out = p.stdout.decode("utf-8", "replace").strip()
    err = p.stderr.decode("utf-8", "replace")
    assert p.returncode == 0 and out == "FccUsbPrint FccLabelGdi", f"exit status {p.returncode}: {out}\n{err[-3000:]}"
