"""FCC's label helper (label_helper/fcc-label-helper.ps1, Groups 70b.4, 70b.5 and 70b.7): how it
sends a job and waits for it.

With the printer's own commands it sends one label at a time, as Brother's manual does (its
Raster Command Reference, 5.4, buffered printing over USB): a label's commands, then the
printer's word that it printed it and is waiting to receive again, then the next label. On
2026-12-17 a job of four, written all at once, printed all four, and the helper heard the
printer say only two had. After each label FCC hears how far the job has got, so a long job
never turns unsure while it prints (label_jobs.progress). Through Windows' driver a job Windows
is printing is waited for, where every job used to be cancelled after two minutes, and FCC hears
every 10 seconds how far it has got (Group 70b.7: it was every minute). The helper never cancels
a Windows job by itself (Derek, 2026-12-17: "canceling a print that came from windows might be a
bad idea ... letting them know theres a pending print and let them decide"): a person's Cancel in
FCC comes back as FCC's answer, which the helper carries out.

Group 70b.7 (Derek, 2026-12-18: "You should probably send them individually and clear them
individually. That way we can cancel mid-print on the first one if they only really needed the
first one"): an FCC that sends each label's page without its print command (`raster_bodies`)
gets them one picture at a time. The helper adds each print command itself (FF when another
follows, Control-Z after the last), tells FCC after every label which labels are surely out of
the printer, cut (`pages`), and which one isn't yet (`printing`), and FCC answers which labels it
still wants (`todo`): a copy a person lowered or took off the print queue is left out, and a
Cancel wants none. A label sent with FF stays in the printer, uncut, until the next page prints,
so a job stopped part-way ends with FCC's closing page, which carries it past the cutter to be cut off. An older
FCC (`raster_pages`) gets today's loop and today's bytes.

Hermetic: Windows PowerShell runs the helper's own functions, taken out of the script by
PowerShell's parser, against stand-ins: for the printer's USB device a C# class of the same
name, FccUsbPrint, that reads the bytes it is sent as a PT-P710BT does (pages found by their print
information and print command, never by where the test expects them to end), answers each page by
its own script (the page's raster line count is its name; FCC's closing page is "close"), keeps
only six of its words while nobody reads, as the print of 2026-12-17 showed, and writes down
every break of Brother's rules it sees; for Windows' print queue a job whose state moves on a
timeline; and for FCC, Invoke-Fcc, which turns each request's body into JSON as the helper's own
Invoke-Fcc does and answers with scripted JSON read back by ConvertFrom-Json, so PowerShell 5.1's
ways with a list of one and with null are the real ones. The test pages are blank pages made by
label_raster's own functions. The waits are shortened (the helper's own variables, set by the
harness). Skipped where there is no Windows PowerShell. Nothing is printed, and nothing reaches
FCC or Spoolman. FCC_TEST_HELPER_PS1 runs the tests against another copy of the script (an older
one, to see which tests it fails).
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import struct
import subprocess
import sys

import pytest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, HUB)

import label_raster as LR  # noqa: E402

HELPER = os.environ.get("FCC_TEST_HELPER_PS1") or os.path.join(HUB, "label_helper", "fcc-label-helper.ps1")
POWERSHELL = shutil.which("powershell") or shutil.which("powershell.exe")

pytestmark = pytest.mark.skipif(not POWERSHELL, reason="Windows PowerShell isn't on this machine")

# The printer's word after each label, as the manual's flow chart has it.
SAID = "printing,printed,ready"
# Each test page's raster lines: its name for the pretend printer (never label_raster.CLOSE_LINES,
# the closing page's).
LINES = [161, 171, 221, 191]
CLOSE = len(LR.closing_page())
STATUS_REQUEST = LR.status_request()
JOB = {"id": "lj-test", "attempt": 3}
REFUSAL = "That job is printed already, so FCC changed nothing: the helper sends no more of it."

HARNESS = r'''param([string]$Helper, [string]$Scenarios)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.IO;
using System.Threading;
// A PT-P710BT on USB, as far as the helper can tell. It reads what it is sent as the printer
// does (Brother's Raster Command Reference): invalidate bytes, ESC @, ESC i a, ESC i !, ESC i S,
// then each page: its print information (ESC i z: its raster line count, and whether it is the
// first page since ESC @), its mode commands, its G and Z lines, then its print command, FF or
// Control-Z. After each page's print command it says what it is doing (32-byte statuses, 4.4),
// by that page's script, found by its line count ("close" for FCC's closing page, label_raster.CLOSE_LINES). It
// keeps only Buffer of them while nobody reads: the rest are lost. It writes down each break of
// Brother's rules it sees.
public static class FccUsbPrint {
  class Ev { public DateTime At; public byte[] S; public int Page; public bool Throws; }
  public static Dictionary<int, string> Scripts = new Dictionary<int, string>();
  public static string CloseScript = "printing,printed,ready";
  public static string DefaultScript = "printing,printed,ready";
  public static int Buffer = 6;
  public static long StallAt = -1;
  public static long Received = 0;
  public static int Lost = 0;
  public static int StatusesRead = 0;
  public static List<string> Log = new List<string>();
  public static List<long> Times = new List<long>();
  public static List<string> Violations = new List<string>();
  public static List<string> Pages = new List<string>();
  static List<Ev> outq = new List<Ev>();
  static List<byte> pend = new List<byte>();
  static MemoryStream all = new MemoryStream();
  static DateTime t0 = DateTime.UtcNow;
  static bool rasterMode, inPage, tiff, afterZ, last01Read, troubleRead, gone;
  static int pagesSinceInit, seq, lastEnd, lastSeq, pLines, pGot, pN9, pMargin;
  static HashSet<int> pending01 = new HashSet<int>();
  static HashSet<int> pendingReady = new HashSet<int>();
  static HashSet<string> noted = new HashSet<string>();

  public static void Reset(int[] ids, string[] scripts, string closeScript, int buffer, long stallAt) {
    Scripts = new Dictionary<int, string>();
    for (int k = 0; k < ids.Length && k < scripts.Length; k++) Scripts[ids[k]] = scripts[k];
    CloseScript = closeScript; Buffer = buffer; StallAt = stallAt;
    Received = 0; Lost = 0; StatusesRead = 0;
    Log = new List<string>(); Times = new List<long>(); Violations = new List<string>(); Pages = new List<string>();
    outq = new List<Ev>(); pend = new List<byte>(); all = new MemoryStream(); t0 = DateTime.UtcNow;
    rasterMode = false; inPage = false; tiff = false; afterZ = false; last01Read = false; troubleRead = false;
    gone = false;
    pagesSinceInit = 0; seq = 0; lastEnd = 0; lastSeq = 0; pLines = 0; pGot = 0; pN9 = 0; pMargin = 0;
    pending01 = new HashSet<int>(); pendingReady = new HashSet<int>(); noted = new HashSet<string>();
  }

  static void Add(string what) { Log.Add(what); Times.Add((long)(DateTime.UtcNow - t0).TotalMilliseconds); }
  public static void Note(string what) { Add(what); }
  static void Bad(string what) { if (noted.Add(what)) Violations.Add(what); }
  public static byte[] Bytes() { return all.ToArray(); }

  static byte[] Status(int type, int phase, int err1, int err2, int number) {
    var r = new byte[32];
    r[0] = 0x80; r[1] = 0x20; r[2] = 0x42; r[3] = 0x30; r[4] = 0x76; r[5] = 0x30;
    r[8] = (byte)err1; r[9] = (byte)err2; r[10] = 24; r[11] = 1;
    r[18] = (byte)type; r[19] = (byte)phase; r[20] = (byte)(number >> 8); r[21] = (byte)(number & 0xFF);
    r[24] = 1; r[25] = 8;
    return r;
  }

  static byte[] Token(string tok) {
    switch (tok) {
      case "printing": return Status(6, 1, 0, 0, 0);          // phase change: printing
      case "printed": return Status(1, 0, 0, 0, 0);           // printing completed
      case "printed-weak": return Status(1, 0, 0x08, 0, 0);   // printing completed, the battery weak
      case "printed-jam": return Status(1, 0, 0x04, 0, 0);    // printing completed, the cutter jammed
      case "ready": return Status(6, 0, 0, 0, 0);             // phase change: waiting to receive
      case "feed": return Status(6, 0, 0, 0, 1);              // phase change: feeding (not ready)
      case "cover-recv": return Status(6, 1, 0, 0, 0x14);     // cover open while receiving (not printing)
      case "notice": return Status(5, 0, 0, 0, 0);            // a notification
      case "off": return Status(4, 0, 0, 0, 0);               // turned off
      case "tape-end": return Status(2, 0, 0, 0x01, 0);       // error: the tape needs changing
      case "cover": return Status(2, 0, 0, 0x10, 0);          // error: the cover is open
      default: throw new ArgumentException("unknown status " + tok);
    }
  }

  static bool IsReady(byte[] s) { return s[18] == 6 && s[19] == 0 && s[20] == 0 && s[21] == 0; }

  static void Say(int page, string script, bool last) {
    DateTime t = DateTime.UtcNow;
    foreach (string tok in (script ?? "").Split(new char[] { ',' }, StringSplitOptions.RemoveEmptyEntries)) {
      if (tok.StartsWith("delay:")) { t = t.AddMilliseconds(int.Parse(tok.Substring(6))); continue; }
      Ev e = new Ev(); e.At = t; e.Page = page;
      if (tok == "throw") e.Throws = true; else e.S = Token(tok);
      if (outq.Count >= Buffer) { Lost++; continue; }
      outq.Add(e);
      if (e.S != null && e.S[18] == 1) pending01.Add(page);
      if (last && e.S != null && IsReady(e.S)) pendingReady.Add(page);
    }
  }

  public static int Write(object h, byte[] data, int timeoutMs) {
    long take = data.Length;
    if (StallAt >= 0) take = Math.Max(0, Math.Min(take, StallAt - Received));
    Add("write " + data.Length + " took " + take + " after " + StatusesRead);
    for (long i = 0; i < take; i++) { pend.Add(data[i]); all.WriteByte(data[i]); }
    Received += take;
    Parse();
    return (int)take;
  }

  public static byte[] Read(object h, int size, int timeoutMs) {
    DateTime until = DateTime.UtcNow.AddMilliseconds(Math.Min(timeoutMs, 50));
    while (true) {
      if (outq.Count > 0 && outq[0].At <= DateTime.UtcNow) {
        Ev e = outq[0];
        outq.RemoveAt(0);
        if (e.Throws) { gone = true; Add("read throws"); throw new IOException("the printer's device went away"); }
        byte[] s = e.S;
        StatusesRead++;
        int number = (s[20] << 8) | s[21];
        Add("read " + s[18] + "/" + s[19] + (number != 0 ? "/" + number : ""));
        if (s[18] == 1) pending01.Remove(e.Page);
        if (IsReady(s)) pendingReady.Remove(e.Page);
        if (e.Page == lastSeq) {
          if (s[18] == 1) last01Read = true;
          if (s[18] == 2 || s[18] == 4) troubleRead = true;
        }
        return s;
      }
      if (DateTime.UtcNow >= until) return new byte[0];
      Thread.Sleep(5);
    }
  }

  // At the end of a scenario: a job whose last page went with FF, "more to come", and that the
  // printer said it printed, with no error since and no page begun after it (a printer that
  // stopped taking bytes mid-page is no job the helper left open, and nor is one whose device
  // went away: nothing can be written to it), was left open: that label stays in the printer.
  public static void Check() {
    if (lastEnd == 0x0C && last01Read && !troubleRead && !inPage && !gone)
      Bad("the job was left open: its last page went with FF, so its label stays in the printer, uncut");
  }

  static void Parse() {
    int i = 0;
    while (i < pend.Count) {
      int n = Need(i);
      if (n < 0 || i + n > pend.Count) break;
      Handle(i);
      i += n;
    }
    pend.RemoveRange(0, i);
  }

  // How many bytes the command at i takes; -1 while it isn't all here yet.
  static int Need(int i) {
    int left = pend.Count - i;
    byte b = pend[i];
    if (b == 0x47) { if (left < 3) return -1; return 3 + (pend[i + 1] | (pend[i + 2] << 8)); }
    if (b == 0x4D) return 2;
    if (b != 0x1B) return 1;
    if (left < 2) return -1;
    if (pend[i + 1] == 0x40) return 2;
    if (pend[i + 1] != 0x69) return 1;
    if (left < 3) return -1;
    switch (pend[i + 2]) {
      case 0x53: return 3;
      case 0x61: case 0x21: case 0x4D: case 0x4B: return 4;
      case 0x64: return 5;
      case 0x7A: return 13;
      default: return 3;
    }
  }

  static void Handle(int i) {
    foreach (int p in pending01) Bad("something was written before page " + p + "'s printing completed was read");
    byte b = pend[i];
    if (b == 0x00) { if (inPage) Bad("a 00 byte inside a page"); return; }
    if (b == 0x1B && pend[i + 1] == 0x40) { Initialize(); return; }
    if (b == 0x1B && pend[i + 1] == 0x69) {
      byte c = pend[i + 2];
      if (c == 0x53) {
        Add("status request");
        Ev e = new Ev(); e.At = DateTime.UtcNow; e.Page = -1; e.S = Status(0, 0, 0, 0, 0);
        if (outq.Count >= Buffer) Lost++; else outq.Add(e);
        return;
      }
      if (c == 0x61) { rasterMode = pend[i + 3] == 1; return; }
      if (c == 0x21) return;
      if (c == 0x7A) { StartPage(i); return; }
      if (c == 0x4D || c == 0x4B) { if (!inPage) Bad("a mode command outside a page"); return; }
      if (c == 0x64) { if (!inPage) Bad("a margin outside a page"); else pMargin = pend[i + 3] | (pend[i + 4] << 8); return; }
      Bad("an unknown command ESC i " + c.ToString("x2"));
      return;
    }
    if (b == 0x4D) { tiff = pend[i + 1] == 0x02; return; }
    if (b == 0x47) { if (!inPage) Bad("a raster line outside a page"); else pGot++; return; }
    if (b == 0x5A) {
      if (!inPage) Bad("a blank raster line outside a page");
      else if (!tiff) Bad("a Z line outside TIFF mode");
      else pGot++;
      return;
    }
    if (b == 0x0C || b == 0x1A) { EndPage(b); return; }
    Bad("an unknown byte " + b.ToString("x2"));
  }

  static void Initialize() {
    foreach (int p in pendingReady) Bad("ESC @ came before page " + p + "'s waiting to receive was read: the printer may still be feeding and cutting");
    pagesSinceInit = 0; rasterMode = false; inPage = false; tiff = false; afterZ = false;
  }

  static void StartPage(int i) {
    if (inPage) Bad("a page started before the one before it had its print command");
    if (!rasterMode) Bad("a page before raster mode");
    if (afterZ) Bad("a page after the job's Control-Z, with no ESC @ before it");
    pLines = pend[i + 7] | (pend[i + 8] << 8) | (pend[i + 9] << 16) | (pend[i + 10] << 24);
    pN9 = pend[i + 11];
    if (pagesSinceInit == 0 && pN9 != 0) Bad("the first page after ESC @ says it isn't the first (n9 " + pN9 + ")");
    if (pagesSinceInit > 0 && pN9 == 0) Bad("page " + (seq + 1) + " says it is the first after ESC @ (n9 0), and isn't");
    pagesSinceInit++;
    inPage = true; pGot = 0; pMargin = 0;
  }

  static void EndPage(byte b) {
    if (!inPage) { Bad("a print command outside a page"); return; }
    inPage = false;
    seq++;
    if (pGot != pLines) Bad("page " + seq + " has " + pGot + " raster lines, and its print information said " + pLines);
    if (pLines + 2 * pMargin < 60) Bad("page " + seq + " is " + (pLines + 2 * pMargin) + " dots long with its margins, under the printer's least, 60");
    string end = b == 0x1A ? "1A" : "FF";
    Pages.Add(pLines + " n9=" + pN9 + " end=" + end);
    Add("print " + pLines + " " + end);
    lastEnd = b; lastSeq = seq; last01Read = false; troubleRead = false;
    if (b == 0x1A) afterZ = true;
    string script;
    if (pLines == __CLOSE_LINES__) script = CloseScript;
    else if (!Scripts.TryGetValue(pLines, out script)) script = DefaultScript;
    Say(seq, script, b == 0x1A);
  }
}
"@

# The helper's own functions, as its script defines them, and its status request.
$errs = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Helper, [ref]$null, [ref]$errs)
if ($errs.Count) { throw ("the helper doesn't parse: " + (($errs | ForEach-Object { $_.ToString() }) -join '; ')) }
$wanted = @('ConvertTo-Hex', 'Send-Progress', 'Send-Commands', 'Wait-Printed', 'Get-QueueProblem', 'Get-HeldWhy',
  'Stop-WindowsJob', 'Send-Pictures', 'Add-PicturesOut', 'Update-PicturesFlight', 'Get-PicturesResult',
  'Read-PrinterStatus', 'Add-Report', 'Send-Reports', 'Invoke-CommandsRound', 'Invoke-DriverRound',
  'Set-Stand', 'Start-Showing', 'Stop-Showing', 'Add-Self', 'Read-FccWord', 'Get-NotReady', 'Get-Ready', 'Get-PrinterWords')
$found = @()
foreach ($f in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
  if ($wanted -contains $f.Name) { . ([scriptblock]::Create($f.Extent.Text)); $found += $f.Name }
}
foreach ($st in $ast.EndBlock.Statements) {
  if ($st.Extent.Text.StartsWith('$statusRequest')) { . ([scriptblock]::Create($st.Extent.Text)) }
}
Write-Output (@{ name = '_loaded'; found = @($found) } | ConvertTo-Json -Compress)

# FCC and the helper's own words, as stand-ins. The stand-ins name the harness's own variables by
# their scope: a helper function's local of the same name would be found first.
$said = New-Object System.Collections.ArrayList
$fccCalls = New-Object System.Collections.ArrayList
$fccScript = New-Object System.Collections.ArrayList     # answers to the words of progress, in turn
$fccNext = New-Object System.Collections.ArrayList       # answers to next, in turn
$pendingReports = New-Object System.Collections.ArrayList
$fccMode = 'ok'
$fccRefusal = ''
$fccRefusalCode = 'not_taken'
function Say([string]$words) { [void]$script:said.Add($words) }
# Run by hand, in a console: no icon (Group 70e; tests/test_label_tray_70e.py has the icon's side).
$Tray = $false
$files = ''
$notThere = 'no Brother label printer is on and plugged into this PC by USB'
function ConvertFrom-Answer([string]$text) { return ($text | ConvertFrom-Json) }
function Get-WantedAnswer($sent) {
  # FCC wanting every label that isn't out or printing.
  $pages = @()
  $p = $sent.PSObject.Properties['pages']
  if ($null -ne $p -and $null -ne $p.Value) { $pages = @($p.Value) }
  $want = New-Object System.Collections.ArrayList
  for ($i = 0; $i -lt [int]$sent.of; $i++) {
    if (($pages -contains $i) -or ($null -ne $sent.printing -and [int]$sent.printing -eq $i)) { continue }
    [void]$want.Add($i)
  }
  return ('{"success":true,"cancel":false,"todo":' + (ConvertTo-Json -InputObject @($want.ToArray()) -Compress) + '}')
}
function Use-Answer($spec, $sent) {
  if ($spec.down) { throw "FCC didn't answer at http://fcc.test (no answer)" }
  if ($spec.busy) { throw ("FCC didn't answer just now: " + [string]$spec.busy) }
  if ($spec.refuse) { $script:fccError = [string]$spec.refuse; throw [string]$spec.msg }
  if ($spec.wanted) { return (ConvertFrom-Answer (Get-WantedAnswer $sent)) }
  return (ConvertFrom-Answer ([string]$spec.raw))
}
function Invoke-Fcc([string]$path, $body, [int]$timeoutS = 60) {
  # Each request's body as the helper's own Invoke-Fcc sends it, then a scripted answer.
  $json = ($body | ConvertTo-Json -Compress -Depth 5)
  [void]$script:fccCalls.Add(@{ path = $path; json = $json; timeoutS = $timeoutS })
  [FccUsbPrint]::Note('fcc ' + (($path -replace '^/api/label_jobs/', '') -replace '^[^/]+/', ''))
  $script:fccError = ''
  $sent = ConvertFrom-Answer $json
  if ($path -like '*/progress') {
    if ($script:fccScript.Count -gt 0) {
      $spec = $script:fccScript[0]
      $script:fccScript.RemoveAt(0)
      return (Use-Answer $spec $sent)
    }
    if ($script:fccMode -eq 'down') { throw "FCC didn't answer at http://fcc.test (no answer)" }
    if ($script:fccMode -eq 'refuse') { $script:fccError = $script:fccRefusalCode; throw $script:fccRefusal }
    # A person presses Cancel once the job list shows Windows holding the job, or at any word.
    if ($script:fccMode -eq 'cancel' -and $sent.held) { return (ConvertFrom-Answer '{"success":true,"cancel":true}') }
    if ($script:fccMode -eq 'cancel-any') { return (ConvertFrom-Answer '{"success":true,"cancel":true}') }
    if ($null -ne $sent.PSObject.Properties['pages']) { return (ConvertFrom-Answer (Get-WantedAnswer $sent)) }
    return (ConvertFrom-Answer '{"success":true,"cancel":false}')
  }
  if ($path -like '*/next') {
    if ($script:fccNext.Count -gt 0) {
      $spec = $script:fccNext[0]
      $script:fccNext.RemoveAt(0)
      return (Use-Answer $spec $sent)
    }
    return (ConvertFrom-Answer '{"success":true,"job":null}')
  }
  return (ConvertFrom-Answer '{"success":true}')
}
# The rest of a round, as stand-ins: nothing waits in Windows, the printer's device, Windows' driver.
function Get-QueueBusy { return '' }
function Get-PrinterProblem { return '' }
function Open-UsbPrinter {
  $d = [pscustomobject]@{ name = 'pretend' }
  $d | Add-Member -MemberType ScriptMethod -Name Dispose -Value { }
  return $d
}
function Send-Labels($job, $labels) { return @{ printed = $true } }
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
  $said.Clear(); $fccCalls.Clear(); $fccScript.Clear(); $fccNext.Clear(); $pendingReports.Clear()
  foreach ($a in @($s.fcc_script)) { if ($null -ne $a) { [void]$fccScript.Add($a) } }
  foreach ($a in @($s.fcc_next)) { if ($null -ne $a) { [void]$fccNext.Add($a) } }
  $fccMode = if ($s.fcc) { $s.fcc } else { 'ok' }
  $fccRefusal = [string]$s.refusal
  $fccRefusalCode = if ($s.refusal_code) { [string]$s.refusal_code } else { 'not_taken' }
  $DryRun = [bool]$s.dry_run
  $labelWaitS = 1.0; $readyWaitS = 0.3; $heldAfterS = 1.0; $slowAfterS = 1.0; $progressEveryS = 0.4; $heldEveryS = 0.2
  $settleS = 0.5; $settleUntil = [DateTime]::MinValue
  if ($null -ne $s.waits) { foreach ($p in $s.waits.PSObject.Properties) { Set-Variable -Name $p.Name -Value ([double]$p.Value) } }
  [FccUsbPrint]::Reset([int[]]@($s.ids), [string[]]@($s.scripts), [string]$s.close_script, [int]$s.buffer, [long]$s.stall_at)
  $t0 = Get-Date
  $row = @{ name = $s.name }
  if ($s.kind -eq 'commands') {
    $answer = ConvertFrom-Answer ([string]$s.answer)
    $row.result = Send-Commands $null $answer
  } elseif ($s.kind -eq 'stand-in') {
    # The stand-in itself, written to all at once and read afterwards, as the helper did before.
    [void][FccUsbPrint]::Write($null, [Convert]::FromBase64String([string]$s.stream), 30000)
    $types = @()
    while ($true) { $r = [FccUsbPrint]::Read($null, 32, 100); if ($r.Length -lt 32) { break }; $types += [int]$r[18] }
    $row.types = $types
  } elseif ($s.kind -eq 'round' -or $s.kind -eq 'driver-round') {
    # The helper's own rounds: its status request, FCC's next, the job, its report.
    $rounds = @()
    for ($n = 0; $n -lt [int]$s.rounds; $n++) {
      try {
        $back = if ($s.kind -eq 'round') { Invoke-CommandsRound } else { Invoke-DriverRound }
        $rounds += ,@{ said = [string]$back.said; job = [bool]$back.job }
      } catch { $rounds += ,@{ error = [string]$_ } }
    }
    $row.rounds = $rounds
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
    $row.result = Wait-Printed 7 $fccJob ([int]$s.before) ([int]$s.total) ([int]$s.count)
    $row.cancelled = $cancelled
  }
  [FccUsbPrint]::Check()
  $row.ms = [int]((Get-Date) - $t0).TotalMilliseconds
  $row.log = @([FccUsbPrint]::Log)
  $row.times = @([FccUsbPrint]::Times)
  $row.lost = [FccUsbPrint]::Lost
  $row.violations = @([FccUsbPrint]::Violations)
  $row.printed_pages = @([FccUsbPrint]::Pages)
  $row.stream = [Convert]::ToBase64String([FccUsbPrint]::Bytes())
  $row.fcc = @($fccCalls)
  $row.said = @($said)
  Write-Output ($row | ConvertTo-Json -Compress -Depth 8)
}
'''
# The pretend printer knows FCC's closing page by its raster line count.
HARNESS = HARNESS.replace("__CLOSE_LINES__", str(LR.CLOSE_LINES))


# --- the test pages, made by label_raster's own functions -------------------------------------

def _b64(data):
    return base64.b64encode(data).decode("ascii")


# A raster line whose data holds bytes a reader that doesn't count could take for commands: FF,
# Control-Z, ESC @ and ESC i z. The pretend printer reads it by its length, as the printer does.
TRICKY_LINE = LR._packed_line(bytes([0x0C, 0x1A, 0x1B, 0x40, 0x1B, 0x69, 0x7A, 0x0C] + [0] * 8))


def _page(lines, first):
    """A label page of `lines` raster lines, headed as FCC heads one, with no print command: what
    FCC's `raster_bodies` hold. Blank but for one line in its middle (TRICKY_LINE). Its line
    count names it for the pretend printer."""
    half = lines // 2
    return (LR._head_bytes(lines, first) + LR.ZERO_LINE * half
            + b"\x47" + struct.pack("<H", len(TRICKY_LINE)) + TRICKY_LINE + LR.ZERO_LINE * (lines - half - 1))


def _old_pieces(lines):
    """An older FCC's `raster_pages`: each page with its print command, the first with the job's
    opening (`label_raster.job_pages` for these pages)."""
    n = len(lines)
    return [(LR.opening() if i == 0 else b"") + _page(count, i == 0) + (LR.LAST_PAGE if i == n - 1 else LR.NEXT_PAGE)
            for i, count in enumerate(lines)]


# The pieces the test pages make as the helper writes them, the first with the job's opening.
PAGES = [len(p) for p in _old_pieces(LINES)]
DRY_RUN_SAID = "Dry run: 2 label(s) as %d bytes of the printer's own commands, not sent." % (PAGES[0] + PAGES[1])


def _answer(lines, *, old=False, labels=None, **extra):
    """FCC's answer to next, as JSON: an older FCC's (raster_pages), or one that sends each page
    on its own (raster_open, raster_bodies, raster_close; labels with index, copy and part)."""
    ans = {"success": True, "job": JOB}
    if old:
        ans["labels"] = [{"key": "spool:1"} for _ in lines]
        ans["raster_pages"] = [_b64(p) for p in _old_pieces(lines)]
    else:
        ans["labels"] = labels or [{"key": "spool:%d" % (57 + i), "index": i, "copy": 1, "part": 0}
                                   for i in range(len(lines))]
        ans["raster_open"] = _b64(LR.opening())
        ans["raster_bodies"] = [_b64(_page(count, i == 0)) for i, count in enumerate(lines)]
        ans["raster_close"] = _b64(LR.closing_page())
    ans.update(extra)
    return json.dumps(ans)


def _printer(name, kind, lines, scripts, *, close=SAID, buffer=6, stall_at=-1, **more):
    row = {"name": name, "kind": kind, "ids": list(lines), "scripts": list(scripts), "close_script": close,
           "buffer": buffer, "stall_at": stall_at}
    row.update(more)
    return row


def _old(name, lines, scripts, **more):
    """A job from an older FCC, sent by today's loop."""
    answer = more.pop("answer", None) or _answer(lines, old=True)
    return _printer(name, "commands", lines, scripts, answer=answer, **more)


