#!/bin/sh
# Check and set up the Godot Game Master starter. See mcp_server/tools/gm_setup.py for what it does.
#   ./setup.sh          check, then propose steps and ask before each one
#   ./setup.sh check    report only; changes nothing
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
for py in python3 python; do
  if command -v "$py" >/dev/null 2>&1; then
    exec "$py" "$here/mcp_server/tools/gm_setup.py" "$@"
  fi
done
echo "Python 3.10 or newer is required and was not found. Install it with your package manager, then run ./setup.sh again." >&2
exit 1
