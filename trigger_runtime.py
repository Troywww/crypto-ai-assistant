"""Trigger evaluation helpers for summaries and multi-timeframe confirmation."""

from __future__ import annotations

from typing import Any


CORE_SIGNAL_CODES = {
    "price_move_trigger",
    "volume_expansion_trigger",
    "macd_golden_cross_trigger",
    "macd_dead_cross_trigger",
    "boll_break_trigger",
    "rsi_overbought_trigger",
    "rsi_oversold_trigger",
}


def evaluate_summary_triggers(summary: dict[str, Any]) -> dict[str, Any]:
    indicators = summary["indicators"]
    latest = summary["latest_candle"]

    reasons: list[str] = []

    change_pct = indicators.get("change_pct")
    volume_ratio = indicators.get("volume_ratio")
    macd_signal = indicators.get("macd_signal")
    rsi_state = indicators.get("rsi_state")
    boll_position = indicators.get("boll_position")
    warmup_ready = bool(indicators.get("warmup_ready"))

    if change_pct is not None and abs(change_pct) >= 0.5:
        reasons.append("price_move_trigger")
    if volume_ratio is not None and volume_ratio >= 1.5:
        reasons.append("volume_expansion_trigger")
    if macd_signal == "golden_cross":
        reasons.append("macd_golden_cross_trigger")
    if macd_signal == "dead_cross":
        reasons.append("macd_dead_cross_trigger")
    if rsi_state in {"overbought", "oversold"}:
        reasons.append(f"rsi_{rsi_state}_trigger")
    if boll_position in {"above_upper", "below_lower"}:
        reasons.append("boll_break_trigger")

    return {
        "symbol": summary["symbol"],
        "timeframe": summary["timeframe"],
        "close_price": latest["close_price"],
        "warmup_ready": warmup_ready,
        "should_trigger": warmup_ready and bool(reasons),
        "trigger_reasons": reasons,
        "trigger_count": len(reasons),
    }


def _collect_reasons(summary: dict[str, Any], runtime_settings: dict[str, Any]) -> tuple[list[str], bool]:
    indicators = summary["indicators"]
    reasons: list[str] = []

    change_pct = indicators.get("change_pct")
    volume_ratio = indicators.get("volume_ratio")
    macd_signal = indicators.get("macd_signal")
    rsi_state = indicators.get("rsi_state")
    boll_position = indicators.get("boll_position")
    warmup_ready = bool(indicators.get("warmup_ready"))

    price_move_threshold = float(runtime_settings.get("price_move_threshold", 0.5))
    volume_ratio_threshold = float(runtime_settings.get("volume_ratio_threshold", 1.5))

    if change_pct is not None and abs(change_pct) >= price_move_threshold:
        reasons.append("price_move_trigger")
    if volume_ratio is not None and volume_ratio >= volume_ratio_threshold:
        reasons.append("volume_expansion_trigger")
    if runtime_settings.get("macd_trigger_enabled", 1) and macd_signal == "golden_cross":
        reasons.append("macd_golden_cross_trigger")
    if runtime_settings.get("macd_trigger_enabled", 1) and macd_signal == "dead_cross":
        reasons.append("macd_dead_cross_trigger")
    if runtime_settings.get("rsi_trigger_enabled", 1) and rsi_state in {"overbought", "oversold"}:
        reasons.append(f"rsi_{rsi_state}_trigger")
    if runtime_settings.get("boll_trigger_enabled", 1) and boll_position in {"above_upper", "below_lower"}:
        reasons.append("boll_break_trigger")

    return reasons, warmup_ready


def _timeframe_bias(summary: dict[str, Any] | None) -> str | None:
    if not summary:
        return None
    indicators = summary.get("indicators", {})
    change_pct = indicators.get("change_pct")
    macd_signal = indicators.get("macd_signal")
    trend_bias = indicators.get("trend_bias")

    if trend_bias in {"bullish", "bearish"}:
        return trend_bias
    if macd_signal == "golden_cross":
        return "bullish"
    if macd_signal == "dead_cross":
        return "bearish"
    if isinstance(change_pct, (int, float)):
        if change_pct > 0:
            return "bullish"
        if change_pct < 0:
            return "bearish"
    return None


def evaluate_multi_timeframe_triggers_with_settings(
    summary: dict[str, Any],
    runtime_settings: dict[str, Any],
    multi_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    latest = summary["latest_candle"]
    reasons, warmup_ready = _collect_reasons(summary, runtime_settings)

    five_min_bias = _timeframe_bias(summary)
    confirm_timeframes: list[str] = []
    confirm_biases: dict[str, str] = {}
    if multi_summary:
        for timeframe_code in ("15m", "1h"):
            tf_summary = multi_summary.get("timeframes", {}).get(timeframe_code)
            tf_bias = _timeframe_bias(tf_summary) if tf_summary else None
            if tf_bias:
                confirm_biases[timeframe_code] = tf_bias
                if five_min_bias and tf_bias == five_min_bias:
                    confirm_timeframes.append(timeframe_code)

    trigger_set = set(reasons)
    strong_pair = "price_move_trigger" in trigger_set and "volume_expansion_trigger" in trigger_set
    two_or_more_signals = len(trigger_set.intersection(CORE_SIGNAL_CODES)) >= 2
    confirmed_by_higher_tf = len(confirm_timeframes) >= 1

    should_trigger = (
        bool(runtime_settings.get("event_enabled", 1))
        and warmup_ready
        and bool(reasons)
        and (strong_pair or two_or_more_signals)
        and confirmed_by_higher_tf
    )

    suppression_reasons: list[str] = []
    if not warmup_ready:
        suppression_reasons.append("warmup_not_ready")
    if reasons and not (strong_pair or two_or_more_signals):
        suppression_reasons.append("insufficient_signal_stack")
    if reasons and not confirmed_by_higher_tf:
        suppression_reasons.append("higher_timeframe_not_confirmed")
    if not runtime_settings.get("event_enabled", 1):
        suppression_reasons.append("event_disabled")

    return {
        "symbol": summary["symbol"],
        "timeframe": summary["timeframe"],
        "close_price": latest["close_price"],
        "warmup_ready": warmup_ready,
        "should_trigger": should_trigger,
        "trigger_reasons": reasons,
        "trigger_count": len(reasons),
        "notify_enabled": bool(runtime_settings.get("notify_enabled", 1)),
        "ai_analysis_enabled": bool(runtime_settings.get("ai_analysis_enabled", 1)),
        "summary_enabled": bool(runtime_settings.get("summary_enabled", 1)),
        "confirmed_timeframes": confirm_timeframes,
        "confirmed_biases": confirm_biases,
        "suppression_reasons": suppression_reasons,
        "strong_pair": strong_pair,
        "two_or_more_signals": two_or_more_signals,
    }


def evaluate_summary_triggers_with_settings(
    summary: dict[str, Any],
    runtime_settings: dict[str, Any],
) -> dict[str, Any]:
    return evaluate_multi_timeframe_triggers_with_settings(summary, runtime_settings, None)