def _new(name, lines, scripts, fcc=(), **more):
    """A job from an FCC that sends each page on its own (Group 70b.7). `fcc`: FCC's answers to
    the helper's words, in turn; past them, FCC wants every label not out or printing."""
    answer = more.pop("answer", None) or _answer(lines)
    return _printer(name, "commands", lines, scripts, answer=answer, fcc_script=list(fcc), **more)


def _raw(**answer):
    return {"raw": json.dumps({"success": True, "cancel": False, **answer})}


WANTED = {"wanted": True}
DOWN = {"down": True}
CANCEL = {"raw": json.dumps({"success": True, "cancel": True, "todo": []})}
TOO_SHORT = (0, None)   # no strict decode: the job wasn't ended (an error stopped it)


def _steps(*steps):
    return [{"at": at, "set": props} for at, props in steps]


def _driver(name, **more):
    row = {"name": name, "kind": "driver", "ids": [], "scripts": [], "close_script": "", "buffer": 6, "stall_at": -1}
    row.update(more)
    return row


SCENARIOS = [
    # --- an older FCC (raster_pages): today's loop, one label at a time
    _old("four-old", LINES, [SAID] * 4),
    {"name": "stand-in", "kind": "stand-in", "ids": LINES, "scripts": [SAID] * 4, "close_script": SAID, "buffer": 6,
     "stall_at": -1, "stream": _b64(b"".join(_old_pieces(LINES)))},
    # The pretend printer's rule book, on a stream that breaks each rule once.
    {"name": "rule-book", "kind": "stand-in", "ids": [], "scripts": [], "close_script": SAID, "buffer": 6,
     "stall_at": -1, "stream": _b64(
         LR.opening() + _page(3, True) + LR.NEXT_PAGE                     # 59 dots with its margins
         + LR._head_bytes(20, True) + LR.ZERO_LINE * 19 + LR.LAST_PAGE    # n9 0 again; a line short
         + _page(30, False) + LR.LAST_PAGE                                # after Control-Z, no ESC @
         + STATUS_REQUEST)},                                              # ESC @ before the ready
    _old("no-ready", LINES[:3], ["printing,printed"] * 3),
    _old("tape-end", LINES, [SAID, SAID, "printing,tape-end", SAID]),
    _old("cover-first", LINES, ["printing,cover", SAID, SAID, SAID]),
    _old("quiet", LINES, [SAID, "printing", SAID, SAID]),
    _old("off-second", LINES, [SAID, "printing,off", SAID, SAID]),
    _old("off-first", LINES, ["off", SAID, SAID, SAID]),
    _old("stall", LINES, [SAID] * 4, stall_at=400),
    _old("stall-none", LINES, [SAID] * 4, stall_at=0),
    _old("fcc-refuses", LINES, [SAID] * 4, fcc="refuse", refusal=REFUSAL),
    _old("fcc-down", LINES, [SAID] * 4, fcc="down"),
    # FCC turns the word away for another reason (the label printer's token made again): the
    # job isn't the helper's to stop.
    _old("fcc-turns-away", LINES, [SAID] * 4, fcc="refuse", refusal_code="bad_token",
         refusal="FCC doesn't know this helper's token."),
    # The printer says it printed a label with an error bit set (a weak battery).
    _old("printed-weak", LINES[:2], ["printing,printed-weak,ready", SAID]),
    # The last label: it waits for the printer to be ready again (feeding and cutting) before
    # the job is done.
    _old("last-ready", LINES[:2], [SAID, "printing,printed,delay:150,ready"]),
    _old("error-after-last", LINES[:2], [SAID, "printing,printed,cover"]),
    _old("one-old", LINES[:1], [SAID]),
    _old("slow", LINES[:2], [SAID, "printing,delay:700,notice,delay:700,printed,ready"]),
    _old("dry-run", LINES[:2], [SAID] * 2, dry_run=True),
    _old("no-pages", LINES[:2], [SAID] * 2, answer=_answer(LINES[:2], old=True, raster_pages=None)),
    # --- an FCC that sends each page on its own (Group 70b.7): a picture at a time
    _new("four", LINES, [SAID] * 4),
    _new("one", LINES[:1], [SAID]),
    # FCC leaves the middle label out (its copy was lowered), then wants nothing more.
    _new("skip-middle", LINES[:3], [SAID] * 3, fcc=[_raw(todo=[2]), _raw(todo=[])]),
    # FCC answers with labels the helper has sent or left out: it sends neither again.
    _new("todo-stale", LINES[:3], [SAID] * 3, fcc=[_raw(todo=[0, 2]), _raw(todo=[0, 1])]),
    # The person lowered the count to one while the first printed: the closing page ends it.
    _new("stop-after-first", LINES[:3], [SAID] * 3, fcc=[_raw(todo=[])]),
    _new("cancel-after-first", LINES[:3], [SAID] * 3, fcc=[CANCEL]),
    _new("cancel-on-last", LINES[:2], [SAID] * 2, fcc=[WANTED, CANCEL]),
    _new("close-tape-end", LINES[:3], [SAID] * 3, fcc=[CANCEL], close="printing,tape-end"),
    # The review of 70b.7: the closing page printed, then the printer stopped before its feed
    # had cut the label before it (helper-1); a cancel heard, then the printer stopped before
    # the closing page (helper-2).
    _new("close-printed-cover", LINES[:3], [SAID] * 3, fcc=[CANCEL], close="printing,printed,cover"),
    _new("lowered-close-printed-cover", LINES[:3], [SAID] * 3, fcc=[_raw(todo=[])],
         close="printing,printed,cover"),
    _new("cancel-then-cover", LINES[:3], ["printing,printed,cover", SAID, SAID], fcc=[CANCEL]),
    _new("close-silent", LINES[:3], [SAID] * 3, fcc=[CANCEL], close=""),
    _new("close-feed", LINES[:3], [SAID] * 3, fcc=[_raw(todo=[])], close="printing,printed,feed,delay:300,ready"),
    _new("last-feed", LINES[:2], [SAID, "printing,printed,feed"]),
    # An error after a label sent with FF, before the next one's printing: that label isn't out.
    _new("error-after-ff", LINES[:3], [SAID, "tape-end", SAID]),
    _new("fcc-down-decision", LINES[:3], [SAID] * 3,
         fcc=[DOWN, {"busy": "FCC couldn't read its own files just now."}, DOWN]),
    # FCC heard the first word but its answer was lost; its next answer wants nothing more.
    _new("lost-then-empty", LINES[:3], [SAID] * 3, fcc=[DOWN, _raw(todo=[])]),
    _new("todo-absent", LINES[:2], [SAID] * 2, fcc=[_raw()]),
    _new("todo-null", LINES[:2], [SAID] * 2, fcc=[_raw(todo=None)]),
    _new("todo-one", LINES, [SAID] * 4, fcc=[_raw(todo=[3])]),
    # A place's label and two of its slot labels, then a spool's: FCC leaves the spool's copy out.
    _new("place-set", LINES, [SAID] * 4, fcc=[WANTED, _raw(todo=[2])], answer=_answer(LINES, labels=[
        {"key": "location:SHELF-1", "index": 0, "copy": 1, "part": 0},
        {"key": "location:SHELF-1", "index": 1, "copy": 1, "part": 1},
        {"key": "location:SHELF-1", "index": 2, "copy": 1, "part": 2},
        {"key": "spool:57", "index": 3, "copy": 1, "part": 0}])),
    _new("pic-fcc-refuses", LINES, [SAID] * 4, fcc=[{"refuse": "not_taken", "msg": REFUSAL}]),
    _new("pic-fcc-turns-away", LINES, [SAID] * 4,
         fcc=[{"refuse": "bad_token", "msg": "FCC doesn't know this helper's token."}]),
    _new("pic-dry-run", LINES[:2], [SAID] * 2, dry_run=True),
    _new("pic-no-bodies", LINES[:1], [SAID], answer=_answer(LINES[:1], raster_bodies=[])),
    # The cover opened while the printer received the next label: that is no printing.
    _new("cover-recv", LINES[:2], [SAID, "cover-recv"]),
    _new("pic-tape-end", LINES, [SAID, SAID, "printing,tape-end", SAID]),
    _new("pic-cover-first", LINES, ["printing,cover", SAID, SAID, SAID]),
    _new("pic-off-second", LINES, [SAID, "printing,off", SAID, SAID]),
    _new("pic-quiet", LINES, [SAID, "printing", SAID, SAID]),
    _new("pic-silent-second", LINES[:3], [SAID, "", SAID]),
    _new("pic-stall", LINES, [SAID] * 4, stall_at=400),
    _new("pic-stall-none", LINES, [SAID] * 4, stall_at=0),
    _new("pic-printed-weak", LINES[:2], ["printing,printed-weak,ready", SAID]),
    # A printing completed with an error bit and no printing before it: nothing is out by it.
    _new("pic-jam-ff", LINES[:3], [SAID, "printed-jam,ready", SAID]),
    _new("pic-weak-last", LINES[:2], [SAID, "printing,printed-weak,ready"]),
    _new("pic-last-no-ready", LINES[:2], [SAID, "printing,printed"]),
    _new("pic-error-after-last", LINES[:2], [SAID, "printing,printed,cover"]),
    # --- the helper's own rounds
    _printer("round-pictures", "round", LINES[:2], [SAID] * 2, rounds=2, fcc_next=[{"raw": _answer(LINES[:2])}]),
    _printer("round-cancel", "round", LINES[:3], [SAID] * 3, rounds=2, fcc_next=[{"raw": _answer(LINES[:3])}],
             fcc_script=[CANCEL]),
    _printer("round-lowered", "round", LINES[:3], [SAID] * 3, rounds=1, fcc_next=[{"raw": _answer(LINES[:3])}],
             fcc_script=[_raw(todo=[])]),
    _printer("round-close-error", "round", LINES[:3], [SAID] * 3, rounds=2, close="printing,cover",
             fcc_next=[{"raw": _answer(LINES[:3])}], fcc_script=[CANCEL]),
    _printer("round-crash", "round", LINES[:3], [SAID, "printing,throw", SAID], rounds=1,
             fcc_next=[{"raw": _answer(LINES[:3])}]),
    _printer("round-cancel-throw", "round", LINES[:3], ["printing,printed,throw", SAID, SAID], rounds=1,
             fcc_next=[{"raw": _answer(LINES[:3])}], fcc_script=[CANCEL]),
    _printer("round-old", "round", LINES[:2], [SAID] * 2, rounds=2, fcc_next=[{"raw": _answer(LINES[:2], old=True)}]),
    _printer("driver-round", "driver-round", [], [], rounds=1, fcc_next=[{"raw": json.dumps(
        {"success": True, "job": {"id": "lj-d", "attempt": 1}, "labels": [{"key": "spool:57"}]})}]),
    # --- Windows' driver: the wait for Windows to print a job
    _driver("win-long", count=4, total=4, before=0, gone_at=2300,
            timeline=_steps((0, {"IsPrinting": True}), (500, {"NumberOfPagesPrinted": 1}),
                            (1000, {"NumberOfPagesPrinted": 2}), (1500, {"NumberOfPagesPrinted": 3}),
                            (2000, {"NumberOfPagesPrinted": 4}))),
    # Windows holds it: a person's Cancel in FCC, a printer back, a cancel in Windows' own queue.
    _driver("win-held", count=4, total=4, before=0, gone_at=None, fcc="cancel", waits={"heldAfterS": 60},
            timeline=_steps((0, {"IsPaused": True}))),
    _driver("win-quiet", count=4, total=4, before=0, gone_at=2600, timeline=_steps((0, {"JobStatus": "Spooled"}))),
    _driver("win-stopped", count=4, total=4, before=0, gone_at=None, fcc="cancel",
            timeline=_steps((0, {"IsPrinting": True}), (300, {"NumberOfPagesPrinted": 1}), (600, {"IsPrinting": False}))),
    _driver("win-tape-out", count=4, total=4, before=0, gone_at=1900,
            timeline=_steps((0, {"IsPrinting": True}), (400, {"IsPaperOut": True}),
                            (1500, {"IsPaperOut": False, "NumberOfPagesPrinted": 4}))),
    _driver("win-offline-first", count=4, total=4, before=0, gone_at=None, fcc="cancel",
            timeline=_steps((0, {"Q.IsOffline": True}))),
    # Windows deletes it for a while before it is gone: long enough for a poll (every 500 ms) to see.
    _driver("win-cancelled-there", count=4, total=4, before=0, gone_at=1600,
            timeline=_steps((0, {"IsPaperOut": True}), (600, {"IsDeleting": True}))),
    _driver("win-cancelled-there-printing", count=4, total=4, before=0, gone_at=1600,
            timeline=_steps((0, {"IsPrinting": True}), (300, {"NumberOfPagesPrinted": 1}), (600, {"IsDeleting": True}))),
    _driver("win-behind", count=2, total=2, before=0, gone_at=1300,
            timeline=_steps((0, {"PositionInPrintQueue": 2}), (800, {"PositionInPrintQueue": 1, "IsPrinting": True}),
                            (1100, {"NumberOfPagesPrinted": 2}))),
    _driver("win-cancel-refused", count=4, total=4, before=0, gone_at=None, fcc="cancel", cancel_fails=True,
            timeline=_steps((0, {"IsPaused": True}))),
    _driver("win-fcc-refuses", count=4, total=6, before=2, gone_at=None, fcc="refuse",
            refusal="That job is waiting already, so FCC changed nothing: the helper sends no more of it.",
            timeline=_steps((0, {"IsPrinting": True}))),
    _driver("win-fcc-turns-away", count=2, total=2, before=0, gone_at=1400, fcc="refuse", refusal_code="bad_token",
            refusal="FCC doesn't know this helper's token.",
            timeline=_steps((0, {"IsPrinting": True}), (500, {"NumberOfPagesPrinted": 1}),
                            (1000, {"NumberOfPagesPrinted": 2}))),
    _driver("win-too-long", count=1, total=1, before=0, gone_at=2600, waits={"labelWaitS": 0.5},
            timeline=_steps((0, {"IsPrinting": True}), *[(200 * k, {"NumberOfPagesPrinted": k}) for k in range(1, 30)])),
    _driver("win-gone", count=4, total=4, before=0, gone_at=0, timeline=[]),
    _driver("win-fcc-down", count=2, total=2, before=0, gone_at=1500, fcc="down",
            timeline=_steps((0, {"IsPrinting": True}), (700, {"NumberOfPagesPrinted": 1}))),
    # A person's Cancel while Windows prints it (FCC lets one through at any word since 70b.7).
    _driver("win-cancel-printing", count=4, total=4, before=0, gone_at=None, fcc="cancel-any",
            timeline=_steps((0, {"IsPrinting": True}), (100, {"NumberOfPagesPrinted": 1}))),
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
                       capture_output=True, timeout=900)
    text = p.stdout.decode("utf-8", "replace")
    problem = p.stderr.decode("utf-8", "replace")
    assert p.returncode == 0, "the harness failed:\n" + problem + "\n" + text
    got = {}
    for line in text.splitlines():
        line = line.strip().lstrip("\ufeff")
        if line.startswith("{"):
            row = json.loads(line)
            got[row["name"]] = row
    return got


