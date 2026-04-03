"""SQLite schema helpers for the MVP database."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from settings_runtime import Settings


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS symbols (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'binance',
    enabled INTEGER NOT NULL DEFAULT 1,
    base_asset TEXT,
    quote_asset TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(symbol, exchange)
);

CREATE TABLE IF NOT EXISTS timeframes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    minutes INTEGER NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    display_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS symbol_timeframe_settings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol_id INTEGER NOT NULL,
    timeframe_id INTEGER NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    init_candle_count INTEGER NOT NULL DEFAULT 0,
    retention_days INTEGER,
    cooldown_seconds INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(symbol_id, timeframe_id),
    FOREIGN KEY(symbol_id) REFERENCES symbols(id) ON DELETE CASCADE,
    FOREIGN KEY(timeframe_id) REFERENCES timeframes(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS symbol_runtime_settings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol_id INTEGER NOT NULL UNIQUE,
    collect_enabled INTEGER NOT NULL DEFAULT 1,
    ai_analysis_enabled INTEGER NOT NULL DEFAULT 1,
    notify_enabled INTEGER NOT NULL DEFAULT 1,
    summary_enabled INTEGER NOT NULL DEFAULT 1,
    event_enabled INTEGER NOT NULL DEFAULT 1,
    summary_interval_minutes INTEGER NOT NULL DEFAULT 60,
    price_move_threshold REAL NOT NULL DEFAULT 0.5,
    volume_ratio_threshold REAL NOT NULL DEFAULT 1.5,
    rsi_trigger_enabled INTEGER NOT NULL DEFAULT 1,
    macd_trigger_enabled INTEGER NOT NULL DEFAULT 1,
    boll_trigger_enabled INTEGER NOT NULL DEFAULT 1,
    last_summary_at_utc TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(symbol_id) REFERENCES symbols(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS candles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol_id INTEGER NOT NULL,
    timeframe_id INTEGER NOT NULL,
    open_time_utc TEXT NOT NULL,
    close_time_utc TEXT NOT NULL,
    open_price REAL NOT NULL,
    high_price REAL NOT NULL,
    low_price REAL NOT NULL,
    close_price REAL NOT NULL,
    volume REAL NOT NULL,
    quote_volume REAL,
    is_closed INTEGER NOT NULL DEFAULT 1,
    source TEXT NOT NULL DEFAULT 'binance',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(symbol_id, timeframe_id, open_time_utc),
    FOREIGN KEY(symbol_id) REFERENCES symbols(id) ON DELETE CASCADE,
    FOREIGN KEY(timeframe_id) REFERENCES timeframes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_candles_symbol_tf_time
ON candles(symbol_id, timeframe_id, open_time_utc DESC);

CREATE TABLE IF NOT EXISTS market_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol_id INTEGER NOT NULL,
    snapshot_time_utc TEXT NOT NULL,
    last_price REAL NOT NULL,
    mark_price REAL,
    index_price REAL,
    change_24h_pct REAL,
    volume_24h REAL,
    open_interest REAL,
    funding_rate REAL,
    source TEXT NOT NULL DEFAULT 'binance',
    FOREIGN KEY(symbol_id) REFERENCES symbols(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS indicator_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol_id INTEGER NOT NULL,
    timeframe_id INTEGER NOT NULL,
    candle_id INTEGER NOT NULL UNIQUE,
    computed_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    change_pct REAL,
    amplitude_pct REAL,
    volume_ratio REAL,
    ma_5 REAL,
    ma_10 REAL,
    ma_20 REAL,
    ma_60 REAL,
    ema_12 REAL,
    ema_26 REAL,
    macd_dif REAL,
    macd_dea REAL,
    macd_hist REAL,
    macd_signal TEXT,
    rsi_14 REAL,
    rsi_state TEXT,
    boll_upper REAL,
    boll_middle REAL,
    boll_lower REAL,
    boll_position TEXT,
    trend_bias TEXT,
    warmup_ready INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY(symbol_id) REFERENCES symbols(id) ON DELETE CASCADE,
    FOREIGN KEY(timeframe_id) REFERENCES timeframes(id) ON DELETE CASCADE,
    FOREIGN KEY(candle_id) REFERENCES candles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS signal_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol_id INTEGER NOT NULL,
    timeframe_id INTEGER,
    event_time_utc TEXT NOT NULL,
    signal_code TEXT NOT NULL,
    severity TEXT,
    payload_json TEXT,
    triggered_by_rule TEXT,
    FOREIGN KEY(symbol_id) REFERENCES symbols(id) ON DELETE CASCADE,
    FOREIGN KEY(timeframe_id) REFERENCES timeframes(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS analysis_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol_id INTEGER NOT NULL,
    trigger_type TEXT NOT NULL,
    trigger_reason TEXT,
    request_payload_json TEXT,
    request_model TEXT,
    request_started_at_utc TEXT,
    request_finished_at_utc TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    error_message TEXT,
    FOREIGN KEY(symbol_id) REFERENCES symbols(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_analysis_runs_symbol_started
ON analysis_runs(symbol_id, request_started_at_utc DESC);

CREATE TABLE IF NOT EXISTS analysis_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_run_id INTEGER NOT NULL,
    symbol_id INTEGER NOT NULL,
    report_time_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    global_bias TEXT,
    timeframe_conflict INTEGER NOT NULL DEFAULT 0,
    market_state TEXT,
    summary_text TEXT,
    risk_overview TEXT,
    short_term_json TEXT,
    mid_term_json TEXT,
    long_term_json TEXT,
    confidence REAL,
    risk_level TEXT,
    follow_up_focus TEXT,
    FOREIGN KEY(analysis_run_id) REFERENCES analysis_runs(id) ON DELETE CASCADE,
    FOREIGN KEY(symbol_id) REFERENCES symbols(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_analysis_reports_symbol_time
ON analysis_reports(symbol_id, report_time_utc DESC);

CREATE TABLE IF NOT EXISTS telegram_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_report_id INTEGER NOT NULL,
    chat_id TEXT NOT NULL,
    message_type TEXT NOT NULL,
    telegram_message_id TEXT,
    sent_at_utc TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    error_message TEXT,
    FOREIGN KEY(analysis_report_id) REFERENCES analysis_reports(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS telegram_followups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_report_id INTEGER NOT NULL,
    reply_to_message_id TEXT,
    user_message_text TEXT NOT NULL,
    user_message_time_utc TEXT NOT NULL,
    ai_response_text TEXT,
    ai_response_json TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    error_message TEXT,
    FOREIGN KEY(analysis_report_id) REFERENCES analysis_reports(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS network_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_name TEXT NOT NULL UNIQUE,
    global_proxy TEXT,
    ai_proxy TEXT,
    telegram_proxy TEXT,
    binance_proxy TEXT,
    proxy_username TEXT,
    proxy_password_encrypted TEXT,
    request_timeout_seconds INTEGER NOT NULL DEFAULT 30,
    request_retries INTEGER NOT NULL DEFAULT 3,
    allow_direct_fallback INTEGER NOT NULL DEFAULT 1,
    enabled INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS app_settings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    setting_key TEXT NOT NULL UNIQUE,
    setting_value TEXT,
    value_type TEXT NOT NULL DEFAULT 'string',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS system_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_time_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    event_type TEXT NOT NULL,
    component TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'INFO',
    message TEXT NOT NULL,
    payload_json TEXT
);

INSERT OR IGNORE INTO timeframes (code, minutes, enabled, display_order) VALUES
('5m', 5, 1, 1),
('15m', 15, 1, 2),
('1h', 60, 1, 3),
('4h', 240, 1, 4),
('8h', 480, 1, 5),
('1d', 1440, 1, 6),
('1w', 10080, 1, 7),
('1M', 43200, 1, 8);
"""


def initialize_database(settings: Settings) -> Path:
    settings.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(settings.sqlite_path) as connection:
        connection.executescript(SCHEMA_SQL)
        connection.commit()
    return settings.sqlite_path
