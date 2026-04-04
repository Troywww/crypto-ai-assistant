"""Helpers to read and format stored analysis reports."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from settings_runtime import Settings


def _connect(settings: Settings) -> sqlite3.Connection:
    connection = sqlite3.connect(settings.sqlite_path)
    connection.row_factory = sqlite3.Row
    return connection


def fetch_latest_analysis_report(settings: Settings, symbol: str | None = None) -> dict[str, Any]:
    where_clause = ""
    params: tuple[object, ...] = ()
    if symbol:
        where_clause = "WHERE s.symbol = ?"
        params = (symbol.upper(),)

    with _connect(settings) as connection:
        row = connection.execute(
            f"""
            SELECT
                ar.id AS report_id,
                ar.analysis_run_id,
                ar.report_time_utc,
                ar.global_bias,
                ar.timeframe_conflict,
                ar.market_state,
                ar.summary_text,
                ar.risk_overview,
                ar.short_term_json,
                ar.mid_term_json,
                ar.long_term_json,
                ar.confidence,
                ar.risk_level,
                ar.follow_up_focus,
                s.symbol
            FROM analysis_reports ar
            JOIN symbols s ON s.id = ar.symbol_id
            {where_clause}
            ORDER BY ar.id DESC
            LIMIT 1
            """,
            params,
        ).fetchone()

    if row is None:
        raise ValueError("no analysis report found")

    return {
        "report_id": row["report_id"],
        "analysis_run_id": row["analysis_run_id"],
        "report_time_utc": row["report_time_utc"],
        "symbol": row["symbol"],
        "global_bias": row["global_bias"],
        "timeframe_conflict": bool(row["timeframe_conflict"]),
        "market_state": row["market_state"],
        "summary_text": row["summary_text"],
        "risk_overview": row["risk_overview"],
        "short_term_view": json.loads(row["short_term_json"]) if row["short_term_json"] else {},
        "mid_term_view": json.loads(row["mid_term_json"]) if row["mid_term_json"] else {},
        "long_term_view": json.loads(row["long_term_json"]) if row["long_term_json"] else {},
        "confidence": row["confidence"],
        "risk_level": row["risk_level"],
        "follow_up_focus": row["follow_up_focus"],
    }



def _display_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    mapping = {
        "bullish": "偏多",
        "bearish": "偏空",
        "neutral": "中性",
        "long": "偏多",
        "short": "偏空",
        "high": "高",
        "medium": "中",
        "low": "低",
        "warming_up": "预热中",
        "trend_following": "趋势跟随",
        "consolidation": "震荡整理",
        "with_trend": "顺势",
        "unclear": "待确认",
        "golden_cross": "金叉",
        "dead_cross": "死叉",
        "overbought": "超买",
        "oversold": "超卖",
    }
    return mapping.get(text, text)
def _first_non_empty(values: list[Any]) -> str:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _format_view_block(title: str, view: dict[str, Any]) -> list[str]:
    if not view:
        return []
    lines = [title]
    summary = _first_non_empty([
        view.get("summary"),
        view.get("analysis"),
        view.get("recommendation"),
    ])
    action = _first_non_empty([
        view.get("action"),
        view.get("entry_idea"),
    ])
    stop_loss = _first_non_empty([view.get("stop_loss")])
    take_profit = _first_non_empty([view.get("take_profit")])
    invalid_condition = _first_non_empty([view.get("invalid_condition")])
    bias = _first_non_empty([view.get("bias")])

    if bias:
        lines.append(f"- 方向: {_display_text(bias)}")
    if summary:
        lines.append(f"- 观点: {summary}")
    if action:
        lines.append(f"- 操作: {action}")
    if stop_loss:
        lines.append(f"- 止损: {stop_loss}")
    if take_profit:
        lines.append(f"- 止盈: {take_profit}")
    if invalid_condition:
        lines.append(f"- 失效条件: {invalid_condition}")
    lines.append("")
    return lines


def format_report_for_telegram(report: dict[str, Any]) -> str:
    short_term = report.get("short_term_view", {})
    mid_term = report.get("mid_term_view", {})
    long_term = report.get("long_term_view", {})
    current_price = report.get("current_price") or short_term.get("current_price") or "-"
    report_time = report.get("report_time_utc") or "-"

    lines = [
        f"{report['symbol']} 行情分析",
        "",
        f"时间: {report_time}",
        f"现价: {current_price}",
        f"一句话结论: {report.get('summary_text') or '-'}",
        f"全局方向: {_display_text(report.get('global_bias')) or '-'}",
        f"市场状态: {_display_text(report.get('market_state')) or '-'}",
        f"风险等级: {_display_text(report.get('risk_level')) or '-'}",
        f"置信度: {report.get('confidence') if report.get('confidence') is not None else '-'}",
        "",
        "行情分析:",
        _first_non_empty([
            report.get("summary_text"),
            short_term.get("summary"),
        ]) or "暂无",
        "",
    ]

    lines.extend(_format_view_block("短期看法:", short_term))
    lines.extend(_format_view_block("中期看法:", mid_term))
    lines.extend(_format_view_block("长期看法:", long_term))

    lines.extend(
        [
            "操作建议:",
            _first_non_empty([
                short_term.get("action"),
                mid_term.get("action"),
                long_term.get("action"),
                report.get("follow_up_focus"),
            ]) or "当前更适合等待更清晰的信号。",
            "",
            "风险提示:",
            str(report.get("risk_overview", "") or "暂无"),
            "",
            "后续关注:",
            str(report.get("follow_up_focus", "") or "暂无"),
        ]
    )
    return "\n".join(lines).strip()


