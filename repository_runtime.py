"""Small SQLite repository helpers for the MVP runtime."""

from __future__ import annotations

import json
import sqlite3
from typing import Iterable

from settings_runtime import Settings


def connect(settings: Settings) -> sqlite3.Connection:
    connection = sqlite3.connect(settings.sqlite_path)
    connection.row_factory = sqlite3.Row
    return connection


def ensure_symbol(settings: Settings, symbol: str, exchange: str = "binance") -> int:
    normalized = symbol.upper()
    with connect(settings) as connection:
        connection.execute(
            """
            INSERT INTO symbols (symbol, exchange, enabled)
            VALUES (?, ?, 1)
            ON CONFLICT(symbol, exchange) DO UPDATE SET updated_at = CURRENT_TIMESTAMP
            """,
            (normalized, exchange),
        )
        row = connection.execute(
            "SELECT id FROM symbols WHERE symbol = ? AND exchange = ?",
            (normalized, exchange),
        ).fetchone()
        connection.commit()
        return int(row["id"])


def upsert_symbol_runtime_settings(
    settings: Settings,
    symbol_id: int,
    *,
    collect_enabled: bool = True,
    ai_analysis_enabled: bool = True,
    notify_enabled: bool = True,
    summary_enabled: bool = True,
    event_enabled: bool = True,
    summary_interval_minutes: int = 60,
    price_move_threshold: float = 0.5,
    volume_ratio_threshold: float = 1.5,
    rsi_trigger_enabled: bool = True,
    macd_trigger_enabled: bool = True,
    boll_trigger_enabled: bool = True,
) -> None:
    with connect(settings) as connection:
        connection.execute(
            """
            INSERT INTO symbol_runtime_settings (
                symbol_id,
                collect_enabled,
                ai_analysis_enabled,
                notify_enabled,
                summary_enabled,
                event_enabled,
                summary_interval_minutes,
                price_move_threshold,
                volume_ratio_threshold,
                rsi_trigger_enabled,
                macd_trigger_enabled,
                boll_trigger_enabled
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol_id) DO UPDATE SET
                collect_enabled = excluded.collect_enabled,
                ai_analysis_enabled = excluded.ai_analysis_enabled,
                notify_enabled = excluded.notify_enabled,
                summary_enabled = excluded.summary_enabled,
                event_enabled = excluded.event_enabled,
                summary_interval_minutes = excluded.summary_interval_minutes,
                price_move_threshold = excluded.price_move_threshold,
                volume_ratio_threshold = excluded.volume_ratio_threshold,
                rsi_trigger_enabled = excluded.rsi_trigger_enabled,
                macd_trigger_enabled = excluded.macd_trigger_enabled,
                boll_trigger_enabled = excluded.boll_trigger_enabled,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                symbol_id,
                1 if collect_enabled else 0,
                1 if ai_analysis_enabled else 0,
                1 if notify_enabled else 0,
                1 if summary_enabled else 0,
                1 if event_enabled else 0,
                summary_interval_minutes,
                price_move_threshold,
                volume_ratio_threshold,
                1 if rsi_trigger_enabled else 0,
                1 if macd_trigger_enabled else 0,
                1 if boll_trigger_enabled else 0,
            ),
        )
        connection.commit()


def get_symbol_runtime_settings(settings: Settings, symbol: str) -> sqlite3.Row | None:
    with connect(settings) as connection:
        return connection.execute(
            """
            SELECT
                s.id AS resolved_symbol_id,
                s.symbol,
                rs.*
            FROM symbol_runtime_settings rs
            JOIN symbols s ON s.id = rs.symbol_id
            WHERE s.symbol = ?
            """,
            (symbol.upper(),),
        ).fetchone()


def list_symbol_runtime_settings(settings: Settings) -> list[sqlite3.Row]:
    with connect(settings) as connection:
        rows = connection.execute(
            """
            SELECT
                s.id AS resolved_symbol_id,
                s.symbol,
                rs.*
            FROM symbol_runtime_settings rs
            JOIN symbols s ON s.id = rs.symbol_id
            ORDER BY s.symbol ASC
            """
        ).fetchall()
        return list(rows)



def delete_symbol_runtime_settings(settings: Settings, symbol_id: int) -> None:
    with connect(settings) as connection:
        connection.execute(
            "DELETE FROM symbol_runtime_settings WHERE symbol_id = ?",
            (symbol_id,),
        )
        connection.execute(
            "UPDATE symbols SET enabled = 0, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (symbol_id,),
        )
        connection.commit()


def update_symbol_runtime_summary_time(
    settings: Settings,
    symbol_id: int,
) -> None:
    with connect(settings) as connection:
        connection.execute(
            """
            UPDATE symbol_runtime_settings
            SET last_summary_at_utc = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE symbol_id = ?
            """,
            (symbol_id,),
        )
        connection.commit()


def get_timeframe(settings: Settings, code: str) -> sqlite3.Row | None:
    with connect(settings) as connection:
        return connection.execute(
            "SELECT * FROM timeframes WHERE code = ?",
            (code,),
        ).fetchone()


def upsert_symbol_timeframe_setting(
    settings: Settings,
    symbol_id: int,
    timeframe_id: int,
    init_candle_count: int,
) -> None:
    with connect(settings) as connection:
        connection.execute(
            """
            INSERT INTO symbol_timeframe_settings (
                symbol_id,
                timeframe_id,
                enabled,
                init_candle_count,
                cooldown_seconds
            )
            VALUES (?, ?, 1, ?, 0)
            ON CONFLICT(symbol_id, timeframe_id) DO UPDATE SET
                enabled = 1,
                init_candle_count = excluded.init_candle_count,
                updated_at = CURRENT_TIMESTAMP
            """,
            (symbol_id, timeframe_id, init_candle_count),
        )
        connection.commit()


def insert_candles(
    settings: Settings,
    symbol_id: int,
    timeframe_id: int,
    candles: Iterable[dict[str, object]],
) -> int:
    inserted = 0
    with connect(settings) as connection:
        for candle in candles:
            cursor = connection.execute(
                """
                INSERT INTO candles (
                    symbol_id,
                    timeframe_id,
                    open_time_utc,
                    close_time_utc,
                    open_price,
                    high_price,
                    low_price,
                    close_price,
                    volume,
                    quote_volume,
                    is_closed,
                    source
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'binance')
                ON CONFLICT(symbol_id, timeframe_id, open_time_utc) DO UPDATE SET
                    close_time_utc = excluded.close_time_utc,
                    open_price = excluded.open_price,
                    high_price = excluded.high_price,
                    low_price = excluded.low_price,
                    close_price = excluded.close_price,
                    volume = excluded.volume,
                    quote_volume = excluded.quote_volume,
                    is_closed = excluded.is_closed,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    symbol_id,
                    timeframe_id,
                    candle["open_time_utc"],
                    candle["close_time_utc"],
                    candle["open_price"],
                    candle["high_price"],
                    candle["low_price"],
                    candle["close_price"],
                    candle["volume"],
                    candle["quote_volume"],
                    candle["is_closed"],
                ),
            )
            if cursor.rowcount != 0:
                inserted += 1
        connection.commit()
    return inserted


