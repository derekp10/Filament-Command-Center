# FCC's label helper: its set-up on the PC a label printer is plugged into (Group 70e.2; Derek,
# 2026-12-24: "I think the whole process for another user probably needs a pass so it's easy to set
# up if they want to").
#
# FCC's Settings, Label Printers shows one line to paste into PowerShell there (or a file to
# double-click); it fetches these files from FCC and runs this script, as you, with no
# administrator. It
#   - takes the label printer for this PC in FCC, which gives this PC's helper its token,
#   - puts the helper in %LOCALAPPDATA%\FCC label helper, with its settings,
#   - adds "FCC label helper" to the Start menu, to what starts when you log in and to Windows'
#     list of installed apps,
#   - ends an older helper for the same label printer, and starts this one.
#
#   fcc-label-setup.ps1 -Fcc http://192.168.1.20:8000 -Printer lp-0123456789    set this PC up
#   fcc-label-setup.ps1 -Update     put FCC's newer helper in this one's place (the icon's menu)
#   fcc-label-setup.ps1 -Remove     take the helper off this PC (the icon's menu, or Windows' Apps)
#   fcc-label-setup.ps1 -Restart    end a stuck helper of this folder's settings and start it again
#
# It only ever writes and deletes what is listed here. Plain ASCII: Windows PowerShell 5.1 reads a
# script with no byte order mark in the PC's own code page.
param(
  [string]$Fcc = '',
  [string]$Printer = '',
  [switch]$Update,
  [switch]$Remove,
  [switch]$Restart,
  [switch]$Over        # the second half of -Update, run from the newer files by the older script
)
if ($ExecutionContext.SessionState.LanguageMode -ne 'FullLanguage') {
  Write-Host 'Windows only runs signed scripts on this PC (Smart App Control, or a rule of the people who look after it), so the label helper cannot run here. Nothing was changed.' -ForegroundColor Yellow
  exit 3
}
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$program = @('fcc-label-helper.ps1', 'fcc-label-tray.cs', 'fcc-label-setup.ps1')
$beside = @('fcc-label-helper.json', 'fcc-label-helper.version', 'FCC label helper.ico', 'helper.log', 'helper.old.log', 'described.txt')
# The tests' own place (never this PC's real folders), with the helper unseen.
$testRoot = if ($env:FCC_LABEL_HELPER_UNSEEN -eq '1') { [string]$env:FCC_LABEL_HELPER_ROOT } else { '' }
$folder = if ($Update -or $Remove -or $Restart) { $here } else { Join-Path $(if ($testRoot) { $testRoot } else { $env:LOCALAPPDATA }) 'FCC label helper' }
$appsKey = if ($testRoot) { 'HKCU:\Software\FCC label helper tests\' + (Split-Path -Leaf $testRoot) } else { 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\FCC label helper' }
$console = -not ($Update -or $Remove -or $Restart -or $Over)      # run by the pasted line or the file: its words go to that window
$powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'

function Say([string]$words, [string]$color = 'Gray') { if ($console) { Write-Host $words -ForegroundColor $color } }

function Tell([string]$title, [string]$words) {
  if ($console) { Write-Host $words -ForegroundColor Yellow } else { [void][Question]::Alone($title, $words, @('OK'), 0, 0) }
}

function Stop-SetUp([string]$words) {
  # It can't go on: `words` say why, and what was or wasn't changed.
  throw (New-Object System.OperationCanceledException $words)
}

