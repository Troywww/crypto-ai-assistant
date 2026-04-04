# Docker One-Line Deployment

## One-line bootstrap

```bash
bash -lc "$(curl -fsSL https://raw.githubusercontent.com/Troywww/crypto-ai-assistant/main/scripts/bootstrap-docker.sh)"
```

This will:

- install Docker Engine and Docker Compose plugin if missing
- clone or update the repository
- create `.env` from `.env.example` if needed
- run `docker compose up -d --build`

## Bootstrap with environment variables

```bash
AI_API_KEY="your-key" \
AI_MODEL="gemini-2.5-flash" \
TELEGRAM_BOT_TOKEN="your-bot-token" \
TELEGRAM_CHAT_ID="your-chat-id" \
APP_TIMEZONE="Asia/Shanghai" \
bash -lc "$(curl -fsSL https://raw.githubusercontent.com/Troywww/crypto-ai-assistant/main/scripts/bootstrap-docker.sh)"
```

## After deployment

```bash
cd ~/apps/crypto-ai-assistant
sudo docker compose ps
sudo docker compose logs --tail=100 webui
sudo docker compose logs --tail=100 data-worker
sudo docker compose logs --tail=100 analysis-worker
```
