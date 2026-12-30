@echo off
rem Starts FCC's label helper: the label icon by the clock. Double-click it; its entry in the Start
rem menu opens it too. Started while it runs already, it shows the helper's window. To stop it:
rem right-click the icon, then Quit.
rem conhost, and not the default: Windows Terminal, where it is that, would put it in a tab of its
rem own window. Minimized, then hidden: no window stays but the helper's own.
start "FCC label helper" /min "%SystemRoot%\System32\conhost.exe" "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0fcc-label-helper.ps1" -Tray -Show