def _writes(run):
    return [int(e.split()[1]) for e in run["log"] if e.startswith("write ")]


def _calls(run, tail):
    return [c for c in run["fcc"] if c["path"].endswith(tail)]


def _body(call):
    """A request's body, as the JSON the helper sends."""
    return json.loads(call["json"])


def _words(run):
    """The bodies of the helper's words of how far a job has got, in order."""
    return [_body(c) for c in _calls(run, "/progress")]


def _progress(run):
    return [(b["printed"], b["of"], b["attempt"]) for b in _words(run)]


def _held(run):
    return [b["held"] for b in _words(run)]


def _report(run):
    """The job's report as the helper would send it (without the counts for its own words, and
    without `sent`, the labels it sent whole, which _sent reads: the review of Group 70b.7)."""
    return {k: v for k, v in run["result"].items() if k not in ("done", "of", "count", "sent")}


def _sent(run):
    """The labels the helper's report says it sent the printer whole (the review of 70b.7)."""
    return list(run["result"].get("sent") or [])


def _stream(run):
    return base64.b64decode(run["stream"])


def _job_stream(run):
    """What the helper sent for its job, without the status requests around it."""
    b = _stream(run)
    while b.startswith(STATUS_REQUEST):
        b = b[len(STATUS_REQUEST):]
    while b.endswith(STATUS_REQUEST):
        b = b[:-len(STATUS_REQUEST)]
    return b


