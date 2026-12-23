#!/bin/bash
# Puts the spirit firmware on the board. Plug the board in with a data USB cable first.
# Easier option: the web flasher at https://andrawin.github.io/spirit-a-cybernetic-host-or-mc/ (Chrome or Edge).
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then echo "Run install-mac.command first."; exit 1; fi
PORT=$(ls /dev/cu.usbserial-* /dev/cu.wchusbserial* /dev/cu.usbmodem* 2>/dev/null | head -1)
if [ -z "$PORT" ]; then
  echo "No board found. Plug it in (try another cable if it still doesn't show up) and run this again."
  read -n 1 -s -r -p "Press any key to close."; exit 1
fi
echo "Flashing the board on $PORT (about a minute)..."
uvx esptool --chip esp32s3 --port "$PORT" --baud 115200 write-flash 0x0 docs/spirit-esp32s3.bin
printf "\nDone. The board restarts and shows SETUP: join its Spirit-XXXX Wi-Fi and open 192.168.4.1.\n"
read -n 1 -s -r -p "Press any key to close."
