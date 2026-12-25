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
$saidFile = Join-Path $here 'said.txt'      # what -Over has to say: -Update says it
# How long it waits, in seconds: for another set-up's turn to end; for another program (a backup, an
# antivirus) to let go of a file; and for the helper it started to answer.
$turnS = 6
$swapS = 20
$startS = 90

function Say([string]$words, [string]$color = 'Gray') { if ($console) { Write-Host $words -ForegroundColor $color } }

function Tell([string]$title, [string]$words) {
  if ($console) { Write-Host $words -ForegroundColor Yellow }
  elseif ($Over) { [IO.File]::WriteAllText($saidFile, $words, (New-Object Text.UTF8Encoding $false)) }
  else { [void][Question]::Alone($title, $words, @('OK'), 0, 0) }
}

function Stop-SetUp([string]$words) {
  # It can't go on: `words` say why, and what was or wasn't changed.
  throw (New-Object System.OperationCanceledException $words)
}

# --- FCC ------------------------------------------------------------------------
function Invoke-Fcc([string]$at, [string]$path, $body, [string]$token = '', [int]$seconds = 60) {
  # FCC's answer; its own refusal too, which says so (success is false) with a code (error) and
  # words (msg). No answer stops the set-up.
  $headers = @{}
  if ($token) { $headers.Authorization = "Bearer $token" }
  try {
    if ($null -eq $body) { return Invoke-RestMethod -Uri ($at + $path) -Headers $headers -TimeoutSec $seconds }
    return Invoke-RestMethod -Method Post -Uri ($at + $path) -Headers $headers -TimeoutSec $seconds -ContentType 'application/json; charset=utf-8' `
      -Body ([Text.Encoding]::UTF8.GetBytes(($body | ConvertTo-Json -Compress)))
  } catch {
    $o = $null
    if ($_.ErrorDetails -and $_.ErrorDetails.Message) { try { $o = $_.ErrorDetails.Message | ConvertFrom-Json } catch { } }
    if ($o -and $o.error) { return $o }
    # Whether FCC may have heard it: not when Windows found no FCC there to send it to.
    $script:sent = @('NameResolutionFailure', 'ConnectFailure', 'ProxyNameResolutionFailure') -notcontains [string]$_.Exception.Status
    Stop-SetUp ("FCC didn't answer at {0} ({1}), so nothing was changed." -f $at, $_.Exception.Message)
  }
}

function Get-Who([string]$at, $cfg) {
  # The label printer the FCC at `at` gave this helper's token for, its id and name; $null for one it
  # doesn't take (another FCC's, or a printer's older one). Whatever address the helper's settings
  # have for FCC: one FCC has several names. A look: FCC doesn't take this for the helper itself.
  if (-not $cfg -or -not $cfg.token) { return $null }
  return (Invoke-Fcc $at '/api/label_jobs/hello' @{ look = $true } ([string]$cfg.token)).printer
}

function Get-Claim([string]$at, [bool]$sure) {
  # Takes the label printer for this PC, and gives its answer. With no answer FCC may have taken it all
  # the same, and the token the running helper has is then gone: the same PC may ask again.
  $heard = $false
  for ($i = 1; ; $i++) {
    try { return Invoke-Fcc $at "/api/label_printers/$Printer/claim" @{ pc = [string]$env:COMPUTERNAME; sure = $sure } '' 30 }
    catch [System.OperationCanceledException] {
      $heard = $heard -or $script:sent
      if (-not $heard) { throw }
      if ($i -ge 3) { Stop-SetUp ("FCC didn't answer at {0}, so the set-up can't tell whether FCC gave this PC the label printer. Run this again once FCC answers." -f $at) }
      Start-Sleep -Seconds 2
    }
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

function Get-Helpers {
  # The label helpers this person has on this PC, each @{ id; folder; cfg }: the ones that run now (`id`,
  # its process), then those that only start at log-in and the one the set-up put here (`id` 0). `cfg` is
  # $null when its settings can't be read. One started by hand inside its folder doesn't say where that
  # is: its `folder` is ''. One typed into an open PowerShell window isn't found: only its name is taken
  # (Install-Helper). Read it as @(Get-Helpers): one is then a list of one, and none an empty list.
  $found = @()
  $session = (Get-Process -Id $PID).SessionId
  foreach ($p in @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'")) {
    $line = [string]$p.CommandLine
    if ($p.SessionId -ne $session) { continue }
    # With -File, as its .cmd and its shortcuts start it, or as Explorer's Run with PowerShell does.
    if ($line -match '\s[-/]f(?:i|il|ile)?\s+(?:"([^"]*fcc-label-helper\.ps1)"|(\S*fcc-label-helper\.ps1))') { $script = if ($Matches[1]) { $Matches[1] } else { $Matches[2] } }
    elseif ($line -match "&\s*'([^']*fcc-label-helper\.ps1)'") { $script = $Matches[1] } else { continue }
    if ($line -match '\s-Check\b') { continue }        # it only looks, and is over in a moment
    if ($testRoot -and $line.IndexOf($testRoot, [StringComparison]::OrdinalIgnoreCase) -lt 0) { continue }
    $at = if ([IO.Path]::IsPathRooted($script)) { Split-Path -Parent $script } else { '' }
    $file = if ($at) { Join-Path $at 'fcc-label-helper.json' } else { '' }
    if ($line -match '\s-Settings\s+(?:"([^"]+)"|(\S+))') { $file = if ($Matches[1]) { $Matches[1] } else { $Matches[2] } }
    $found += @{ id = [int]$p.ProcessId; folder = $at; cfg = $(if ($file -and [IO.Path]::IsPathRooted($file)) { Read-Settings $file }) }
  }
  foreach ($at in @([FccTray]::StartUpFolders()) + $folder) {
    if (@($found | Where-Object { $_.folder -eq $at }).Count) { continue }
    $cfg = Read-Settings (Join-Path $at 'fcc-label-helper.json')
    if ($cfg) { $found += @{ id = 0; folder = $at; cfg = $cfg } }
  }
  return $found
}

function Test-Shares($a, $b) {
  # Whether two helpers' settings may print on one label printer. Only two that name different USB
  # devices, or different printers in Windows, surely don't.
  $how = @(foreach ($s in $a, $b) { $w = ([string]$s.send).Trim().ToLower(); if ($w) { $w } else { 'driver' } })
  if ($how[0] -ne $how[1]) { return $true }
  $name = if ($how[0] -eq 'driver') { 'printer' } else { 'usb_device' }
  $x = ([string]$a.$name).Trim(); $y = ([string]$b.$name).Trim()
  return (-not $x -or -not $y -or $x.IndexOf($y, [StringComparison]::OrdinalIgnoreCase) -ge 0 -or $y.IndexOf($x, [StringComparison]::OrdinalIgnoreCase) -ge 0)
}

function Stop-Running($one, [switch]$Now) {
  # Ends a running helper: one with an icon is asked, and finishes what it prints; an older one,
  # which has none, is ended, and so is one that doesn't answer (`-Now`: a person said it is stuck).
  $p = if ($one.id) { Get-Process -Id $one.id -ErrorAction SilentlyContinue }
  if ($null -eq $p) { return }
  if (-not $Now -and [FccTray]::QuitOther($one.id)) {
    $quiet = 0
    while (-not $p.WaitForExit(1000)) {
      if ([FccTray]::OtherIsBusy($one.id)) {
        if ($quiet -ge 0) { Say '  The helper that runs now is printing: this goes on once it is done.'; $quiet = -1000000 }
        continue
      }
      $quiet = [Math]::Max(0, $quiet) + 1
      if ($quiet -ge 20) { break }
      [void][FccTray]::QuitOther($one.id)      # a person who started it again meanwhile took the first one back
    }
  }
  if (-not $p.HasExited) {
    Stop-Process -Id $one.id -Force -ErrorAction SilentlyContinue
    [void]$p.WaitForExit(5000)
  }
}

# --- its files ---------------------------------------------------------------------
function Write-Whole([string]$file, [byte[]]$bytes) {
  # A new file, on the disk before this goes on: a power cut leaves no file half written.
  $s = New-Object IO.FileStream $file, ([IO.FileMode]::Create), ([IO.FileAccess]::Write)
  try { $s.Write($bytes, 0, $bytes.Length); $s.Flush($true) } finally { $s.Dispose() }
}

function Switch-File([string]$file, [string]$keep = '', [string]$from = '.new') {
  # Puts `file`.new (`from`) in `file`'s place in one step, the one there kept as `keep`. Another program
  # may be reading it: tried again for $swapS seconds.
  $until = (Get-Date).AddSeconds($swapS)
  while ($true) {
    try {
      if (Test-Path -LiteralPath $file) { [IO.File]::Replace("$file$from", $file, $(if ($keep) { $keep } else { [NullString]::Value })) } else { [IO.File]::Move("$file$from", $file) }
      return
    } catch { if ((Get-Date) -ge $until) { throw }; Start-Sleep -Milliseconds 400 }
  }
}

function Write-File([string]$name, [string]$text) {
  # One small file of the helper's, new or in place of the one there. The settings hold a token: what
  # couldn't be put in place isn't left beside it.
  $file = Join-Path $folder $name
  try { Write-Whole "$file.new" ((New-Object Text.UTF8Encoding $false).GetBytes($text)); Switch-File $file }
  catch { $why = $_; Remove-Item -LiteralPath "$file.new" -Force -ErrorAction SilentlyContinue; throw $why }
}

function Copy-Newer {
  # The newer files beside the ones there. Nothing that runs reads them yet.
  if ($here -eq $folder) { return }
  [void](New-Item -ItemType Directory -Force -Path $folder)
  foreach ($name in $program) { Write-Whole (Join-Path $folder "$name.new") ([IO.File]::ReadAllBytes((Join-Path $here $name))) }
}

function Remove-Empty {
  # The helper's folder, once nothing is in it: never a folder with a file in it.
  try { [IO.Directory]::Delete($folder) } catch { }
}

function Clear-Newer {
  # What Copy-Newer wrote, taken back, and what a set-up cut short left.
  foreach ($name in $program + 'fcc-label-helper.json' + 'fcc-label-helper.version') { foreach ($end in '.new', '.old') { $f = Join-Path $folder ($name + $end); if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue } } }
}

function Switch-Program {
  # The newer files in the place of the ones there, all of them or none: a helper that runs has read its
  # own already. Answers '', or the name of the one another program didn't let go of.
  if ($here -eq $folder) { return '' }
  $in = @()
  $held = ''
  foreach ($name in $program) {
    $file = Join-Path $folder $name
    try { Switch-File $file "$file.old"; $in += $name } catch { $held = $name; $in += $name; break }
  }
  if ($held) {
    foreach ($name in $in) {
      $file = Join-Path $folder $name
      if (-not (Test-Path -LiteralPath "$file.old")) { continue }
      try { Switch-File $file '' '.old' } catch { }      # it stays newer: FCC still offers Update it, which puts all of them in
    }
  } else {
    $version = 'copied'                      # run from a copy of FCC's own folder: FCC's files are always the newer ones
    try { $version = ([string](Get-Content -Raw -LiteralPath (Join-Path $here 'fcc-label-helper.version') -ErrorAction Stop)).Trim() } catch { }
    Write-File 'fcc-label-helper.version' $version
  }
  Clear-Newer
  return $held
}

function Write-Entries {
  # Its icon, its place in the Start menu and in Windows' list of apps. Answers '', or what Windows
  # said: the helper runs without them.
  try {
    try { [FccTray]::SaveIcon((Join-Path $folder 'FCC label helper.ico')) } catch { }       # an older one in use will do
    [void](New-Item -ItemType Directory -Force -Path (Split-Path -Parent ([FccTray]::StartMenuLink)))
    [FccTray]::Link([FccTray]::StartMenuLink, $folder, $true)
    [void](New-Item -Path $appsKey -Force)
    $remove = '"{0}\System32\conhost.exe" "{1}" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{2}" -Remove' -f $env:SystemRoot, $powershell, (Join-Path $folder 'fcc-label-setup.ps1')
    $values = [ordered]@{ DisplayName = 'FCC label helper'; Publisher = 'Filament Command Center'; DisplayIcon = (Join-Path $folder 'FCC label helper.ico')
      DisplayVersion = ([string](Get-Content -Raw -LiteralPath (Join-Path $folder 'fcc-label-helper.version'))).Trim(); InstallLocation = $folder; UninstallString = $remove; InstallDate = (Get-Date -Format 'yyyyMMdd') }
    foreach ($k in $values.Keys) { [void](New-ItemProperty -Path $appsKey -Name $k -Value $values[$k] -PropertyType String -Force) }
    foreach ($k in 'NoModify', 'NoRepair') { [void](New-ItemProperty -Path $appsKey -Name $k -Value 1 -PropertyType DWord -Force) }
    return ''
  } catch { return $_.Exception.Message }
}

# --- starting it ---------------------------------------------------------------------
# How a person starts it: from the Start menu, but for a copy put there by hand.
$startIt = 'pen the Start menu, type FCC label helper and press Enter.'
if ($folder -eq $here -and -not (Test-Path -LiteralPath (Join-Path $folder 'fcc-label-helper.version'))) { $startIt = "pen its folder, $folder, and double-click FCC label helper.cmd." }
$logSays = ' If nothing shows, ' + (Join-Path $folder 'helper.log') + ' may say why.'
$slowWords = " It hasn't answered yet, but its label icon should show by the clock soon. If it doesn't, o" + $startIt

function Start-Helper($cfg) {
  # Starts the helper as the Start menu does, its window open. Answers 'up' once it has shown it;
  # 'ended' when what was started is gone again; 'slow' when it hasn't answered in $startS seconds.
  $link = [FccTray]::StartMenuLink
  $me = New-Object Security.Principal.WindowsPrincipal ([Security.Principal.WindowsIdentity]::GetCurrent())
  $p = $null
  # From an administrator's window it still runs as you do every day: Explorer starts it.
  if ($me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) -and -not $testRoot -and (Test-Path -LiteralPath $link)) { Start-Process -FilePath (Join-Path $env:SystemRoot 'explorer.exe') -ArgumentList ('"{0}"' -f $link) }
  else { $p = [FccTray]::Launch($folder, $true) }
  $signal = Get-Signal $cfg
  $until = (Get-Date).AddSeconds($startS)
  while ((Get-Date) -lt $until) {
    $over = $null -ne $p -and $p.HasExited
    if ([FccTray]::ShowOther($signal, 2000)) { return 'up' }
    if ($over) { return 'ended' }
    Start-Sleep -Milliseconds 300
  }
  return 'slow'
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

function Confirm-Going($one, [string]$at) {
  # A person says whether this set-up may take the place of a helper that prints for something else, or
  # one it can't place. Two helpers on one label printer would spoil each other's labels. One this FCC
  # gives no labels any more is no question.
  $wait = " If it is printing now, wait until it's done."
  $leave = 'Leave it as it is'
  $title = ''
  if ($null -eq $one.cfg) {
    if ($one.folder -eq $folder) { return }
    $title = 'End the label helper that runs?'
    $what = if ($one.folder) { "The label helper in {0} runs, but its settings can't be read, so" -f $one.folder } else { 'A label helper started by hand runs in a PowerShell window on this PC, and' }
    $words = "$what the set-up can't tell which label printer it prints on. Two helpers on one label printer spoil each other's labels, so it has to end first.$wait"
    $yes = 'End it'
  } elseif ($one.who) {
    $title = 'Set this PC up for another label printer?'
    $words = "The label helper on this PC prints for {0} in FCC. From now on it would print for the one you picked in FCC instead.$wait" -f (Get-The ([string]$one.who.name))
    $yes = 'Set it up'
  } elseif (([string]$one.cfg.fcc_url).TrimEnd('/') -eq $at) { return }
  else {
    $title = 'Switch this PC to this FCC?'
    $words = "The label helper on this PC prints labels for the FCC at {0}. One helper prints for one FCC, so from now on it would print for the FCC at {1} instead.$wait" -f ([string]$one.cfg.fcc_url).TrimEnd('/'), $at
    $yes = 'Switch it'
  }
  if ([Question]::Alone($title, $words, @($yes, $leave), 1, 1) -ne 0) { Stop-SetUp 'Nothing was changed.' }
}

function Install-Helper {
  if (-not $Fcc -or -not $Printer) { Stop-SetUp "It needs FCC's address and its label printer. Copy the line from FCC's Settings, Label Printers." }
  $at = $Fcc.TrimEnd('/')
  Say ''
  Say 'FCC label helper' 'Cyan'
  $all = @(Get-Helpers)
  foreach ($h in $all) { $h.who = Get-Who $at $h.cfg }
  # The ones for this label printer in this FCC: their place is this one's, with nothing to ask.
  $mine = @($all | Where-Object { $_.who -and [string]$_.who.id -eq $Printer })
  # Its settings: what a person changed by hand in the file of the helper whose place it takes.
  $known = @($all | Where-Object { $_.cfg })
  $from = @($mine) + @($known | Where-Object { $_.folder -eq $folder }) + @(if ($known.Count -eq 1) { $known })
  $values = Get-Kept $(if ($from.Count) { $from[0].cfg })
  $going = @($all | Where-Object { $mine -contains $_ -or $_.folder -eq $folder -or -not $_.cfg -or (Test-Shares $values $_.cfg) })
  foreach ($h in $going) { if ($mine -notcontains $h) { Confirm-Going $h $at } }
  $new = -not (Test-Path -LiteralPath $folder)
  try { Copy-Newer } catch { $why = $_.Exception.Message; Clear-Newer; if ($new) { Remove-Empty }; Stop-SetUp ("Windows didn't let the set-up write to {0} ({1}). Nothing was changed." -f $folder, $why) }
  $got = $null
  try {
    $got = Get-Claim $at ($mine.Count -gt 0)
    if ($got.error -eq 'elsewhere') {
      $a = [Question]::Alone('Set it up on this PC?', [string]$got.msg, @('Set it up here', 'Leave it as it is'), 1, 1)
      if ($a -ne 0) { Stop-SetUp 'Nothing was changed.' }
      $got = Get-Claim $at $true
    }
    if (-not $got.printer) { Stop-SetUp ([string]$got.msg) }
  } catch { Clear-Newer; if ($new) { Remove-Empty }; throw }
  Say ("  Setting this PC up for {0}, for the FCC at {1}." -f (Get-The ([string]$got.printer.name)), $at)
  # On the disk first: the helper that runs has read its own settings and files, and goes on until these are there.
  $now = [ordered]@{ fcc_url = $at; token = [string]$got.printer.token; label_printer = [string]$got.printer.id; label_printer_name = [string]$got.printer.name }
  foreach ($k in $values.Keys) { $now[$k] = $values[$k] }
  try { Write-File 'fcc-label-helper.json' (($now | ConvertTo-Json) + "`r`n") }
  catch {
    $why = $_.Exception.GetBaseException().Message; Clear-Newer; if ($new) { Remove-Empty }
    Stop-SetUp ("FCC gave this PC the label printer, but Windows didn't let the set-up write the helper's settings ({0}), so it can't print yet. Run this again in a few minutes." -f $why)
  }
  $held = Switch-Program
  if ($held -and -not (Test-Path -LiteralPath (Join-Path $folder 'fcc-label-helper.version'))) { Stop-SetUp ("Windows didn't let the set-up write {0}. Run this again in a few minutes." -f $held) }
  # Its places in Windows before the older ones go: cut short here, this PC still starts one at log-in.
  $entries = Write-Entries
  foreach ($h in $all) { if ($going -notcontains $h -and $h.folder) { try { [FccTray]::KeepStart($h.folder) } catch { } } }
  $login = ''
  try { [FccTray]::StartAtLogIn($folder, $true) } catch { $login = $_.Exception.Message }
  foreach ($h in $going) {
    Stop-Running $h
    if ($h.folder -and $h.folder -ne $folder) {
      try { [FccTray]::StartAtLogIn($h.folder, $false) } catch { }
      $what = if ($h.id) { '  Ended the helper in {0}.' } else { '  The helper in {0} no longer starts when you log in.' }
      # FCC's own copy of these files, run from there, is no folder to delete.
      Say (($what -f $h.folder) + $(if (Test-Path -LiteralPath (Join-Path $h.folder 'get.ps1')) { '' } else { ' You can delete that folder.' }))
    }
    # The label printer it printed for has no helper now, and its FCC should know.
    if ($h.cfg -and $h.cfg.token -and $mine -notcontains $h) {
      $where = if ($h.who) { $at } else { ([string]$h.cfg.fcc_url).TrimEnd('/') }
      if ($where) { try { [void](Invoke-Fcc $where '/api/label_jobs/goodbye' @{ pc = [string]$env:COMPUTERNAME } ([string]$h.cfg.token) 6) } catch { } }
    }
  }
  Say ("  The helper is in {0}." -f $folder)
  if (-not $entries -and -not $login) { Say '  It is in the Start menu as FCC label helper, and it starts when you log in.' }
  elseif ($entries) { Say ("  Windows didn't let the set-up add it to the Start menu and the list of apps ({0})." -f $entries) 'Yellow' }
  if ($login) { Say ("  Windows didn't let it start when you log in ({0})." -f $login) 'Yellow' }
  if ($held) { Say ("  Another program is using {0}, so the helper's older files stay for now: choose Update it from its icon in a few minutes." -f $held) 'Yellow' }
  if ($got.warning) { Say ("  {0}" -f $got.warning) 'Yellow' }
  if (-not [FccTray]::Free((Get-Signal ([pscustomobject]$now)))) {
    Stop-SetUp ("The helper is set up, but one that was started by hand in a PowerShell window still runs, and the set-up can't find it. Close that window (its title is FCC label helper), then o" + $startIt)
  }
  Say '  Starting it now.'
  $how = Start-Helper ([pscustomobject]$now)
  if ($how -eq 'up') {
    Say "Done: its window is open, and its label icon is by the clock. If you don't see the icon, press the ^ there and drag it beside the clock." 'Green'
  } elseif ($how -eq 'slow') { Stop-SetUp ('The helper is set up and starting.' + $slowWords) }
  else { Stop-SetUp ("The helper is set up, but it didn't start. O" + $startIt + $logSays) }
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
    # It shows no window of its own (Windows would hide the first one of a program started hidden, and
    # nobody could answer it): what it has to say, this one says once the turn is over.
    $p = Start-Process -FilePath $powershell -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File "{0}" -Over' -f (Join-Path $new 'fcc-label-setup.ps1')) -WindowStyle Hidden -PassThru
    [void]$p.Handle           # held, or Windows forgets how it ended
    $p.WaitForExit()          # that one alone: Start-Process -Wait waits for the helper it starts as well
    if ($p.ExitCode -ne 0) {
      $words = ''
      try { $words = [IO.File]::ReadAllText((Join-Path $new 'said.txt')).Trim() } catch { }
      if (-not $words) { $words = "The update stopped part-way, and nothing says why. If the label icon isn't by the clock, o" + $startIt }
      Stop-SetUp $words
    }
  } finally { Remove-Item -LiteralPath $new -Recurse -Force -ErrorAction SilentlyContinue }
}

function Install-Over {
  # The newer files, in place of the ones there: its settings, its token and whether it starts at
  # log-in stay as they are. The helper that runs is ended only once they are in.
  $cfg = Read-Settings (Join-Path $folder 'fcc-label-helper.json')
  if (-not $cfg) { Stop-SetUp "The helper's settings can't be read, so it wasn't updated. Set this PC up again from FCC's Settings, Label Printers." }
  Copy-Newer
  $held = Switch-Program
  if ($held) { Stop-SetUp ("The helper wasn't updated: another program is using {0}, so Windows didn't let the set-up replace it. The one you had runs on. Choose Update it again in a few minutes." -f $held) }
  $atLogIn = [FccTray]::StartsAtLogIn($folder)
  [void](Write-Entries)
  if ($atLogIn) { [FccTray]::StartAtLogIn($folder, $true) }
  foreach ($h in @(Get-Helpers)) { if ($h.folder -eq $folder) { Stop-Running $h } }
  Add-Log "Updated: FCC's newer label helper is in its place."
  $how = Start-Helper $cfg
  if ($how -eq 'slow') { Stop-SetUp ('The helper was updated and is starting.' + $slowWords) }
  if ($how -ne 'up') { Stop-SetUp ('The helper was updated, but it did not start again. O' + $startIt + $logSays) }
}

function Restart-Helper {
  # A person said the one that runs is stuck: it is ended, and started again.
  $cfg = Read-Settings (Join-Path $folder 'fcc-label-helper.json')
  if (-not $cfg) { Stop-SetUp "The helper's settings can't be read, so nothing was changed. Set this PC up again from FCC's Settings, Label Printers." }
  $signal = Get-Signal $cfg
  $all = @(Get-Helpers | Where-Object { $_.id })
  foreach ($h in $all) { if ($h.folder -eq $folder -or ($h.cfg -and (Get-Signal $h.cfg) -eq $signal)) { Stop-Running $h -Now } }
  # One the set-up can't place (started inside its folder, or its settings can't be read) may be it.
  foreach ($h in $all) { if (-not $h.cfg -and -not [FccTray]::Free($signal)) { Stop-Running $h -Now } }
  if (-not [FccTray]::Free($signal)) { Stop-SetUp ("The one that runs was started by hand in a PowerShell window, and the set-up can't find it. Close that window (its title is FCC label helper), then o" + $startIt) }
  $how = Start-Helper $cfg
  if ($how -eq 'slow') { Stop-SetUp ('The label helper was ended and is starting again.' + $slowWords) }
  if ($how -ne 'up') { Stop-SetUp ('The label helper did not start again. O' + $startIt + $logSays) }
}

# --- taking it off -------------------------------------------------------------------
function Remove-Helper {
  Assert-Installed
  $cfg = Read-Settings (Join-Path $folder 'fcc-label-helper.json')
  $for = if ($cfg -and $cfg.label_printer_name) { " for " + (Get-The ([string]$cfg.label_printer_name)) } else { '' }
  $wait = "then wait in FCC until a PC is set up for it again, from FCC's Settings, Label Printers."
  # What goes with it, by FCC's own word: a helper FCC no longer gives labels to loses nothing.
  $o = $null
  $at = if ($cfg) { ([string]$cfg.fcc_url).TrimEnd('/') } else { '' }
  if ($at -and $cfg.token) { try { $o = Invoke-Fcc $at '/api/label_jobs/hello' @{ look = $true; pc = [string]$env:COMPUTERNAME } ([string]$cfg.token) 6 } catch { } }
  $words = if ($o -and $o.printer) { "Labels you print$for $wait" }
    elseif ($o -and $o.error -eq 'bad_token') { "{0} Taking it off this PC loses nothing." -f (([string]$o.msg) -replace " (Set this PC up again|Set a PC up again) from FCC's Settings, Label Printers\.$", '') }
    else { "FCC isn't answering now, so the set-up can't tell whether it still sends this PC labels. If it does, labels you print$for " + $wait.Substring(5) }
  $a = [Question]::Alone('Remove the label helper from this PC?', $words, @('Remove it', 'Keep it'), 1, 1)
  if ($a -ne 0) { return }
  foreach ($h in @(Get-Helpers)) { if ($h.folder -eq $folder) { Stop-Running $h } }
  $heard = $false
  if ($at -and $cfg.token) { try { $o = Invoke-Fcc $at '/api/label_jobs/goodbye' @{ pc = [string]$env:COMPUTERNAME } ([string]$cfg.token) 20; $heard = ($o.success -eq $true -or $o.error -eq 'bad_token') } catch { } }
  try { [FccTray]::StartAtLogIn($folder, $false) } catch { }
  if (Test-Path -LiteralPath ([FccTray]::StartMenuLink)) { Remove-Item -LiteralPath ([FccTray]::StartMenuLink) -Force -ErrorAction SilentlyContinue }
  if (Test-Path $appsKey) { Remove-Item -Path $appsKey -Recurse -Force -ErrorAction SilentlyContinue }
  Clear-Newer
  foreach ($f in $program + $beside) { $file = Join-Path $folder $f; if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue } }
  Remove-Empty
  $more = if ($heard) { '' } else { " FCC didn't answer, so its Settings may still show this PC: press Set up its PC$([char]0x2026) there when you need it." }
  if (Test-Path -LiteralPath $folder) { $more += " Its folder is still there, with a file another program was using or one of your own: {0}" -f $folder }
  $script:last = @('The label helper is off this PC', ("You can set it up again from FCC's Settings, Label Printers." + $more))
}

try {
  Set-Location -LiteralPath ([IO.Path]::GetTempPath())
  $code = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $here 'fcc-label-tray.cs')
  Add-Type -TypeDefinition $code -ReferencedAssemblies System.Windows.Forms, System.Drawing
} catch {
  $why = "The label helper can't run on this PC: Windows didn't build its icon ({0}). Nothing was changed." -f $_.Exception.Message
  if ($console -or $Over) { Tell '' $why } else { Add-Type -AssemblyName System.Windows.Forms; [void][System.Windows.Forms.MessageBox]::Show($why, 'FCC label helper') }
  exit 4
}
# One set-up at a time. -Over runs in -Update's turn.
$one = $null
if (-not $Over) {
  $turn = $false
  try {
    $one = New-Object Threading.Mutex($false, [FccTray]::SignalFor('set-up', '', ''))
    $turn = $one.WaitOne($turnS * 1000)
  } catch [Threading.AbandonedMutexException] { $turn = $true } catch { }      # an administrator's window has it: not even to be looked at
  if (-not $turn) {
    Tell 'FCC label helper' 'Another set-up of the label helper is open on this PC. Answer its question first, then run this again. Nothing was changed.'
    exit 1
  }
}
$last = $null
$exit = 0
try {
  if ($Remove) { Remove-Helper } elseif ($Update) { Update-Helper } elseif ($Restart) { Restart-Helper } elseif ($Over) { Install-Over } else { Install-Helper }
} catch [System.OperationCanceledException] {
  $last = @('FCC label helper', $_.Exception.Message)
  $exit = 1
} catch {
  $last = @('FCC label helper', ("The set-up stopped part-way: {0}" -f $_.Exception.Message))
  $exit = 2
}
# What is left is words to read: they hold up no other set-up.
if (-not $Over) { $one.ReleaseMutex() }
if ($last) { Tell $last[0] $last[1] }
exit $exit
