"""Follow-up question handling based on latest analysis context."""

from __future__ import annotations

from typing import Any

from ai_runtime import run_real_analysis
from multi_summary_runtime import build_multi_timeframe_summary
from report_runtime import fetch_latest_analysis_report
from settings_runtime import Settings


def build_followup_payload(
    settings: Settings,
    symbol: str,
    question: str,
    timeframes: list[str] | None = None,
) -> dict[str, Any]:
    latest_report = fetch_latest_analysis_report(settings, symbol)
    multi_summary = build_multi_timeframe_summary(settings, symbol, timeframes)
    return {
        "mode": "followup",
        "symbol": symbol.upper(),
        "question": question,
        "latest_report": latest_report,
        "multi_summary": multi_summary,
        "instruction": (
            "请结合 latest_report 和 multi_summary，直接回答用户当前最关心的操作问题。"
            "如果维持原观点，请明确说明；如果观点改变，也请明确说明。"
            "请重点回答：当前怎么看、现在更适合怎么做、风险在哪里。"
            "只输出 JSON，字段至少包含 answer, stance_changed, updated_bias, risk_note, next_focus。"
        ),
    }


def normalize_followup_result(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "answer": result.get("answer") or result.get("action_advice") or result.get("summary") or result.get("market_state"),
        "stance_changed": bool(result.get("stance_changed", False)),
        "updated_bias": result.get("updated_bias") or result.get("global_bias"),
        "risk_note": result.get("risk_note") or result.get("risk_overview"),
        "next_focus": result.get("next_focus") or result.get("follow_up_focus"),
        "raw": result,
    }


def run_followup(
    settings: Settings,
    symbol: str,
    question: str,
    timeframes: list[str] | None = None,
) -> dict[str, Any]:
    payload = build_followup_payload(settings, symbol, question, timeframes)
    result = run_real_analysis(settings, payload)
    normalized = normalize_followup_result(result)
    normalized["payload"] = payload
    return normalized
