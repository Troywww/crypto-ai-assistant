#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Troywww/crypto-ai-assistant.git}"
BRANCH="${BRANCH:-main}"
INSTALL_DIR="${INSTALL_DIR:-$HOME/apps/crypto-ai-assistant}"
ENABLE_SYSTEMD="${ENABLE_SYSTEMD:-0}"
APP_PORT="${APP_PORT:-8000}"

require_cmd() {
  command -v "$1" >/dev/null 2>&1
}

ensure_apt_packages() {
  if ! require_cmd apt-get; then
    echo "apt-get not found. Please install git, python3, and python3-venv manually."
    return
  fi

  echo "Installing system packages..."
  sudo apt-get update
  sudo apt-get install -y git python3 python3-venv curl
}

clone_or_update_repo() {
  mkdir -p "$(dirname "$INSTALL_DIR")"
  if [ -d "$INSTALL_DIR/.git" ]; then
    echo "Updating existing repository in $INSTALL_DIR ..."
    git -C "$INSTALL_DIR" fetch origin
    git -C "$INSTALL_DIR" checkout "$BRANCH"
    git -C "$INSTALL_DIR" pull --ff-only origin "$BRANCH"
  else
    echo "Cloning repository to $INSTALL_DIR ..."
    git clone --branch "$BRANCH" "$REPO_URL" "$INSTALL_DIR"
  fi
}

prepare_env_file() {
  cd "$INSTALL_DIR"
  if [ ! -f ".env" ]; then
    cp .env.example .env
  fi

  if [ -n "${AI_API_KEY:-}" ]; then
    sed -i "s|^AI_API_KEY=.*|AI_API_KEY=${AI_API_KEY}|" .env
  fi
  if [ -n "${AI_MODEL:-}" ]; then
    sed -i "s|^AI_MODEL=.*|AI_MODEL=${AI_MODEL}|" .env
  fi
  if [ -n "${TELEGRAM_BOT_TOKEN:-}" ]; then
    sed -i "s|^TELEGRAM_BOT_TOKEN=.*|TELEGRAM_BOT_TOKEN=${TELEGRAM_BOT_TOKEN}|" .env
  fi
  if [ -n "${TELEGRAM_CHAT_ID:-}" ]; then
    sed -i "s|^TELEGRAM_CHAT_ID=.*|TELEGRAM_CHAT_ID=${TELEGRAM_CHAT_ID}|" .env
  fi
  if [ -n "${APP_TIMEZONE:-}" ]; then
    sed -i "s|^APP_TIMEZONE=.*|APP_TIMEZONE=${APP_TIMEZONE}|" .env
  fi
}

install_project() {
  cd "$INSTALL_DIR"
  bash scripts/install.sh
}

write_systemd_service() {
  local name="$1"
  local command="$2"
  local service_path="/etc/systemd/system/${name}.service"

  sudo tee "$service_path" >/dev/null <<EOF
[Unit]
Description=${name}
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$INSTALL_DIR
Environment=PYTHONUNBUFFERED=1
ExecStart=/bin/bash -lc 'cd "$INSTALL_DIR" && $command'
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
}

setup_systemd() {
  echo "Setting up systemd services..."
  write_systemd_service "crypto-webui" "bash scripts/start-webui.sh"
  write_systemd_service "crypto-data-worker" "bash scripts/start-data-worker.sh"
  write_systemd_service "crypto-analysis-worker" "bash scripts/start-analysis-worker.sh"

  sudo systemctl daemon-reload
  sudo systemctl enable --now crypto-webui crypto-data-worker crypto-analysis-worker
}

print_summary() {
  cat <<EOF

Bootstrap complete.

Install directory:
  $INSTALL_DIR

WebUI:
  http://<your-vps-ip>:${APP_PORT}

Next steps:
  1. Review $INSTALL_DIR/.env
  2. If you did not set ENABLE_SYSTEMD=1, start services manually:
     bash $INSTALL_DIR/scripts/start-webui.sh
     bash $INSTALL_DIR/scripts/start-data-worker.sh
     bash $INSTALL_DIR/scripts/start-analysis-worker.sh
EOF

  if [ "$ENABLE_SYSTEMD" = "1" ]; then
    cat <<EOF
  3. Check service status:
     sudo systemctl status crypto-webui
     sudo systemctl status crypto-data-worker
     sudo systemctl status crypto-analysis-worker
EOF
  fi
}

main() {
  ensure_apt_packages
  clone_or_update_repo
  prepare_env_file
  install_project

  if [ "$ENABLE_SYSTEMD" = "1" ]; then
    setup_systemd
  fi

  print_summary
}

main "$@"
