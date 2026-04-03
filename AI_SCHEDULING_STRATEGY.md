# AI 调度与多币种汇报策略

## 目标

在多币种场景下，避免以下问题：

- 多币种同时触发导致 AI 请求拥堵
- 多币种同时通知导致 Telegram 刷屏
- 低价值分析占用高价值任务的执行资源
- 过时任务排队过久后仍被执行

## 一、任务分类

系统中的 AI 请求分为以下几类：

### 1. 人工主动请求

- Telegram `/analyze SYMBOL`
- Telegram `/ask SYMBOL 问题`
- Telegram 普通回复追问

特点：

- 由用户主动触发
- 交互性强
- 响应速度要求最高

### 2. 事件触发分析

- 价格异动
- 成交量放大
- RSI 超买/超卖
- MACD 金叉/死叉
- BOLL 突破

特点：

- 对时效性要求较高
- 适合单币种独立分析

### 3. 定时汇报分析

- 每 15 分钟
- 每 30 分钟
- 每 1 小时

特点：

- 可延后
- 更适合合并汇总

## 二、优先级模型

建议按如下优先级执行：

### `P0`

- Telegram `/ask`
- Telegram `/analyze`
- Telegram 回复追问

### `P1`

- 核心币种重大事件触发
- 如 BTC/ETH 放量突破、急跌、关键位跌破

### `P2`

- 普通币种事件触发

### `P3`

- 定时汇报任务

## 三、并发控制

第一版建议：

- `max_ai_concurrency = 1`

如后续稳定可调整为：

- `max_ai_concurrency = 2`

不建议在 1GB VPS 上一开始就提高更多。

## 四、冷却时间

### 币种分析冷却

防止同一币种短时间重复分析：

- `ai_cooldown_minutes = 10`

### 通知冷却

防止同一币种短时间重复通知：

- `notify_cooldown_minutes = 10`

### 人工请求

人工请求优先级最高，可选择：

- 不受冷却限制
- 或仅受较弱限制

## 五、任务过期策略

低优先级任务如果排队太久，执行价值会显著降低。

建议：

- `P0`：不过期
- `P1`：不过期
- `P2`：超过 10 分钟可丢弃
- `P3`：超过 5 分钟可丢弃

## 六、Telegram 汇报策略

### 定时汇报

建议使用合并消息，而不是每个币种单独一条。

示例：

```text
30分钟市场汇总

BTCUSDT: 偏空，短反弹，风险高
ETHUSDT: 中性，等待确认
SOLUSDT: 偏多，量能放大
```

### 事件触发

事件类消息建议单独发送。

适合单独发送的场景：

- 关键突破
- 关键跌破
- 高优先级异动
- 周期冲突显著变化

## 七、币种级通知配置建议

后续应支持：

- `summary_notify_enabled`
- `event_notify_enabled`
- `notify_cooldown_minutes`
- `notify_priority`

从而支持：

- 只做定时摘要
- 只做事件通知
- 定时和事件都发
- 完全不通知

## 八、币种级运行配置建议

每个币种应具备以下配置：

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

## 九、Worker 调度原则

每轮 worker 的处理顺序建议如下：

1. 遍历所有已配置币种
2. 判断是否到达采集时间
3. 更新行情数据
4. 计算指标
5. 判断是否触发事件
6. 判断是否到达定时汇报时间
7. 生成 AI 候选任务
8. 对 AI 任务做优先级排序
9. 去重
10. 应用冷却时间
11. 丢弃过期任务
12. 按并发限制执行 AI
13. 将结果按通知策略发送

## 十、WebUI 需要支持的全局参数

建议加入以下全局配置：

- `worker_interval_seconds`
- `telegram_poll_interval_seconds`
- `max_ai_concurrency`
- `default_ai_cooldown_minutes`
- `default_notify_cooldown_minutes`
- `summary_batch_enabled`
- `summary_batch_size`
- `followup_max_per_report`
- `followup_ttl_minutes`

## 十一、第一版推荐默认值

- `worker_interval_seconds = 60`
- `telegram_poll_interval_seconds = 5`
- `max_ai_concurrency = 1`
- `ai_cooldown_minutes = 10`
- `notify_cooldown_minutes = 10`
- `followup_max_per_report = 5`
- `followup_ttl_minutes = 60`

## 十二、实施建议

第一阶段先实现：

- 优先级排序
- AI 并发数限制
- 币种级冷却时间
- Telegram 定时摘要合并
- Telegram 事件消息单发

后续再扩展：

- 真正的 AI 任务队列
- 过期任务清理
- 更细粒度优先级
- 批量 AI 汇总分析
