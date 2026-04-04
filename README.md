# Crypto AI Assistant

本地优先的加密合约监控与 AI 分析助手，适合 Linux、WSL、VPS 与 Docker 部署。

项目采用三条独立链路：

- 数据采集：只负责从 Binance 增量更新本地数据库
- 分析与通知：只读取本地数据库，执行定时分析、事件提醒与 Telegram 问答
- WebUI：查看状态、管理币种、补齐数据、查看历史分析

## 核心特性

- Binance Futures 多周期 K 线本地落库
- 5m / 15m / 1h / 4h / 1d / 1w / 1M 指标计算
- 独立 `data-worker` 与 `analysis-worker`
- 分析前数据新鲜度检查
- AI 失败与数据过期 Telegram 告警
- Telegram 命令支持：
  - `/help`
  - `/status`
  - `/list`
  - `/refresh BTCUSDT`
  - `/analyze BTCUSDT`
  - `/summary BTCUSDT`
  - `/ask BTCUSDT 现在适合怎么做`
- WebUI 页面支持：
  - 仪表盘
  - 币种管理
  - 数据采集
  - 分析运维
  - 配置页
  - 历史分析

## Quick Start

### 方式一：本地 / WSL 一键安装

```bash
bash scripts/install.sh
```

安装完成后：

```bash
bash scripts/start-webui.sh
bash scripts/start-data-worker.sh
bash scripts/start-analysis-worker.sh
```

默认访问：

