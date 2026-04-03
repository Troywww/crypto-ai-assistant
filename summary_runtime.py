"""Build AI-ready summaries from local SQLite data."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from settings_runtime import Settings


def _connect(settings: Settings) -> sqlite3.Connection:
    connection = sqlite3.connect(settings.sqlite_path)
    connection.row_factory = sqlite3.Row
    return connection


def fetch_latest_summary(
    settings: Settings,
    symbol: str,
    timeframe: str,
) -> dict[str, Any]:
    with _connect(settings) as connection:
        row = connection.execute(
            """
            SELECT
                s.symbol,
                t.code AS timeframe,
                c.id AS candle_id,
                c.open_time_utc,
                c.close_time_utc,
                c.open_price,
                c.high_price,
                c.low_price,
                c.close_price,
                c.volume,
                c.quote_volume,
                i.change_pct,
                i.amplitude_pct,
                i.volume_ratio,
                i.ma_5,
                i.ma_10,
                i.ma_20,
                i.ma_60,
                i.ema_12,
                i.ema_26,
                i.macd_dif,
                i.macd_dea,
                i.macd_hist,
                i.macd_signal,
                i.rsi_14,
                i.rsi_state,
                i.boll_upper,
                i.boll_middle,
                i.boll_lower,
                i.boll_position,
                i.trend_bias,
                i.warmup_ready
            FROM candles c
            JOIN symbols s ON s.id = c.symbol_id
            JOIN timeframes t ON t.id = c.timeframe_id
            LEFT JOIN indicator_snapshots i ON i.candle_id = c.id
            WHERE s.symbol = ? AND t.code = ?
            ORDER BY c.open_time_utc DESC
            LIMIT 1
            """,
            (symbol.upper(), timeframe),
        ).fetchone()
        if row is None:
            raise ValueError(f"no summary data found for {symbol.upper()} {timeframe}")

        recent_rows = connection.execute(
            """
            SELECT
                c.close_price,
                c.volume,
                i.macd_hist,
                i.rsi_14
            FROM candles c
            JOIN symbols s ON s.id = c.symbol_id
            JOIN timeframes t ON t.id = c.timeframe_id
            LEFT JOIN indicator_snapshots i ON i.candle_id = c.id
            WHERE s.symbol = ? AND t.code = ?
            ORDER BY c.open_time_utc DESC
            LIMIT 12
            """,
            (symbol.upper(), timeframe),
        ).fetchall()

    recent_rows = list(reversed(recent_rows))
    return {
        "symbol": row["symbol"],
        "timeframe": row["timeframe"],
        "latest_candle": {
            "open_time_utc": row["open_time_utc"],
            "close_time_utc": row["close_time_utc"],
            "open_price": row["open_price"],
            "high_price": row["high_price"],
            "low_price": row["low_price"],
            "close_price": row["close_price"],
            "volume": row["volume"],
            "quote_volume": row["quote_volume"],
        },
        "indicators": {
            "change_pct": row["change_pct"],
            "amplitude_pct": row["amplitude_pct"],
            "volume_ratio": row["volume_ratio"],
            "ma_5": row["ma_5"],
            "ma_10": row["ma_10"],
            "ma_20": row["ma_20"],
            "ma_60": row["ma_60"],
            "ema_12": row["ema_12"],
            "ema_26": row["ema_26"],
            "macd_dif": row["macd_dif"],
            "macd_dea": row["macd_dea"],
            "macd_hist": row["macd_hist"],
            "macd_signal": row["macd_signal"],
            "rsi_14": row["rsi_14"],
            "rsi_state": row["rsi_state"],
            "boll_upper": row["boll_upper"],
            "boll_middle": row["boll_middle"],
            "boll_lower": row["boll_lower"],
            "boll_position": row["boll_position"],
            "trend_bias": row["trend_bias"],
            "warmup_ready": row["warmup_ready"],
        },
        "recent_series": {
            "close": [item["close_price"] for item in recent_rows],
            "volume": [item["volume"] for item in recent_rows],
            "macd_hist": [item["macd_hist"] for item in recent_rows],
            "rsi_14": [item["rsi_14"] for item in recent_rows],
        },
    }


def format_summary_json(summary: dict[str, Any]) -> str:
    return json.dumps(summary, ensure_ascii=False, indent=2)