def test_the_harness_runs_the_helpers_own_functions(runs):
    assert sorted(runs["_loaded"]["found"]) == [
        "Add-PicturesOut", "Add-Report", "Add-Self", "ConvertTo-Hex", "Get-HeldWhy", "Get-NotReady",
        "Get-PicturesResult", "Get-PrinterWords", "Get-QueueProblem", "Get-Ready", "Invoke-CommandsRound",
        "Invoke-DriverRound", "Read-FccWord", "Read-PrinterStatus", "Send-Commands", "Send-Pictures", "Send-Progress",
        "Send-Reports", "Set-Stand", "Start-Showing", "Stop-Showing", "Stop-WindowsJob", "Update-PicturesFlight",
        "Wait-Printed"]


def test_the_helper_is_plain_ascii_with_crlf_line_ends_and_no_bom():
    """Windows PowerShell 5.1 reads a script with no BOM in the PC's own code page: anything but
    ASCII could read as something else there."""
    data = open(HELPER, "rb").read()
    assert not data.startswith(b"\xef\xbb\xbf")
    assert all(b < 128 for b in data), "plain ASCII"
    assert data.count(b"\n") == data.count(b"\r\n"), "CRLF line ends"


# --- the pretend printer itself ---------------------------------------------------------------

def test_the_stand_in_loses_what_the_printer_says_while_nobody_reads(runs):
    """What the stand-in models, as the print of 2026-12-17 showed: a job of four written all at
    once, its words read only afterwards, is heard to have printed only two. Its rule book sees
    the labels written before the printer had said the one before printed."""
    run = runs["stand-in"]
    assert run["types"].count(1) == 2 and run["lost"] == 6
    assert any("before page 1's printing completed was read" in v for v in run["violations"])
    assert [p.split()[0] for p in run["printed_pages"]] == [str(n) for n in LINES], \
        "pages are found by their print information and print command"


