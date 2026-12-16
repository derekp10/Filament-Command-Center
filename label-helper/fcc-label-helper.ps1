# FCC's label helper (Group 70b.4): prints the labels FCC draws on the label printer
# plugged into this PC, through the printer's own Windows driver.
#
# Every few seconds it asks FCC for the next print job of its label printer (FCC knows it by
# its token, from FCC's Settings), prints each label as its own page, waits until Windows says
# the job printed, and tells FCC. Labels leave FCC's print queue only once it says they printed;
# a job that couldn't print keeps its labels queued, with the reason in FCC's Activity Log.
# While the printer isn't ready (off, unplugged, paused, an error), it takes no job: it tells
# FCC why instead, and FCC's Settings shows it.
#
# It installs nothing, needs no administrator, and never changes the printer's saved settings:
# each job asks the driver for its own page (the label's length, high resolution) in memory.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File fcc-label-helper.ps1          run it
#   powershell -NoProfile -ExecutionPolicy Bypass -File fcc-label-helper.ps1 -Check   check only
#   powershell -NoProfile -ExecutionPolicy Bypass -File fcc-label-helper.ps1 -Once    one job, then stop
#   powershell -NoProfile -ExecutionPolicy Bypass -File fcc-label-helper.ps1 -DryRun  one job, no tape
#
# -Check reads its settings, asks FCC whether it knows its token (taking no job), and asks the
# driver what page it would give each label size, printing nothing. -DryRun takes one job and
# does everything but print it: it reads the labels, checks the driver's page for them, and tells
# FCC the job didn't print (a dry run), so its labels stay queued.
# Its settings are in fcc-label-helper.json beside it (see fcc-label-helper.example.json).
param(
  [string]$Settings = '',
  [switch]$Check,
  [switch]$Once,
  [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Settings) { $Settings = Join-Path $here 'fcc-label-helper.json' }

function Say([string]$words) {
  Write-Host ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $words)
}

# --- its settings ---------------------------------------------------------------
if (-not (Test-Path $Settings)) {
  Say ("No settings file at {0}. Copy fcc-label-helper.example.json to fcc-label-helper.json beside this script and fill it in." -f $Settings)
  exit 2
}
$cfg = Get-Content -Raw -Encoding UTF8 $Settings | ConvertFrom-Json
$fcc = ([string]$cfg.fcc_url).TrimEnd('/')
$token = [string]$cfg.token
$printerName = [string]$cfg.printer
$every = if ($cfg.ask_every_seconds) { [Math]::Max(2, [int]$cfg.ask_every_seconds) } else { 5 }
if (-not $fcc -or -not $token -or -not $printerName -or $token -like '*paste*') {
  Say "Its settings need fcc_url (FCC's address), token (from FCC's Settings, Label printers) and printer (the label printer's name in Windows)."
  exit 2
}

