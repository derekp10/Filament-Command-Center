@echo off
rem Starts FCC's label helper in a window of its own, minimized. Double-click it, or let
rem start-at-login.ps1 start it when you log in. Closing its window stops it.
rem conhost: the plain console window, so it never becomes a tab of another terminal window,
rem which would stop it when that window closes.
start "FCC label helper" /min conhost.exe "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0fcc-label-helper.ps1"
