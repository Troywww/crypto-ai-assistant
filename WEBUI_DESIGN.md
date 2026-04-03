# WebUI 页面与接口设计说明

## 1. 文档目标

本设计文档用于定义“合约行情 AI 分析助手”的 WebUI 后台结构、页面职责、交互方式、后端接口范围与配置映射关系，确保后续实现时：

- 配置项完整且不遗漏
- 页面职责边界清晰
- 能覆盖多币种、多周期、AI 分析、Telegram 交互、网络代理、Worker 运维等核心场景
- 适配 1GB VPS 的轻量部署目标

本阶段目标是先完成“可实现的后台设计”，而不是直接做复杂前端工程。

---

## 2. 实现原则

### 2.1 技术方向

- 后端框架：FastAPI
- 模板渲染：Jinja2
- 前端交互：HTMX 或少量原生 JavaScript
- 数据库：SQLite
- 样式：轻量 CSS 或 Bootstrap

### 2.2 设计原则

- 优先解决配置、查看、运维三类核心任务
- 轻量优先，不采用重型前后端分离架构
- 所有关键动作都应可从页面直接触发
- 全局配置与币种级配置分层
- 敏感配置不以明文回显
- 页面信息密度高，但保持可扫读

---

## 3. WebUI 总体导航

建议采用左侧导航，页面结构如下：

1. 仪表盘
2. 币种管理
3. AI 配置
4. Telegram 配置
5. 触发与调度
6. 网络与代理
7. 历史分析
8. 追问记录
9. Worker 运维
10. 系统设置

---

## 4. 页面详细设计

### 4.1 仪表盘

#### 目标

快速查看系统当前是否健康运行。

#### 展示内容

- Worker 当前状态
- 最近一次 worker 执行时间
- 最近一次 Binance 数据更新时间
- 最近一次 AI 调用时间
- 最近一次 Telegram 发送时间
- 最近一次 Telegram 追问处理时间
- 当前启用采集币种数量
- 当前启用 AI 分析币种数量
- 当前启用通知币种数量
- 今日 AI 调用次数
- 今日 Telegram 发送次数
- 最近错误摘要

#### 组件建议

- 状态卡片
- 最近事件列表
- 今日统计卡片
- 快捷操作区

#### 快捷操作

- 立即执行一次 worker
- 立即拉取 Telegram updates
- 发送测试消息
- 查看最近错误日志

---

### 4.2 币种管理

#### 目标

管理每个币种是否采集、是否参与 AI 分析、是否允许通知，以及该币种的汇报周期与事件触发规则。

#### 列表字段

- 币种
- 采集开关 `collect_enabled`
- AI 分析开关 `ai_analysis_enabled`
- 通知开关 `notify_enabled`
- 定时汇报开关 `summary_enabled`
- 事件触发开关 `event_enabled`
- 定时汇报周期 `summary_interval_minutes`
- 采集间隔 `collect_interval_seconds`
- 价格异动阈值 `price_move_threshold`
- 成交量阈值 `volume_ratio_threshold`
- RSI 开关
- MACD 开关
- BOLL 开关
- AI 冷却时间 `ai_cooldown_minutes`
- 通知冷却时间 `notify_cooldown_minutes`
- 定时汇报通知开关 `summary_notify_enabled`
- 事件通知开关 `event_notify_enabled`
- 通知优先级 `notify_priority`
- 最近分析时间
- 最近通知时间

#### 操作

- 新增币种
- 编辑币种配置
- 启用 / 停用
- 删除币种
- 立即补数
- 立即分析

#### 编辑表单字段

- `symbol`
- `collect_enabled`
- `ai_analysis_enabled`
- `notify_enabled`
- `summary_enabled`
- `event_enabled`
- `summary_interval_minutes`
- `collect_interval_seconds`
- `price_move_threshold`
- `volume_ratio_threshold`
- `rsi_trigger_enabled`
- `macd_trigger_enabled`
- `boll_trigger_enabled`
- `ai_cooldown_minutes`
- `notify_cooldown_minutes`
- `summary_notify_enabled`
- `event_notify_enabled`
- `notify_priority`

#### 页面说明

这里要清楚区分三层：

- 采集币种：只更新数据
- AI 分析币种：允许进入 AI 分析链路
- 通知币种：允许把结果推送到 Telegram

也就是说，默认不应把“监控币种”等同于“通知币种”。

---

### 4.3 AI 配置

#### 目标

配置 AI 服务、模型与分析行为。

#### 配置字段

- `ai_provider`
- `ai_api_base`
- `ai_api_key`
- `ai_model`
- `request_timeout_seconds`
- `request_retries`
- `max_ai_concurrency`
- `default_ai_cooldown_minutes`
- `system_prompt`
- `analysis_prompt`
- `followup_prompt`

