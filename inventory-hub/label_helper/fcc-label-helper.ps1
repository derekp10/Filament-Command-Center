# FCC's label helper (Group 70b.4): prints the labels FCC draws on the label printer
# plugged into this PC, through the printer's own Windows driver.
#
# Every few seconds it asks FCC for the next print job of its label printer (FCC knows it by
# its token, from FCC's Settings), prints each label as its own page, waits until Windows says
# the job printed, and tells FCC. Labels leave FCC's print queue only once it says they printed;
# a job that couldn't print keeps its labels queued, with the reason in FCC's Activity Log.
# While Windows prints a long job, FCC hears every 10 seconds how far it has got, so FCC never
# takes a job it is still printing for one whose helper went quiet. It never cancels a job in
# Windows' print queue by itself: when Windows holds one (the printer off or out of tape, the job
# paused, another job ahead of it), FCC hears why and shows it with a Cancel, and a person decides
# there, or in Windows' print queue. A person's Cancel in FCC reaches the helper at its next word,
# held or printing, and the helper cancels the job in Windows' print queue (Windows may have sent
# its labels to the printer already, so they may still print).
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
# With -Tray (Group 70e; Derek, 2026-12-24: "Yah, a TSR") it needs no window: an icon by the clock
# says how it stands, its own window what it has been doing, and its menu quits it
# (fcc-label-tray.cs, compiled as it starts, on a thread of its own). Its words go to helper.log
# beside it. FCC's set-up starts it so (Settings, Label Printers), and so does a double-click on
# "FCC label helper.cmd". Started again while it runs, it shows the running one's window.
#
# -Check reads its settings, asks FCC whether it knows its token (taking no job), and asks the
# driver what page it would give each label size, printing nothing. -DryRun takes one job and
# does everything but print it: it reads the labels, checks the driver's page for them, and tells
# FCC the job didn't print (a dry run), so its labels stay queued.
# Its settings are in fcc-label-helper.json beside it (see fcc-label-helper.example.json).
#
# With "send": "commands" in its settings (Group 70b.5) it sends the printer's own commands
# instead, straight to its USB device (Windows' usbprint.sys: no print queue, no driver), as FCC
# turns each job into them (Brother's Raster Command Reference). The printer then says what it is
# doing: before a job the helper asks it for its status, and FCC words it (no tape, cover open,
# the wrong tape). It sends one label at a time, as Brother's manual does: a label, then the
# printer's word that it printed it and is ready for the next, then the next, and FCC hears how
# far the job has got after each. A label the printer never confirms is one FCC can't tell
# about, and FCC asks the person at once. -Check reads the printer's status, printing nothing.
# With an FCC that sends each label's page on its own (Group 70b.7), the helper adds each page's
# print command itself and asks FCC after each label which labels it still wants: a copy a
# person took off the print queue or lowered is left out, and a Cancel stops the job once the
# printer has printed the labels it has (a place's label with its slots' labels). FCC hears which labels are out of the printer, cut, so each copy
# leaves the print queue as it comes out. A label sent with "more to come" stays in the printer,
# uncut, until the next one prints, so a job stopped part-way ends with FCC's closing page, a
# blank one, which carries that label past the cutter to be cut off and stays in the printer
# as the next print's blank start.
param(
  [string]$Settings = '',
  [switch]$Check,
  [switch]$Once,
  [switch]$DryRun,
  [switch]$Tray,      # no console: its icon by the clock, its menu and its window
  [switch]$Show       # with -Tray: open its window as it starts
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Settings) { $Settings = Join-Path $here 'fcc-label-helper.json' }
if ($Check -or $Once -or $DryRun) { $Tray = $false }

function Say([string]$words) {
  if ($Tray) { [FccTray]::Note($words); return }
  Write-Host ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $words)
}

function Stop-Starting([string]$words, [int]$code) {
  # It can't run: says why, in a window of its own with -Tray (there is no console to read) and in
  # its log, and ends.
  if ($Tray) { [FccTray]::Say($words, $true); [void][Question]::Alone("The label helper can't start", $words, @('OK'), 0, 0) } else { Say $words }
  exit $code
}

# Whatever nobody thought of, before its icon is up: its console is hidden, so it would end without a
# word. (Its rounds catch their own.)
trap {
  if (-not $Tray -or -not ('FccTray' -as [type])) { break }
  Stop-Starting ("Something went wrong as it started: {0} Set this PC up again from FCC's Settings, Label Printers. helper.log, in its folder, has this too." -f ($_.Exception.GetBaseException().Message.Trim() -replace '[^.!?]$', '$0.')) 5
}

# How it stands, for its icon and window (-Tray). $stood is the last one it stood at while not
# printing, so a line of its window's list is said once, and never again after each job.
$stood = ''
function Set-Stand([string]$mood, [string]$head, [string]$detail, [string]$line = '') {
  if (-not $Tray) { return }
  [FccTray]::Stand($mood, $head, $detail)
  if ($mood -eq 'print') { return }
  $now = "$mood|$head|$line"
  if ($line -and $now -ne $script:stood) { [FccTray]::Say($line, ($mood -eq 'look')) }
  $script:stood = $now
}

if ($Tray) {
  try { Add-Type -Path (Join-Path $here 'fcc-label-tray.cs') -ReferencedAssemblies System.Windows.Forms, System.Drawing }
  catch {
    Add-Type -AssemblyName System.Windows.Forms
    [void][System.Windows.Forms.MessageBox]::Show(("The label helper couldn't start: Windows didn't build its icon ({0})." -f $_.Exception.Message), 'FCC label helper')
    exit 5
  }
  [FccTray]::LogIn($here)
}

# --- its settings ---------------------------------------------------------------
function Read-SettingsFile {
  # What its settings file says. Another program (a backup, say) may hold it for some seconds.
  for ($i = 0; ; $i++) {
    try { $words = [IO.File]::ReadAllText($Settings); break }
    catch { if ($i -ge 40 -or $_.Exception.GetBaseException() -isnot [IO.IOException]) { throw }; Start-Sleep -Milliseconds 500 }
  }
  $got = $words.Trim([char]0, ' ', "`r", "`n", "`t") | ConvertFrom-Json
  if ($null -eq $got) { throw 'it holds nothing' }
  return $got
}

if (-not (Test-Path -LiteralPath $Settings)) {
  if ($Tray) { Stop-Starting 'It has no settings yet. Set it up from FCC: open Settings, then Label Printers, on this PC.' 2 }
  Say ("No settings file at {0}. Copy fcc-label-helper.example.json to fcc-label-helper.json beside this script and fill it in." -f $Settings)
  exit 2
}
try { $cfg = Read-SettingsFile }
catch {
  Stop-Starting ("Its settings can't be read ({0}): {1}. Put that file right, or set this PC up again from FCC's Settings, Label Printers." -f $Settings, $_.Exception.GetBaseException().Message.Trim().TrimEnd('.')) 2
}
$fcc = ([string]$cfg.fcc_url).TrimEnd('/')
$token = [string]$cfg.token
$printerName = [string]$cfg.printer
$every = if ($cfg.ask_every_seconds) { [Math]::Min(20, [Math]::Max(2, [int]$cfg.ask_every_seconds)) } else { 5 }      # quiet for 30, FCC says it may not be running
$send = if ($cfg.send) { ([string]$cfg.send).Trim().ToLower() } else { 'driver' }
$usbDevice = [string]$cfg.usb_device
$files = ''      # which of FCC's files this helper is, written by the set-up; '' for a copy put here by hand
try { $files = ([string](Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $here 'fcc-label-helper.version') -ErrorAction Stop)).Trim() } catch { }
# How long it waits, in seconds. With the printer's own commands: for the printer's word after it
# sends a label, each word starting the wait again (a label prints in about 7); and once the
# printer says a label printed, for its word that it is ready for the next, before it sends the
# next anyway. Through Windows' driver: how long Windows may sit on a job without printing it,
# saying nothing of why, before FCC hears that Windows is holding it (a reason Windows gives is
# said at once); how long a job may print, past that and labelWaitS a label, before FCC hears it
# is taking longer than its labels should; how often FCC hears how far a job Windows prints has
# got, and how often it hears that Windows still holds one, so a person's Cancel there reaches
# the helper soon. The helper never cancels a job in Windows' print queue by itself. After a job
# of the printer's own commands, how long it waits before it asks the printer for its status
# again, so that request never lands while the printer still feeds and cuts the job's end.
$labelWaitS = 30
$readyWaitS = 5
$heldAfterS = 30
$slowAfterS = 120
$progressEveryS = 10
$heldEveryS = 10
$settleS = 1
# How long a second start waits for the one that runs to show its window, or to be gone, before it
# asks whether that one is stuck.
$otherS = 20
# How long a helper that prints through Windows waits for Windows' print service as it starts.
$spoolerS = 20
if ($send -ne 'driver' -and $send -ne 'commands') {
  Stop-Starting "Its setting send is driver (print through the printer's Windows driver) or commands (send the printer's own commands to it over USB)." 2
}
if (-not $fcc -or -not $token -or $token -like '*paste*' -or ($send -eq 'driver' -and -not $printerName)) {
  Stop-Starting "Its settings need fcc_url (FCC's address), token (from FCC's Settings, Label printers) and printer (the label printer's name in Windows)." 2
}

function Get-SignalName {
  # What the one copy of the helper for this printer is known by on this PC: its mutex, and the
  # event by which a second start reaches it (fcc-label-tray.cs's SignalFor, the same rule, for
  # the runs that build no icon). A test's helper is never taken for a real one.
  $sha = [System.Security.Cryptography.SHA1]::Create()
  $id = ('{0}|{1}|{2}' -f $send, $usbDevice, $printerName)
  if ($env:FCC_LABEL_HELPER_UNSEEN -eq '1' -and $env:FCC_LABEL_HELPER_ROOT) { $id += '|' + $env:FCC_LABEL_HELPER_ROOT }
  $id = $id.ToLowerInvariant()
  $hash = -join ($sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($id)) | ForEach-Object { $_.ToString('x2') })
  return ('Local\FccLabelHelper-' + $hash)
}

