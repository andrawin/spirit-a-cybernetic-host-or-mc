#!/bin/bash
# Pocket spirit installer for macOS.
# Double-click it (first time: right-click > Open), or in Terminal:  ./install-mac.command
# Add --light for 8 GB Macs (it picks this by itself when memory is low).
# Safe to run again: it skips what's already done.
set -e
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$PATH"
KOKORO="https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"

step() { printf "\n\033[1;35m== %s ==\033[0m\n" "$1"; }

LIGHT=0
[ "$1" = "--light" ] && LIGHT=1
GB=$(( $(sysctl -n hw.memsize) / 1073741824 ))
if [ "$GB" -lt 12 ]; then LIGHT=1; fi
echo "Pocket spirit setup. This Mac has ${GB} GB of memory$([ $LIGHT = 1 ] && echo ', so it gets the lighter setup')."
echo "It downloads about 6 GB and takes 30 to 60 minutes. Keep this window open."

step "1/5 Ollama (the brain)"
if ! command -v ollama >/dev/null 2>&1 && [ ! -d /Applications/Ollama.app ]; then
  echo "Ollama isn't installed. Opening its download page."
  echo "Install it, open it once, then run this installer again."
  open "https://ollama.com/download"
  read -n 1 -s -r -p "Press any key to close."
  exit 1
fi
open -a Ollama 2>/dev/null || true
for i in $(seq 1 30); do ollama list >/dev/null 2>&1 && break; sleep 1; done

step "2/5 uv (Python manager)"
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
uv --version

step "3/5 Python packages"
cd spirit
[ -d .venv ] || uv venv --python 3.12
uv pip install -r requirements.txt

step "4/5 Voice (Kokoro, about 350 MB)"
mkdir -p voices
for f in kokoro-v1.0.onnx voices-v1.0.bin; do
  [ -s "voices/$f" ] || curl -L --fail --progress-bar -o "voices/$f" "$KOKORO/$f"
done

step "5/5 Brain and ears (the big downloads)"
MODEL=gemma3:4b; WHISPER=large-v3-turbo
if [ $LIGHT = 1 ]; then MODEL=gemma3:1b; WHISPER=small; fi
ollama pull "$MODEL"
echo "Downloading Whisper $WHISPER (no progress bar, it can take a while)..."
uv run python -c "from faster_whisper import WhisperModel; WhisperModel('$WHISPER', device='cpu', compute_type='int8'); print('Whisper ready')"
if [ $LIGHT = 1 ]; then
  uv run python -c "
import json; p='character.json'; c=json.load(open(p))
c['model']='$MODEL'; c['whisper_model']='$WHISPER'
json.dump(c, open(p,'w'), indent=2, ensure_ascii=False)
print('character.json set to the lighter setup')"
fi

printf "\n\033[1;32mAll set.\033[0m Start your spirit with start-mac.command.\n"
read -n 1 -s -r -p "Press any key to close."
