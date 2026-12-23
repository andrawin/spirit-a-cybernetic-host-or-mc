@echo off
rem Pocket spirit installer for Windows. Double-click it. Add -Light for 8 GB laptops.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install\install-windows.ps1" %*
pause
