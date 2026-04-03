#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

if [ ! -f ".env" ]; then
  cp .env.example .env
fi

mkdir -p data logs config
python manage.py init-db

echo "Install complete."
echo "Next:"
echo "  1. Edit .env"
echo "  2. bash scripts/start-webui.sh"
echo "  3. bash scripts/start-data-worker.sh"
echo "  4. bash scripts/start-analysis-worker.sh"