def count_candles(settings: Settings, symbol_id: int, timeframe_id: int) -> int:
    with connect(settings) as connection:
        row = connection.execute(
            "SELECT COUNT(*) AS total FROM candles WHERE symbol_id = ? AND timeframe_id = ?",
            (symbol_id, timeframe_id),
        ).fetchone()
        return int(row["total"])


def fetch_candles(settings: Settings, symbol_id: int, timeframe_id: int) -> list[sqlite3.Row]:
    with connect(settings) as connection:
        rows = connection.execute(
            """
            SELECT *
            FROM candles
            WHERE symbol_id = ? AND timeframe_id = ?
            ORDER BY open_time_utc ASC
            """,
            (symbol_id, timeframe_id),
        ).fetchall()
        return list(rows)


def fetch_latest_candle(settings: Settings, symbol_id: int, timeframe_id: int) -> sqlite3.Row | None:
    with connect(settings) as connection:
        return connection.execute(
            """
            SELECT *
            FROM candles
            WHERE symbol_id = ? AND timeframe_id = ?
            ORDER BY open_time_utc DESC
            LIMIT 1
            """,
            (symbol_id, timeframe_id),
        ).fetchone()


def upsert_indicator_snapshot(
    settings: Settings,
    symbol_id: int,
    timeframe_id: int,
    candle_id: int,
    payload: dict[str, object],
) -> None:
    with connect(settings) as connection:
        connection.execute(
            """
            INSERT INTO indicator_snapshots (
                symbol_id,
                timeframe_id,
                candle_id,
                change_pct,
                amplitude_pct,
                volume_ratio,
                ma_5,
                ma_10,
                ma_20,
                ma_60,
                ema_12,
                ema_26,
                macd_dif,
                macd_dea,
                macd_hist,
                macd_signal,
                rsi_14,
                rsi_state,
                boll_upper,
                boll_middle,
                boll_lower,
                boll_position,
                trend_bias,
                warmup_ready
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(candle_id) DO UPDATE SET
                change_pct = excluded.change_pct,
                amplitude_pct = excluded.amplitude_pct,
                volume_ratio = excluded.volume_ratio,
                ma_5 = excluded.ma_5,
                ma_10 = excluded.ma_10,
                ma_20 = excluded.ma_20,
                ma_60 = excluded.ma_60,
                ema_12 = excluded.ema_12,
                ema_26 = excluded.ema_26,
                macd_dif = excluded.macd_dif,
                macd_dea = excluded.macd_dea,
                macd_hist = excluded.macd_hist,
                macd_signal = excluded.macd_signal,
                rsi_14 = excluded.rsi_14,
                rsi_state = excluded.rsi_state,
                boll_upper = excluded.boll_upper,
                boll_middle = excluded.boll_middle,
                boll_lower = excluded.boll_lower,
                boll_position = excluded.boll_position,
                trend_bias = excluded.trend_bias,
                warmup_ready = excluded.warmup_ready,
                computed_at_utc = CURRENT_TIMESTAMP
            """,
            (
                symbol_id,
                timeframe_id,
                candle_id,
                payload.get("change_pct"),
                payload.get("amplitude_pct"),
                payload.get("volume_ratio"),
                payload.get("ma_5"),
                payload.get("ma_10"),
                payload.get("ma_20"),
                payload.get("ma_60"),
                payload.get("ema_12"),
                payload.get("ema_26"),
                payload.get("macd_dif"),
                payload.get("macd_dea"),
                payload.get("macd_hist"),
                payload.get("macd_signal"),
                payload.get("rsi_14"),
                payload.get("rsi_state"),
                payload.get("boll_upper"),
                payload.get("boll_middle"),
                payload.get("boll_lower"),
                payload.get("boll_position"),
                payload.get("trend_bias"),
                payload.get("warmup_ready", 0),
            ),
        )
        connection.commit()


