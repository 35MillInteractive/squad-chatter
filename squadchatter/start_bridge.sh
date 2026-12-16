#!/bin/sh
# Resolve bridge data relative to the mod even when started from a different directory.
set -eu
cd -P -- "$(dirname -- "$0")"
if ! command -v python3 >/dev/null 2>&1; then
    printf '%s\n' 'Squad Chatter needs Python 3 on your PATH.' >&2
    exit 1
fi
exec python3 ./squadchatter_bridge.py "$@"
