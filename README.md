# Crypto AI Assistant

轻量化的加密合约监控与 AI 分析助手，面向 Linux / WSL / VPS 场景设计。

它把系统拆成三条独立链路：

- 数据采集：只负责从 Binance 增量更新本地数据库
- 分析与通知：只读取本地数据库，做定时分析与异常提醒
- WebUI：查看状态、管理币种、补齐数据、查看历史分析

## 当前特性

- Binance Futures 多周期 K 线本地落库
- 5m / 15m / 1h 等周期指标计算
- 独立 `data-worker` 与 `analysis-worker`
- 分析前数据新鲜度检查
- Telegram 命令：
  - `/help`
  - `/status`
  - `/list`
  - `/refresh BTCUSDT`
  - `/analyze BTCUSDT`
  - `/summary BTCUSDT`
  - `/ask BTCUSDT 现在适合怎么做`
- WebUI 页面：
  - 仪表盘
  - 币种管理
  - 数据采集
  - 分析运维
  - 配置页
  - 历史分析

## 架构说明

### 1. Data Worker

只负责：

- 增量补缺
- 指标更新
- 数据健康状态记录

不会做：

- AI 分析
- Telegram 行情推送

### 2. Analysis Worker

只负责：

- 固定时刻定时分析
- 事件提醒
- Telegram 命令分析

分析时：

- 只读取本地数据库
- 先检查数据是否新鲜
- 数据过期则跳过 AI，并发送告警

### 3. WebUI

只负责：

- 管理配置
- 查看运行状态
- 手动补齐数据
- 手动立即分析

## 目录结构

```text
app/                     FastAPI WebUI
data/                    SQLite 数据目录
docs/                    项目说明
scripts/                 安装与启动脚本
ai_runtime.py            AI 调用
binance_runtime.py       Binance REST 接口
data_worker_loop_runtime.py
worker_execute_runtime.py
worker_loop_runtime.py
manage.py                CLI 入口
settings_runtime.py      配置读取
```

## 本地安装

### 方式一：一键安装

```bash
bash scripts/install.sh
```

安装脚本会：

- 创建 `.venv`
- 安装依赖
- 初始化数据库
- 复制 `.env.example` 为 `.env`（若不存在）

### 方式二：手动安装

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py init-db
```

然后编辑 `.env`，至少补上：

- `AI_API_KEY`
- `AI_MODEL`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

## 本地运行

### 启动 WebUI

```bash
bash scripts/start-webui.sh
```

### 启动数据采集 Worker

```bash
bash scripts/start-data-worker.sh
```

### 启动分析 Worker

```bash
bash scripts/start-analysis-worker.sh
```

默认访问：

- WebUI: [http://127.0.0.1:8000](http://127.0.0.1:8000)

## CLI 常用命令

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

## Docker 安装

### 启动

```bash
docker compose up -d --build
```

默认会启动：

- `webui`
- `data-worker`
- `analysis-worker`

### 查看日志

```bash
docker compose logs -f webui
docker compose logs -f data-worker
docker compose logs -f analysis-worker
```

## Telegram BotFather 命令建议

可直接配置为：

```text
help - 查看命令帮助
status - 查看系统状态
list - 查看当前币种配置
refresh - 补齐一个币种的本地数据
analyze - 基于本地数据立即分析
summary - 查看币种快速摘要
ask - 针对币种直接提问
```

## 发布前建议

在正式发布到 GitHub 前，建议再确认：

- `.env` 不要提交
- `data/market.db` 不要提交真实数据
- README 截图更新
- Docker 与本地安装都验证一次

## 许可证

当前项目已附带 `MIT` 许可证。