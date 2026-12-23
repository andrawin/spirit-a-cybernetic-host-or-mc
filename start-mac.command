#!/bin/bash
# Starts the spirit's brain and opens its setup page. Leave this window open while you talk to it.
# Options:  --local  --cloud1  --cloud2  --no-browser
cd "$(dirname "$0")/spirit"
export PATH="$HOME/.local/bin:$PATH"
open -a Ollama 2>/dev/null || true
exec uv run server.py "$@"
