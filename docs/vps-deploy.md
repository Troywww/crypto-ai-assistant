# VPS One-Line Deployment

## Basic bootstrap

```bash
bash -lc "$(curl -fsSL https://raw.githubusercontent.com/Troywww/crypto-ai-assistant/main/scripts/bootstrap-vps.sh)"
```

This will:

- install `git`, `python3`, `python3-venv`, and `curl`
- clone or update the repository
- create `.env` from `.env.example` if needed
- run `scripts/install.sh`

## Bootstrap with systemd services

```bash
ENABLE_SYSTEMD=1 APP_TIMEZONE=Asia/Shanghai bash -lc "$(curl -fsSL https://raw.githubusercontent.com/Troywww/crypto-ai-assistant/main/scripts/bootstrap-vps.sh)"
```

This will additionally create and start:

- `crypto-webui`
- `crypto-data-worker`
- `crypto-analysis-worker`

## Bootstrap with environment variables

You can also pass key settings inline:

```bash
AI_API_KEY="your-key" \
AI_MODEL="gemini-2.5-flash" \
TELEGRAM_BOT_TOKEN="your-bot-token" \
TELEGRAM_CHAT_ID="your-chat-id" \
APP_TIMEZONE="Asia/Shanghai" \
ENABLE_SYSTEMD=1 \
bash -lc "$(curl -fsSL https://raw.githubusercontent.com/Troywww/crypto-ai-assistant/main/scripts/bootstrap-vps.sh)"
```

After bootstrap, you should still review:

- `.env`
- `sudo systemctl status crypto-webui`
- `sudo systemctl status crypto-data-worker`
- `sudo systemctl status crypto-analysis-worker`
