#!/usr/bin/env bash
# One local setup pass. Does not install packages or submit work to an LLM.
set -euo pipefail
cd -- "$(dirname -- "$0")"
if ! command -v python3 >/dev/null || ! python3 -c 'import sys,sqlite3; sys.exit(sys.version_info < (3, 11) or not sys.platform.startswith("linux"))'; then
    echo "Use Linux with Python 3.11 or newer and SQLite support." >&2
    exit 2
fi
if ! command -v git >/dev/null; then
    echo "Git is required. On Ubuntu run sudo apt install git." >&2
    exit 2
fi
python3 -m aidc init
python3 -m aidc demo
echo
echo "Offline test passed. Checking the local OpenCode command."
if python3 -m aidc doctor; then
    echo "When ready, try one public example with python3 -m aidc smoke --live"
else
    echo "Offline mode works. Review the doctor output before using live mode."
fi
