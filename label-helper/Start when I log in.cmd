@echo off
rem FCC's label helper starts when you log in to this PC, from now on (and now).
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-at-login.ps1"
pause
