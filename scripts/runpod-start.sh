#!/bin/sh
# Dry-run-only example; preserve the caller's application as the main process.
# Template entrypoint behavior varies; verify before replacing a startup command.
# https://docs.runpod.io/pods/templates/create-custom-template
set -eu
if [ "$#" -eq 0 ]; then
    echo 'Usage: runpod-start.sh APPLICATION [ARG ...]' >&2
    exit 2
fi
export IDLESTOP_HOME="${IDLESTOP_HOME:-/workspace/.idlestop}"
if [ ! -f "$IDLESTOP_HOME/config.yaml" ]; then
    idlestop init --yes --provider runpod
fi
python - <<'PY'
from pathlib import Path
import os
from idlestop.config import load_config
config = load_config(Path(os.environ['IDLESTOP_HOME']))
if config.enforce or config.action.mode != 'stop':
    raise SystemExit('This example requires dry-run stop-mode config; review it explicitly.')
PY
idlestop start
exec "$@"
