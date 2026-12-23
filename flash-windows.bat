@echo off
rem Puts the spirit firmware on the board. Plug it in with a data USB cable first.
rem Easier option: https://andrawin.github.io/spirit-a-cybernetic-host-or-mc/ in Chrome or Edge.
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
cd /d "%~dp0"
echo Flashing the board (about a minute). esptool finds the board by itself.
uvx esptool --chip esp32s3 --baud 115200 write-flash 0x0 docs\spirit-esp32s3.bin
echo.
echo Done. The board restarts and shows SETUP: join its Spirit-XXXX Wi-Fi and open 192.168.4.1.
pause
