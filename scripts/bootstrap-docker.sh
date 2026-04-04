#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Troywww/crypto-ai-assistant.git}"
BRANCH="${BRANCH:-main}"
INSTALL_DIR="${INSTALL_DIR:-$HOME/apps/crypto-ai-assistant}"

require_cmd() {
  command -v "$1" >/dev/null 2>&1
}

ensure_apt_packages() {
  if ! require_cmd apt-get; then
    echo "apt-get not found. Please install Docker and git manually."
    return
  fi

  echo "Installing system packages..."
  sudo apt-get update
  sudo apt-get install -y git curl ca-certificates gnupg
}

ensure_docker() {
  if require_cmd docker && docker compose version >/dev/null 2>&1; then
    echo "Docker and Docker Compose already available."
    return
  fi

  echo "Installing Docker..."
  sudo install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  sudo chmod a+r /etc/apt/keyrings/docker.gpg

  . /etc/os-release
  echo \
    "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" | \
    sudo tee /etc/apt/sources.list.d/docker.list >/dev/null

  sudo apt-get update
  sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  sudo usermod -aG docker "$USER" || true
  sudo systemctl enable --now docker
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

start_compose() {
  cd "$INSTALL_DIR"
  sudo docker compose up -d --build
}

print_summary() {
  cat <<EOF

Docker bootstrap complete.

Install directory:
  $INSTALL_DIR

Useful commands:
  cd $INSTALL_DIR
  sudo docker compose ps
  sudo docker compose logs --tail=100 webui
  sudo docker compose logs --tail=100 data-worker
  sudo docker compose logs --tail=100 analysis-worker

WebUI:
  http://<your-vps-ip>:8000

Note:
  If docker group membership was just added, you may need to log out and log back in before using docker without sudo.
EOF
}

main() {
  ensure_apt_packages
  ensure_docker
  clone_or_update_repo
  prepare_env_file
  start_compose
  print_summary
}

main "$@"
