#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

source .venv/bin/activate
source .env 2>/dev/null || true

INTERVAL="${ANALYSIS_WORKER_INTERVAL_SECONDS:-300}"
SUMMARY_TF="${ANALYSIS_SUMMARY_TIMEFRAME:-5m}"
TIMEFRAMES="${DEFAULT_TIMEFRAMES:-5m,15m,1h,4h,8h,1d,1w,1M}"
FOLLOWUP_SYMBOL_VALUE="${FOLLOWUP_SYMBOL:-BTCUSDT}"

python manage.py analysis-worker-loop --interval-seconds "$INTERVAL" --summary-timeframe "$SUMMARY_TF" --timeframes "$TIMEFRAMES" --followup-symbol "$FOLLOWUP_SYMBOL_VALUE"