def test_the_stand_ins_rule_book_sees_each_break_of_brothers_rules(runs):
    """So an empty list of breaks in the tests below means something."""
    got = runs["rule-book"]["violations"]
    for words in ("page 1 is 59 dots long with its margins, under the printer's least, 60",
                  "something was written before page 1's printing completed was read",
                  "page 2 says it is the first after ESC @ (n9 0), and isn't",
                  "page 2 has 19 raster lines, and its print information said 20",
                  "a page after the job's Control-Z, with no ESC @ before it",
                  "ESC @ came before page 2's waiting to receive was read"):
        assert any(words in v for v in got), (words, got)


def test_the_older_loop_left_a_job_stopped_by_fcc_open(runs):
    """Why a job stopped part-way needs its closing page: today's loop, stopped by FCC after a
    label sent with FF, leaves that label in the printer, uncut, and the rule book says so."""
    assert any("left open" in v for v in runs["fcc-refuses"]["violations"])
    assert runs["pic-fcc-refuses"]["violations"] == []


# --- an older FCC: today's loop ---------------------------------------------------------------

def test_an_older_fcc_gets_todays_loop_and_todays_bytes(runs):
    """An FCC without `raster_bodies`: one label at a time as before, each piece written as FCC
    sent it, FCC hearing after each label but the last, with no word of pages, and next asked
    the same way but for `helper: 2`, which an older FCC doesn't read."""
    run = runs["four-old"]
    assert run["result"] == {"printed": True}
    assert _writes(run) == PAGES, "one label a write, never the whole job"
    assert _stream(run) == b"".join(_old_pieces(LINES)), "today's bytes, exactly"
    assert [int(e.split()[-1]) for e in run["log"] if e.startswith("write ")] == [0, 3, 6, 9], \
        "each label waits for the three words about the label before it"
    assert run["lost"] == 0 and run["violations"] == []
    assert _progress(run) == [(1, 4, 3), (2, 4, 3), (3, 4, 3)], "after each label but the last"
    assert all(set(b) == {"attempt", "printed", "of", "held"} for b in _words(run)), "no pages for an older FCC"
    assert {c["timeoutS"] for c in run["fcc"]} == {5}, "a word of progress never holds the printing up long"
    assert runs["one-old"]["result"] == {"printed": True} and runs["one-old"]["fcc"] == []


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
    assert run["said"] == [DRY_RUN_SAID]


