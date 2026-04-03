"""Telegram command handlers for local-data-first market queries."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from ai_runtime import format_ai_failure_alert, run_real_analysis
from followup_runtime import run_followup
from multi_summary_runtime import DEFAULT_TIMEFRAMES, build_multi_timeframe_summary
from report_runtime import format_report_for_telegram
from repository_runtime import (
    connect,
    create_analysis_report,
    create_analysis_run,
    ensure_symbol,
    get_app_setting,
    list_symbol_runtime_settings,
)
from settings_runtime import Settings
from worker_execute_runtime import _evaluate_data_freshness, refresh_symbol_market_data


def _load_local_multi_summary(
    settings: Settings,
    symbol: str,
    timeframes: list[str],
) -> tuple[int, dict[str, Any], dict[str, Any]]:
    symbol_id = ensure_symbol(settings, symbol)
    multi_summary = build_multi_timeframe_summary(settings, symbol, timeframes)
    freshness = _evaluate_data_freshness(
        settings,
        multi_summary,
        required_timeframes=["5m", "15m", "1h"],
    )
    return symbol_id, multi_summary, freshness


def _format_stale_data_message(
    *,
    symbol: str,
    freshness: dict[str, Any],
    scenario: str,
) -> str:
    lines = [
        f"{symbol.upper()} 暂不分析",
        "",
        f"原因: {scenario} 前发现本地数据不是最新状态。",
    ]
    if freshness.get("missing_timeframes"):
        lines.append(f"缺失周期: {', '.join(freshness['missing_timeframes'])}")
    if freshness.get("stale_timeframes"):
        stale_parts: list[str] = []
        for item in freshness["stale_timeframes"]:
            stale_parts.append(f"{item['timeframe']} 滞后 {item['lag_minutes']} 分钟")
        lines.append(f"滞后周期: {', '.join(stale_parts)}")
    lines.extend(
        [
            "",
            "建议先到 WebUI 的币种管理页点击“补齐数据”，再重新发起分析。",
        ]
    )
    return "\n".join(lines)


def _store_real_analysis(
    settings: Settings,
    symbol: str,
    symbol_id: int,
    multi_summary: dict[str, Any],
    report: dict[str, Any],
) -> int:
    run_id = create_analysis_run(
        settings,
        symbol_id=symbol_id,
        trigger_type="telegram_command",
        trigger_reason="manual_command",
        request_payload_json=json.dumps(multi_summary, ensure_ascii=False),
        request_model=settings.ai_model or "local-analysis-runtime",
    )
    storage_report = {
        "global_bias": report.get("global_bias"),
        "timeframe_conflict": report.get("timeframe_conflict", False),
        "market_state": report.get("market_state"),
        "summary": report.get("summary"),
        "risk_overview": report.get("risk_overview"),
        "short_term_json": json.dumps(report.get("short_term_view", {}), ensure_ascii=False),
        "mid_term_json": json.dumps(report.get("mid_term_view", {}), ensure_ascii=False),
        "long_term_json": json.dumps(report.get("long_term_view", {}), ensure_ascii=False),
        "confidence": report.get("confidence"),
        "risk_level": report.get("risk_level"),
        "follow_up_focus": report.get("follow_up_focus"),
    }
    return create_analysis_report(
        settings,
        analysis_run_id=run_id,
        symbol_id=symbol_id,
        report=storage_report,
    )


def _status_time(value: str | None, timezone_name: str) -> str:
    if not value:
        return "-"
    try:
        dt = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        return dt.astimezone(ZoneInfo(timezone_name)).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return value


def handle_refresh_command(settings: Settings, symbol: str, timeframes: list[str] | None = None) -> str:
    selected = timeframes or list(DEFAULT_TIMEFRAMES)
    symbol_id = ensure_symbol(settings, symbol)
    try:
        result = refresh_symbol_market_data(
            settings,
            symbol=symbol,
            symbol_id=symbol_id,
            timeframes=selected,
        )
    except Exception as exc:
        return (
            f"{symbol.upper()} 补齐数据失败\n\n"
            f"原因: {str(exc)}\n"
            "建议稍后重试，若持续失败请检查 Binance 网络、代理或数据库状态。"
        )

    backfill_results = result.get("backfill_results", [])
    indicator_results = result.get("indicator_results", [])
    written_total = sum(int(item.get("written", 0)) for item in backfill_results)
    changed_timeframes = [item.get("timeframe") for item in backfill_results if int(item.get("written", 0)) > 0]
    indicator_ok = [item.get("timeframe") for item in indicator_results if item.get("status") == "ok"]

    lines = [
        f"{symbol.upper()} 补齐数据完成",
        "",
        f"刷新周期: {', '.join(selected)}",
        f"写入条数: {written_total}",
        f"发生更新的周期: {', '.join(changed_timeframes) if changed_timeframes else '无新增，仅校准检查'}",
        f"指标更新周期: {', '.join(indicator_ok) if indicator_ok else '-'}",
        "",
        f"后续可直接发送: /analyze {symbol.upper()}",
    ]
    return "\n".join(lines)


def handle_analyze_command(settings: Settings, symbol: str, timeframes: list[str] | None = None) -> str:
    selected = timeframes or list(DEFAULT_TIMEFRAMES)
    try:
        symbol_id, multi_summary, freshness = _load_local_multi_summary(settings, symbol, selected)
    except Exception as exc:
        return f"{symbol.upper()} 暂无可用本地数据\n\n原因: {str(exc)}\n建议先补齐数据后再分析。"
    if not freshness.get("healthy"):
        return _format_stale_data_message(
            symbol=symbol,
            freshness=freshness,
            scenario="Telegram /analyze",
        )
    try:
        report = run_real_analysis(settings, multi_summary)
    except Exception as exc:
        return format_ai_failure_alert(settings, symbol=symbol, scenario="Telegram /analyze", error=exc)
    report_id = _store_real_analysis(settings, symbol, symbol_id, multi_summary, report)
    return format_report_for_telegram(
        {
            "report_id": report_id,
            "report_time_utc": report.get("report_time_utc", ""),
            "current_price": report.get("current_price"),
            "symbol": symbol.upper(),
            "global_bias": report.get("global_bias"),
            "summary_text": report.get("summary"),
            "risk_overview": report.get("risk_overview"),
            "short_term_view": report.get("short_term_view", {}),
            "mid_term_view": report.get("mid_term_view", {}),
            "long_term_view": report.get("long_term_view", {}),
            "confidence": report.get("confidence"),
            "risk_level": report.get("risk_level"),
            "follow_up_focus": report.get("follow_up_focus"),
        }
    )


def handle_summary_command(settings: Settings, symbol: str, timeframes: list[str] | None = None) -> str:
    selected = timeframes or list(DEFAULT_TIMEFRAMES)
    try:
        _, multi_summary, freshness = _load_local_multi_summary(settings, symbol, selected)
    except Exception as exc:
        return f"{symbol.upper()} 暂无可用本地摘要\n\n原因: {str(exc)}\n建议先补齐数据。"
    if not freshness.get("healthy"):
        return _format_stale_data_message(
            symbol=symbol,
            freshness=freshness,
            scenario="Telegram /summary",
        )
    coverage = multi_summary["coverage"]
    lines = [
        f"{symbol.upper()} 快速摘要",
        "",
        f"短期周期: {', '.join(coverage['short_term']) or '-'}",
        f"中期周期: {', '.join(coverage['mid_term']) or '-'}",
        f"长期周期: {', '.join(coverage['long_term']) or '-'}",
        "",
    ]
    for timeframe in selected:
        item = multi_summary["timeframes"].get(timeframe)
        if not item:
            continue
        indicators = item["indicators"]
        lines.append(
            f"{timeframe}: close={item['latest_candle']['close_price']}, "
            f"trend={indicators.get('trend_bias')}, "
            f"macd={indicators.get('macd_signal')}, "
            f"rsi={indicators.get('rsi_14')}, "
            f"boll={indicators.get('boll_position')}"
        )
    return "\n".join(lines)


def handle_ask_command(
    settings: Settings,
    symbol: str,
    question: str,
    timeframes: list[str] | None = None,
) -> str:
    selected = timeframes or list(DEFAULT_TIMEFRAMES)
    try:
        _, _, freshness = _load_local_multi_summary(settings, symbol, selected)
    except Exception as exc:
        return f"{symbol.upper()} 暂无法回答\n\n原因: {str(exc)}\n建议先补齐数据后再提问。"
    if not freshness.get("healthy"):
        return _format_stale_data_message(
            symbol=symbol,
            freshness=freshness,
            scenario="Telegram /ask",
        )
    try:
        result = run_followup(settings, symbol=symbol, question=question, timeframes=selected)
    except Exception as exc:
        return format_ai_failure_alert(settings, symbol=symbol, scenario="Telegram /ask", error=exc)
    return (
        f"{symbol.upper()} 即时问答\n\n"
        f"问题:\n{question}\n\n"
        f"回答:\n{result.get('answer')}\n\n"
        f"方向: {result.get('updated_bias')}\n"
        f"观点变化: {result.get('stance_changed')}\n\n"
        f"风险提示:\n{result.get('risk_note')}\n\n"
        f"后续关注:\n{result.get('next_focus')}"
    )


def handle_list_command(settings: Settings) -> str:
    rows = list_symbol_runtime_settings(settings)
    if not rows:
        return "当前没有已配置的监控币种。"
    lines = ["当前币种配置", ""]
    for row in rows:
        item = dict(row)
        lines.append(
            f"{item['symbol']}: 采集={bool(item['collect_enabled'])} "
            f"AI={bool(item['ai_analysis_enabled'])} 通知={bool(item['notify_enabled'])} "
            f"定时={bool(item['summary_enabled'])} 事件={bool(item['event_enabled'])} "
            f"间隔={item['summary_interval_minutes']}m"
        )
    return "\n".join(lines)


def handle_help_command() -> str:
    return "\n".join(
        [
            "可用命令",
            "",
            "/help - 查看命令帮助",
            "/status - 查看系统状态",
            "/list - 查看当前币种配置",
            "/refresh BTCUSDT - 立即补齐一个币种的本地数据",
            "/analyze BTCUSDT - 基于本地最新数据立即分析",
            "/summary BTCUSDT - 查看快速摘要",
            "/ask BTCUSDT 现在适合追空吗 - 针对币种提问",
            "直接回复分析消息 - 继续追问",
        ]
    )


def handle_status_command(settings: Settings) -> str:
    with connect(settings) as connection:
        symbol_total = connection.execute("SELECT COUNT(*) AS total FROM symbol_runtime_settings").fetchone()["total"]
        latest_report = connection.execute(
            "SELECT report_time_utc FROM analysis_reports ORDER BY id DESC LIMIT 1"
        ).fetchone()
        latest_message = connection.execute(
            "SELECT sent_at_utc, status FROM telegram_messages ORDER BY id DESC LIMIT 1"
        ).fetchone()
    task_state = get_app_setting(settings, "worker_task_state") or "idle"
    task_started = get_app_setting(settings, "worker_task_started_at") or ""
    task_finished = get_app_setting(settings, "worker_task_finished_at") or ""
    data_interval = get_app_setting(settings, "data_worker_interval_seconds") or get_app_setting(settings, "worker_interval_seconds") or "180"
    summary_times = get_app_setting(settings, "summary_schedule_times") or "09:00,13:00,21:00"
    lines = [
        "系统状态",
        "",
        f"环境: {settings.app_env}",
        f"时区: {settings.timezone}",
        f"已配置币种: {symbol_total}",
        f"数据轮询间隔: {data_interval} 秒",
        f"固定汇报时刻: {summary_times}",
        f"分析任务状态: {task_state}",
        f"最近开始: {_status_time(task_started, settings.timezone)}",
        f"最近完成: {_status_time(task_finished, settings.timezone)}",
        f"最近分析: {_status_time(latest_report['report_time_utc'], settings.timezone) if latest_report else '-'}",
        f"最近发送: {_status_time(latest_message['sent_at_utc'], settings.timezone) if latest_message else '-'}",
        f"最近发送状态: {latest_message['status'] if latest_message else '-'}",
    ]
    return "\n".join(lines)

