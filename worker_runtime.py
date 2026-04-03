"""Simple single-run worker planner for symbol-level decisions."""

from __future__ import annotations

from typing import Any

from multi_summary_runtime import build_multi_timeframe_summary
from repository_runtime import list_symbol_runtime_settings
from settings_runtime import Settings
from trigger_runtime import evaluate_summary_triggers_with_settings


def build_worker_plan(
    settings: Settings,
    *,
    summary_timeframe: str = "5m",
) -> dict[str, Any]:
    rows = list_symbol_runtime_settings(settings)
    decisions: list[dict[str, Any]] = []

    for row in rows:
        runtime_settings = dict(row)
        symbol = runtime_settings["symbol"]

        decision = {
            "symbol": symbol,
            "collect_enabled": bool(runtime_settings["collect_enabled"]),
            "ai_analysis_enabled": bool(runtime_settings["ai_analysis_enabled"]),
            "notify_enabled": bool(runtime_settings["notify_enabled"]),
            "summary_enabled": bool(runtime_settings["summary_enabled"]),
            "event_enabled": bool(runtime_settings["event_enabled"]),
            "summary_interval_minutes": runtime_settings["summary_interval_minutes"],
            "should_collect": bool(runtime_settings["collect_enabled"]),
            "should_run_summary": False,
            "should_run_event_analysis": False,
            "should_notify": False,
            "reason": None,
        }

        if not decision["collect_enabled"]:
            decision["reason"] = "collect_disabled"
            decisions.append(decision)
            continue

        if not decision["ai_analysis_enabled"]:
            decision["reason"] = "ai_analysis_disabled"
            decisions.append(decision)
            continue

        try:
            summary = build_multi_timeframe_summary(settings, symbol, [summary_timeframe])
            timeframe_summary = summary["timeframes"][summary_timeframe]
        except Exception as exc:  # noqa: BLE001
            decision["reason"] = f"summary_unavailable: {exc}"
            decisions.append(decision)
            continue

        trigger_eval = evaluate_summary_triggers_with_settings(
            timeframe_summary,
            runtime_settings,
        )

        decision["trigger"] = trigger_eval
        decision["should_run_summary"] = bool(runtime_settings["summary_enabled"])
        decision["should_run_event_analysis"] = bool(trigger_eval["should_trigger"])
        decision["should_notify"] = bool(runtime_settings["notify_enabled"]) and (
            decision["should_run_summary"] or decision["should_run_event_analysis"]
        )
        decision["reason"] = "ready"
        decisions.append(decision)

    return {
        "summary_timeframe": summary_timeframe,
        "symbols": decisions,
    }
