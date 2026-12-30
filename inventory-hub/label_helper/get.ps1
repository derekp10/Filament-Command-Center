# FCC's label helper: this sets up the PC a label printer is plugged into, so it prints FCC's labels.
# For the label printer: {{NAME}}
#
# This text is all that the line you paste runs. It fetches the helper from your own FCC,
# {{FCC}}, into a folder for temporary files, and runs its set-up from there, which
#   - puts the helper in a folder of yours: %LOCALAPPDATA%\FCC label helper
#   - adds it to your Start menu, and starts it when you log in
#   - takes the place of the label helper this PC has, if any (it asks first when that one prints
#     for something else)
#   - starts it: a label icon by the clock
# It needs no administrator, installs no driver and changes nothing else. To take it off again,
# right-click its icon and choose Remove it from this PC, or use Windows Settings, Apps.
#
# To read what it installs first, open these in your browser:
#   {{FCC}}/api/label_helper/files/fcc-label-setup.ps1     its set-up
#   {{FCC}}/api/label_helper/files/fcc-label-helper.ps1    the helper
#   {{FCC}}/api/label_helper/files/fcc-label-tray.cs       its icon and its window
#   {{FCC}}/api/label_helper/files/FCC%20label%20helper.cmd     what its Start menu entry opens
& {
  if ($PSVersionTable.PSEdition -eq 'Core' -and -not $IsWindows) {
    Write-Host 'The label helper runs on Windows: run this line on the Windows PC the label printer is plugged into.' -ForegroundColor Yellow
    return
  }
  if ($ExecutionContext.SessionState.LanguageMode -ne 'FullLanguage') {
    Write-Host 'Windows only runs signed scripts on this PC (Smart App Control, or a rule of the people who look after it), so the label helper cannot run here. Nothing was changed.' -ForegroundColor Yellow
    return
  }
  $ErrorActionPreference = 'Stop'
  $folder = Join-Path ([IO.Path]::GetTempPath()) ('FCC label helper set-up ' + [Guid]::NewGuid().ToString('N').Substring(0, 8))
  try {
    $got = Invoke-RestMethod -Uri '{{FCC}}/api/label_helper/files' -TimeoutSec 60
    [void](New-Item -ItemType Directory -Path $folder)
    foreach ($f in $got.files) { [IO.File]::WriteAllBytes((Join-Path $folder $f.name), [Convert]::FromBase64String($f.body)) }
    [IO.File]::WriteAllText((Join-Path $folder 'fcc-label-helper.version'), $got.version)
    # From the 32-bit PowerShell (x86) too, in the 64-bit one: Sysnative is Windows' name there for the real System32.
    $system = Join-Path $env:SystemRoot $(if (Test-Path -LiteralPath (Join-Path $env:SystemRoot 'Sysnative')) { 'Sysnative' } else { 'System32' })
    & "$system\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File (Join-Path $folder 'fcc-label-setup.ps1') -Fcc '{{FCC}}' -Printer '{{PRINTER}}'
  } catch {
    Write-Host ("The label helper couldn't be fetched from FCC at {0}, so nothing was changed: {1}" -f '{{FCC}}', $_.Exception.Message) -ForegroundColor Yellow
  } finally {
    if (Test-Path -LiteralPath $folder) { Remove-Item -LiteralPath $folder -Recurse -Force -ErrorAction SilentlyContinue }
  }
}