function Enter-OnlyHelper {
  # One copy of the helper for one printer on this PC (the review of Group 70b): two would
  # share its USB device, and one's status request could land in the other's job. Exits with
  # words when another copy runs. The name comes from the settings that pick the printer. With
  # -Tray the running copy shows its window instead. One just started has its name before it can
  # answer, and one that stops has it until it is gone: this one waits for the answer or for the
  # name (then it is the one). A copy that still doesn't answer can be ended and started again, by
  # the set-up beside this script, which finds the right one.
  $name = Get-SignalName
  $script:onlyHelper = New-Object System.Threading.Mutex($false, $name)
  $until = (Get-Date).AddSeconds($otherS)
  while ($true) {
    $mine = $false
    try { $mine = $script:onlyHelper.WaitOne($(if ($Tray) { 300 } else { 0 })) } catch [System.Threading.AbandonedMutexException] { $mine = $true }
    if ($mine) { return }
    if (-not $Tray) {
      Say 'Another copy of the helper is running for this printer on this PC: stop it first (Ctrl+C in its window, or Quit in the menu of its icon by the clock), then run this one again.'
      exit 3
    }
    if ([FccTray]::ShowOther($name, 1500)) { exit 0 }
    if ((Get-Date) -ge $until) { break }
  }
  $a = [Question]::Alone('The label helper is already running', "The one that is running didn't answer: it may be stuck, or it may run in a PowerShell window, with no icon by the clock. Ending it while a label prints leaves FCC asking whether that label printed.", @('End it and start again', 'Leave it running'), 1, 1)
  if ($a -eq 0) { [FccTray]::SetUp($here, '-Restart') }
  exit 3
}
if ($Tray) { Enter-OnlyHelper }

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