- WebUI: [http://127.0.0.1:8000](http://127.0.0.1:8000)

### 方式二：Docker

```bash
docker compose up -d --build
```

默认会启动：

- `webui`
- `data-worker`
- `analysis-worker`

查看日志：

```bash
docker compose logs -f webui
docker compose logs -f data-worker
docker compose logs -f analysis-worker
```

### 方式三：VPS 一键引导

基础引导命令：

```bash
bash -lc "$(curl -fsSL https://raw.githubusercontent.com/Troywww/crypto-ai-assistant/main/scripts/bootstrap-vps.sh)"
```

如果希望同时创建并启动 `systemd` 服务：

```bash
ENABLE_SYSTEMD=1 APP_TIMEZONE=Asia/Shanghai bash -lc "$(curl -fsSL https://raw.githubusercontent.com/Troywww/crypto-ai-assistant/main/scripts/bootstrap-vps.sh)"
```

更多说明见：

- `docs/vps-deploy.md`

### 方式四：Docker 一键引导

基础引导命令：

```bash
bash -lc "$(curl -fsSL https://raw.githubusercontent.com/Troywww/crypto-ai-assistant/main/scripts/bootstrap-docker.sh)"
```

更多说明见：

- `docs/docker-deploy.md`

## 架构说明

### Data Worker

只负责：

- 增量补缺
- 指标更新
- 数据健康状态记录

不会做：

- AI 分析
- Telegram 行情推送

### Analysis Worker

只负责：

- 固定时刻定时分析
- 事件提醒
- Telegram 命令分析

分析时：

- 只读取本地数据库
- 先检查数据是否新鲜
- 数据过期则跳过 AI，并发送告警

### WebUI

只负责：

- 管理配置
- 查看运行状态
- 手动补齐数据
- 手动立即分析

## 环境变量

复制配置模板并填写至少这些关键项：

```bash
cp .env.example .env
```

至少需要配置：

- `AI_API_KEY`
- `AI_MODEL`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

推荐同时确认：

- `APP_TIMEZONE`
- `DATA_WORKER_INTERVAL_SECONDS`
- `ANALYSIS_WORKER_INTERVAL_SECONDS`
- `SUMMARY_SCHEDULE_TIMES`

## 常用 CLI 命令

### 初始化数据库

```bash
python manage.py init-db
```

### 单次补齐数据

```bash
python manage.py data-worker-run-once --timeframes 5m,15m,1h,4h,8h,1d,1w,1M
```

### 持续运行数据采集

```bash
python manage.py data-worker-loop --interval-seconds 180 --timeframes 5m,15m,1h,4h,8h,1d,1w,1M
```

### 单次分析

```bash
python manage.py analysis-worker-run-once --summary-timeframe 5m --timeframes 5m,15m,1h,4h,8h,1d,1w,1M
```

### 持续运行分析

```bash
python manage.py analysis-worker-loop --interval-seconds 300 --summary-timeframe 5m --timeframes 5m,15m,1h,4h,8h,1d,1w,1M --followup-symbol BTCUSDT
```

## Telegram 命令

建议在 BotFather 中配置为：

```text
help - 查看命令帮助
status - 查看系统状态
list - 查看当前币种配置
refresh - 补齐一个币种的本地数据
analyze - 基于本地数据立即分析
summary - 查看币种快速摘要
ask - 针对币种直接提问
```

## Screenshots

后续建议把 WebUI 截图放在：

```text
docs/screenshots/dashboard.png
docs/screenshots/data-worker.png
docs/screenshots/analysis-worker.png
docs/screenshots/reports.png
```

截图区模板：

```md
## Screenshots

### Dashboard
![Dashboard](./docs/screenshots/dashboard.png)

### Data Worker
![Data Worker](./docs/screenshots/data-worker.png)

### Analysis Worker
![Analysis Worker](./docs/screenshots/analysis-worker.png)

### Reports
![Reports](./docs/screenshots/reports.png)
```

## 目录结构

```text
app/                     FastAPI WebUI
config/                  配置占位目录
data/                    SQLite 数据目录
docs/                    项目说明
logs/                    日志目录
scripts/                 安装与启动脚本
ai_runtime.py            AI 调用
binance_runtime.py       Binance REST 接口
data_worker_loop_runtime.py
worker_execute_runtime.py
worker_loop_runtime.py
manage.py                CLI 入口
settings_runtime.py      配置读取
```

## 全新 VPS 前置条件

如果你的 VPS 是全新 Ubuntu 系统，建议先确认：

- 当前账号有 `sudo` 权限，或直接使用 `root`
- 系统可以正常联网
- 至少安装 `curl`

最小前置命令：

```bash
sudo apt-get update
sudo apt-get install -y curl
```

说明：

- 非 Docker 一键引导脚本会继续安装 `git`、`python3`、`python3-venv`
- Docker 一键引导脚本会继续安装 `git`、`curl`、Docker Engine 与 Docker Compose 插件
- 如果你直接以 `root` 登录，可以把 `sudo` 去掉

## VPS 运维说明

### 1. 使用 `ENABLE_SYSTEMD=1` 时

部署完成后会自动创建并启动：

- `crypto-webui`
- `crypto-data-worker`
- `crypto-analysis-worker`

查看状态：

```bash
sudo systemctl status crypto-webui
sudo systemctl status crypto-data-worker
sudo systemctl status crypto-analysis-worker
```

重启服务：

```bash
sudo systemctl restart crypto-webui crypto-data-worker crypto-analysis-worker
```

停止服务：

```bash
sudo systemctl stop crypto-webui crypto-data-worker crypto-analysis-worker
```

关闭开机自启：

```bash
sudo systemctl disable crypto-webui crypto-data-worker crypto-analysis-worker
```

### 2. 不使用 `ENABLE_SYSTEMD=1` 时

这种方式不会自动开机自启。你需要手动启动：

```bash
cd ~/apps/crypto-ai-assistant
bash scripts/start-webui.sh
bash scripts/start-data-worker.sh
bash scripts/start-analysis-worker.sh
```

如果你想让它们在后台长期运行，建议至少使用：

- `tmux`
- `screen`
- 或直接改用 `ENABLE_SYSTEMD=1`

例如用 `tmux`：

```bash
tmux new -d -s crypto-webui 'cd ~/apps/crypto-ai-assistant && bash scripts/start-webui.sh'
tmux new -d -s crypto-data-worker 'cd ~/apps/crypto-ai-assistant && bash scripts/start-data-worker.sh'
tmux new -d -s crypto-analysis-worker 'cd ~/apps/crypto-ai-assistant && bash scripts/start-analysis-worker.sh'
```

查看后台会话：

```bash
tmux ls
```

停止这些会话：

```bash
tmux kill-session -t crypto-webui
tmux kill-session -t crypto-data-worker
tmux kill-session -t crypto-analysis-worker
```

### 3. 卸载项目

如果你是 `systemd` 方式部署：

```bash
sudo systemctl stop crypto-webui crypto-data-worker crypto-analysis-worker
sudo systemctl disable crypto-webui crypto-data-worker crypto-analysis-worker
sudo rm -f /etc/systemd/system/crypto-webui.service
sudo rm -f /etc/systemd/system/crypto-data-worker.service
sudo rm -f /etc/systemd/system/crypto-analysis-worker.service
sudo systemctl daemon-reload
rm -rf ~/apps/crypto-ai-assistant
```

如果你是手动 / `tmux` 方式部署：

```bash
tmux kill-session -t crypto-webui || true
tmux kill-session -t crypto-data-worker || true
tmux kill-session -t crypto-analysis-worker || true
rm -rf ~/apps/crypto-ai-assistant
```

## 维护者备注

- `.env` 不要提交
- `data/market.db` 不要提交真实数据
- README 截图建议在界面稳定后再更新
- 发布前建议再次验证 Docker 与本地安装流程

## 许可证

本项目使用 `MIT` 许可证。

