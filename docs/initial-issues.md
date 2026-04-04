# Initial GitHub Issues

以下内容可直接复制到 GitHub Issues，作为首批项目任务。

## 1. Improve WebUI layout consistency

**Title**

```text
Improve WebUI layout consistency
```

**Body**

```text
Clean up spacing, typography, table overflow, and card hierarchy across:

- dashboard
- data worker
- analysis worker
- reports
- symbols
- settings

Goals:
- improve visual consistency
- reduce oversized text and uneven spacing
- make table overflow handling more stable
- keep a clean light-theme style
```

## 2. Add systemd service templates

**Title**

```text
Add systemd service templates
```

**Body**

```text
Provide production-ready systemd service templates for:

- webui
- data-worker
- analysis-worker

Goals:
- automatic restart
- startup on boot
- simple deployment on Ubuntu VPS
- documented environment file usage
```

## 3. Add tests for workers and Telegram commands

**Title**

```text
Add tests for workers and Telegram commands
```

**Body**

```text
Add test coverage for:

- data worker refresh flow
- analysis worker freshness gate
- AI failure alert handling
- Telegram command parsing
- /refresh, /analyze, /summary, /ask behavior

Goals:
- reduce regression risk
- make future refactors safer
```

## 4. Production deployment checklist

**Title**

```text
Production deployment checklist
```

**Body**

```text
Create a deployment checklist for VPS usage.

Include:
- environment variables
- reverse proxy
- process management
- database backup
- log rotation
- monitoring and alerting
- Telegram connectivity checks
- AI provider connectivity checks
```