# The printer's USB device, for "send": "commands" (Group 70b.5). Windows' usbprint.sys gives
# every USB printer a device interface (GUID_DEVINTERFACE_USBPRINT) that a program opens as a
# file: a write goes to the printer, a read brings back what it says (its 32-byte status). No
# install and no driver change: Brother's driver and P-touch Editor keep working.
Add-Type @"
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Threading;
using Microsoft.Win32.SafeHandles;
public static class FccUsbPrint {
  [StructLayout(LayoutKind.Sequential)]
  struct SP_DEVICE_INTERFACE_DATA { public int cbSize; public Guid InterfaceClassGuid; public int Flags; public IntPtr Reserved; }
  [DllImport("setupapi.dll", SetLastError = true)]
  static extern IntPtr SetupDiGetClassDevsW(ref Guid classGuid, IntPtr enumerator, IntPtr parent, int flags);
  [DllImport("setupapi.dll", SetLastError = true)]
  static extern bool SetupDiEnumDeviceInterfaces(IntPtr set, IntPtr info, ref Guid classGuid, int index, ref SP_DEVICE_INTERFACE_DATA data);
  [DllImport("setupapi.dll", SetLastError = true, CharSet = CharSet.Unicode)]
  static extern bool SetupDiGetDeviceInterfaceDetailW(IntPtr set, ref SP_DEVICE_INTERFACE_DATA data, IntPtr detail, int size, out int needed, IntPtr info);
  [DllImport("setupapi.dll")]
  static extern bool SetupDiDestroyDeviceInfoList(IntPtr set);
  [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
  static extern SafeFileHandle CreateFileW(string name, uint access, uint share, IntPtr security, uint disposition, uint flags, IntPtr template);
  [DllImport("kernel32.dll", SetLastError = true)]
  static extern bool WriteFile(SafeFileHandle h, IntPtr buf, int n, IntPtr done, ref NativeOverlapped ov);
  [DllImport("kernel32.dll", SetLastError = true)]
  static extern bool ReadFile(SafeFileHandle h, IntPtr buf, int n, IntPtr done, ref NativeOverlapped ov);
  [DllImport("kernel32.dll", SetLastError = true)]
  static extern bool GetOverlappedResult(SafeFileHandle h, ref NativeOverlapped ov, out int done, bool wait);
  [DllImport("kernel32.dll", SetLastError = true)]
  static extern bool CancelIoEx(SafeFileHandle h, ref NativeOverlapped ov);

  // The device paths of the USB printers that are on and plugged in (\\?\usb#vid_04f9&pid_20af#...).
  public static string[] Paths() {
    var paths = new List<string>();
    Guid usbPrint = new Guid("28d78fad-5a12-11d1-ae5b-0000f803a8c2");
    IntPtr set = SetupDiGetClassDevsW(ref usbPrint, IntPtr.Zero, IntPtr.Zero, 0x02 | 0x10);   // present; interfaces
    if (set == new IntPtr(-1)) return paths.ToArray();
    try {
      for (int i = 0; ; i++) {
        var d = new SP_DEVICE_INTERFACE_DATA();
        d.cbSize = Marshal.SizeOf(typeof(SP_DEVICE_INTERFACE_DATA));
        if (!SetupDiEnumDeviceInterfaces(set, IntPtr.Zero, ref usbPrint, i, ref d)) break;
        int needed;
        SetupDiGetDeviceInterfaceDetailW(set, ref d, IntPtr.Zero, 0, out needed, IntPtr.Zero);
        if (needed <= 0) continue;
        IntPtr detail = Marshal.AllocHGlobal(needed);
        try {
          Marshal.WriteInt32(detail, IntPtr.Size == 8 ? 8 : 6);   // SP_DEVICE_INTERFACE_DETAIL_DATA_W's cbSize
          if (SetupDiGetDeviceInterfaceDetailW(set, ref d, detail, needed, out needed, IntPtr.Zero))
            paths.Add(Marshal.PtrToStringUni(new IntPtr(detail.ToInt64() + 4)));
        } finally { Marshal.FreeHGlobal(detail); }
      }
    } finally { SetupDiDestroyDeviceInfoList(set); }
    return paths.ToArray();
  }

  // The device, open to write to and read from (shared, so Windows' own use of it isn't refused).
  public static SafeFileHandle Open(string path) {
    SafeFileHandle h = CreateFileW(path, 0xC0000000, 3, IntPtr.Zero, 3, 0x40000000, IntPtr.Zero);
    if (h.IsInvalid) throw new Win32Exception(Marshal.GetLastWin32Error());
    return h;
  }

  // One transfer: the bytes it moved, or -1 when it didn't finish within timeoutMs (it is then
  // cancelled, and waited for, so its buffer is free again before this returns).
  static int Transfer(SafeFileHandle h, IntPtr buf, int n, bool write, int timeoutMs) {
    using (var finished = new ManualResetEvent(false)) {
      var ov = new NativeOverlapped();
      ov.EventHandle = finished.SafeWaitHandle.DangerousGetHandle();
      bool ok = write ? WriteFile(h, buf, n, IntPtr.Zero, ref ov) : ReadFile(h, buf, n, IntPtr.Zero, ref ov);
      if (!ok) {
        int err = Marshal.GetLastWin32Error();
        if (err != 997) throw new Win32Exception(err);                 // not ERROR_IO_PENDING
        if (!finished.WaitOne(Math.Max(0, timeoutMs))) {
          CancelIoEx(h, ref ov);
          int ignored;
          GetOverlappedResult(h, ref ov, out ignored, true);
          return -1;
        }
      }
      int moved;
      if (!GetOverlappedResult(h, ref ov, out moved, true)) {
        int err = Marshal.GetLastWin32Error();
        if (err == 995) return -1;                                       // ERROR_OPERATION_ABORTED
        throw new Win32Exception(err);
      }
      return moved;
    }
  }

  // Writes all of data, 16 KB at a time. Answers how many bytes the printer took: fewer when it
  // stopped taking them for timeoutMs.
  public static int Write(SafeFileHandle h, byte[] data, int timeoutMs) {
    IntPtr buf = Marshal.AllocHGlobal(16384);
    try {
      int sent = 0;
      while (sent < data.Length) {
        int n = Math.Min(16384, data.Length - sent);
        Marshal.Copy(data, sent, buf, n);
        int moved = Transfer(h, buf, n, true, timeoutMs);
        if (moved <= 0) break;
        sent += moved;
      }
      return sent;
    } finally { Marshal.FreeHGlobal(buf); }
  }

  // Up to `size` bytes the printer sends within timeoutMs. A read with nothing to give comes back
  // empty, and is asked again a moment later.
  public static byte[] Read(SafeFileHandle h, int size, int timeoutMs) {
    var got = new List<byte>();
    IntPtr buf = Marshal.AllocHGlobal(size);
    try {
      DateTime until = DateTime.UtcNow.AddMilliseconds(timeoutMs);
      while (got.Count < size) {
        int left = (int)(until - DateTime.UtcNow).TotalMilliseconds;
        if (left <= 0) break;
        int moved = Transfer(h, buf, size - got.Count, false, left);
        if (moved < 0) break;
        if (moved == 0) { Thread.Sleep(50); continue; }
        var chunk = new byte[moved];
        Marshal.Copy(buf, chunk, 0, moved);
        got.AddRange(chunk);
      }
    } finally { Marshal.FreeHGlobal(buf); }
    return got.ToArray();
  }
}
"@

$queue = $null
if ($printerName) {
  # Windows' print service may be down, or not up yet at log-in. The printer's own commands need none:
  # that helper goes on (Get-WindowsQueues finds the printer by its USB port once the service is back).
  $server = $null
  $until = (Get-Date).AddSeconds($spoolerS)
  while (-not $server) {
    try { $server = New-Object System.Printing.LocalPrintServer }
    catch { if ($send -ne 'driver' -or (Get-Date) -ge $until) { break }; Start-Sleep -Seconds 1 }
  }
  if ($server) {
    try { $queue = $server.GetPrintQueue($printerName) }
    catch {
      if ($send -eq 'driver') { Stop-Starting ("Windows has no printer named '{0}'. Check the printer setting against Windows' Printers & scanners." -f $printerName) 2 }
      Say ("Windows has no printer named '{0}', so the helper can't see whether Windows is printing on it." -f $printerName)
    }
  } elseif ($send -eq 'driver') {
    Stop-Starting "Windows' print service (Print Spooler) isn't answering, and this helper prints through it. Restart this PC, then start the helper again." 2
  } else { Say "Windows' print service isn't answering, so the helper can't see yet whether Windows is printing on its printer." }
}

# --- the printer ------------------------------------------------------------------
function Get-QueueProblem {
  # What Windows says is wrong with the printer, in words, from its print queue as last
  # refreshed; '' when nothing.
  if ($queue.IsOffline -or $queue.IsNotAvailable) { return 'it is off or unplugged' }
  if ($queue.IsPaused) { return "its Windows print queue is paused" }
  if ($queue.IsOutOfPaper) { return 'it is out of tape' }
  if ($queue.IsPaperJammed -or $queue.HasPaperProblem) { return 'it reports a tape problem' }
  if ($queue.IsDoorOpened) { return 'its cover is open' }
  if ($queue.IsInError) { return ("it reports a problem ({0})" -f $queue.QueueStatus) }
  return ''
}

function Get-WaitingJobs($queue = $queue) {
  # How many jobs in the printer's Windows queue are still to print: never one Windows keeps
  # after printing it ("Keep printed documents") or is deleting, nor one just printed (the
  # review of Group 70b: they counted as waiting, and with kept documents the helper took no
  # job again).
  try {
    return @($queue.GetPrintJobInfoCollection() | Where-Object {
      -not ($_.IsCompleted -or $_.IsPrinted -or $_.IsDeleted -or $_.IsDeleting) }).Count
  } catch { return [int]$queue.NumberOfJobs }
}

function Get-PrinterProblem {
  # Why the printer can't take a job now, in words; '' when it can.
  $queue.Refresh()
  $problem = Get-QueueProblem
  if ($problem) { return $problem }
  $n = Get-WaitingJobs
  if ($n -gt 0) { return ("{0} other print job(s) are waiting in its Windows queue" -f $n) }
  return ''
}

function Get-HeldWhy($job) {
  # Why Windows holds a job, in words: what Windows says of the job, then of its printer, then
  # the jobs ahead of it; '' when Windows says nothing of why.
  if ($job.IsPaperOut) { return 'the printer is out of tape' }
  if ($job.IsOffline) { return 'the printer is off or unplugged' }
  if ($job.IsPaused) { return "the job is paused in Windows' print queue" }
  if ($job.IsUserInterventionRequired) { return 'Windows says the printer needs attention' }
  if ($job.IsBlocked) { return 'Windows says the job is blocked' }
  if ($job.IsInError) { return ("Windows reports a problem with the job ({0})" -f $job.JobStatus) }
  $problem = Get-QueueProblem
  if ($problem) { return ($problem -replace '^its ', "the printer's " -replace '^it ', 'the printer ') }
  $ahead = [int]$job.PositionInPrintQueue - 1
  if ($ahead -eq 1) { return "another print job is ahead of it in Windows' print queue" }
  if ($ahead -gt 1) { return ("{0} other print jobs are ahead of it in Windows' print queue" -f $ahead) }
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

function Wait-Printed([int]$jobId, $fccJob, [int]$before, [int]$total, [int]$count) {
  # Waits until Windows has sent the job (`count` labels) to the printer. Answers the report:
  # printed $true; $false when Windows printed none of it; $null when it may have printed some;
  # with words. While Windows prints it, FCC hears every progressEveryS seconds how far the FCC
  # job has got (the pages Windows says it printed, after `before` its earlier sizes printed, of
  # `total`). It never cancels the job by itself (Derek, 2026-12-17: "canceling a print that came
  # from windows might be a bad idea ... letting them know theres a pending print and let them
  # decide"). When Windows holds it (Windows says why; it hasn't moved on for heldAfterS, saying
  # nothing of why; or it has printed past slowAfterS and labelWaitS a label), FCC hears why at
  # once and every heldEveryS seconds after, and its print queue window shows it with a Cancel.
  # A person's Cancel there comes back as FCC's answer: the helper cancels the job in Windows'
  # print queue and reports how it ended. FCC refusing its word (the job is no longer the
  # helper's: a person said it printed, or printed it again) cancels it too. A person who
  # cancels it in Windows' print queue is heard as such, and a job that leaves the queue while
  # Windows held it, never seen printing, is one FCC asks about.
  $start = Get-Date
  $moved = $start                     # when Windows last showed the job going on
  $said = $start                      # when FCC last heard of it
  $seen = ''
  $printing = $false                  # Windows was seen printing it
  $held = ''                          # why Windows holds it, as the helper last said
  $wasHeld = $false                   # Windows held it at some point
  $deleting = $false                  # Windows was seen deleting it: cancelled in its print queue
  $labelWords = if ($count -eq 1) { 'one label' } else { "its $count labels" }
  while ($true) {
    try { $queue.Refresh() }
    catch { return @{ printed = $null; words = ("the helper lost sight of the job in Windows' print queue ({0})" -f $_.Exception.Message) } }
    $job = $null
    try { $job = $queue.GetJob($jobId); $job.Refresh() } catch { $job = $null }
    if ($job -and ($job.IsPrinted -or $job.IsCompleted)) { return @{ printed = $true } }
    if ($job -and $job.IsDeleting) { $deleting = $true }
    if (-not $job -or $job.IsDeleted) {
      # Gone from the queue: printed, unless Windows was seen deleting it, or it was holding it
      # and never seen printing it.
      if ($deleting -and $printing) { return @{ printed = $null; words = "the job was cancelled in Windows' print queue while Windows was printing it: some of its labels may have printed" } }
      if ($deleting) { return @{ printed = $false; words = "the job was cancelled in Windows' print queue before it printed" } }
      if ($wasHeld -and -not $printing) { return @{ printed = $null; words = "the job left Windows' print queue while Windows was holding it, and Windows didn't say it printed it: a person may have cancelled it there" } }
      return @{ printed = $true }
    }
    $pages = [int]$job.NumberOfPagesPrinted
    if ($job.IsPrinting -or $pages -gt 0) { $printing = $true }
    $now = Get-Date
    $state = '{0}|{1}|{2}' -f $job.IsPrinting, $job.IsSpooling, $pages
    if ($state -ne $seen) { $seen = $state; $moved = $now }
    $why = ''
    if (-not $deleting) {
      $why = Get-HeldWhy $job
      if (-not $why -and -not $job.IsPrinting -and ($now - $moved).TotalSeconds -ge $heldAfterS) {
        $why = if ($pages -gt 0) { ("Windows stopped printing it after {0} of {1}, and doesn't say why" -f $pages, $labelWords) } else { "Windows hasn't started printing it, and doesn't say why" }
      }
      if (-not $why -and ($now - $start).TotalSeconds -ge ($slowAfterS + $labelWaitS * $count)) {
        $why = ("Windows has been printing it for longer than {0} should take" -f $labelWords)
      }
    }
    if ($why) { $wasHeld = $true }
    $changed = $why -ne $held
    if ($changed) {
      $id = if ($fccJob) { $fccJob.id } else { $jobId }
      if ($why) { Say ("Job {0}: Windows is holding it: {1}. It prints once the printer is ready; to cancel it, press Cancel on it in FCC's print queue window, or cancel it in Windows' print queue." -f $id, $why) }
      else { Say ("Job {0}: Windows isn't holding it any more." -f $id) }
      $held = $why
    }
    $due = if ($why) { $heldEveryS } else { $progressEveryS }
    if ($fccJob -and ($changed -or ($now - $said).TotalSeconds -ge $due)) {
      $said = $now
      $heard = Send-Progress $fccJob ($before + $pages) $total $why
      if ($heard.cancel) { return (Stop-WindowsJob $job $printing 'you cancelled it in FCC') }
      if ($heard.stop) {
        try { $job.Cancel() } catch { }
        return @{ printed = $null; words = ("FCC stopped the job while Windows was printing it, so it was cancelled: {0}" -f $heard.stop) }
      }
      if ($heard.quiet) {
        Say ("Job {0}: FCC turned away the helper's word of how far it has got ({1}), so the helper sends no more of them and lets Windows finish it." -f $fccJob.id, $heard.quiet)
        $fccJob = $null
      }
    }
    Start-Sleep -Milliseconds 500
  }
}

function Stop-WindowsJob($job, [bool]$printing, [string]$why) {
  # Cancels a job in Windows' print queue because a person asked (`why`), and answers its report.
  try { $job.Cancel() }
  catch { return @{ printed = $null; words = ("{0}, but Windows didn't let the helper cancel it in its print queue ({1}): it may still print, so check there" -f $why, $_.Exception.GetBaseException().Message) } }
  if ($printing) { return @{ printed = $null; words = ("{0} while Windows was printing it, so the helper cancelled it in Windows' print queue: some of its labels may have printed" -f $why) } }
  return @{ printed = $false; words = ("{0}, so the helper cancelled it in Windows' print queue before it printed" -f $why) }
}

function Stop-Labels([int]$before, [int]$total, [string]$why) {
  # The report of a job that stopped before Windows took one of its label sizes: nothing
  # printed, or its earlier sizes did.
  if ($before -gt 0) { return @{ printed = $null; words = ("{0}, after {1} of its {2} labels printed" -f $why, $before, $total) } }
  return @{ printed = $false; words = $why }
}

function Send-Labels($job, $labels) {
  # Prints a job's labels, each its own page, through the printer's Windows driver. Answers the
  # report, as Send-Commands does: printed $true when Windows says they printed; $false when
  # none did; $null when some may have; with words. A dry run stops before the printer.
  $labels = @($labels)
  $total = $labels.Count
  $before = 0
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
      if ($problem) { return (Stop-Labels $before $total $problem) }
      if ($DryRun) {
        Say ("Dry run: {0} label(s) of {1} dots read, and the driver's page fits them." -f $pages.Count, $first.length_dots)
        continue
      }
      $dc = [FccLabelGdi]::CreateDCW('WINSPOOL', $printerName, $null, $hdm)
      if ($dc -eq [IntPtr]::Zero) { return (Stop-Labels $before $total "the driver didn't open a page to print on") }
      try {
        $di = New-Object FccLabelGdi+DOCINFOW
        $di.cbSize = [System.Runtime.InteropServices.Marshal]::SizeOf([type][FccLabelGdi+DOCINFOW])
        $di.lpszDocName = ("FCC labels {0} (try {1})" -f $job.id, $job.attempt)
        $jobId = [FccLabelGdi]::StartDocW($dc, [ref]$di)
        if ($jobId -le 0) { return (Stop-Labels $before $total "Windows didn't start the print job") }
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
          return (Stop-Labels $before $total ("Windows refused the job ({0})" -f $_.Exception.Message))
        } finally {
          if (-not $ok) { [void][FccLabelGdi]::AbortDoc($dc) }
        }
      } finally { [void][FccLabelGdi]::DeleteDC($dc) }
    } finally { [System.Runtime.InteropServices.Marshal]::FreeHGlobal($hdm) }
    if ($DryRun) { continue }
    $result = Wait-Printed $jobId $job $before $total $g.Count
    if ($result.printed -ne $true) {
      if ($before -gt 0 -and $result.printed -eq $false) { return (Stop-Labels $before $total $result.words) }
      return $result
    }
    $before += $g.Count
  }
  if ($DryRun) { return @{ printed = $false; words = 'a dry run of the helper, so nothing was printed' } }
  return @{ printed = $true }
}

