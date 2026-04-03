#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "Start these in separate terminals:"
echo
echo "1. WebUI"
echo "   bash scripts/start-webui.sh"
echo
echo "2. Data Worker"
echo "   bash scripts/start-data-worker.sh"
echo
echo "3. Analysis Worker"
echo "   bash scripts/start-analysis-worker.sh"