def test_a_job_without_the_printers_own_commands_isnt_printed(runs):
    run = runs["no-pages"]
    assert run["result"] == {"printed": False, "words": (
        "FCC sent the job without the printer's own commands, so nothing was printed")}
    assert run["log"] == []


# --- a picture at a time (Group 70b.7) ----------------------------------------------------------

def test_a_job_goes_one_label_at_a_time_and_fcc_hears_each_label_printed(runs):
    """Each label is sent once the printer has said the one before printed and it is waiting to
    receive (three words a label), so nothing it says is lost. FCC hears after every label, the
    last too, which labels are out of the printer (`pages`) and which one isn't yet (`printing`):
    a label sent with FF is out once the next one's printing starts, and the last once the
    printer is waiting to receive again."""
    run = runs["four"]
    assert _report(run) == {"printed": True, "pages": [0, 1, 2, 3], "printing": None}
    assert _writes(run) == PAGES, "one label a write, never the whole job"
    assert _stream(run) == b"".join(_old_pieces(LINES)), "each page with its print command, as job_pages has them"
    writes = [e for e in run["log"] if e.startswith("write ")]
    assert [int(e.split()[-1]) for e in writes] == [0, 3, 6, 9], \
        "each label waits for the three words about the label before it"
    assert run["lost"] == 0 and run["violations"] == []
    assert _progress(run) == [(1, 4, 3), (2, 4, 3), (3, 4, 3), (4, 4, 3)], "after every label"
    assert [(b["pages"], b["printing"]) for b in _words(run)] == [([], 0), ([0], 1), ([0, 1], 2), ([0, 1, 2], 3)]
    assert all(b["held"] == "" for b in _words(run))
    assert {c["timeoutS"] for c in run["fcc"]} == {5}, "a word of progress never holds the printing up long"


def test_a_list_of_one_is_sent_as_a_list(runs):
    """PowerShell 5.1 turns a list of one into its item, and an empty list into nothing, where
    they pass through a pipeline: the words carry `pages` as a JSON list whatever it holds."""
    jsons = [c["json"] for c in _calls(runs["four"], "/progress")]
    assert '"pages":[]' in jsons[0] and '"pages":[0]' in jsons[1] and '"printing":0' in jsons[0]


def test_one_label_gets_its_word_too(runs):
    run = runs["one"]
    assert _report(run) == {"printed": True, "pages": [0], "printing": None}
    assert _writes(run) == PAGES[:1]
    assert _words(run) == [{"attempt": 3, "printed": 1, "of": 1, "held": "", "pages": [], "printing": 0}]


def test_a_label_fcc_left_out_is_skipped(runs):
    """The person lowered a label's count while the job printed: FCC leaves its copy out, and the
    helper goes on with the next label FCC wants, ending it with Control-Z."""
    run = runs["skip-middle"]
    assert _report(run) == {"printed": True, "pages": [0, 2], "printing": None}
    assert _writes(run) == [PAGES[0], PAGES[2]]
    assert run["printed_pages"] == ["161 n9=0 end=FF", "221 n9=1 end=1A"]
    assert [(b["pages"], b["printing"]) for b in _words(run)] == [([], 0), ([0], 2)]
    assert run["violations"] == []


def test_the_helper_never_sends_a_label_twice_whatever_fcc_answers(runs):
    """FCC naming a label already sent (or out), or one it left out before, sends nothing again:
    the helper only ever narrows its own list."""
    run = runs["todo-stale"]
    assert _report(run) == {"printed": True, "pages": [0, 2], "printing": None}
    assert _writes(run) == [PAGES[0], PAGES[2]]


def test_fcc_wanting_nothing_more_ends_the_job_with_its_closing_page(runs):
    """The first label went with FF ("more to come"), so it is still in the printer, uncut: the
    closing page carries it past the cutter, which cuts it off. Its printing completed says the label is out. The
    closing page is no label, and FCC hears no word of it."""
    run = runs["stop-after-first"]
    assert _report(run) == {"printed": True, "pages": [0], "printing": None, "close": "ok"}
    assert _writes(run) == [PAGES[0], CLOSE]
    assert run["printed_pages"] == ["161 n9=0 end=FF", f"{LR.CLOSE_LINES} n9=1 end=1A"]
    assert len(_words(run)) == 1
    log = run["log"]
    assert all(e != "fcc progress" for e in log[log.index(f"print {LR.CLOSE_LINES} 1A"):]), "no word for the closing page"
    assert run["violations"] == []


def test_a_cancel_stops_after_the_label_the_printer_is_on(runs):
    run = runs["cancel-after-first"]
    assert _report(run) == {
        "printed": None, "pages": [0], "printing": None, "stopped": "cancel", "close": "ok",
        "words": "you cancelled it in FCC after 1 of 3 labels printed, so the helper sent no more"}
    assert _writes(run) == [PAGES[0], CLOSE]
    assert run["violations"] == []


def test_a_cancel_on_the_last_label_needs_no_closing_page(runs):
    """Nothing was left to stop: the last label went with Control-Z, and the job printed."""
    run = runs["cancel-on-last"]
    assert _report(run) == {"printed": True, "pages": [0, 1], "printing": None}
    assert _writes(run) == PAGES[:2]
    assert run["printed_pages"][-1] == "171 n9=1 end=1A"


def test_a_closing_page_that_fails_leaves_its_label_not_out(runs):
    """The closing page met an error, or the printer said nothing: the label before it may still
    be inside, uncut, so it is FCC's `printing`, never `pages`."""
    run = runs["close-tape-end"]
    rep = _report(run)
    assert rep["close"] == "error" and rep["stopped"] == "cancel" and rep["printed"] is None
    assert rep["pages"] == [] and rep["printing"] == 0
    assert bytes.fromhex(rep["printer_status"])[9] == 0x01, "the printer's own status goes to FCC"
    assert rep["words"] == ("you cancelled it in FCC after 1 of 3 labels printed, so the helper sent no more, and "
                            "the printer reported a problem before it fed out the last label it printed")
    silent = _report(runs["close-silent"])
    assert silent["close"] == "silent" and silent["pages"] == [] and silent["printing"] == 0
    assert silent["words"].endswith("and the printer didn't say it fed out the last label it printed")
    assert runs["close-silent"]["ms"] >= 1000


def test_a_feed_is_not_the_printer_waiting_to_receive(runs):
    """06 / 00 with phase number 1 is a feed: the helper waits on for the real ready."""
    run = runs["close-feed"]
    assert _report(run) == {"printed": True, "pages": [0], "printing": None, "close": "ok"}
    assert "read 6/0/1" in run["log"] and run["log"][-1] == "read 6/0"
    last = runs["last-feed"]
    assert _report(last) == {"printed": None, "pages": [0], "printing": 1,
                             "words": "the printer printed label 2 of 2 but didn't say it came out"}


