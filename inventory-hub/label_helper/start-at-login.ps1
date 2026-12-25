# Starts FCC's label helper by itself when you log in to this PC, or stops doing so
# (Derek, 2026-12-24: "Yes to auto start ... but also a way and a reminder to decommission that
# later on if the configuration/loadout of the label printer changes").
#
#   start-at-login.ps1           start it at log-in from now on, and now if it isn't running
#   start-at-login.ps1 -Remove   stop starting it at log-in, and stop it now
#   start-at-login.ps1 -Status   say how it stands, changing nothing
#
# "Start when I log in.cmd" and "Stop starting when I log in.cmd" beside it do the first two with
# a double-click. It puts one shortcut, "FCC label helper", in your own Startup folder, to the
# helper in this folder: so put the folder somewhere it can stay first. Nothing is installed, and
# it needs no administrator. Windows lists it too: Settings, Apps, Startup.
param(
  [switch]$Remove,
  [switch]$Status,
  [switch]$NoStart,             # set it up without starting it now
  [string]$StartupFolder = ''   # another folder than your Startup folder (the tests')
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$helper = Join-Path $here 'fcc-label-helper.ps1'
$starter = Join-Path $here 'FCC label helper.cmd'
$settings = Join-Path $here 'fcc-label-helper.json'
$name = 'FCC label helper'
if (-not $StartupFolder) { $StartupFolder = [Environment]::GetFolderPath('Startup') }
$link = Join-Path $StartupFolder ($name + '.lnk')

function Get-Running {
  # This folder's helper, running and printing for FCC: never one run by hand to check it. Its
  # callers wrap it in @(): PowerShell hands back a list of one bare, with no Count.
  return @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object {
    $_.CommandLine -and $_.CommandLine.IndexOf($helper, [StringComparison]::OrdinalIgnoreCase) -ge 0 -and
    $_.CommandLine -notmatch '\s-(Check|DryRun|Once)\b' })
}

function Test-SwitchedOff {
  # Whether Windows' own list (Settings, Apps, Startup) has it switched off.
  $key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder'
  try { $v = (Get-ItemProperty -Path $key -ErrorAction Stop).($name + '.lnk') } catch { return $false }
  return ($v -is [byte[]] -and $v.Length -gt 0 -and ($v[0] -band 1) -eq 1)
}

if ($Remove) {
  $had = Test-Path $link
  if ($had) { Remove-Item $link }
  $running = @(Get-Running)
  foreach ($p in $running) { try { Stop-Process -Id $p.ProcessId -Force -ErrorAction Stop } catch { } }
  Write-Host $(if ($had) { "The label helper no longer starts when you log in." } else { "The label helper wasn't set to start when you log in." })
  if ($running.Count) { Write-Host 'It was running, and is stopped. If a label was printing, FCC asks you about it at the top of its print queue.' }
  Write-Host 'Printing from another PC now? Set the helper up there. No label printer any more? Take it off the list in FCC (Settings, Label Printers), then delete this folder:'
  Write-Host ("  {0}" -f $here)
  exit 0
}

if ($Status) {
  $running = @(Get-Running)
  if (-not (Test-Path $link)) { Write-Host "It doesn't start when you log in." }
  elseif (Test-SwitchedOff) { Write-Host "It is set to start when you log in, but Windows has it switched off (Settings, Apps, Startup)." }
  else { Write-Host 'It starts when you log in.' }
  Write-Host $(if ($running.Count) { 'It is running now.' } else { "It isn't running now." })
  if (Test-Path $settings) { Write-Host ("It prints for FCC at {0}." -f (Get-Content -Raw -Encoding UTF8 $settings | ConvertFrom-Json).fcc_url) }
  exit 0
}

if (-not (Test-Path $settings)) {
  Write-Host 'Set the helper up first: it has no fcc-label-helper.json yet. README.md says how, under "Setting it up".'
  exit 2
}
$shell = New-Object -ComObject WScript.Shell
$s = $shell.CreateShortcut($link)
$s.TargetPath = $starter
$s.WorkingDirectory = $here
$s.WindowStyle = 7                # minimized
$s.Description = "Prints the labels FCC sends to the label printer on this PC. To turn it off: Windows Settings, Apps, Startup."
$s.Save()
Write-Host 'The label helper starts when you log in to this PC from now on, minimized.'
if (Test-SwitchedOff) { Write-Host "Windows has it switched off, though: switch FCC label helper on in Windows Settings, Apps, Startup." }
if (-not $NoStart) {
  if (@(Get-Running).Count) { Write-Host 'It is running already.' }
  else { Start-Process -FilePath $starter -WorkingDirectory $here -WindowStyle Minimized; Write-Host 'It is starting now.' }
}
Write-Host 'If the label printer moves to another PC, is replaced or goes, turn this off here: "Stop starting when I log in.cmd" in this folder, or Windows Settings, Apps, Startup.'