# --- FCC ------------------------------------------------------------------------
function Invoke-Fcc([string]$at, [string]$path, $body, [string]$token = '') {
  # FCC's answer; its own refusal too, which says so (success is false) with a code (error) and
  # words (msg). No answer stops the set-up.
  $headers = @{}
  if ($token) { $headers.Authorization = "Bearer $token" }
  try {
    if ($null -eq $body) { return Invoke-RestMethod -Uri ($at + $path) -Headers $headers -TimeoutSec 60 }
    return Invoke-RestMethod -Method Post -Uri ($at + $path) -Headers $headers -TimeoutSec 60 -ContentType 'application/json; charset=utf-8' `
      -Body ([Text.Encoding]::UTF8.GetBytes(($body | ConvertTo-Json -Compress)))
  } catch {
    $o = $null
    if ($_.ErrorDetails -and $_.ErrorDetails.Message) { try { $o = $_.ErrorDetails.Message | ConvertFrom-Json } catch { } }
    if ($o -and $o.error) { return $o }
    Stop-SetUp ("FCC didn't answer at {0} ({1}), so nothing was changed." -f $at, $_.Exception.Message)
  }
}

# --- the helpers on this PC -------------------------------------------------------
function Read-Settings([string]$path) {
  # A helper's settings, or $null when there are none it can read.
  try { return (Get-Content -Raw -Encoding UTF8 -LiteralPath $path | ConvertFrom-Json) } catch { return $null }
}

function Get-Signal($cfg) {
  # The name one helper goes by on this PC: one runs for one label printer.
  return [FccTray]::SignalFor([string]$cfg.send, [string]$cfg.usb_device, [string]$cfg.printer)
}

function Get-Running {
  # The label helpers running now as this person, each @{ id; folder; cfg; signal }. Read it as
  # @(Get-Running): one helper is then a list of one, and none an empty list.
  $found = @()
  foreach ($p in @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'")) {
    if ([string]$p.CommandLine -notmatch '-File\s+(?:"([^"]*fcc-label-helper\.ps1)"|(\S*fcc-label-helper\.ps1))') { continue }
    $script = if ($Matches[1]) { $Matches[1] } else { $Matches[2] }
    $at = Split-Path -Parent $script
    if (-not $at) { continue }
    if ($testRoot -and -not $at.StartsWith($testRoot, [StringComparison]::OrdinalIgnoreCase)) { continue }
    $file = Join-Path $at 'fcc-label-helper.json'
    if ([string]$p.CommandLine -match '-Settings\s+(?:"([^"]+)"|(\S+))') { $file = if ($Matches[1]) { $Matches[1] } else { $Matches[2] } }
    $cfg = Read-Settings $file
    if ($null -eq $cfg) { continue }
    $found += @{ id = [int]$p.ProcessId; folder = $at; cfg = $cfg; signal = (Get-Signal $cfg) }
  }
  return $found
}

function Stop-Running($one, [switch]$Now) {
  # Ends a running helper: one with an icon is asked, and finishes what it prints; an older one,
  # which has none, is ended, and so is one that doesn't answer (`-Now`: a person said it is stuck).
  $p = Get-Process -Id $one.id -ErrorAction SilentlyContinue
  if ($null -eq $p) { return }
  if (-not $Now -and [FccTray]::QuitOther($one.signal)) {
    $quiet = 0
    while (-not $p.WaitForExit(1000)) {
      if ([FccTray]::OtherIsBusy($one.signal)) {
        if ($quiet -ge 0) { Say '  The helper that runs now is printing: this goes on once it is done.'; $quiet = -1000000 }
        continue
      }
      $quiet = [Math]::Max(0, $quiet) + 1
      if ($quiet -ge 20) { break }
    }
  }
  if (-not $p.HasExited) {
    Stop-Process -Id $one.id -Force -ErrorAction SilentlyContinue
    [void]$p.WaitForExit(5000)
  }
}

# --- setting a PC up ---------------------------------------------------------------
function Get-The([string]$name) {
  # A label printer as a sentence names it: "the Computer room printer", "Ann's printer" (FCC's own
  # rule, label_jobs.the_printer).
  $n = $name.Trim()
  if (-not $n) { return 'its label printer' }
  return ($(if ($n -match "^(the|my|our|your)\b|'s\b") { '' } else { 'the ' }) + $n + $(if ($n -match '\bprinter\b') { '' } else { ' printer' }))
}

function Get-Kept($cfg) {
  # The settings a person may have changed by hand in an earlier helper's file, kept.
  $keep = [ordered]@{}
  foreach ($name in 'send', 'printer', 'usb_device', 'ask_every_seconds') {
    if ($cfg -and $cfg.PSObject.Properties[$name] -and [string]$cfg.$name) { $keep[$name] = $cfg.$name }
  }
  if (-not $keep['send']) { $keep['send'] = if ($cfg) { 'driver' } else { 'commands' } }      # an older file with no `send` prints through the driver
  return $keep
}

function Write-Settings($values) {
  $file = Join-Path $folder 'fcc-label-helper.json'
  [IO.File]::WriteAllText($file + '.new', (($values | ConvertTo-Json) + "`r`n"), (New-Object Text.UTF8Encoding $false))
  Move-Item -LiteralPath ($file + '.new') -Destination $file -Force
}

function Write-Program {
  # The helper's own files, its icon, its shortcuts and its entry in Windows' list of apps.
  if ($here -ne $folder) { foreach ($name in $program) { Copy-Item -LiteralPath (Join-Path $here $name) -Destination (Join-Path $folder $name) -Force } }
  $version = 'copied'                      # run from a copy of FCC's own folder: FCC's files are always the newer ones
  try { $version = ([string](Get-Content -Raw -LiteralPath (Join-Path $here 'fcc-label-helper.version') -ErrorAction Stop)).Trim() } catch { }
  [IO.File]::WriteAllText((Join-Path $folder 'fcc-label-helper.version'), $version)
  [FccTray]::SaveIcon((Join-Path $folder 'FCC label helper.ico'))
  foreach ($link in [FccTray]::StartMenuLink, [FccTray]::StartUpLink) { [void](New-Item -ItemType Directory -Force -Path (Split-Path -Parent $link)) }
  [FccTray]::Link([FccTray]::StartMenuLink, $folder, $true)
  [void](New-Item -Path $appsKey -Force)
  $remove = '"{0}\System32\conhost.exe" "{1}" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{2}" -Remove' -f $env:SystemRoot, $powershell, (Join-Path $folder 'fcc-label-setup.ps1')
  $values = [ordered]@{ DisplayName = 'FCC label helper'; Publisher = 'Filament Command Center'; DisplayVersion = $version; DisplayIcon = (Join-Path $folder 'FCC label helper.ico')
    InstallLocation = $folder; UninstallString = $remove; InstallDate = (Get-Date -Format 'yyyyMMdd') }
  foreach ($k in $values.Keys) { [void](New-ItemProperty -Path $appsKey -Name $k -Value $values[$k] -PropertyType String -Force) }
  foreach ($k in 'NoModify', 'NoRepair') { [void](New-ItemProperty -Path $appsKey -Name $k -Value 1 -PropertyType DWord -Force) }
}

function Start-Helper($cfg) {
  # Starts the helper as the Start menu does, its window open, and waits until it answers.
  $link = [FccTray]::StartMenuLink
  $me = New-Object Security.Principal.WindowsPrincipal ([Security.Principal.WindowsIdentity]::GetCurrent())
  # From an administrator's window it still runs as you do every day: Explorer starts it.
  if ($me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) -and -not $testRoot -and (Test-Path -LiteralPath $link)) { Start-Process -FilePath (Join-Path $env:SystemRoot 'explorer.exe') -ArgumentList ('"{0}"' -f $link) }
  else { [FccTray]::Launch($folder, $true) }
  $signal = Get-Signal $cfg
  $until = (Get-Date).AddSeconds(30)
  while ((Get-Date) -lt $until) {
    if ([FccTray]::ShowOther($signal, 2000)) { return $true }
    Start-Sleep -Milliseconds 300
  }
  return $false
}

function Install-Helper {
  if (-not $Fcc -or -not $Printer) { Stop-SetUp "It needs FCC's address and its label printer. Copy the line from FCC's Settings, Label Printers." }
  $at = $Fcc.TrimEnd('/')
  $pc = [string]$env:COMPUTERNAME
  Say ''
  Say 'FCC label helper' 'Cyan'
  $running = @(Get-Running)
  $installed = Read-Settings (Join-Path $folder 'fcc-label-helper.json')
  $mine = $null           # the running helper this set-up replaces, for this label printer in this FCC
  foreach ($r in $running) {
    if (([string]$r.cfg.fcc_url).TrimEnd('/') -ne $at -or -not $r.cfg.token) { continue }
    $who = Invoke-Fcc $at '/api/label_jobs/hello' @{ printer_says = '' } ([string]$r.cfg.token)
    if ($who.printer -and [string]$who.printer.id -eq $Printer) { $mine = $r }
  }
  # Its settings: an earlier helper's, for whatever a person changed there by hand.
  $from = if ($mine) { $mine.cfg } else { $installed }
  $values = Get-Kept $from
  $signal = [FccTray]::SignalFor([string]$values['send'], [string]$values['usb_device'], [string]$values['printer'])
  # One helper runs for one label printer: another on it now, or set up here before, is another
  # FCC's or another label printer's, and a person says whether this one takes its place.
  $others = @($running | Where-Object { $_ -ne $mine -and $_.signal -eq $signal })
  $was = $null
  if ($others.Count) { $was = $others[0].cfg }
  elseif (-not $mine -and $installed -and $installed.fcc_url) { $was = $installed }
  if ($was) {
    $wasAt = ([string]$was.fcc_url).TrimEnd('/')
    if ($wasAt -ne $at) {
      $a = [Question]::Alone('Switch this PC to this FCC?', ("The label helper on this PC prints labels for the FCC at {0}. One helper prints for one FCC, so from now on it would print for the FCC at {1} instead. If it is printing now, wait until it's done." -f $wasAt, $at), @('Switch it', 'Leave it as it is'), 1, 1)
      if ($a -ne 0) { Stop-SetUp 'Nothing was changed.' }
    } elseif ($was.label_printer -and [string]$was.label_printer -ne $Printer) {
      $name = if ($was.label_printer_name) { Get-The ([string]$was.label_printer_name) } else { 'another label printer' }
      $a = [Question]::Alone('Set this PC up for another label printer?', ("The label helper on this PC prints for {0} in FCC. From now on it would print for the one you picked in FCC instead." -f $name), @('Set it up', 'Leave it as it is'), 1, 1)
      if ($a -ne 0) { Stop-SetUp 'Nothing was changed.' }
    }
  }
  $got = Invoke-Fcc $at "/api/label_printers/$Printer/claim" @{ pc = $pc; sure = $false }
  if ($got.error -eq 'elsewhere') {
    $a = [Question]::Alone('Set it up on this PC?', [string]$got.msg, @('Set it up here', 'Leave it as it is'), 1, 1)
    if ($a -ne 0) { Stop-SetUp 'Nothing was changed.' }
    $got = Invoke-Fcc $at "/api/label_printers/$Printer/claim" @{ pc = $pc; sure = $true }
  }
  if (-not $got.printer) { Stop-SetUp ([string]$got.msg) }
  Say ("  Setting this PC up for {0}, for the FCC at {1}." -f (Get-The ([string]$got.printer.name)), $at)
  foreach ($r in @($mine) + $others) {
    if ($null -eq $r) { continue }
    Stop-Running $r
    if ($r.folder -ne $folder) { Say ("  Ended the helper in {0}. You can delete that folder." -f $r.folder) }
  }
  [void](New-Item -ItemType Directory -Force -Path $folder)
  $all = [ordered]@{ fcc_url = $at; token = [string]$got.printer.token; label_printer = [string]$got.printer.id; label_printer_name = [string]$got.printer.name }
  foreach ($k in $values.Keys) { $all[$k] = $values[$k] }
  Write-Settings $all
  Write-Program
  [FccTray]::Link([FccTray]::StartUpLink, $folder, $false)
  Say ("  The helper is in {0}." -f $folder)
  Say '  It is in the Start menu as FCC label helper, and it starts when you log in.'
  if ($got.warning) { Say ("  {0}" -f $got.warning) 'Yellow' }
  if (Start-Helper ([pscustomobject]$all)) {
    Say "Done: its window is open, and its label icon is by the clock. If you don't see the icon, press the ^ there and drag it beside the clock." 'Green'
  } else {
    Stop-SetUp ("The helper is set up, but it didn't start. Open the Start menu, type FCC label helper and press Enter. If nothing shows, {0} may say why." -f (Join-Path $folder 'helper.log'))
  }
}

# --- updating it ---------------------------------------------------------------------
function Add-Log([string]$words) {
  # A line of the helper's own list, read by its window when it starts again.
  try { [IO.File]::AppendAllText((Join-Path $folder 'helper.log'), ("{0:yyyy-MM-dd HH:mm:ss}  {1}`r`n" -f (Get-Date), $words), (New-Object Text.UTF8Encoding $false)) } catch { }
}

function Assert-Installed {
  if (-not (Test-Path -LiteralPath (Join-Path $folder 'fcc-label-helper.version'))) { Stop-SetUp ("The label helper in {0} was put there by hand, so its set-up can't change it. Nothing was changed." -f $folder) }
}

function Update-Helper {
  # Fetches FCC's files into a folder of their own, and lets the newer set-up put them in place.
  Assert-Installed
  $cfg = Read-Settings (Join-Path $folder 'fcc-label-helper.json')
  if (-not $cfg -or -not $cfg.fcc_url) { Stop-SetUp "The helper's settings can't be read, so it wasn't updated. Set this PC up again from FCC's Settings, Label Printers." }
  $at = ([string]$cfg.fcc_url).TrimEnd('/')
  $got = Invoke-Fcc $at '/api/label_helper/files' $null
  if (-not $got.files) { Stop-SetUp ("The helper wasn't updated. {0}" -f $got.msg) }
  $new = Join-Path ([IO.Path]::GetTempPath()) ('FCC label helper update ' + [Guid]::NewGuid().ToString('N').Substring(0, 8))
  [void](New-Item -ItemType Directory -Path $new)
  try {
    foreach ($f in $got.files) { [IO.File]::WriteAllBytes((Join-Path $new ([IO.Path]::GetFileName([string]$f.name))), [Convert]::FromBase64String([string]$f.body)) }
    [IO.File]::WriteAllText((Join-Path $new 'fcc-label-helper.version'), [string]$got.version)
    $p = Start-Process -FilePath $powershell -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File "{0}" -Over' -f (Join-Path $new 'fcc-label-setup.ps1')) -WindowStyle Hidden -PassThru
    $p.WaitForExit()          # that one alone: Start-Process -Wait waits for the helper it starts as well
  } finally { Remove-Item -LiteralPath $new -Recurse -Force -ErrorAction SilentlyContinue }
}

function Install-Over {
  # The newer files, in place of the ones there: its settings, its token and whether it starts at
  # log-in stay as they are.
  $cfg = Read-Settings (Join-Path $folder 'fcc-label-helper.json')
  if (-not $cfg) { Stop-SetUp "The helper's settings can't be read, so it wasn't updated. Set this PC up again from FCC's Settings, Label Printers." }
  foreach ($r in @(Get-Running)) { if ($r.folder -eq $folder) { Stop-Running $r } }
  $atLogIn = Test-Path -LiteralPath ([FccTray]::StartUpLink)
  Write-Program
  Add-Log "Updated: FCC's newer label helper is in its place."
  if ($atLogIn) { [FccTray]::Link([FccTray]::StartUpLink, $folder, $false) }
  if (-not (Start-Helper $cfg)) { Stop-SetUp 'The helper was updated, but it did not start again. Open the Start menu, type FCC label helper and press Enter.' }
}

function Restart-Helper {
  # A person said the one that runs is stuck: it is ended, and started again.
  $cfg = Read-Settings (Join-Path $folder 'fcc-label-helper.json')
  if (-not $cfg) { Stop-SetUp "The helper's settings can't be read, so nothing was changed. Set this PC up again from FCC's Settings, Label Printers." }
  $signal = Get-Signal $cfg
  foreach ($r in @(Get-Running)) { if ($r.signal -eq $signal) { Stop-Running $r -Now } }
  if (-not (Start-Helper $cfg)) { Stop-SetUp 'The label helper did not start again. Restart the PC, then open the Start menu and type FCC label helper.' }
}

# --- taking it off -------------------------------------------------------------------
function Remove-Helper {
  Assert-Installed
  $cfg = Read-Settings (Join-Path $folder 'fcc-label-helper.json')
  $name = if ($cfg -and $cfg.label_printer_name) { " for " + (Get-The ([string]$cfg.label_printer_name)) } else { '' }
  $a = [Question]::Alone('Remove the label helper from this PC?', ("Labels you print{0} then wait in FCC until a PC is set up for it again, from FCC's Settings, Label Printers." -f $name), @('Remove it', 'Keep it'), 1, 1)
  if ($a -ne 0) { return }
  foreach ($r in @(Get-Running)) { if ($r.folder -eq $folder) { Stop-Running $r } }
  $heard = $false
  if ($cfg -and $cfg.token) {
    try { $o = Invoke-Fcc (([string]$cfg.fcc_url).TrimEnd('/')) '/api/label_jobs/goodbye' @{ pc = [string]$env:COMPUTERNAME } ([string]$cfg.token); $heard = ($o.success -eq $true -or $o.error -eq 'bad_token') } catch { }
  }
  foreach ($link in [FccTray]::StartMenuLink, [FccTray]::StartUpLink) { if (Test-Path -LiteralPath $link) { Remove-Item -LiteralPath $link -Force } }
  if (Test-Path $appsKey) { Remove-Item -Path $appsKey -Recurse -Force }
  foreach ($f in $program + $beside) { $file = Join-Path $folder $f; if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue } }
  if (-not (Get-ChildItem -LiteralPath $folder -Force -ErrorAction SilentlyContinue)) { Remove-Item -LiteralPath $folder -Force -ErrorAction SilentlyContinue }
  $more = if ($heard) { '' } else { " FCC didn't answer, so its Settings may still show this PC: press Set up another PC there when you need it." }
  Tell 'The label helper is off this PC' ("You can set it up again from FCC's Settings, Label Printers." + $more)
}

try {
  Set-Location -LiteralPath ([IO.Path]::GetTempPath())
  $code = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $here 'fcc-label-tray.cs')
  Add-Type -TypeDefinition $code -ReferencedAssemblies System.Windows.Forms, System.Drawing
} catch {
  $why = "The label helper can't run on this PC: Windows didn't build its icon ({0}). Nothing was changed." -f $_.Exception.Message
  if ($console) { Write-Host $why -ForegroundColor Yellow } else { Add-Type -AssemblyName System.Windows.Forms; [void][System.Windows.Forms.MessageBox]::Show($why, 'FCC label helper') }
  exit 4
}
# One set-up at a time: a second press of the same button does nothing.
$one = New-Object Threading.Mutex($false, [FccTray]::SignalFor('set-up', '', ''))
if (-not $Over) { try { if (-not $one.WaitOne(0)) { exit 0 } } catch [Threading.AbandonedMutexException] { } }
try {
  if ($Remove) { Remove-Helper } elseif ($Update) { Update-Helper } elseif ($Restart) { Restart-Helper } elseif ($Over) { Install-Over } else { Install-Helper }
  exit 0
} catch [System.OperationCanceledException] {
  Tell 'FCC label helper' $_.Exception.Message
  exit 1
} catch {
  Tell 'FCC label helper' ("The set-up stopped part-way: {0}" -f $_.Exception.Message)
  exit 2
}