def test_the_cover_opened_while_receiving_is_no_printing(runs):
    """06 / 01 with phase number 20: the label before isn't out by it."""
    run = runs["cover-recv"]
    assert _report(run) == {"printed": None, "pages": [], "printing": 0, "words": (
        "the printer took label 2 of 2 and didn't say it printed it (the 1 before it printed)")}


def test_an_error_after_a_label_sent_with_ff_leaves_it_not_out(runs):
    """No label is sent after an error, and no closing page (the printer has cleared what it
    held): the label before is FCC's `printing`, and FCC hears the printer stopped it."""
    run = runs["error-after-ff"]
    rep = _report(run)
    assert rep["printed"] is None and rep["stopped"] == "error" and "close" not in rep
    assert rep["pages"] == [] and rep["printing"] == 0
    assert rep["words"] == "it stopped after printing 1 of 3 labels"
    assert bytes.fromhex(rep["printer_status"])[18] == 2
    assert _writes(run) == PAGES[:2]
    assert run["violations"] == []


def test_fcc_not_answering_at_a_decision_keeps_the_helpers_own_list(runs):
    """No answer, or FCC's own 503 while it can't read its files: the helper prints the labels it
    had, never fewer."""
    run = runs["fcc-down-decision"]
    assert _report(run) == {"printed": True, "pages": [0, 1, 2], "printing": None}
    assert len(_words(run)) == 3
    lost = runs["lost-then-empty"]
    assert _report(lost) == {"printed": True, "pages": [0, 1], "printing": None, "close": "ok"}
    assert _writes(lost) == [PAGES[0], PAGES[1], CLOSE]


def test_fccs_list_of_labels_read_as_powershell_5_reads_json(runs):
    """No todo, or todo null, leaves the helper's own list; a todo of one item is a list of one."""
    for name in ("todo-absent", "todo-null"):
        assert _report(runs[name]) == {"printed": True, "pages": [0, 1], "printing": None}, name
    one = runs["todo-one"]
    assert _report(one) == {"printed": True, "pages": [0, 3], "printing": None}
    assert _writes(one) == [PAGES[0], PAGES[3]]


def test_a_place_and_its_slot_labels_are_pictures_like_any_other(runs):
    run = runs["place-set"]
    assert _report(run) == {"printed": True, "pages": [0, 1, 2], "printing": None}
    assert _writes(run) == PAGES[:3]
    assert run["printed_pages"][-1] == "221 n9=1 end=1A"


def test_fcc_refusing_a_word_stops_the_job_with_its_closing_page(runs):
    run = runs["pic-fcc-refuses"]
    assert _report(run) == {"printed": None, "pages": [0], "printing": None, "stopped": "fcc", "close": "ok",
                            "words": "FCC stopped the job after 1 of 4 labels printed: " + REFUSAL}
    assert _writes(run) == [PAGES[0], CLOSE] and len(_words(run)) == 1
    away = runs["pic-fcc-turns-away"]
    assert _report(away) == {"printed": True, "pages": [0, 1, 2, 3], "printing": None}
    assert len(_words(away)) == 1


def test_a_dry_run_of_a_picture_job_sends_nothing(runs):
    run = runs["pic-dry-run"]
    assert run["result"]["printed"] is False
    assert run["result"]["words"] == "a dry run of the helper, so nothing was printed"
    assert run["log"] == [] and run["fcc"] == []
    assert run["said"] == [DRY_RUN_SAID]


def test_a_job_with_no_pages_isnt_printed(runs):
    run = runs["pic-no-bodies"]
    assert run["result"]["printed"] is False
    assert run["result"]["words"] == "FCC sent the job without the printer's own commands, so nothing was printed"
    assert run["log"] == []


def test_an_error_stops_a_picture_job_where_it_is(runs):
    rep = _report(runs["pic-tape-end"])
    assert rep["printed"] is None and rep["stopped"] == "error"
    assert rep["words"] == "it stopped after printing 2 of 4 labels"
    assert rep["pages"] == [0, 1] and rep["printing"] == 2
    assert _writes(runs["pic-tape-end"]) == PAGES[:3]
    first = _report(runs["pic-cover-first"])
    assert first["printed"] is False and first["words"] == "it stopped before a label printed"
    assert first["stopped"] == "error" and first["pages"] == [] and first["printing"] == 0
    off = _report(runs["pic-off-second"])
    assert off == {"printed": None, "pages": [0], "printing": 1, "stopped": "error",
                   "words": "the printer was turned off after printing 1 of 4 labels"}


def test_a_printer_gone_quiet_is_one_fcc_cant_tell_about(runs):
    """No error, no stop: the helper lost the printer, so FCC asks, knowing which labels are out
    and which one may not be."""
    quiet = _report(runs["pic-quiet"])
    assert quiet == {"printed": None, "pages": [0], "printing": 1, "words": (
        "the printer took label 2 of 4 and didn't say it printed it (the 1 before it printed)")}
    stall = _report(runs["pic-stall"])
    assert stall == {"printed": None, "pages": [], "printing": 0,
                     "words": "the printer stopped taking label 2 of 4 part-way, after printing 1"}
    none = _report(runs["pic-stall-none"])
    assert none == {"printed": False, "pages": [], "printing": None,
                    "words": "the printer took none of the job, so nothing was printed"}


def test_a_printing_completed_with_an_error_bit_makes_nothing_out_by_itself(runs):
    """It still counts as printed, and the job goes on; a clean ready after it ends the job's last
    page, as it does after a clean one."""
    assert _report(runs["pic-printed-weak"]) == {"printed": True, "pages": [0, 1], "printing": None}
    jam = runs["pic-jam-ff"]
    assert [(b["printed"], b["pages"], b["printing"]) for b in _words(jam)] == [
        (1, [], 0), (1, [], 0), (3, [0, 1], 2)], "the jammed label's 01 made nothing out"
    assert _report(jam) == {"printed": True, "pages": [0, 1, 2], "printing": None}
    assert _report(runs["pic-weak-last"]) == {"printed": True, "pages": [0, 1], "printing": None}


def test_the_last_label_is_out_only_once_the_printer_is_ready_again(runs):
    run = runs["pic-last-no-ready"]
    assert _report(run) == {"printed": None, "pages": [0], "printing": 1,
                            "words": "the printer printed label 2 of 2 but didn't say it came out"}
    assert run["ms"] >= 1000, "it waits labelWaitS for the last label's ready"
    err = _report(runs["pic-error-after-last"])
    assert err["printed"] is None and err["pages"] == [0] and err["printing"] == 1 and "stopped" not in err
    assert err["words"] == "it stopped after printing 2 of 2 labels"


@pytest.mark.parametrize("name", [
    "four", "one", "skip-middle", "todo-stale", "stop-after-first", "cancel-after-first", "cancel-on-last",
    "close-tape-end", "close-silent", "close-feed", "last-feed", "error-after-ff", "fcc-down-decision",
    "lost-then-empty", "todo-absent", "todo-null", "todo-one", "place-set", "pic-fcc-refuses",
    "pic-fcc-turns-away", "cover-recv", "pic-tape-end", "pic-cover-first", "pic-off-second", "pic-quiet",
    "pic-stall", "pic-stall-none", "pic-printed-weak", "pic-jam-ff", "pic-weak-last", "pic-last-no-ready",
    "pic-error-after-last", "round-pictures", "round-cancel", "round-lowered", "round-close-error",
    "round-crash", "round-old", "close-printed-cover", "lowered-close-printed-cover", "cancel-then-cover",
    "round-cancel-throw"])
def test_brothers_rules_hold(runs, name):
    """n9 0 only on the first page after ESC @; nothing written before the page before it said it
    printed; no ESC @ before the last page's ready; no job left open; no page under 60 dots."""
    assert runs[name]["violations"] == []
    if name != "pic-stall-none":
        assert runs[name]["printed_pages"], "the printer was sent a page to judge"


@pytest.mark.parametrize("name, pages", [
    ("four", [(161, False), (171, False), (221, False), (191, True)]),
    ("one", [(161, True)]),
    ("skip-middle", [(161, False), (221, True)]),
    ("stop-after-first", [(161, False), (LR.CLOSE_LINES, True)]),
    ("cancel-after-first", [(161, False), (LR.CLOSE_LINES, True)]),
    ("close-tape-end", [(161, False), (LR.CLOSE_LINES, True)]),
    ("lost-then-empty", [(161, False), (171, False), (LR.CLOSE_LINES, True)]),
    ("todo-one", [(161, False), (191, True)]),
    ("pic-fcc-refuses", [(161, False), (LR.CLOSE_LINES, True)]),
    ("round-pictures", [(161, False), (171, True)]),
    ("round-cancel", [(161, False), (LR.CLOSE_LINES, True)]),
    ("round-lowered", [(161, False), (LR.CLOSE_LINES, True)]),
])
def test_every_job_it_ends_reads_back_as_a_whole_job(runs, name, pages):
    """label_raster.decode, strictly: every page has its print command, and the job ends with
    Control-Z. A stop after the first label is that label then the blank closing page."""
    got = LR.decode(_job_stream(runs[name]), strict=True)
    assert [(p["lines_said"], p["last"]) for p in got] == pages
    assert [p["info"][5] for p in got] == [0] + [1] * (len(pages) - 1), "n9: the first page, then the others"
    if pages[-1][0] == LR.CLOSE_LINES:
        assert got[-1]["blank"]


