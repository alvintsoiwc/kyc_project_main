#!/bin/bash
# Double-click in Finder to start the SoW Verification Agent launcher on macOS.
# First time only (if macOS says it can't be opened):  chmod +x Launch_Mac.command
cd "$(dirname "$0")" || exit 1
export PYTHONUTF8=1
if command -v python3 >/dev/null 2>&1; then
  python3 launcher.py --ui
else
  echo "Python 3 was not found. Install it from https://www.python.org/downloads/ or: brew install python"
fi
read -r -p "Press Enter to close..."