# --- the printer's own commands ("send": "commands") ----------------------------------
$statusRequest = New-Object byte[] 105      # invalidate (100 zeros), initialize (ESC @), ESC i S
$statusRequest[100] = 0x1B; $statusRequest[101] = 0x40
$statusRequest[102] = 0x1B; $statusRequest[103] = 0x69; $statusRequest[104] = 0x53
$usbPath = ''
$notThere = 'no Brother label printer is on and plugged into this PC by USB'
# What Windows wrote down of each USB printer as it was plugged in, and of each of its own printers.
$usbKey = 'HKLM:\SYSTEM\CurrentControlSet\Control\DeviceClasses\{28d78fad-5a12-11d1-ae5b-0000f803a8c2}'
$printersKey = 'HKLM:\SYSTEM\CurrentControlSet\Control\Print\Printers'
$portQueues = @{}      # a printer in Windows, by its name, open to look at its jobs

function ConvertTo-Hex([byte[]]$bytes) {
  return (($bytes | ForEach-Object { $_.ToString('x2') }) -join '')
}

function Get-UsbFacts([string]$path) {
  # What Windows knows of a USB printer: the name it gave itself ("BrotherPT-P710BT") and the port
  # Windows prints to it by ("USB002"), '' for what isn't there. Nothing is sent to it to learn it.
  $facts = @{ name = ''; port = '' }
  try {
    $k = Get-ItemProperty -LiteralPath ($usbKey + '\' + $path.Replace('\\?\', '##?#') + '\#\Device Parameters') -ErrorAction Stop
    $facts.name = [string]$k.'Port Description'
    if ($k.'Base Name' -and $null -ne $k.'Port Number') { $facts.port = '{0}{1:d3}' -f $k.'Base Name', [int]$k.'Port Number' }
  } catch { }
  return $facts
}

function Get-LabelPrinters {
  # The device paths of the Brother label printers that are on and plugged in, or of what the
  # usb_device setting names. Any other Brother printer (a laser, say) is left alone: these are a
  # label printer's own commands. A test's helper (tests/test_label_tray_70e.py) never reaches one.
  if ($env:FCC_LABEL_HELPER_UNSEEN -eq '1') { return }
  foreach ($path in [FccUsbPrint]::Paths()) {
    if ($path -notmatch 'vid_04f9') { continue }
    if ($usbDevice) { if ($path.IndexOf($usbDevice, [StringComparison]::OrdinalIgnoreCase) -ge 0) { $path }; continue }
    $name = (Get-UsbFacts $path).name
    if ($name -match '^Brother\s*PT-' -or (-not $name -and $path -match 'pid_20af')) { $path }      # 20af: the PT-P710BT
  }
}

function Open-WindowsQueue([string]$name) { return (New-Object System.Printing.LocalPrintServer).GetPrintQueue($name) }

function Get-WindowsQueues {
  # The label printer's own printers in Windows, open to look at their jobs: the one the settings name,
  # else each that prints to its USB port.
  if ($queue) { return $queue }
  $there = @(Get-LabelPrinters)
  if ($there.Count -ne 1) { return }
  $port = (Get-UsbFacts $there[0]).port
  if (-not $port) { return }
  foreach ($k in @(Get-ChildItem -LiteralPath $printersKey -ErrorAction SilentlyContinue)) {
    if (@(([string]$k.GetValue('Port')) -split '\s*,\s*') -notcontains $port) { continue }
    try {
      if (-not $portQueues[$k.PSChildName]) { $portQueues[$k.PSChildName] = Open-WindowsQueue $k.PSChildName }
      $portQueues[$k.PSChildName]
    } catch { }      # a printer Windows can't open has no jobs to wait for
  }
}

function Get-QueueBusy {
  # Windows printing on the same printer, in words; '' when nothing of it waits.
  $n = 0
  foreach ($q in @(Get-WindowsQueues)) {
    try { $q.Refresh(); $n += Get-WaitingJobs $q } catch { $portQueues.Clear() }      # taken off Windows meanwhile
  }
  if ($n -gt 0) { return ("{0} print job(s) are waiting in its Windows queue" -f $n) }
  return ''
}

function Open-UsbPrinter {
  # The printer's USB device, opened; throws with why not, in words that follow "the printer
  # isn't ready:".
  $paths = @(Get-LabelPrinters)
  if ($paths.Count -eq 0) { throw $notThere }
  if ($paths.Count -gt 1) {
    $how = $(if ($files) { "unplug the others, or use a manual set-up for each one (the helper's README says how)" }
      else { "name the one to use in the usb_device setting, by any part of its device path that the others' don't share: {0}" -f ($paths -join '; ') })
    throw ("{0} Brother label printers are plugged in: {1}" -f $paths.Count, $how)
  }
  $script:usbPath = $paths[0]
  try { return [FccUsbPrint]::Open($paths[0]) }
  catch { throw ("Windows didn't let the helper open it ({0})" -f $_.Exception.GetBaseException().Message) }
}

function Read-PrinterStatus($h) {
  # The printer's reply to a status request (Brother's Raster Command Reference, 4.4): its 32
  # bytes, or $null when it didn't answer. A notice left from an earlier job is skipped.
  if ([FccUsbPrint]::Write($h, $statusRequest, 5000) -lt $statusRequest.Length) { return $null }
  for ($i = 0; $i -lt 5; $i++) {
    $r = [FccUsbPrint]::Read($h, 32, 3000)
    if ($r.Length -lt 32) { return $null }
    if ($r[18] -eq 0) { return ,$r }
  }
  return $null
}

function Send-Progress($job, [int]$printed, [int]$of, [string]$held = '', $pages = $null, $printing = $null) {
  # Tells FCC how far a job the helper is printing has got, and why Windows is holding it ('' when
  # it isn't), so a long job never turns unsure while it prints, and the print queue window's job
  # list shows it. Given `pages` (a job sent a picture at a time, Group 70b.7), it also says which
  # labels are out of the printer, cut (`pages`, every one so far), and the one it has printed or
  # is printing that isn't out yet (`printing`, or $null).
  # Answers a hashtable, never a list: `answered` ($true when FCC answered); `has_todo` and `todo`
  # (the labels FCC still wants printed, a List[int], when its answer gives them); `cancel` ($true
  # when a person cancelled the job in FCC: the helper stops it, and reports how it ended);
  # `stop` (FCC's words when it says the job is no longer the helper's: not_taken, a person said
  # it printed or printed it again; old_attempt, an earlier try's word: the helper sends no more
  # of it); `quiet` (FCC's words for any other refusal, its token made again, say: the helper
  # sends no more words of how far it has got, and lets the job finish; the review of Group 70b:
  # any refusal cancelled the Windows job). FCC not answering is no refusal: the printing goes on.
  $heard = @{ answered = $false; has_todo = $false; todo = $null; cancel = $false; stop = ''; quiet = '' }
  if ($held) { Set-Stand 'look' 'Windows is holding the labels' ("{0}. They print once it lets them go, or cancel them in FCC's print queue." -f ($held.Substring(0, 1).ToUpper() + $held.Substring(1))) }
  elseif ($of -gt 0) { Set-Stand 'print' 'Printing' ("Label {0} of {1}{2}" -f [Math]::Min($printed + 1, $of), $of, $(if ($script:jobNames) { ": $script:jobNames" } else { '' })) }
  if (-not $job) { return $heard }
  $body = @{ attempt = $job.attempt; printed = $printed; of = $of; held = $held }
  if ($null -ne $pages) {
    $body.pages = @($pages)
    $body.printing = $printing
  }
  $answer = $null
  try { $answer = Invoke-Fcc ("/api/label_jobs/{0}/progress" -f $job.id) $body 5 }
  catch {
    $words = [string]$_
    if ($words -like "FCC didn't answer*") { return $heard }
    if (@('not_taken', 'old_attempt') -contains $script:fccError) { $heard.stop = $words; return $heard }
    $heard.quiet = $words
    return $heard
  }
  $heard.answered = $true
  if ($null -eq $answer) { return $heard }
  if ($answer.cancel -eq $true) { $heard.cancel = $true }
  # The labels FCC still wants, when its answer gives them (a list, even of one; null or no
  # todo at all leaves the helper's own list as it is). A number FCC can't have meant is left out.
  $given = $answer.PSObject.Properties['todo']
  if ($null -ne $given -and $null -ne $given.Value) {
    $list = New-Object 'System.Collections.Generic.List[int]'
    foreach ($t in @($given.Value)) {
      $i = 0
      if ($null -ne $t -and [int]::TryParse([string]$t, [ref]$i)) { $list.Add($i) }
    }
    $heard.has_todo = $true
    $heard.todo = $list
  }
  return $heard
}

function Send-Commands($h, $answer) {
  # Sends a job's commands one label at a time, as Brother's manual does (its Raster Command
  # Reference, 5.4, buffered printing over USB): a label's commands (`raster_pages`, one piece
  # a label, the first opening the job), then the printer's word that it printed it (status
  # type 01) and is waiting to receive again (a phase change, type 06, to phase type 00), then
  # the next label. Every word the printer says starts the wait again. Written all at once, a
  # job of four printed all four on 2026-12-17, but the helper heard the printer say only two
  # had. After each label but the last, FCC hears how far the job has got. Answers the report:
  # printed $true; $false when nothing printed; $null when FCC can't tell; with words, and the
  # printer's status when it stopped with an error (type 02).
  # An FCC that sends each label's page without its print command (`raster_bodies`, Group 70b.7,
  # told by its presence, never by what it holds) gets them a picture at a time, asked about
  # after each (Send-Pictures); an older FCC's `raster_pages` are sent as below, unchanged.
  $script:picturesJob = $false
  $script:closing = $false
  $script:out = New-Object 'System.Collections.Generic.List[int]'
  $script:flight = $null
  $script:todo = New-Object 'System.Collections.Generic.List[int]'
  $script:written = New-Object 'System.Collections.Generic.List[int]'
  $script:stopReason = ''
  if ($null -ne $answer -and $null -ne $answer.PSObject.Properties['raster_bodies']) { return (Send-Pictures $h $answer) }
  $job = $answer.job
  if (-not $answer.raster_pages) {
    return @{ printed = $false; words = "FCC sent the job without the printer's own commands, so nothing was printed" }
  }
  $pages = @(@($answer.raster_pages) | ForEach-Object { ,[Convert]::FromBase64String([string]$_) })
  $count = $pages.Count
  if ($DryRun) {
    $bytes = 0
    foreach ($p in $pages) { $bytes += $p.Length }
    Say ("Dry run: {0} label(s) as {1} bytes of the printer's own commands, not sent." -f $count, $bytes)
    return @{ printed = $false; words = 'a dry run of the helper, so nothing was printed' }
  }
  $done = 0
  for ($i = 0; $i -lt $count; $i++) {
    $data = $pages[$i]
    $sent = [FccUsbPrint]::Write($h, $data, 30000)
    if ($sent -lt $data.Length) {
      if ($i -eq 0 -and $sent -eq 0) { return @{ printed = $false; words = 'the printer took none of the job, so nothing was printed' } }
      return @{ printed = $null; words = ("the printer stopped taking label {0} of {1} part-way, after printing {2}" -f ($i + 1), $count, $done) }
    }
    $printedIt = $false
    $until = (Get-Date).AddSeconds($labelWaitS)
    while ((Get-Date) -lt $until) {
      $r = [FccUsbPrint]::Read($h, 32, 1000)
      if ($r.Length -lt 32) { continue }
      $until = (Get-Date).AddSeconds($(if ($printedIt) { $readyWaitS } else { $labelWaitS }))
      if ($r[18] -eq 1) {
        # Printing completed: the label printed, whatever else the status says (the review of
        # Group 70b: an error bit on it read as nothing printed). The job goes on only once the
        # printer says it is waiting to receive again, the last label too, so nothing is sent
        # while it still feeds and cuts (or readyWaitS passes).
        if (-not $printedIt) {
          $printedIt = $true
          $done++
          if ($i -lt $count - 1) {
            $heard = Send-Progress $job $done $count
            if ($heard.stop) { return @{ printed = $null; words = ("FCC stopped the job after {0} of {1} labels printed: {2}" -f $done, $count, $heard.stop) } }
            if ($heard.cancel) { return @{ printed = $null; words = ("you cancelled it in FCC after {0} of {1} labels printed, so the helper sent no more" -f $done, $count) } }
            if ($heard.quiet) {
              Say ("Job {0}: FCC turned away the helper's word of how far it has got ({1}), so the helper sends no more of them and prints the rest." -f $job.id, $heard.quiet)
              $job = $null
            }
          }
        }
        $until = (Get-Date).AddSeconds($readyWaitS)
        continue
      }
      if ($printedIt -and $r[18] -eq 6 -and $r[19] -eq 0) { break }      # waiting to receive: the next label
      if ($r[18] -eq 2 -or $r[8] -ne 0 -or $r[9] -ne 0) {
        if ($done -eq $count) { break }                                  # after the last label printed
        $hex = ConvertTo-Hex $r
        if ($done -eq 0) { return @{ printed = $false; words = 'it stopped before a label printed'; printer_status = $hex } }
        return @{ printed = $null; words = ("it stopped after printing {0} of {1} labels" -f $done, $count); printer_status = $hex }
      }
      if ($r[18] -eq 4) {
        if ($done -eq $count) { break }
        if ($done -eq 0) { return @{ printed = $false; words = 'the printer was turned off before a label printed' } }
        return @{ printed = $null; words = ("the printer was turned off after printing {0} of {1} labels" -f $done, $count) }
      }
    }
    if (-not $printedIt) {
      $earlier = if ($done) { (" (the {0} before it printed)" -f $done) } else { '' }
      return @{ printed = $null; words = ("the printer took label {0} of {1} and didn't say it printed it{2}" -f ($i + 1), $count, $earlier) }
    }
  }
  return @{ printed = $true }
}

# --- a picture at a time (Group 70b.7) ------------------------------------------------
# The job Send-Pictures is sending: the labels out of the printer, cut ($out); the one it has
# printed or is printing that isn't out yet ($flight); the labels still to send ($todo); the
# labels sent whole ($written: FCC hears them as `sent`, so it knows which may have come out
# unheard), each by its place in the job's pictures; and why it sent no more of what FCC
# wanted ($stopReason). The report reads them when the helper couldn't finish a job.
$picturesJob = $false
$closing = $false
$out = New-Object 'System.Collections.Generic.List[int]'
$flight = $null
$todo = New-Object 'System.Collections.Generic.List[int]'
$written = New-Object 'System.Collections.Generic.List[int]'
$stopReason = ''

function Add-PicturesOut($pages) {
  # These labels are out of the printer, cut.
  foreach ($p in @($pages)) {
    if ($null -ne $p -and -not $script:out.Contains([int]$p)) { $script:out.Add([int]$p) }
  }
  $script:out.Sort()
}

function Update-PicturesFlight($written) {
  # The label the printer has printed or is printing that isn't out yet: the oldest one sent and
  # not out, or $null.
  $script:flight = $null
  foreach ($w in $written) {
    if (-not $script:out.Contains($w)) { $script:flight = $w; return }
  }
}

function Get-PicturesResult($Printed, [string]$Words = '', [string]$Status = '', [string]$Stopped = '',
    [string]$Close = '', [int]$Done = 0, [int]$Of = 0, [int]$Count = 0) {
  # The report of a job sent a picture at a time: printed, the labels out (pages), the one not
  # out yet (printing), the labels sent whole (sent), why the helper sent no more of what FCC
  # wanted (stopped), how its closing page went (close), words and the printer's status. Done,
  # of and count are for the helper's own words: the labels the printer said it printed, the
  # labels FCC wanted, and the job's pictures.
  $r = @{ printed = $Printed; pages = @($script:out); printing = $script:flight; sent = @($script:written);
          done = $Done; of = $Of; count = $Count }
  if ($Words) { $r.words = $Words }
  if ($Status) { $r.printer_status = $Status }
  if ($Stopped) { $r.stopped = $Stopped }
  if ($Close) { $r.close = $Close }
  return $r
}

function Send-Pictures($h, $answer) {
  # Sends a job a picture at a time, for an FCC that sends each label's page without its print
  # command (`raster_bodies`, Group 70b.7): the job's opening (`raster_open`) and its first page,
  # then the printer's word that it printed it, then FCC's word of which labels it still wants
  # (a copy a person took off the print queue, or lowered, is left out; after a Cancel it wants
  # none), then the next page. The helper ends each page with its print command: FF, "more to
  # come", when another follows; Control-Z after the last, which the printer feeds out and cuts.
  # A page sent with FF stays in the printer, uncut, until the next page prints (Brother's flow
  # charts), so a label is out of the printer, cut, only once the next page's printing starts
  # (status 06, phase 01, phase number 0), or, for the job's last page and for the closing page
  # after it, once the printer has said it printed it (01) and is waiting to receive again (06,
  # phase 00, phase number 0: phase number 1 is a feed, not that): a closing page fed and cut
  # said it printed before its feed had cut the label before it (the review of Group 70b.7). A printing
  # completed that carries an error bit makes nothing out by itself. When FCC wants nothing more
  # after a page sent with FF, the helper ends the job with FCC's closing page (`raster_close`), a
  # blank one with Control-Z, which carries that label past the cutter to be cut off. After an error nothing
  # more is sent (the printer has cleared what it held). FCC hears after each label which labels
  # are out and which one isn't yet, so each copy leaves its print queue as it comes out.
  # Answers the report: printed $true when every label FCC still wanted is out; $false when none
  # printed; $null otherwise (FCC then asks the person); with pages and printing, stopped (cancel,
  # fcc or error: why the helper sent no more of what FCC wanted), close (ok, error, off or
  # silent: how its closing page went), words, and the printer's status when it stopped with an
  # error.
  $script:picturesJob = $true
  $job = $answer.job
  $bodies = @(@($answer.raster_bodies) | Where-Object { $null -ne $_ } | ForEach-Object { ,[Convert]::FromBase64String([string]$_) })
  $count = $bodies.Count
  if ($count -eq 0 -or -not $answer.raster_open -or -not $answer.raster_close) {
    return (Get-PicturesResult -Printed $false -Words "FCC sent the job without the printer's own commands, so nothing was printed" -Count $count)
  }
  $open = [Convert]::FromBase64String([string]$answer.raster_open)
  $close = [Convert]::FromBase64String([string]$answer.raster_close)
  if ($DryRun) {
    $bytes = $open.Length + $count
    foreach ($b in $bodies) { $bytes += $b.Length }
    Say ("Dry run: {0} label(s) as {1} bytes of the printer's own commands, not sent." -f $count, $bytes)
    return (Get-PicturesResult -Printed $false -Words 'a dry run of the helper, so nothing was printed' -Count $count)
  }
  for ($i = 0; $i -lt $count; $i++) { $script:todo.Add($i) }
  $script:written = New-Object 'System.Collections.Generic.List[int]'
  $written = $script:written   # the pages sent whole, in order (the report's `sent`)
  $script:stopReason = ''
  $wordJob = $job          # $null once FCC is to hear no more words of this job
  $done = 0                # labels the printer said it printed
  $planned = $count        # labels FCC still wanted: sent, or still to send
  $stopped = ''            # why the helper sent no more of what FCC wanted: cancel or fcc
  $stopWords = ''
  while ($true) {
    $k = $script:todo[0]
    $end = if ($script:todo.Count -gt 1) { 0x0C } else { 0x1A }
    $ms = New-Object System.IO.MemoryStream
    if ($written.Count -eq 0) { $ms.Write($open, 0, $open.Length) }
    $page = [byte[]]$bodies[$k]
    $ms.Write($page, 0, $page.Length)
    $ms.WriteByte([byte]$end)
    $data = $ms.ToArray()
    $sent = [FccUsbPrint]::Write($h, $data, 30000)
    if ($sent -lt $data.Length) {
      if ($written.Count -eq 0 -and $sent -eq 0) {
        return (Get-PicturesResult -Printed $false -Words 'the printer took none of the job, so nothing was printed' -Done $done -Of $planned -Count $count)
      }
      return (Get-PicturesResult -Printed $null -Words ("the printer stopped taking label {0} of {1} part-way, after printing {2}" -f ($k + 1), $count, $done) -Done $done -Of $planned -Count $count)
    }
    $written.Add($k)
    [void]$script:todo.Remove($k)
    Update-PicturesFlight $written
    # The page's words: its printing, printing completed (01), then waiting to receive. Every
    # word starts the wait again: labelWaitS for its printing completed, then readyWaitS for its
    # ready (a page sent with FF: the next page's printing tells whether it came out), or
    # labelWaitS for the job's last page, whose ready is what says it is out.
    $after = if ($end -eq 0x1A) { $labelWaitS } else { $readyWaitS }
    $printedIt = $false
    $ready = $false
    $until = (Get-Date).AddSeconds($labelWaitS)
    while ((Get-Date) -lt $until) {
      $r = [FccUsbPrint]::Read($h, 32, 1000)
      if ($r.Length -lt 32) { continue }
      $until = (Get-Date).AddSeconds($(if ($printedIt) { $after } else { $labelWaitS }))
      $clean = $r[8] -eq 0 -and $r[9] -eq 0
      $phase0 = $r[20] -eq 0 -and $r[21] -eq 0
      if ($r[18] -eq 1) {
        # Printing completed: the label printed, whatever else the status says, and the job goes
        # on. A clean one also says the pages before it are out (its printing started). FCC
        # hears how far the job has got, and says which labels it still wants.
        if (-not $printedIt) {
          $printedIt = $true
          $done++
          if ($clean) { Add-PicturesOut @($written | Where-Object { $_ -ne $k }) }
          Update-PicturesFlight $written
          if ($wordJob) {
            $n = $script:out.Count
            if ($null -ne $script:flight) { $n++ }
            $heard = Send-Progress $wordJob $n $count '' $script:out $script:flight
            $left = $script:todo.Count -gt 0
            if ($heard.cancel) {
              if ($left) { $stopped = 'cancel'; $script:stopReason = 'cancel' }
              $script:todo.Clear()
            } elseif ($heard.stop) {
              if ($left) { $stopped = 'fcc'; $stopWords = $heard.stop; $script:stopReason = 'fcc' }
              $script:todo.Clear()
              $wordJob = $null
            } elseif ($heard.quiet) {
              Say ("Job {0}: FCC turned away the helper's word of how far it has got ({1}), so the helper sends no more of them and prints the rest." -f $job.id, $heard.quiet)
              $wordJob = $null
            } elseif ($heard.has_todo) {
              # Only labels the helper still had to send: it never sends one twice, nor one it
              # left out before.
              $keep = New-Object 'System.Collections.Generic.List[int]'
              foreach ($t in $heard.todo) {
                if ($script:todo.Contains($t) -and -not $keep.Contains($t)) { $keep.Add($t) }
              }
              $keep.Sort()
              $script:todo = $keep
              $planned = $written.Count + $script:todo.Count
            }
          }
        }
        $until = (Get-Date).AddSeconds($after)
        continue
      }
      if ($printedIt -and $r[18] -eq 6 -and $r[19] -eq 0 -and $phase0) { $ready = $true; break }
      if ($r[18] -eq 6 -and $r[19] -eq 1 -and $phase0 -and $clean) {
        # Its printing started: the pages before it, sent with FF, are out.
        Add-PicturesOut @($written | Where-Object { $_ -ne $k })
        Update-PicturesFlight $written
        continue
      }
      if ($r[18] -eq 2 -or -not $clean -or $r[18] -eq 4) {
        # An error, or the printer turned off: nothing more is sent, and no closing page.
        $off = $r[18] -eq 4 -and $clean
        if (-not $stopped -and ($script:todo.Count -gt 0 -or -not $printedIt)) { $stopped = 'error' }
        $hex = if ($off) { '' } else { ConvertTo-Hex $r }
        if ($done -eq 0) {
          $words = if ($off) { 'the printer was turned off before a label printed' } else { 'it stopped before a label printed' }
          return (Get-PicturesResult -Printed $false -Words $words -Status $hex -Stopped $stopped -Done $done -Of $planned -Count $count)
        }
        $words = if ($off) { ("the printer was turned off after printing {0} of {1} labels" -f $done, $planned) } else { ("it stopped after printing {0} of {1} labels" -f $done, $planned) }
        return (Get-PicturesResult -Printed $null -Words $words -Status $hex -Stopped $stopped -Done $done -Of $planned -Count $count)
      }
    }
    if (-not $printedIt) {
      $earlier = if ($done) { (" (the {0} before it printed)" -f $done) } else { '' }
      return (Get-PicturesResult -Printed $null -Words ("the printer took label {0} of {1} and didn't say it printed it{2}" -f ($k + 1), $count, $earlier) -Done $done -Of $planned -Count $count)
    }
    if ($end -eq 0x1A) {
      # The job's last page: out once the printer is waiting to receive again.
      if (-not $ready) {
        return (Get-PicturesResult -Printed $null -Words ("the printer printed label {0} of {1} but didn't say it came out" -f ($k + 1), $count) -Done $done -Of $planned -Count $count)
      }
      Add-PicturesOut $written
      Update-PicturesFlight $written
      $p = if ($stopped) { $null } else { $true }
      return (Get-PicturesResult -Printed $p -Done $done -Of $planned -Count $count)
    }
    if ($script:todo.Count -gt 0) { continue }
    # FCC wants nothing more, and the last page went with FF: the closing page carries that label
    # past the cutter, which cuts it off. The label is out once the printer is waiting to receive
    # again after it (a closing page fed and cut said it printed before the feed had reached the
    # cutter: the review of Group 70b.7). It is never counted as a label, and FCC hears no word of it.
    $script:closing = $true
    $closeHow = ''
    $hex = ''
    $sent = [FccUsbPrint]::Write($h, $close, 30000)
    if ($sent -lt $close.Length) { $closeHow = 'silent' }
    else {
      $closePrinted = $false
      $until = (Get-Date).AddSeconds($labelWaitS)
      while ((Get-Date) -lt $until) {
        $r = [FccUsbPrint]::Read($h, 32, 1000)
        if ($r.Length -lt 32) { continue }
        $until = (Get-Date).AddSeconds($labelWaitS)
        $clean = $r[8] -eq 0 -and $r[9] -eq 0
        $phase0 = $r[20] -eq 0 -and $r[21] -eq 0
        if ($r[18] -eq 1) {
          $closePrinted = $true
          continue
        }
        if ($closePrinted -and $r[18] -eq 6 -and $r[19] -eq 0 -and $phase0) {
          Add-PicturesOut $written
          Update-PicturesFlight $written
          $closeHow = 'ok'
          break
        }
        if ($r[18] -eq 2 -or -not $clean) { $closeHow = 'error'; $hex = ConvertTo-Hex $r; break }
        if ($r[18] -eq 4) { $closeHow = 'off'; break }
      }
      if (-not $closeHow) { $closeHow = 'silent' }
    }
    $script:closing = $false
    $words = ''
    if ($stopped -eq 'cancel') { $words = ("you cancelled it in FCC after {0} of {1} labels printed, so the helper sent no more" -f $done, $planned) }
    elseif ($stopped -eq 'fcc') { $words = ("FCC stopped the job after {0} of {1} labels printed: {2}" -f $done, $planned, $stopWords) }
    if ($closeHow -ne 'ok' -and $null -ne $script:flight) {
      $how = "the printer didn't say it fed out the last label it printed"
      if ($closeHow -eq 'error') { $how = 'the printer reported a problem before it fed out the last label it printed' }
      if ($closeHow -eq 'off') { $how = 'the printer was turned off before it fed out the last label it printed' }
      $words = if ($words) { ("{0}, and {1}" -f $words, $how) } else { $how }
    }
    $p = if (-not $stopped -and $null -eq $script:flight) { $true } else { $null }
    return (Get-PicturesResult -Printed $p -Words $words -Status $hex -Stopped $stopped -Close $closeHow -Done $done -Of $planned -Count $count)
  }
}

# --- FCC --------------------------------------------------------------------------
function Invoke-Fcc([string]$path, $body, [int]$timeoutS = 60) {
  # FCC's answer as an object, or throws with FCC's own words when it refused; the refusal's
  # code (FCC's `error`) is left in $script:fccError. An answer FCC gives while it can't read
  # its own files for a moment (HTTP 503) is no refusal: its words start "FCC didn't answer
  # just now", as when FCC is down, so a report waits to be sent again.
  $script:fccError = ''
  $json = ($body | ConvertTo-Json -Compress -Depth 5)
  try {
    $got = Invoke-RestMethod -Method Post -Uri ($fcc + $path) -Headers @{ Authorization = "Bearer $token" } `
      -ContentType 'application/json; charset=utf-8' -Body ([System.Text.Encoding]::UTF8.GetBytes($json)) -TimeoutSec $timeoutS
    Set-FccHeard $true
    return $got
  } catch {
    $words = $null
    $code = ''
    if ($_.ErrorDetails -and $_.ErrorDetails.Message) {
      try { $o = ($_.ErrorDetails.Message | ConvertFrom-Json); $words = $o.msg; $code = [string]$o.error } catch { }
    }
    $status = 0
    try { $status = [int]$_.Exception.Response.StatusCode } catch { }
    if ($words -and $status -eq 503) { $words = ("FCC didn't answer just now: {0}" -f $words) }
    if (-not $words) { $words = ("FCC didn't answer at {0} ({1})" -f $fcc, $_.Exception.Message) }
    $script:fccError = $code
    Set-FccHeard ($words -notlike "FCC didn't answer*")
    throw $words
  }
}

$pendingReports = New-Object System.Collections.ArrayList   # reports FCC hasn't heard yet
$settleUntil = [DateTime]::MinValue                         # no status request before this
$askFirst = $true                                           # FCC before the printer (Invoke-CommandsRound)

function Send-Reports([int]$seconds = 60) {
  while ($pendingReports.Count -gt 0) {
    $r = $pendingReports[0]
    try { [void](Invoke-Fcc ("/api/label_jobs/{0}/report" -f $r.id) $r.body $seconds) }
    catch {
      $words = [string]$_
      if ($words -like "FCC didn't answer*") { return $false }                 # try again later
      Say ("FCC didn't take the report of job {0}: {1}" -f $r.id, $words)       # refused: drop it
    }
    $pendingReports.RemoveAt(0)
  }
  return $true
}

function Add-Report($job, $result) {
  # Keeps a job's report until FCC hears it, and says how the job went, as FCC settles it. A job
  # sent a picture at a time (Group 70b.7) also tells FCC which labels are out of the printer
  # (pages), the one that isn't out yet (printing), why the helper sent no more of what FCC
  # wanted (stopped) and how its closing page went (close).
  $body = @{ attempt = $job.attempt; printed = $result.printed }
  if ($result.words) { $body.words = $result.words }
  if ($result.printer_status) { $body.printer_status = $result.printer_status }
  # A hashtable's own keys, read by index: done, of and count are its keys, never its size.
  $pictures = $result -is [hashtable] -and $result.ContainsKey('pages')
  if ($pictures) {
    $body.pages = @($result.pages)
    $body.printing = $result.printing
    if ($result.ContainsKey('sent')) { $body.sent = @($result.sent) }
    if ($result.stopped) { $body.stopped = $result.stopped }
    if ($result.close) { $body.close = $result.close }
  }
  [void]$pendingReports.Add(@{ id = $job.id; body = $body })
  $inside = ''
  if ($result.close -ne 'ok' -and $null -ne $result.printing -and ($result.close -or $result.stopped)) {
    $inside = ' Its last label may still be inside the printer, uncut: open the cover and take it out.'
  }
  if ($result.stopped -eq 'cancel' -and $null -eq $result['done']) {
    Say ("Job {0}: cancelled in FCC, and the helper lost the printer before the job ended ({1}).{2}" -f $job.id, $result.words, $inside)
  }
  elseif ($result.stopped -eq 'cancel') { Say ("Job {0}: cancelled in FCC after {1} of its {2} labels printed.{3}" -f $job.id, $result['done'], $result['of'], $inside) }
  elseif ($result.stopped -eq 'fcc') { Say ("Job {0}: FCC no longer wanted the rest of it ({1}).{2}" -f $job.id, $result.words, $inside) }
  elseif ($result.printed -eq $false) { Say ("Job {0} didn't print: {1}." -f $job.id, $result.words) }
  elseif ($result.stopped -eq 'error') { Say ("Job {0}: the printer stopped it ({1})." -f $job.id, $result.words) }
  elseif ($null -eq $result.printed) { Say ("Job {0}: the helper can't tell whether it printed ({1}), so FCC asks you.{2}" -f $job.id, $result.words, $inside) }
  elseif ($pictures -and @($result.pages).Count -lt [int]$result['count']) {
    Say ("Job {0} printed {1} of its {2} labels: FCC no longer wanted the others." -f $job.id, @($result.pages).Count, $result['count'])
  }
  else { Say ("Job {0} printed." -f $job.id) }
  [void](Send-Reports)
}

function Get-PrinterWords([string]$name) {
  # A label printer as a sentence names it: "The Computer room label printer", "Ann's printer".
  $n = $name.Trim()
  if (-not $n) { return 'The label printer' }
  $the = if ($n -match "^(the|my|our|your)\b|['\u2019]s\b") { '' } else { 'The ' }
  return ($the + $n + $(if ($n -match '\bprinter\b') { '' } else { ' label printer' }))
}

function Get-NotReady([string]$why) {
  # How the helper stands while the printer can't print (Set-Stand's words): one switched off is
  # nothing to worry about, and neither is Windows printing on it; anything else needs a person.
  if ($why -eq $notThere -or $why -eq 'it is off or unplugged') {
    return @('off', 'The label printer is off', "Turn it on, and check its USB cable. Labels wait in FCC until it's on.", "The label printer is off. Labels wait in FCC until it's on.")
  }
  if ($why -match 'print job\(s\) are waiting in its Windows queue') {
    return @('off', 'Windows is printing on it', "The labels wait until Windows has finished. If nothing prints, look at the printer's own print queue in Windows.", 'Windows is printing on the label printer, so the labels wait.')
  }
  $words = $why.Trim()
  if ($words) { $words = $words.Substring(0, 1).ToUpper() + $words.Substring(1) }
  if ($words -and $words -notmatch '[.!?]$') { $words += '.' }
  return @('look', 'The label printer needs a look', $words, ("The label printer needs a look: {0}" -f $words))
}

function Get-Ready([string]$name, [string]$how) {
  return @('ready', 'Ready', ("{0} is {1}. No labels are waiting." -f (Get-PrinterWords $name), $how), ("The label printer is {0}. Ready." -f $how))
}

function Add-Self($body) {
  # What FCC keeps of a helper, for its Settings: the PC it runs on, and which of FCC's files it is.
  $body.pc = [string]$env:COMPUTERNAME
  if ($files) { $body.files = $files }
  return $body
}

function Read-FccWord($answer) {
  # What FCC's answer says to the helper itself, for its icon: its printer's name, and whether FCC
  # has a newer helper than this one (never for a copy put here by hand, which FCC can't replace).
  if (-not $Tray -or $null -eq $answer) { return }
  if ($answer.printer -and $answer.printer.name) { $script:fccPrinter = [string]$answer.printer.name; [FccTray]::Printer($script:fccPrinter) }
  $newer = [bool]($files -and $answer.helper_files -and [string]$answer.helper_files -ne $files)
  [FccTray]::Update($newer)
  if ($newer -and -not $script:newerSaid) { [FccTray]::Say("FCC has a newer label helper: right-click the icon, then Update it.", $false) }
  $script:newerSaid = $newer
}

function Start-Showing($answer) {
  # A job begins: its icon says so, and Quit then offers to let it finish.
  $script:jobNames = [string]$answer.names
  if (-not $Tray) { return }
  [FccTray]::Busy($true)
  $n = @($answer.labels).Count
  Set-Stand 'print' 'Printing' ("Label 1 of {0}{1}" -f $n, $(if ($script:jobNames) { ": $script:jobNames" } else { '' }))
}

function Stop-Showing($result, [int]$count) {
  # A job is over: how it went, for its window's list, in fewer words than its log's.
  if (-not $Tray) { return }
  [FccTray]::Busy($false)
  $what = $(if ($count -eq 1) { '1 label' } else { "$count labels" })
  $names = $(if ($script:jobNames) { ": $script:jobNames" } else { '' })
  $script:jobNames = ''
  $out = -1
  if ($result.ContainsKey('pages')) { $out = @($result.pages).Count }
  $inside = $(if ($null -ne $result['printing'] -and $result['close'] -ne 'ok' -and ($result['close'] -or $result['stopped'])) { ' The last one may still be inside the printer, uncut: open its cover and take it out.' } else { '' })
  if ($result['stopped'] -eq 'cancel') { [FccTray]::Say(("Stopped from FCC{0}.{1}" -f $(if ($out -ge 0) { " after $out of $what" } else { '' }), $inside), [bool]$inside) }
  elseif ($result.printed -eq $true) {
    if ($out -ge 0 -and $out -lt $count) { [FccTray]::Say(("Printed {0} of {1}: the others were taken off FCC's print queue." -f $out, $what), $false) }
    else { [FccTray]::Say(("Printed {0}{1}." -f $what, $names), $false) }
  }
  elseif ($result.printed -eq $false) { [FccTray]::Say(("Didn't print {0}{1}. They stay in FCC's print queue ({2})." -f $what, $names, $result['words']), $true) }
  else { [FccTray]::Say(("Can't tell whether it all printed{0}, so FCC asks you ({1}).{2}" -f $names, $result['words'], $inside), $true) }
}

function Set-FccHeard([bool]$answered) {
  # FCC answered, or it didn't. Its icon asks for a person only once FCC has been quiet for
  # fccQuietS: an update of FCC restarts it in less.
  if (-not $Tray) { return }
  if ($answered) {
    $script:fccQuietSince = $null
    if ($script:fccAway) {
      $script:fccAway = $false
      $script:stood = $script:stoodBefore
      [FccTray]::Say('FCC is answering again.', $false)
    }
    return
  }
  if (-not $script:fccQuietSince) { $script:fccQuietSince = Get-Date }
  if (-not $script:fccAway -and ((Get-Date) - $script:fccQuietSince).TotalSeconds -ge $fccQuietS) {
    $script:fccAway = $true
    $script:stoodBefore = $script:stood
    Set-Stand 'look' "FCC isn't answering" ("The helper keeps trying at {0}. Labels wait there until it answers." -f $fcc) ("FCC isn't answering at {0}. Trying again." -f $fcc)
    [FccTray]::Update($false)      # an update needs its answer; the next one says whether there is one
  }
}

function Invoke-DriverRound {
  # One round through the printer's Windows driver: @{ said; job; ready; stand }.
  $problem = Get-PrinterProblem
  if ($problem) {
    Read-FccWord (Invoke-Fcc '/api/label_jobs/hello' (Add-Self @{ printer_says = $problem }))
    return @{ said = "The printer isn't ready: $problem. Waiting."; stand = (Get-NotReady $problem) }
  }
  $answer = Invoke-Fcc '/api/label_jobs/next' (Add-Self @{ helper = 2 })
  Read-FccWord $answer
  if (-not $answer.job) { return @{ said = 'Ready. No labels to print.'; ready = $true; stand = (Get-Ready ([string]$answer.printer.name) 'ready') } }
  $job = $answer.job
  Say ("Job {0}: {1} label(s), try {2}" -f $job.id, @($answer.labels).Count, $job.attempt)
  Start-Showing $answer
  $result = $null
  try { $result = Send-Labels $job @($answer.labels) }
  catch { $result = @{ printed = $false; words = ("the helper couldn't print it ({0})" -f $_.Exception.Message) } }
  $n = @($answer.labels).Count
  Stop-Showing $result $n
  Add-Report $job $result
  return @{ job = $true }
}

function Invoke-CommandsRound {
  # One round with the printer's own commands over USB: @{ said; job; ready; stand }. The printer's
  # status goes to FCC with the request for work, and FCC gives no job to a printer that can't
  # print FCC's labels now (no tape, cover open, the wrong tape), saying why in Settings.
  # Until FCC has taken its token, as it starts and once FCC has refused it, FCC is asked first: the
  # helper that took its place may be printing on this printer, and a status request in the middle of
  # a label initializes it. An FCC that doesn't answer settles nothing.
  if ($script:fccError -eq 'bad_token') { $script:askFirst = $true }
  if ($script:askFirst) {
    Read-FccWord (Invoke-Fcc '/api/label_jobs/hello' (Add-Self @{ printer_says = '' }))
    $script:askFirst = $false
  }
  $busy = Get-QueueBusy
  if ($busy) {
    Read-FccWord (Invoke-Fcc '/api/label_jobs/hello' (Add-Self @{ printer_says = $busy }))
    return @{ said = "The printer isn't ready: $busy. Waiting."; stand = (Get-NotReady $busy) }
  }
  $h = $null
  try { $h = Open-UsbPrinter }
  catch {
    $why = [string]$_
    Read-FccWord (Invoke-Fcc '/api/label_jobs/hello' (Add-Self @{ printer_says = $why }))
    return @{ said = "The printer isn't ready: $why. Waiting."; stand = (Get-NotReady $why) }
  }
  try {
    # After a job the printer feeds and cuts its end: its status request (which initializes it)
    # waits settleS from the job's end, so it never lands on that.
    $wait = ($script:settleUntil - (Get-Date)).TotalMilliseconds
    if ($wait -gt 0) { Start-Sleep -Milliseconds ([int][Math]::Ceiling($wait)) }
    $st = Read-PrinterStatus $h
    if ($null -eq $st) {
      $why = "it didn't answer the helper's status request"
      Read-FccWord (Invoke-Fcc '/api/label_jobs/hello' (Add-Self @{ printer_says = $why }))
      return @{ said = "The printer isn't ready: $why. Waiting."; stand = (Get-NotReady "it didn't answer when the helper asked how it is. Turn it off and on") }
    }
    $answer = Invoke-Fcc '/api/label_jobs/next' (Add-Self @{ commands = $true; printer_status = (ConvertTo-Hex $st); helper = 2 })
    Read-FccWord $answer
    if ($answer.printer_ok -eq $false) { return @{ said = ("The printer isn't ready: {0} Waiting." -f $answer.printer_says); stand = (Get-NotReady ([string]$answer.printer_says)) } }
    if (-not $answer.job) { return @{ said = 'Ready. No labels to print.'; ready = $true; stand = (Get-Ready ([string]$answer.printer.name) 'on') } }
    $job = $answer.job
    Say ("Job {0}: {1} label(s), try {2}, as the printer's own commands" -f $job.id, @($answer.labels).Count, $job.attempt)
    Start-Showing $answer
    $script:picturesJob = $false
    $script:closing = $false
    try { $result = Send-Commands $h $answer }
    catch {
      $result = @{ printed = $null; words = ("the helper couldn't finish sending it ({0})" -f $_.Exception.GetBaseException().Message) }
      if ($script:picturesJob) {
        # FCC hears which labels are out, the one that may be inside the printer, the ones sent
        # whole, and the stop that was under way (a person's cancel, or FCC wanting no more).
        $result.pages = @($script:out)
        $result.printing = $script:flight
        $result.sent = @($script:written)
        if ($script:stopReason) { $result.stopped = $script:stopReason }
        if ($script:closing) { $result.close = 'silent' }
      }
    }
    $script:settleUntil = (Get-Date).AddSeconds($settleS)
    $n = @($answer.labels).Count
    Stop-Showing $result $n
    Add-Report $job $result
    return @{ job = $true }
  } finally { $h.Dispose() }
}

if ($Check -and $send -eq 'commands') {
  Enter-OnlyHelper
  Say ("Settings: {0}; FCC at {1}; it sends the printer's own commands over USB" -f $Settings, $fcc)
  $problem = ''; $hex = ''; $h = $null
  try {
    $h = Open-UsbPrinter
    Say ("The printer's USB device: {0}" -f $usbPath)
    $st = Read-PrinterStatus $h
    if ($null -eq $st) { $problem = "it didn't answer the helper's status request" }
    else { $hex = ConvertTo-Hex $st; Say ("Its status, as it sent it: {0}" -f $hex) }
  } catch { $problem = [string]$_ } finally { if ($h) { $h.Dispose() } }
  if (-not $problem) { $problem = Get-QueueBusy }
  if ($problem) { Say ("The printer: {0}" -f $problem) }
  try {
    $body = @{ printer_says = $problem; look = $true }      # a look: this isn't the helper that runs
    if ($hex) { $body.printer_status = $hex }
    $hello = Invoke-Fcc '/api/label_jobs/hello' $body
    if ($hex) { Say ("FCC reads its status as: {0}" -f $(if ($hello.printer_ok) { 'ready' } else { $hello.printer_says })) }
    Say ("FCC knows this helper as the label printer '{0}'; jobs waiting for it: {1}" -f $hello.printer.name, $hello.waiting)
  } catch { Say ("FCC: {0}" -f $_) }
  Say 'Nothing was printed.'
  exit 0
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
    $hello = Invoke-Fcc '/api/label_jobs/hello' @{ printer_says = $problem; look = $true }
    Say ("FCC knows this helper as the label printer '{0}'; jobs waiting for it: {1}" -f $hello.printer.name, $hello.waiting)
  } catch { Say ("FCC: {0}" -f $_) }
  Say 'Nothing was printed.'
  exit 0
}

if (-not $Tray) { Enter-OnlyHelper }
$how = $(if ($Tray) { '' } else { ' Ctrl+C stops it.' })
if ($send -eq 'commands') {
  Say ("FCC's label helper: printing FCC's labels with the printer's own commands, over USB, for FCC at {0}.{1}" -f $fcc, $how)
} else {
  Say ("FCC's label helper: printing FCC's labels on '{0}' through its Windows driver, for FCC at {1}.{2}" -f $printerName, $fcc, $how)
}
$lastSaid = $null
# With -Tray: the names of the labels it is printing, its printer's name in FCC, whether it said
# FCC has a newer helper, and since when FCC hasn't answered (fccQuietS of it needs a person).
$jobNames = ''
$fccPrinter = ''
$newerSaid = $false
$fccQuietS = 45
$fccQuietSince = $null
$fccAway = $false
$stoodBefore = ''
if ($Tray) {
  try { [FccTray]::Start($here, $fcc, (Get-SignalName), [bool]$Show) }
  catch { Stop-Starting ("Windows didn't show its icon by the clock ({0})." -f $_.Exception.GetBaseException().Message) 5 }
  [FccTray]::Stand('ready', 'Starting', ("Looking for FCC at {0}." -f $fcc))
  [FccTray]::Say(("Started. It prints labels for FCC at {0}." -f $fcc), $false)
}
# Its window by its own name, and a click in it never holds the helper up: a plain console window
# with QuickEdit on stops the program that writes to it from a click until a key is pressed.
try { $Host.UI.RawUI.WindowTitle = 'FCC label helper' } catch { }
try {
  Add-Type -Namespace Fcc -Name ConsoleMode -MemberDefinition @"
[DllImport("kernel32.dll")] public static extern System.IntPtr GetStdHandle(int which);
[DllImport("kernel32.dll")] public static extern bool GetConsoleMode(System.IntPtr h, out uint mode);
[DllImport("kernel32.dll")] public static extern bool SetConsoleMode(System.IntPtr h, uint mode);
"@
  $con = [Fcc.ConsoleMode]::GetStdHandle(-10); $mode = [uint32]0
  if ([Fcc.ConsoleMode]::GetConsoleMode($con, [ref]$mode)) {
    [void][Fcc.ConsoleMode]::SetConsoleMode($con, [uint32](($mode -band 0xFFFFFFBFL) -bor 0x80))   # QuickEdit off
  }
} catch { }
while ($true) {
  if ($Tray -and [FccTray]::Leave()) { break }
  $said = $null
  try {
    if (Send-Reports) {
      $round = if ($send -eq 'commands') { Invoke-CommandsRound } else { Invoke-DriverRound }
      if ($round.job) {
        $lastSaid = $null
        if ($Once -or $DryRun) { break }
        continue
      }
      $said = $round.said
      if ($round.stand) { Set-Stand $round.stand[0] $round.stand[1] $round.stand[2] $round.stand[3] }
      if ($round.ready -and ($Once -or $DryRun)) { Say $said; break }
    } else {
      $said = "FCC didn't answer at $fcc. Trying again."
    }
  } catch {
    $said = [string]$_
    if ($script:fccError -eq 'bad_token') {
      $off = $(if ($files) { 'remove the helper: right-click its icon.' } else { "take off Start when I log in, quit it, and delete its folder ($here)." })
      Set-Stand 'look' "FCC doesn't know this helper" ("{0} If this PC doesn't print FCC's labels any more, {1}" -f $said, $off) "FCC doesn't know this helper any more, so it prints nothing."
      if ($Tray) { [FccTray]::Update($false) }      # updated, it would be turned away again
      $said += " If this PC doesn't print FCC's labels any more, turn this helper off: Windows Settings, Apps, Startup, FCC label helper."
    } elseif ($said -notlike "FCC didn't answer*") {
      Set-Stand 'look' 'Something is wrong' $said $said
    }
  }
  if ($said -and $said -ne $lastSaid) { Say $said; $lastSaid = $said }
  if ($Tray) { [void][FccTray]::Wait($every * 1000) } else { Start-Sleep -Seconds $every }
}
if ($Tray) {
  # Quit: FCC hears a report it hasn't yet, and the icon goes. Soon: a second start waits for its name.
  try { [void](Send-Reports 10) } catch { }
  [FccTray]::Say('Stopped.', $false)
  [FccTray]::Stop()
}
