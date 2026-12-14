#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PORT="${1:-8787}"
echo "Starting ClayBridge Studio on http://127.0.0.1:${PORT} ..."
exec ./.venv/bin/python -m claybridge.cli serve --host 127.0.0.1 --port "${PORT}"
