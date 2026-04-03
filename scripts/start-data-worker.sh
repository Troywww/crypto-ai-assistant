#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

source .venv/bin/activate
source .env 2>/dev/null || true

INTERVAL="${DATA_WORKER_INTERVAL_SECONDS:-180}"
TIMEFRAMES="${DEFAULT_TIMEFRAMES:-5m,15m,1h,4h,8h,1d,1w,1M}"

python manage.py data-worker-loop --interval-seconds "$INTERVAL" --timeframes "$TIMEFRAMES"