#### 页面动作

- 保存配置
- 测试连通性
- 执行一次样例分析
- 查看最近 AI 错误

#### 安全要求

- API Key 输入框默认掩码显示
- 页面仅显示“是否已配置”，不明文回显完整密钥

#### 说明

这里需要覆盖多币种 AI 拥堵问题，因此应明确支持：

- 最大 AI 并发数
- 默认 AI 冷却时间
- 后续接 AI 队列时的全局参数

---

### 4.4 Telegram 配置

#### 目标

管理 Telegram Bot、发送行为、轮询行为与追问限制。

#### 配置字段

- `telegram_bot_token`
- `telegram_chat_id`
- `telegram_enabled`
- `telegram_followup_enabled`
- `telegram_poll_interval_seconds`
- `followup_max_per_report`
- `followup_ttl_minutes`
- `default_symbol_for_reply`
- `telegram_followup_offset`

#### 页面动作

- 保存配置
- 发送测试消息
- 查看最近 updates
- 重置 offset
- 查看最近消息发送记录

#### 关键说明

Telegram 轮询间隔会直接影响用户体验：

- 轮询越短，用户发 `/ask`、`/analyze` 后回复越快
- 轮询越长，用户等待越久

因此这里要把 Telegram 轮询频率和 Worker 轮询频率分开配置。

---

### 4.5 触发与调度

#### 目标

统一配置默认触发规则、AI 调度策略、多币种汇报策略与 Worker 全局节奏。

#### 配置字段

- `worker_interval_seconds`
- `summary_timeframe_for_trigger`
- `summary_batch_enabled`
- `summary_batch_size`
- `default_summary_interval_minutes`
- `default_price_move_threshold`
- `default_volume_ratio_threshold`
- `default_rsi_trigger_enabled`
- `default_macd_trigger_enabled`
- `default_boll_trigger_enabled`
- `default_ai_cooldown_minutes`
- `default_notify_cooldown_minutes`
- `allow_analysis_during_warmup`
- `max_ai_concurrency`
- `p2_task_ttl_minutes`
- `p3_task_ttl_minutes`

#### 页面动作

- 保存默认规则
- 恢复默认值

#### 必须体现的设计

##### Worker 轮询

影响：

- 数据更新检查频率
- 指标刷新频率
- 定时汇报检查频率
- 事件触发检测频率
- 自动 AI 分析机会

##### Telegram 轮询

影响：

- `/summary`
- `/analyze`
- `/ask`
- 普通文本追问

##### AI 调度策略

应明确展示：

- `P0`：Telegram `/ask`、`/analyze`、回复追问
- `P1`：核心币种重大事件触发
- `P2`：普通币种事件触发
- `P3`：定时汇报

##### 多币种汇报策略

- 定时汇报优先合并成摘要消息
- 事件触发优先单币种单消息
- 避免 Telegram 刷屏

---

### 4.6 网络与代理

#### 目标

管理 Binance、AI、Telegram 的网络连通性与代理配置。

#### 配置字段

- `global_proxy`
- `ai_proxy`
- `telegram_proxy`
- `binance_proxy`
- `request_timeout_seconds`
- `request_retries`
- `allow_direct_fallback`

#### 按钮

- 测试 Binance
- 测试 AI
- 测试 Telegram
- 查看当前网络状态

#### 输出内容

- 连通性结果
- 错误信息
- 当前使用的代理路径

---

### 4.7 历史分析

#### 目标

查看系统过去产生的 AI 分析结果。

#### 列表字段

- 时间
- 币种
- 全局方向
- 风险等级
- 置信度
- 周期冲突
- 来源
  - 定时汇报
  - 事件触发
  - `/analyze`
  - worker 自动触发
- 是否已发送通知

#### 筛选条件

- 币种
- 时间范围
- 风险等级
- 全局方向
- 来源

#### 详情页内容

- 多周期摘要
- AI 原始输出
- 短期 / 中期 / 长期建议
- 风险提示
- 对应 Telegram 发送记录
- 对应追问记录

---

### 4.8 追问记录

#### 目标

查看 Telegram 回复追问与 `/ask` 结果。

#### 列表字段

- 时间
- 币种
- 用户问题
- 是否改变观点
- 更新方向
- 风险提示摘要
- 对应分析报告

#### 筛选条件

- 币种
- 时间
- 是否改变观点
- 关键词搜索

#### 特别说明

追问不建议无限制。页面应能配置并显示：

- 每条分析最大追问次数 `followup_max_per_report`
- 追问有效时间 `followup_ttl_minutes`

超过上限或过期后，应提示用户重新使用 `/analyze SYMBOL` 或新的 `/ask SYMBOL 问题`。

---

### 4.9 Worker 运维

#### 目标

执行手动运维动作并查看后台执行状态。