# --- the helper's rounds -------------------------------------------------------------------------

def test_a_round_asks_as_a_new_helper_and_reports_which_labels_came_out(runs):
    run = runs["round-pictures"]
    nexts = [_body(c) for c in _calls(run, "/next")]
    assert len(nexts) == 2 and all(b["helper"] == 2 and b["commands"] is True for b in nexts)
    assert bytes.fromhex(nexts[0]["printer_status"])[18] == 0, "the printer's reply to the status request"
    assert [_body(c) for c in _calls(run, "/report")] == [{"attempt": 3, "printed": True, "pages": [0, 1],
                                                           "printing": None, "sent": [0, 1]}]
    assert "Job lj-test printed." in run["said"]
    assert [r.get("job") for r in run["rounds"]] == [True, False]


def test_the_next_status_request_waits_for_the_printer_to_feed_and_cut(runs):
    """Its initialize must not land while the printer still feeds and cuts the job's end: the
    next round's status request waits settleS (0.5 s here) after the job's last word."""
    for name in ("round-pictures", "round-cancel", "round-old"):
        log, times = runs[name]["log"], runs[name]["times"]
        asks = [i for i, e in enumerate(log) if e == "status request"]
        assert len(asks) == 2, (name, log)
        last_read = max(i for i, e in enumerate(log[:asks[1]]) if e.startswith("read "))
        assert times[asks[1]] - times[last_read] >= 450, (name, times[asks[1]] - times[last_read])


def test_a_cancelled_round_reports_it_and_says_so(runs):
    run = runs["round-cancel"]
    assert [_body(c) for c in _calls(run, "/report")] == [{
        "attempt": 3, "printed": None, "pages": [0], "printing": None, "stopped": "cancel", "close": "ok",
        "sent": [0], "words": "you cancelled it in FCC after 1 of 3 labels printed, so the helper sent no more"}]
    assert "Job lj-test: cancelled in FCC after 1 of its 3 labels printed." in run["said"]


def test_a_round_fcc_cut_short_says_how_many_printed(runs):
    run = runs["round-lowered"]
    assert [_body(c) for c in _calls(run, "/report")] == [{
        "attempt": 3, "printed": True, "pages": [0], "printing": None, "close": "ok", "sent": [0]}]
    assert "Job lj-test printed 1 of its 3 labels: FCC no longer wanted the others." in run["said"]


def test_a_round_whose_closing_page_failed_says_the_label_may_be_inside(runs):
    run = runs["round-close-error"]
    (rep,) = [_body(c) for c in _calls(run, "/report")]
    assert rep["close"] == "error" and rep["printing"] == 0 and rep["pages"] == [] and rep["stopped"] == "cancel"
    assert bytes.fromhex(rep["printer_status"])[9] == 0x10
    assert ("Job lj-test: cancelled in FCC after 1 of its 3 labels printed. Its last label may still be inside "
            "the printer, uncut: open the cover and take it out.") in run["said"]


def test_a_round_the_helper_couldnt_finish_still_says_which_labels_came_out(runs):
    run = runs["round-crash"]
    assert [_body(c) for c in _calls(run, "/report")] == [{
        "attempt": 3, "printed": None, "pages": [0], "printing": 1, "sent": [0, 1],
        "words": "the helper couldn't finish sending it (the printer's device went away)"}]


def test_a_round_for_an_older_fcc_reports_as_today(runs):
    run = runs["round-old"]
    assert [_body(c) for c in _calls(run, "/report")] == [{"attempt": 3, "printed": True}]
    assert _body(_calls(run, "/next")[0])["helper"] == 2
    assert _job_stream(run) == b"".join(_old_pieces(LINES[:2]))


def test_a_driver_round_asks_as_a_new_helper(runs):
    run = runs["driver-round"]
    assert [_body(c) for c in _calls(run, "/next")] == [{"helper": 2, "pc": os.environ["COMPUTERNAME"]}]
    assert [_body(c) for c in _calls(run, "/report")] == [{"attempt": 1, "printed": True}]


# --- Windows' driver -------------------------------------------------------------------------

def test_fcc_hears_every_10_seconds_while_windows_prints():
    """Group 70b.7: a person's Cancel reaches the helper at its next word, so it is said every
    10 seconds while Windows prints, where it was every minute."""
    text = open(HELPER, encoding="utf-8").read()
    assert re.search(r"(?m)^\$progressEveryS = 10\s*$", text), "progressEveryS"
    assert re.search(r"(?m)^\$heldEveryS = 10\s*$", text)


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
    assert all("pages" not in b for b in _words(run)), "a driver word says no pages"


def test_a_job_windows_holds_is_said_at_once_and_a_persons_cancel_in_fcc_cancels_it(runs):
    """Derek, 2026-12-17: "letting them know theres a pending print and let them decide". FCC
    hears why at once (Windows said why), and the person's Cancel comes back as FCC's answer: the
    helper cancels it in Windows' print queue, and nothing printed."""
    run = runs["win-held"]
    assert _held(run)[0] == "the job is paused in Windows' print queue"
    assert run["result"] == {"printed": False, "words": (
        "you cancelled it in FCC, so the helper cancelled it in Windows' print queue before it printed")}
    assert run["cancelled"] == 1
    assert run["ms"] < 30000, "Windows said why, so FCC heard it at once, not after heldAfterS (60 here)"
    assert run["said"][0] == ("Job lj-test: Windows is holding it: the job is paused in Windows' print queue. It "
                              "prints once the printer is ready; to cancel it, press Cancel on it in FCC's print "
                              "queue window, or cancel it in Windows' print queue.")


def test_a_persons_cancel_while_windows_prints_cancels_it_there(runs):
    """FCC lets a Cancel through at any word of a driver job: the helper cancels it in Windows'
    print queue, and says some of its labels may have printed (Windows may have sent them)."""
    run = runs["win-cancel-printing"]
    assert run["result"] == {"printed": None, "words": (
        "you cancelled it in FCC while Windows was printing it, so the helper cancelled it in Windows' print "
        "queue: some of its labels may have printed")}
    assert run["cancelled"] == 1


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


# --- the review of 70b.7 ------------------------------------------------------------------------

def test_every_report_says_which_labels_the_helper_sent_whole(runs):
    """FCC hears which labels were written to the printer whole (`sent`), so it knows which may
    have come out without the printer saying so: the one printed and not yet cut, and the one
    written after it (the review of 70b.7, server-2)."""
    assert _sent(runs["four"]) == [0, 1, 2, 3]
    assert _sent(runs["cancel-after-first"]) == [0], "the closing page is no label"
    quiet = runs["pic-quiet"]
    assert _report(quiet)["pages"] == [0] and _report(quiet)["printing"] == 1 and _sent(quiet) == [0, 1], \
        "the second label was written, and the printer never said it printed"
    two = runs["pic-silent-second"]
    rep = _report(two)
    assert rep["pages"] == [] and rep["printing"] == 0 and _sent(two) == [0, 1], \
        ("the first label printed and wasn't cut, and the second was written after it: both "
         "under way, which only `sent` tells FCC", rep)
    assert _sent(runs["pic-cover-first"]) == [0], "nothing written after an error"


def test_a_closing_page_printed_isnt_its_labels_cut_until_the_printer_is_ready_again(runs):
    """The closing page's printing completed comes before its feed has cut the label before it
    (the review of 70b.7, helper-1): an error then keeps that label as `printing`, never out."""
    rep = _report(runs["close-printed-cover"])
    assert rep["close"] == "error" and rep["stopped"] == "cancel" and rep["printed"] is None
    assert rep["pages"] == [] and rep["printing"] == 0, rep
    lowered = _report(runs["lowered-close-printed-cover"])
    assert lowered["printed"] is None, "never printed: true with a label that may be inside"
    assert lowered["pages"] == [] and lowered["printing"] == 0 and lowered["close"] == "error"
    clean = _report(runs["cancel-after-first"])
    assert clean["pages"] == [0] and clean["printing"] is None and clean["close"] == "ok"


def test_a_cancel_then_a_printer_error_before_the_closing_page_keeps_the_cancel_and_the_label_inside(runs):
    """A person's cancel heard, then the printer stopped before the closing page (its cover
    opened): the report keeps the cancel, names the label printed and not out, and carries the
    printer's own status (the review of 70b.7, helper-2)."""
    rep = _report(runs["cancel-then-cover"])
    assert rep["stopped"] == "cancel" and rep["printed"] is None and "close" not in rep
    assert rep["pages"] == [] and rep["printing"] == 0 and _sent(runs["cancel-then-cover"]) == [0]
    assert bytes.fromhex(rep["printer_status"])[9] == 0x10


def test_a_round_that_lost_the_printer_after_a_cancel_reports_the_cancel(runs):
    """The printer's device went away after a person's cancel was heard: the report says the
    cancel was under way, so FCC ends it as cancelled and says the label may be inside."""
    run = runs["round-cancel-throw"]
    (rep,) = [_body(c) for c in _calls(run, "/report")]
    assert rep["stopped"] == "cancel" and rep["printing"] == 0 and rep["pages"] == [] and rep["sent"] == [0], rep
    assert any(s.startswith("Job lj-test: cancelled in FCC, and the helper lost the printer before the job ended")
               and s.endswith("Its last label may still be inside the printer, uncut: open the cover and take it "
                              "out.") for s in run["said"]), run["said"]
