@echo off
rem FCC's label helper no longer starts when you log in to this PC, and stops now.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-at-login.ps1" -Remove
pause