#### 展示内容

- 当前 worker 配置
- 最近一次 worker 执行摘要
- 最近一次 Telegram 轮询摘要
- 最近一次 AI 调度摘要

#### 按钮

- 立即执行一次 worker
- 立即执行一次 Telegram 轮询
- 立即分析指定币种
- 立即补数指定币种
- 立即计算指定币种指标
- 查看 Telegram offset

---

### 4.10 系统设置

#### 目标

配置后台登录与全局系统参数。

#### 字段

- `admin_username`
- `admin_password`
- `app_timezone`
- `app_env`
- `log_level`

---

## 5. 后端接口建议

### 5.1 仪表盘接口

- `GET /api/dashboard/summary`
- `GET /api/dashboard/recent-events`

### 5.2 币种管理接口

- `GET /api/symbols`
- `POST /api/symbols`
- `GET /api/symbols/{symbol}`
- `PUT /api/symbols/{symbol}`
- `DELETE /api/symbols/{symbol}`
- `POST /api/symbols/{symbol}/analyze`
- `POST /api/symbols/{symbol}/backfill`

### 5.3 AI 配置接口

- `GET /api/settings/ai`
- `PUT /api/settings/ai`
- `POST /api/settings/ai/test`

### 5.4 Telegram 配置接口

- `GET /api/settings/telegram`
- `PUT /api/settings/telegram`
- `POST /api/settings/telegram/test-message`
- `GET /api/settings/telegram/updates`
- `POST /api/settings/telegram/reset-offset`

### 5.5 触发与调度接口

- `GET /api/settings/strategy`
- `PUT /api/settings/strategy`

### 5.6 网络配置接口

- `GET /api/settings/network`
- `PUT /api/settings/network`
- `POST /api/settings/network/test-binance`
- `POST /api/settings/network/test-ai`
- `POST /api/settings/network/test-telegram`

### 5.7 历史分析接口

- `GET /api/reports`
- `GET /api/reports/{report_id}`

### 5.8 追问记录接口

- `GET /api/followups`
- `GET /api/followups/{followup_id}`

### 5.9 Worker 运维接口

- `GET /api/worker/status`
- `POST /api/worker/run-once`
- `POST /api/worker/poll-telegram`
- `POST /api/worker/analyze-symbol`
- `POST /api/worker/backfill-symbol`

---

## 6. 数据库映射建议

页面与当前数据库表的映射建议如下：

### 币种管理

- `symbols`
- `symbol_runtime_settings`
- `symbol_timeframe_settings`

### 历史分析

- `analysis_runs`
- `analysis_reports`

### 追问记录

- `telegram_followups`

### Telegram 发送记录

- `telegram_messages`

### 系统全局设置

- `app_settings`

### 网络配置

- `network_profiles`

### 系统事件与健康状态

- `system_events`

---

## 7. 建议新增或统一的数据字段

为了完整支持 WebUI，建议补齐或统一以下字段：

- `collect_interval_seconds`
- `ai_cooldown_minutes`
- `notify_cooldown_minutes`
- `summary_notify_enabled`
- `event_notify_enabled`
- `notify_priority`
- `worker_interval_seconds`
- `telegram_poll_interval_seconds`
- `followup_max_per_report`
- `followup_ttl_minutes`
- `max_ai_concurrency`
- `summary_batch_enabled`
- `summary_batch_size`

---

## 8. 权限与安全

第一版建议仅支持：

- 单管理员登录
- Session 或简易 Token 认证

同时要求：

- 不在页面明文回显完整 API Key
- 对危险动作做二次确认
- 所有写操作记录日志

---

## 9. 推荐实现顺序

### 第一阶段

- 登录页
- 仪表盘
- 币种管理
- AI / Telegram / 网络配置页

### 第二阶段

- 历史分析页
- 追问记录页
- Worker 运维页

### 第三阶段

- 更丰富的筛选
- 汇总图表
- AI 调度队列可视化
- 定时摘要合并配置

---

## 10. 最小可用后台 MVP

如果现在开始做后台，建议第一版先落这 4 页：

1. 仪表盘
2. 币种管理
3. 配置页
4. 历史分析

这 4 页已经足够支撑当前系统从“命令行原型”进入“可管理的长期运行版本”。

---

## 11. 与现有系统的衔接建议

当前项目已经具备：

- 多周期行情采集
- 指标计算
- 多周期摘要
- AI 分析
- Telegram 主动推送
- Telegram 追问
- 多币种配置开关
- 单次 Worker 和循环 Worker 基础能力

因此 WebUI 第一版不需要重新发明逻辑，只需要优先把现有 CLI 能力映射成：

- 配置编辑
- 状态展示
- 结果查询
- 手动触发

后续实现时，应尽量复用已有运行时模块，而不是另起一套后台专用逻辑。