def count_indicator_snapshots(settings: Settings, symbol_id: int, timeframe_id: int) -> int:
    with connect(settings) as connection:
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM indicator_snapshots
            WHERE symbol_id = ? AND timeframe_id = ?
            """,
            (symbol_id, timeframe_id),
        ).fetchone()
        return int(row["total"])


def create_analysis_run(
    settings: Settings,
    symbol_id: int,
    trigger_type: str,
    trigger_reason: str,
    request_payload_json: str,
    request_model: str,
) -> int:
    with connect(settings) as connection:
        cursor = connection.execute(
            """
            INSERT INTO analysis_runs (
                symbol_id,
                trigger_type,
                trigger_reason,
                request_payload_json,
                request_model,
                request_started_at_utc,
                status
            )
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, 'completed')
            """,
            (symbol_id, trigger_type, trigger_reason, request_payload_json, request_model),
        )
        connection.commit()
        return int(cursor.lastrowid)


def create_analysis_report(
    settings: Settings,
    analysis_run_id: int,
    symbol_id: int,
    report: dict[str, object],
) -> int:
    def _scalar(value: object) -> object:
        if value is None or isinstance(value, (str, int, float)):
            return value
        if isinstance(value, bool):
            return int(value)
        return json.dumps(value, ensure_ascii=False)

    with connect(settings) as connection:
        cursor = connection.execute(
            """
            INSERT INTO analysis_reports (
                analysis_run_id,
                symbol_id,
                global_bias,
                timeframe_conflict,
                market_state,
                summary_text,
                risk_overview,
                short_term_json,
                mid_term_json,
                long_term_json,
                confidence,
                risk_level,
                follow_up_focus
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                analysis_run_id,
                symbol_id,
                _scalar(report.get("global_bias")),
                1 if report.get("timeframe_conflict") else 0,
                _scalar(report.get("market_state")),
                _scalar(report.get("summary")),
                _scalar(report.get("risk_overview")),
                _scalar(report.get("short_term_json")),
                _scalar(report.get("mid_term_json")),
                _scalar(report.get("long_term_json")),
                _scalar(report.get("confidence")),
                _scalar(report.get("risk_level")),
                _scalar(report.get("follow_up_focus")),
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def create_followup_record(
    settings: Settings,
    analysis_report_id: int,
    question: str,
    response_text: str,
    response_json: str,
) -> int:
    with connect(settings) as connection:
        cursor = connection.execute(
            """
            INSERT INTO telegram_followups (
                analysis_report_id,
                user_message_text,
                user_message_time_utc,
                ai_response_text,
                ai_response_json,
                status
            )
            VALUES (?, ?, CURRENT_TIMESTAMP, ?, ?, 'completed')
            """,
            (analysis_report_id, question, response_text, response_json),
        )
        connection.commit()
        return int(cursor.lastrowid)


def get_app_setting(settings: Settings, key: str) -> str | None:
    with connect(settings) as connection:
        row = connection.execute(
            "SELECT setting_value FROM app_settings WHERE setting_key = ?",
            (key,),
        ).fetchone()
        if row is None:
            return None
        return row["setting_value"]


def set_app_setting(settings: Settings, key: str, value: str, value_type: str = "string") -> None:
    with connect(settings) as connection:
        connection.execute(
            """
            INSERT INTO app_settings (setting_key, setting_value, value_type)
            VALUES (?, ?, ?)
            ON CONFLICT(setting_key) DO UPDATE SET
                setting_value = excluded.setting_value,
                value_type = excluded.value_type,
                updated_at = CURRENT_TIMESTAMP
            """,
            (key, value, value_type),
        )
        connection.commit()


def create_signal_event(
    settings: Settings,
    *,
    symbol_id: int,
    timeframe_id: int | None,
    signal_code: str,
    severity: str | None = None,
    payload_json: str | None = None,
    triggered_by_rule: str | None = None,
) -> int:
    with connect(settings) as connection:
        cursor = connection.execute(
            """
            INSERT INTO signal_events (
                symbol_id,
                timeframe_id,
                event_time_utc,
                signal_code,
                severity,
                payload_json,
                triggered_by_rule
            )
            VALUES (?, ?, CURRENT_TIMESTAMP, ?, ?, ?, ?)
            """,
            (
                symbol_id,
                timeframe_id,
                signal_code,
                severity,
                payload_json,
                triggered_by_rule,
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def fetch_latest_signal_event(
    settings: Settings,
    *,
    symbol_id: int,
    signal_code: str,
) -> sqlite3.Row | None:
    with connect(settings) as connection:
        return connection.execute(
            """
            SELECT *
            FROM signal_events
            WHERE symbol_id = ? AND signal_code = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (symbol_id, signal_code),
        ).fetchone()


def create_system_event(
    settings: Settings,
    *,
    event_type: str,
    component: str,
    level: str,
    message: str,
    payload_json: str | None = None,
) -> int:
    with connect(settings) as connection:
        cursor = connection.execute(
            """
            INSERT INTO system_events (
                event_type,
                component,
                level,
                message,
                payload_json
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                event_type,
                component,
                level,
                message,
                payload_json,
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)





