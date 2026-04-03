"""Local AI-style analysis builder for MVP flow validation."""

from __future__ import annotations

import json
from typing import Any


def _to_json(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def analyze_summary(summary: dict[str, Any]) -> dict[str, Any]:
    indicators = summary["indicators"]
    close_price = summary["latest_candle"]["close_price"]
    macd_hist = indicators.get("macd_hist")
    macd_signal = indicators.get("macd_signal")
    trend_bias = indicators.get("trend_bias") or "neutral"
    warmup_ready = bool(indicators.get("warmup_ready"))

    if macd_signal == "golden_cross":
        global_bias = "long"
    elif macd_signal == "dead_cross":
        global_bias = "short"
    else:
        global_bias = "neutral"

    if not warmup_ready:
        market_state = "warming_up"
        risk_level = "high"
        confidence = 0.25
        risk_overview = "样本数量不足，指标仍在预热，当前结论仅供观察。"
    else:
        market_state = "trend_following" if global_bias != "neutral" else "consolidation"
        risk_level = "medium"
        confidence = 0.62 if global_bias != "neutral" else 0.45
        risk_overview = "已满足基础预热要求，但仍需结合更多周期共振确认。"

    short_term_view = {
        "bias": global_bias,
        "alignment": "with_trend" if trend_bias == "bullish" and global_bias == "long" else "unclear",
        "summary": f"{summary['timeframe']} 周期当前偏向 {global_bias}，价格约为 {close_price}",
        "action": "等待更多样本后再执行" if not warmup_ready else "轻仓观察，等待确认",
        "entry_idea": "观察下一根 K 线延续性",
        "stop_loss": "使用最近低点下方作为参考" if global_bias == "long" else "使用最近高点上方作为参考",
        "take_profit": "优先看短周期前高/前低",
        "invalid_condition": "MACD 柱反向且趋势偏向改变",
    }

    mid_term_view = {
        "bias": "neutral",
        "alignment": "unclear",
        "summary": "当前只基于单周期本地摘要，尚未整合 4h/8h/1d 数据。",
        "action": "待完成多周期摘要后再给出正式中期建议",
        "invalid_condition": "多周期整合后判断改变",
    }

    long_term_view = {
        "bias": "neutral",
        "summary": "长期背景尚未纳入当前分析命令。",
        "action": "待补齐 1w/1M 摘要后再启用长期过滤。",
    }

    timeframe_conflict = not warmup_ready
    summary_text = (
        f"{summary['symbol']} {summary['timeframe']} 本地分析结果为 {global_bias}，"
        f"MACD={macd_signal or 'unknown'}，trend={trend_bias}。"
    )

    return {
        "global_bias": global_bias,
        "timeframe_conflict": timeframe_conflict,
        "market_state": market_state,
        "summary": summary_text,
        "risk_overview": risk_overview,
        "short_term_json": _to_json(short_term_view),
        "mid_term_json": _to_json(mid_term_view),
        "long_term_json": _to_json(long_term_view),
        "confidence": confidence,
        "risk_level": risk_level,
        "follow_up_focus": "补齐更多周期并观察 RSI/BOLL 是否可用",
        "short_term_view": short_term_view,
        "mid_term_view": mid_term_view,
        "long_term_view": long_term_view,
    }
