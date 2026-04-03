# 项目目录结构

## 目标

目录结构需要同时满足：

- 当前在 WSL 中开发方便
- 后续迁移 Linux VPS 方便
- 后续 Docker 打包方便
- 代码、数据、日志、配置分离

## 推荐目录

```text
crypto/
├─ app/
│  ├─ __init__.py
│  ├─ main.py
│  ├─ config.py
│  ├─ web/
│  │  ├─ __init__.py
│  │  └─ app.py
│  ├─ worker/
│  │  ├─ __init__.py
│  │  └─ runner.py
│  └─ storage/
│     ├─ __init__.py
│     └─ db.py
├─ config/
├─ data/
├─ docs/
│  ├─ database-design.md
│  └─ project-structure.md
├─ logs/
├─ migrations/
├─ scripts/
├─ .env.example
├─ .gitignore
├─ Dockerfile
├─ docker-compose.yml
├─ PROJECT_SPEC.md
├─ pyproject.toml
└─ README.md
```

## 分层说明

### `app/web`

职责：

- 后台页面
- 健康检查接口
- 配置管理接口
- 历史记录查询接口

### `app/worker`

职责：

- 行情采集
- 历史补数
- 增量更新
- 指标计算
- 触发规则判断
- AI 调用
- Telegram 通知
- Telegram 追问处理

### `app/storage`

职责：

- 数据库连接
- 仓储访问层
- 后续迁移数据库时的隔离层

### `config`

职责：

- 默认配置模板
- 可版本管理的静态配置

### `data`

职责：

- SQLite 数据库
- 本地持久化数据

说明：

- 该目录应作为 Docker volume 挂载点
- 该目录内容不应提交到 GitHub

### `logs`

职责：

- 文件日志
- 调试日志

说明：

- 生产环境建议同时输出 stdout
- 该目录内容不应提交到 GitHub

### `migrations`

职责：

- 数据库建表脚本
- 数据库迁移脚本

### `scripts`

职责：

- 初始化脚本
- 导入导出脚本
- 备份恢复脚本

## 启动方式建议

后续建议支持：

- `python -m app.main`
- `python -m app.web.app`
- `python -m app.worker.runner`

这样在 WSL、本机 Linux、Docker 中都比较统一。

## 后续扩展建议

当第一版主链路稳定后，再继续拆分：

- `app/collectors`
- `app/indicators`
- `app/triggers`
- `app/ai`
- `app/notify`
- `app/models`
- `app/repositories`

这样可以在不推翻现有骨架的前提下演进。

