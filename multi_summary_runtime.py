"""Build multi-timeframe summaries for AI analysis."""

from __future__ import annotations

from typing import Any

from summary_runtime import fetch_latest_summary
from trigger_runtime import evaluate_summary_triggers
from settings_runtime import Settings


DEFAULT_TIMEFRAMES = ["5m", "15m", "1h", "4h", "8h", "1d", "1w", "1M"]

SHORT_TIMEFRAMES = {"5m", "15m", "1h"}
MID_TIMEFRAMES = {"4h", "8h", "1d"}
LONG_TIMEFRAMES = {"1w", "1M"}


def build_multi_timeframe_summary(
    settings: Settings,
    symbol: str,
    timeframes: list[str] | None = None,
) -> dict[str, Any]:
    requested = timeframes or DEFAULT_TIMEFRAMES
    per_timeframe: dict[str, Any] = {}
    trigger_map: dict[str, Any] = {}

    for timeframe in requested:
        try:
            summary = fetch_latest_summary(settings, symbol, timeframe)
        except ValueError:
            continue
        per_timeframe[timeframe] = summary
        trigger_map[timeframe] = evaluate_summary_triggers(summary)

    if not per_timeframe:
        raise ValueError(f"no local summaries found for {symbol.upper()}")

    return {
        "symbol": symbol.upper(),
        "timeframes": per_timeframe,
        "trigger_map": trigger_map,
        "coverage": {
            "short_term": sorted([tf for tf in per_timeframe if tf in SHORT_TIMEFRAMES]),
            "mid_term": sorted([tf for tf in per_timeframe if tf in MID_TIMEFRAMES]),
            "long_term": sorted([tf for tf in per_timeframe if tf in LONG_TIMEFRAMES]),
        },
    }
