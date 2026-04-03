# 数据库表设计

## 设计原则

- 第一版使用 SQLite，路径默认位于 `data/market.db`
- 数据库存 UTC 时间，展示层再转本地时区
- 业务层不直接散落 SQL，统一通过 `app/storage` 访问
- 表结构按“原始数据、指标数据、AI 数据、交互数据、系统数据”分层

## 核心表清单

### 1. `symbols`

用途：保存监控币种配置。

关键字段：

- `id`
- `symbol`
- `exchange`
- `enabled`
- `base_asset`
- `quote_asset`
- `created_at`
- `updated_at`

约束建议：

- `symbol + exchange` 唯一

### 2. `timeframes`

用途：保存系统支持的周期定义。

关键字段：

- `id`
- `code`，例如 `5m`、`1h`
- `minutes`
- `enabled`
- `display_order`

### 3. `symbol_timeframe_settings`

用途：保存每个币种在每个周期上的启用状态和个性化参数。

关键字段：

- `id`
- `symbol_id`
- `timeframe_id`
- `enabled`
- `init_candle_count`
- `retention_days`
- `cooldown_seconds`
- `created_at`
- `updated_at`

### 4. `candles`

用途：保存原始 K 线数据，是指标计算的主基座。

关键字段：

- `id`
- `symbol_id`
- `timeframe_id`
- `open_time_utc`
- `close_time_utc`
- `open_price`
- `high_price`
- `low_price`
- `close_price`
- `volume`
- `quote_volume`
- `is_closed`
- `source`
- `created_at`
- `updated_at`

约束建议：

- `symbol_id + timeframe_id + open_time_utc` 唯一

索引建议：

- `(symbol_id, timeframe_id, open_time_utc desc)`

### 5. `market_snapshots`

用途：保存实时市场快照。

关键字段：

- `id`
- `symbol_id`
- `snapshot_time_utc`
- `last_price`
- `mark_price`
- `index_price`
- `change_24h_pct`
- `volume_24h`
- `open_interest`
- `funding_rate`
- `source`

索引建议：

- `(symbol_id, snapshot_time_utc desc)`

### 6. `indicator_snapshots`

用途：保存每根已闭合 K 线对应的本地指标结果。

关键字段：

- `id`
- `symbol_id`
- `timeframe_id`
- `candle_id`
- `computed_at_utc`
- `change_pct`
- `amplitude_pct`
- `volume_ratio`
- `ma_5`
- `ma_10`
- `ma_20`
- `ma_60`
- `ema_12`
- `ema_26`
- `macd_dif`
- `macd_dea`
- `macd_hist`
- `macd_signal`
- `rsi_14`
- `rsi_state`
- `boll_upper`
- `boll_middle`
- `boll_lower`
- `boll_position`
- `trend_bias`
- `warmup_ready`

约束建议：

- `candle_id` 唯一

### 7. `signal_events`

用途：保存结构化触发信号。

关键字段：

- `id`
- `symbol_id`
- `timeframe_id`
- `event_time_utc`
- `signal_code`
- `severity`
- `payload_json`
- `triggered_by_rule`

索引建议：

- `(symbol_id, event_time_utc desc)`
- `(signal_code, event_time_utc desc)`

### 8. `analysis_runs`

用途：记录一次 AI 分析任务的生命周期。

关键字段：

- `id`
- `symbol_id`
- `trigger_type`
- `trigger_reason`
- `request_payload_json`
- `request_model`
- `request_started_at_utc`
- `request_finished_at_utc`
- `status`
- `error_message`

### 9. `analysis_reports`

用途：保存 AI 返回的结构化分析结果。

关键字段：

- `id`
- `analysis_run_id`
- `symbol_id`
- `report_time_utc`
- `global_bias`
- `timeframe_conflict`
- `market_state`
- `summary_text`
- `risk_overview`
- `short_term_json`
- `mid_term_json`
- `long_term_json`
- `confidence`
- `risk_level`
- `follow_up_focus`

索引建议：

- `(symbol_id, report_time_utc desc)`

### 10. `telegram_messages`

用途：保存发往 Telegram 的消息记录。

关键字段：

- `id`
- `analysis_report_id`
- `chat_id`
- `message_type`
- `telegram_message_id`
- `sent_at_utc`
- `status`
- `error_message`

### 11. `telegram_followups`

用途：保存用户在 Telegram 中对某次分析的追问链路。

关键字段：

- `id`
- `analysis_report_id`
- `reply_to_message_id`
- `user_message_text`
- `user_message_time_utc`
- `ai_response_text`
- `ai_response_json`
- `status`
- `error_message`

### 12. `network_profiles`

用途：保存代理和连通性配置。

关键字段：

- `id`
- `profile_name`
- `global_proxy`
- `ai_proxy`
- `telegram_proxy`
- `binance_proxy`
- `proxy_username`
- `proxy_password_encrypted`
- `request_timeout_seconds`
- `request_retries`
- `allow_direct_fallback`
- `enabled`
- `updated_at`

### 13. `app_settings`

用途：保存全局业务配置。

关键字段：

- `id`
- `setting_key`
- `setting_value`
- `value_type`
- `updated_at`

约束建议：

- `setting_key` 唯一

### 14. `system_events`

用途：记录采集、补数、重连、补缺、清理等系统事件。

关键字段：

- `id`
- `event_time_utc`
- `event_type`
- `component`
- `level`
- `message`
- `payload_json`

## 推荐初始建表顺序

1. `symbols`
2. `timeframes`
3. `symbol_timeframe_settings`
4. `candles`
5. `market_snapshots`
6. `indicator_snapshots`
7. `signal_events`
8. `analysis_runs`
9. `analysis_reports`
10. `telegram_messages`
11. `telegram_followups`
12. `network_profiles`
13. `app_settings`
14. `system_events`

## 第一阶段最先实现的表

建议先实现：

- `symbols`
- `timeframes`
- `symbol_timeframe_settings`
- `candles`
- `market_snapshots`
- `indicator_snapshots`
- `signal_events`
- `analysis_runs`
- `analysis_reports`
- `telegram_messages`
- `app_settings`

这样就足够支撑首版主链路。