Add-Type -AssemblyName System.Printing
Add-Type -AssemblyName ReachFramework
Add-Type -AssemblyName System.Drawing
Add-Type -ReferencedAssemblies System.Drawing @"
using System;
using System.IO;
using System.Runtime.InteropServices;
public static class FccLabelGdi {
  [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
  public struct DOCINFOW { public int cbSize; public string lpszDocName; public string lpszOutput; public string lpszDatatype; public int fwType; }
  [DllImport("gdi32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr CreateICW(string driver, string device, string port, IntPtr devmode);
  [DllImport("gdi32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr CreateDCW(string driver, string device, string port, IntPtr devmode);
  [DllImport("gdi32.dll")] public static extern int GetDeviceCaps(IntPtr hdc, int index);
  [DllImport("gdi32.dll")] public static extern bool DeleteDC(IntPtr hdc);
  [DllImport("gdi32.dll", CharSet = CharSet.Unicode)] public static extern int StartDocW(IntPtr hdc, ref DOCINFOW di);
  [DllImport("gdi32.dll")] public static extern int StartPage(IntPtr hdc);
  [DllImport("gdi32.dll")] public static extern int EndPage(IntPtr hdc);
  [DllImport("gdi32.dll")] public static extern int EndDoc(IntPtr hdc);
  [DllImport("gdi32.dll")] public static extern int AbortDoc(IntPtr hdc);
  [DllImport("gdi32.dll")] public static extern int StretchDIBits(IntPtr hdc, int xDest, int yDest, int wDest, int hDest,
      int xSrc, int ySrc, int wSrc, int hSrc, byte[] bits, byte[] bmi, uint usage, uint rop);

  // A label's PNG as a top-down 1-bit DIB: bit set = palette entry 1 = black.
  public static byte[] Bits(byte[] png, out int w, out int h) {
    using (var ms = new MemoryStream(png))
    using (var bmp = new System.Drawing.Bitmap(ms)) {
      w = bmp.Width; h = bmp.Height;
      int stride = ((w + 31) / 32) * 4;
      var bits = new byte[stride * h];
      for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
          var c = bmp.GetPixel(x, y);
          if (c.R + c.G + c.B < 384) bits[y * stride + (x >> 3)] |= (byte)(0x80 >> (x & 7));
        }
      return bits;
    }
  }
  public static byte[] Header(int w, int h, int xppm, int yppm) {
    var b = new byte[48];
    BitConverter.GetBytes(40).CopyTo(b, 0);             // biSize
    BitConverter.GetBytes(w).CopyTo(b, 4);              // biWidth
    BitConverter.GetBytes(-h).CopyTo(b, 8);             // biHeight < 0: top-down
    BitConverter.GetBytes((short)1).CopyTo(b, 12);      // biPlanes
    BitConverter.GetBytes((short)1).CopyTo(b, 14);      // biBitCount
    BitConverter.GetBytes(((w + 31) / 32) * 4 * h).CopyTo(b, 20);   // biSizeImage
    BitConverter.GetBytes(xppm).CopyTo(b, 24);          // along the tape, dots a metre
    BitConverter.GetBytes(yppm).CopyTo(b, 28);          // across it
    BitConverter.GetBytes(2).CopyTo(b, 32);             // biClrUsed
    BitConverter.GetBytes(2).CopyTo(b, 36);             // biClrImportant
    b[40] = 255; b[41] = 255; b[42] = 255;              // entry 0: white
    return b;                                           // entry 1: black (b[44..47] = 0)
  }
}
"@

$server = New-Object System.Printing.LocalPrintServer
try { $queue = $server.GetPrintQueue($printerName) }
catch { Say ("Windows has no printer named '{0}'. Check the printer setting against Windows' Printers & scanners." -f $printerName); exit 2 }

# --- the printer ------------------------------------------------------------------
function Get-PrinterProblem {
  # Why the printer can't take a job now, in words; '' when it can.
  $queue.Refresh()
  if ($queue.IsOffline -or $queue.IsNotAvailable) { return 'it is off or unplugged' }
  if ($queue.IsPaused) { return "its Windows print queue is paused" }
  if ($queue.IsOutOfPaper) { return 'it is out of tape' }
  if ($queue.IsPaperJammed -or $queue.HasPaperProblem) { return 'it reports a tape problem' }
  if ($queue.IsDoorOpened) { return 'its cover is open' }
  if ($queue.IsInError) { return ("it reports a problem ({0})" -f $queue.QueueStatus) }
  if ($queue.NumberOfJobs -gt 0) { return ("{0} other print job(s) are waiting in its Windows queue" -f $queue.NumberOfJobs) }
  return ''
}

function New-LabelDevMode([int]$lengthDots, [int]$dpiAlong) {
  # The driver's page for one label size, for one job only (a PrintTicket merged in memory and
  # turned into a DEVMODE; the printer's saved settings are never changed). Its length in
  # micrometres: the driver gives exactly the label's dots for it (checked 2026-12-16).
  $um = [int][Math]::Round($lengthDots * 25400.0 / $dpiAlong)
  $quality = if ($dpiAlong -eq 360) { 'psk:High' } else { 'psk:Normal' }
  $psf = 'http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework'
  $psk = 'http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords'
  $capsXml = New-Object System.Xml.XmlDocument
  $capsXml.Load($queue.GetPrintCapabilitiesAsXml())
  $brpsk = $capsXml.DocumentElement.GetNamespaceOfPrefix('brpsk')
  $delta = @"
<?xml version="1.0" encoding="UTF-8"?>
<psf:PrintTicket xmlns:psf="$psf" xmlns:psk="$psk" xmlns:brpsk="$brpsk"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" version="1">
  <psf:Feature name="psk:PageMediaSize">
    <psf:Option name="brpsk:CustomMediaSize261">
      <psf:ScoredProperty name="psk:MediaSizeHeight"><psf:ParameterRef name="psk:PageMediaSizeMediaSizeHeight"/></psf:ScoredProperty>
    </psf:Option>
  </psf:Feature>
  <psf:ParameterInit name="psk:PageMediaSizeMediaSizeHeight"><psf:Value xsi:type="xsd:integer">$um</psf:Value></psf:ParameterInit>
  <psf:ParameterInit name="brpsk:PageMediaSizeMediaSizeHeightOffset"><psf:Value xsi:type="xsd:integer">2000</psf:Value></psf:ParameterInit>
  <psf:Feature name="psk:PageResolution">
    <psf:Option><psf:ScoredProperty name="psk:ResolutionX"><psf:Value xsi:type="xsd:integer">180</psf:Value></psf:ScoredProperty>
    <psf:ScoredProperty name="psk:ResolutionY"><psf:Value xsi:type="xsd:integer">$dpiAlong</psf:Value></psf:ScoredProperty></psf:Option>
  </psf:Feature>
  <psf:Feature name="brpsk:DocumentHalftone"><psf:Option name="brpsk:Binary"/></psf:Feature>
  <psf:Feature name="brpsk:PageRollFeedToEndOfSheet"><psf:Option name="brpsk:FeedToMediaSize"/></psf:Feature>
  <psf:Feature name="brpsk:JobRollCutSheet"><psf:Option name="brpsk:CutSheet"/></psf:Feature>
  <psf:Feature name="psk:PageOutputQuality"><psf:Option name="$quality"/></psf:Feature>
</psf:PrintTicket>
"@
  $ms = New-Object System.IO.MemoryStream (,[System.Text.Encoding]::UTF8.GetBytes($delta))
  $res = $queue.MergeAndValidatePrintTicket($queue.UserPrintTicket, (New-Object System.Printing.PrintTicket ($ms)))
  $conv = New-Object System.Printing.Interop.PrintTicketConverter($printerName, $queue.ClientPrintSchemaVersion)
  $dm = $conv.ConvertPrintTicketToDevMode($res.ValidatedPrintTicket, [System.Printing.Interop.BaseDevModeType]::UserDefault)
  $hdm = [System.Runtime.InteropServices.Marshal]::AllocHGlobal($dm.Length)
  [System.Runtime.InteropServices.Marshal]::Copy($dm, 0, $hdm, $dm.Length)
  return $hdm
}

function Get-PageProblem($hdm, [int]$width, [int]$height, [int]$dpiAlong) {
  # What's wrong with the driver's page for these labels, in words; '' when it fits them.
  $ic = [FccLabelGdi]::CreateICW('WINSPOOL', $printerName, $null, $hdm)
  if ($ic -eq [IntPtr]::Zero) { return "the driver didn't open a page for these labels" }
  try {
    $horz = [FccLabelGdi]::GetDeviceCaps($ic, 8); $vert = [FccLabelGdi]::GetDeviceCaps($ic, 10)
    $dx = [FccLabelGdi]::GetDeviceCaps($ic, 88); $dy = [FccLabelGdi]::GetDeviceCaps($ic, 90)
  } finally { [void][FccLabelGdi]::DeleteDC($ic) }
  if ($dx -ne $dpiAlong -or $dy -ne 180) { return ("the driver's page is {0} x {1} dots an inch, not {2} x 180" -f $dx, $dy, $dpiAlong) }
  if ($vert -ne $height) { return ("it prints {0} dots across the tape, and FCC's labels need {1}: is 24 mm tape in it?" -f $vert, $height) }
  if ($horz -lt $width) { return ("the driver's page is {0} dots long, shorter than the label's {1}" -f $horz, $width) }
  return ''
}

function Wait-Printed([int]$jobId) {
  # Waits until Windows has sent the job to the printer: '' when it printed, else why not.
  # A job still held after two minutes is cancelled, so it never prints later by surprise.
  $deadline = (Get-Date).AddSeconds(120)
  while ((Get-Date) -lt $deadline) {
    $queue.Refresh()
    $job = $null
    try { $job = $queue.GetJob($jobId) } catch { return '' }      # gone from the queue: printed
    $job.Refresh()
    if ($job.IsInError -or $job.IsPaperOut -or $job.IsOffline -or $job.IsBlocked -or $job.IsUserInterventionRequired) {
      $why = if ($job.IsPaperOut) { 'the printer ran out of tape' } elseif ($job.IsOffline) { 'the printer went off or was unplugged' } else { ("Windows reports a problem with the job ({0})" -f $job.JobStatus) }
      try { $job.Cancel() } catch { }
      return ("{0}, so the job was cancelled" -f $why)
    }
    if ($job.IsDeleted -or $job.IsPrinted -or $job.IsCompleted) { return '' }
    Start-Sleep -Milliseconds 500
  }
  try { $queue.GetJob($jobId).Cancel() } catch { }
  return "Windows still held the job after two minutes, so it was cancelled"
}

function Send-Labels($job, $labels) {
  # Prints a job's labels, each its own page. '' when Windows says they printed, else why not.
  # A dry run stops before the printer: it answers why nothing was printed.
  $groups = $labels | Group-Object { "{0}x{1}" -f $_.length_dots, $_.dpi_along }
  foreach ($g in $groups) {
    $first = $g.Group[0]
    $dpiAlong = [int]$first.dpi_along
    $pages = @()
    foreach ($lab in $g.Group) {
      $w = 0; $h = 0
      $bits = [FccLabelGdi]::Bits([Convert]::FromBase64String([string]$lab.png), [ref]$w, [ref]$h)
      $pages += ,@($bits, $w, $h)
    }
    $hdm = New-LabelDevMode ([int]$first.length_dots) $dpiAlong
    try {
      $problem = Get-PageProblem $hdm ([int]$first.width_dots) ([int]$first.height_dots) $dpiAlong
      if ($problem) { return $problem }
      if ($DryRun) {
        Say ("Dry run: {0} label(s) of {1} dots read, and the driver's page fits them." -f $pages.Count, $first.length_dots)
        continue
      }
      $dc = [FccLabelGdi]::CreateDCW('WINSPOOL', $printerName, $null, $hdm)
      if ($dc -eq [IntPtr]::Zero) { return "the driver didn't open a page to print on" }
      try {
        $di = New-Object FccLabelGdi+DOCINFOW
        $di.cbSize = [System.Runtime.InteropServices.Marshal]::SizeOf([type][FccLabelGdi+DOCINFOW])
        $di.lpszDocName = ("FCC labels {0} (try {1})" -f $job.id, $job.attempt)
        $jobId = [FccLabelGdi]::StartDocW($dc, [ref]$di)
        if ($jobId -le 0) { return "Windows didn't start the print job" }
        $ok = $false
        try {
          foreach ($p in $pages) {
            $bmi = [FccLabelGdi]::Header($p[1], $p[2], [int][Math]::Round($dpiAlong / 0.0254), 7087)
            if ([FccLabelGdi]::StartPage($dc) -le 0) { throw 'StartPage failed' }
            $lines = [FccLabelGdi]::StretchDIBits($dc, 0, 0, $p[1], $p[2], 0, 0, $p[1], $p[2], $p[0], $bmi, 0, 0x00CC0020)
            if ($lines -le 0) { throw ("drawing a label failed ({0})" -f $lines) }
            if ([FccLabelGdi]::EndPage($dc) -le 0) { throw 'EndPage failed' }
          }
          if ([FccLabelGdi]::EndDoc($dc) -le 0) { throw 'EndDoc failed' }
          $ok = $true
        } catch {
          return ("Windows refused the job ({0}), so nothing was printed" -f $_.Exception.Message)
        } finally {
          if (-not $ok) { [void][FccLabelGdi]::AbortDoc($dc) }
        }
      } finally { [void][FccLabelGdi]::DeleteDC($dc) }
    } finally { [System.Runtime.InteropServices.Marshal]::FreeHGlobal($hdm) }
    if ($DryRun) { continue }
    $why = Wait-Printed $jobId
    if ($why) { return $why }
  }
  if ($DryRun) { return 'a dry run of the helper, so nothing was printed' }
  return ''
}

# --- FCC --------------------------------------------------------------------------
function Invoke-Fcc([string]$path, $body) {
  # FCC's answer as an object, or throws with FCC's own words when it refused.
  $json = ($body | ConvertTo-Json -Compress -Depth 5)
  try {
    return Invoke-RestMethod -Method Post -Uri ($fcc + $path) -Headers @{ Authorization = "Bearer $token" } `
      -ContentType 'application/json; charset=utf-8' -Body ([System.Text.Encoding]::UTF8.GetBytes($json)) -TimeoutSec 60
  } catch {
    $words = $null
    if ($_.ErrorDetails -and $_.ErrorDetails.Message) {
      try { $words = ($_.ErrorDetails.Message | ConvertFrom-Json).msg } catch { }
    }
    if (-not $words) { $words = ("FCC didn't answer at {0} ({1})" -f $fcc, $_.Exception.Message) }
    throw $words
  }
}

$pendingReports = New-Object System.Collections.ArrayList   # reports FCC hasn't heard yet

function Send-Reports {
  while ($pendingReports.Count -gt 0) {
    $r = $pendingReports[0]
    try { [void](Invoke-Fcc ("/api/label_jobs/{0}/report" -f $r.id) $r.body) }
    catch {
      $words = [string]$_
      if ($words -like "FCC didn't answer*") { return $false }                 # try again later
      Say ("FCC didn't take the report of job {0}: {1}" -f $r.id, $words)       # refused: drop it
    }
    $pendingReports.RemoveAt(0)
  }
  return $true
}

if ($Check) {
  Say ("Settings: {0}; FCC at {1}; printer '{2}'" -f $Settings, $fcc, $printerName)
  $problem = Get-PrinterProblem
  Say ("The printer: {0}" -f $(if ($problem) { $problem } else { 'ready' }))
  foreach ($size in @(@(688, 'a spool or swatch label (48.54 mm)'), @(856, 'a location or slot label (60.39 mm)'))) {
    $hdm = New-LabelDevMode $size[0] 360
    try { $p = Get-PageProblem $hdm ($size[0] - 56) 128 360 } finally { [System.Runtime.InteropServices.Marshal]::FreeHGlobal($hdm) }
    Say ("The driver's page for {0}: {1}" -f $size[1], $(if ($p) { $p } else { 'fits' }))
  }
  try {
    $hello = Invoke-Fcc '/api/label_jobs/hello' @{ printer_says = $problem }
    Say ("FCC knows this helper as the label printer '{0}'; jobs waiting for it: {1}" -f $hello.printer.name, $hello.waiting)
  } catch { Say ("FCC: {0}" -f $_) }
  Say 'Nothing was printed.'
  exit 0
}

Say ("FCC's label helper: printing FCC's labels on '{0}' for FCC at {1}. Ctrl+C stops it." -f $printerName, $fcc)
$lastSaid = $null
while ($true) {
  $said = $null
  try {
    if (Send-Reports) {
      $problem = Get-PrinterProblem
      if ($problem) {
        $said = "The printer isn't ready: $problem. Waiting."
        [void](Invoke-Fcc '/api/label_jobs/hello' @{ printer_says = $problem })
      } else {
        $answer = Invoke-Fcc '/api/label_jobs/next' @{}
        if ($answer.job) {
          $job = $answer.job
          Say ("Job {0}: {1} label(s), try {2}" -f $job.id, @($answer.labels).Count, $job.attempt)
          $why = ''
          try { $why = Send-Labels $job @($answer.labels) }
          catch { $why = ("the helper couldn't print it ({0})" -f $_.Exception.Message) }
          $body = if ($why) { @{ attempt = $job.attempt; printed = $false; words = $why } } else { @{ attempt = $job.attempt; printed = $true } }
          [void]$pendingReports.Add(@{ id = $job.id; body = $body })
          if ($why) { Say ("Job {0} didn't print: {1}." -f $job.id, $why) } else { Say ("Job {0} printed." -f $job.id) }
          [void](Send-Reports)
          $lastSaid = $null
          if ($Once -or $DryRun) { break }
          continue
        }
        $said = 'Ready. No labels to print.'
        if ($Once -or $DryRun) { Say $said; break }
      }
    } else {
      $said = "FCC didn't answer at $fcc. Trying again."
    }
  } catch {
    $said = [string]$_
  }
  if ($said -and $said -ne $lastSaid) { Say $said; $lastSaid = $said }
  Start-Sleep -Seconds $every
}
