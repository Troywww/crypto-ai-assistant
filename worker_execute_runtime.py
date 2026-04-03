"""Single-pass worker execution for configured symbols."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from ai_runtime import format_ai_failure_alert, run_real_analysis
from analysis_runtime import analyze_summary
from binance_runtime import fetch_klines
from indicators_runtime import compute_indicator_snapshots
from multi_summary_runtime import DEFAULT_TIMEFRAMES, build_multi_timeframe_summary
from report_runtime import format_report_for_telegram
from repository_runtime import (
    count_candles,
    create_analysis_report,
    create_analysis_run,
    create_signal_event,
    create_system_event,
    fetch_candles,
    fetch_latest_candle,
    fetch_latest_signal_event,
    get_app_setting,
    get_timeframe,
    insert_candles,
    list_symbol_runtime_settings,
    update_symbol_runtime_summary_time,
    upsert_indicator_snapshot,
    upsert_symbol_timeframe_setting,
)
from settings_runtime import Settings
from summary_runtime import fetch_latest_summary
from telegram_runtime import log_telegram_message, send_telegram_message
from trigger_runtime import evaluate_multi_timeframe_triggers_with_settings

DEFAULT_BACKFILL_LIMITS: dict[str, int] = {
    "5m": 120,
    "15m": 120,
    "1h": 120,
    "4h": 120,
    "8h": 120,
    "1d": 120,
    "1w": 120,
    "1M": 60,
}

CALIBRATION_CANDLES = 3
MAX_INCREMENTAL_FETCH = 50
TIMEFRAME_MINUTES = {
    "5m": 5,
    "15m": 15,
    "1h": 60,
    "4h": 240,
    "8h": 480,
    "1d": 1440,
    "1w": 10080,
    "1M": 43200,
}


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        if "T" in value:
            return datetime.fromisoformat(value).astimezone(UTC)
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def _should_run_summary(runtime_settings: dict[str, Any]) -> bool:
    if not runtime_settings.get("summary_enabled", 1):
        return False
    last_summary = _parse_timestamp(runtime_settings.get("last_summary_at_utc"))
    if last_summary is None:
        return True
    interval = int(runtime_settings.get("summary_interval_minutes", 60))
    return datetime.now(tz=UTC) - last_summary >= timedelta(minutes=interval)


def _parse_schedule_times(raw_value: str | None) -> list[str]:
    if not raw_value:
        return []
    normalized: list[str] = []
    for part in raw_value.replace("\n", ",").split(","):
        item = part.strip()
        if not item:
            continue
        try:
            parsed = datetime.strptime(item, "%H:%M")
            normalized.append(parsed.strftime("%H:%M"))
        except ValueError:
            continue
    return sorted(set(normalized))


def _should_run_scheduled_summary(settings: Settings, runtime_settings: dict[str, Any]) -> tuple[bool, str | None]:
    if not runtime_settings.get("summary_enabled", 1):
        return False, None

    schedule_times = _parse_schedule_times(get_app_setting(settings, "summary_schedule_times"))
    if not schedule_times:
        return _should_run_summary(runtime_settings), None

    now_local = datetime.now(tz=ZoneInfo(settings.timezone))
    current_slot = now_local.strftime("%H:%M")
    if current_slot not in schedule_times:
        return False, current_slot

    last_summary = _parse_timestamp(runtime_settings.get("last_summary_at_utc"))
    if last_summary is None:
        return True, current_slot

    last_local = last_summary.astimezone(ZoneInfo(settings.timezone))
    already_sent_for_slot = (
        last_local.date() == now_local.date()
        and last_local.strftime("%H:%M") == current_slot
    )
    return not already_sent_for_slot, current_slot


def _event_notify_cooldown_minutes(settings: Settings) -> int:
    raw = get_app_setting(settings, "event_notify_cooldown_minutes") or "10"
    try:
        return max(int(raw), 0)
    except ValueError:
        return 10


def _should_send_event_notification(settings: Settings, symbol_id: int) -> bool:
    latest_event = fetch_latest_signal_event(
        settings,
        symbol_id=symbol_id,
        signal_code="event_notification",
    )
    if latest_event is None:
        return True

    last_event_time = _parse_timestamp(latest_event["event_time_utc"])
    if last_event_time is None:
        return True
    cooldown = _event_notify_cooldown_minutes(settings)
    return datetime.now(tz=UTC) - last_event_time >= timedelta(minutes=cooldown)


def _data_freshness_cooldown_minutes(settings: Settings) -> int:
    raw = get_app_setting(settings, "data_freshness_alert_cooldown_minutes") or "30"
    try:
        return max(int(raw), 1)
    except ValueError:
        return 30


def _should_send_data_freshness_alert(settings: Settings, symbol_id: int) -> bool:
    latest_event = fetch_latest_signal_event(
        settings,
        symbol_id=symbol_id,
        signal_code="data_freshness_alert",
    )
    if latest_event is None:
        return True
    last_event_time = _parse_timestamp(latest_event["event_time_utc"])
    if last_event_time is None:
        return True
    cooldown = _data_freshness_cooldown_minutes(settings)
    return datetime.now(tz=UTC) - last_event_time >= timedelta(minutes=cooldown)


def _data_freshness_tolerance_minutes(settings: Settings, timeframe_code: str) -> int:
    raw = get_app_setting(settings, "data_freshness_tolerance_minutes")
    if raw:
        try:
            return max(int(raw), 1)
        except ValueError:
            pass
    worker_interval_seconds = get_app_setting(settings, "data_worker_interval_seconds") or get_app_setting(settings, "worker_interval_seconds") or "180"
    try:
        worker_interval_minutes = max(int(worker_interval_seconds) / 60.0, 1.0)
    except ValueError:
        worker_interval_minutes = 3.0
    timeframe_minutes = TIMEFRAME_MINUTES.get(timeframe_code, 5)
    return int(max(timeframe_minutes + worker_interval_minutes + 2, timeframe_minutes * 2))


def _evaluate_data_freshness(
    settings: Settings,
    multi_summary: dict[str, Any],
    *,
    required_timeframes: list[str],
) -> dict[str, Any]:
    now_utc = datetime.now(tz=UTC)
    stale_timeframes: list[dict[str, Any]] = []
    missing_timeframes: list[str] = []

    for timeframe_code in required_timeframes:
        summary = multi_summary.get("timeframes", {}).get(timeframe_code)
        if not summary:
            missing_timeframes.append(timeframe_code)
            continue
        latest_close = _parse_timestamp(summary.get("latest_candle", {}).get("close_time_utc"))
        if latest_close is None:
            missing_timeframes.append(timeframe_code)
            continue
        lag_minutes = max((now_utc - latest_close).total_seconds() / 60.0, 0.0)
        tolerance_minutes = _data_freshness_tolerance_minutes(settings, timeframe_code)
        if lag_minutes > tolerance_minutes:
            stale_timeframes.append(
                {
                    "timeframe": timeframe_code,
                    "latest_close_time_utc": latest_close.strftime("%Y-%m-%d %H:%M:%S"),
                    "lag_minutes": round(lag_minutes, 2),
                    "tolerance_minutes": tolerance_minutes,
                }
            )

    return {
        "healthy": not stale_timeframes and not missing_timeframes,
        "stale_timeframes": stale_timeframes,
        "missing_timeframes": missing_timeframes,
    }


def _format_data_freshness_alert(
    settings: Settings,
    *,
    symbol: str,
    freshness: dict[str, Any],
) -> str:
    now_local = datetime.now(tz=ZoneInfo(settings.timezone)).strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        f"{symbol.upper()} 数据健康告警",
        "",
        f"时间: {now_local} ({settings.timezone})",
        "本次已跳过 AI 分析，因为本地行情数据不是最新状态。",
    ]
    if freshness.get("missing_timeframes"):
        lines.append(f"缺失周期: {', '.join(freshness['missing_timeframes'])}")
    if freshness.get("stale_timeframes"):
        lines.append("滞后周期:")
        for item in freshness["stale_timeframes"]:
            lines.append(
                f"- {item['timeframe']}: 最新覆盖到 {item['latest_close_time_utc']} UTC，"
                f"已滞后 {item['lag_minutes']} 分钟，允许 {item['tolerance_minutes']} 分钟"
            )
    lines.extend(
        [
            "",
            "建议先检查数据采集 Worker 或等待下一轮采集完成，再执行 /analyze。",
        ]
    )
    return "\n".join(lines)


def _format_event_notification(
    settings: Settings,
    *,
    symbol: str,
    summary_timeframe: str,
    summary: dict[str, Any],
    trigger_info: dict[str, Any],
) -> str:
    now_local = datetime.now(tz=ZoneInfo(settings.timezone)).strftime("%Y-%m-%d %H:%M:%S")
    candle = summary.get("latest_candle", {})
    indicators = summary.get("indicators", {})
    reasons = trigger_info.get("trigger_reasons", [])
    confirmations = trigger_info.get("confirmed_timeframes", [])
    suppressions = trigger_info.get("suppression_reasons", [])
    lines = [
        f"{symbol.upper()} 异常提醒",
        "",
        f"时间: {now_local} ({settings.timezone})",
        f"触发周期: {summary_timeframe}",
        f"最新价格: {candle.get('close_price', '-')}",
        f"趋势判断: {indicators.get('trend_bias', '-')}",
        f"MACD: {indicators.get('macd_signal', '-')}",
        f"RSI: {indicators.get('rsi_14', '-')}",
        f"BOLL: {indicators.get('boll_position', '-')}",
        "",
        f"异常原因: {', '.join(reasons) if reasons else '未分类'}",
        f"高周期确认: {', '.join(confirmations) if confirmations else '无'}",
    ]
    if suppressions:
        lines.append(f"抑制说明: {', '.join(suppressions)}")
    lines.extend(
        [
            "",
            "如需 AI 进一步分析，可直接发送：",
            f"/analyze {symbol.upper()}",
            f"/ask {symbol.upper()} 现在适合怎么做",
        ]
    )
    return "\n".join(lines)


def _format_batched_event_notifications(
    settings: Settings,
    *,
    summary_timeframe: str,
    events: list[dict[str, Any]],
) -> str:
    now_local = datetime.now(tz=ZoneInfo(settings.timezone)).strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "多币种异常汇总",
        "",
        f"时间: {now_local} ({settings.timezone})",
        f"触发周期: {summary_timeframe}",
        f"异常数量: {len(events)}",
        "",
    ]
    for event in events:
        lines.append(
            f"{event['symbol']}: "
            f"价格={event.get('close_price', '-')}, "
            f"原因={', '.join(event.get('trigger_reasons', [])) or '未分类'}, "
            f"高周期确认={', '.join(event.get('confirmed_timeframes', [])) or '无'}"
        )
    lines.extend(["", "如需 AI 进一步分析，可直接发送："])
    for event in events[:8]:
        symbol = event["symbol"].upper()
        lines.append(f"/analyze {symbol}")
    return "\n".join(lines)


def _compute_timeframe_indicators(
    settings: Settings,
    symbol_id: int,
    timeframe_code: str,
) -> dict[str, Any]:
    timeframe = get_timeframe(settings, timeframe_code)
    if timeframe is None:
        return {"timeframe": timeframe_code, "status": "missing_timeframe"}

    candles = [dict(row) for row in fetch_candles(settings, symbol_id, int(timeframe["id"]))]
    if not candles:
        return {"timeframe": timeframe_code, "status": "no_candles"}

    computed = compute_indicator_snapshots(candles)
    for row in computed:
        candle_id = int(row.pop("candle_id"))
        upsert_indicator_snapshot(
            settings,
            symbol_id=symbol_id,
            timeframe_id=int(timeframe["id"]),
            candle_id=candle_id,
            payload=row,
        )
    return {
        "timeframe": timeframe_code,
        "status": "ok",
        "rows": len(computed),
    }


def _timeframe_minutes(timeframe_row: dict[str, Any] | Any) -> int:
    return int(timeframe_row["minutes"])


def _compute_incremental_limit(last_open_time_utc: str, timeframe_minutes: int) -> int:
    last_open = _parse_timestamp(last_open_time_utc)
    if last_open is None:
        return CALIBRATION_CANDLES
    now_utc = datetime.now(tz=UTC)
    elapsed_minutes = max((now_utc - last_open).total_seconds() / 60.0, 0)
    estimated_candles = int(elapsed_minutes // timeframe_minutes)
    return min(max(estimated_candles + 2, CALIBRATION_CANDLES), MAX_INCREMENTAL_FETCH)


def _should_fetch_timeframe(latest_candle_open_utc: str | None, timeframe_minutes: int) -> bool:
    if not latest_candle_open_utc:
        return True
    latest_open = _parse_timestamp(latest_candle_open_utc)
    if latest_open is None:
        return True
    next_expected = latest_open + timedelta(minutes=timeframe_minutes)
    return datetime.now(tz=UTC) >= next_expected


def _backfill_symbol_timeframes(
    settings: Settings,
    symbol: str,
    symbol_id: int,
    timeframes: list[str],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for timeframe_code in timeframes:
        timeframe = get_timeframe(settings, timeframe_code)
        if timeframe is None:
            results.append({"timeframe": timeframe_code, "status": "missing_timeframe"})
            continue

        timeframe_id = int(timeframe["id"])
        timeframe_minutes = _timeframe_minutes(timeframe)
        init_limit = DEFAULT_BACKFILL_LIMITS.get(timeframe_code, 120)
        upsert_symbol_timeframe_setting(
            settings,
            symbol_id=symbol_id,
            timeframe_id=timeframe_id,
            init_candle_count=init_limit,
        )

        latest_candle = fetch_latest_candle(settings, symbol_id, timeframe_id)
        if latest_candle is None:
            candles = fetch_klines(settings, symbol=symbol, interval=timeframe_code, limit=init_limit)
            inserted = insert_candles(
                settings,
                symbol_id=symbol_id,
                timeframe_id=timeframe_id,
                candles=candles,
            )
            total = count_candles(settings, symbol_id, timeframe_id)
            results.append(
                {
                    "timeframe": timeframe_code,
                    "status": "initialized",
                    "fetched": len(candles),
                    "written": inserted,
                    "total": total,
                }
            )
            continue

        latest_open_time_utc = str(latest_candle["open_time_utc"])
        if not _should_fetch_timeframe(latest_open_time_utc, timeframe_minutes):
            results.append(
                {
                    "timeframe": timeframe_code,
                    "status": "up_to_date",
                    "fetched": 0,
                    "written": 0,
                    "total": count_candles(settings, symbol_id, timeframe_id),
                }
            )
            continue

        incremental_limit = _compute_incremental_limit(latest_open_time_utc, timeframe_minutes)
        candles = fetch_klines(
            settings,
            symbol=symbol,
            interval=timeframe_code,
            limit=incremental_limit,
            start_time_utc=latest_open_time_utc,
        )
        inserted = insert_candles(
            settings,
            symbol_id=symbol_id,
            timeframe_id=timeframe_id,
            candles=candles,
        )
        total = count_candles(settings, symbol_id, timeframe_id)
        results.append(
            {
                "timeframe": timeframe_code,
                "status": "incremental",
                "fetched": len(candles),
                "written": inserted,
                "total": total,
                "start_time_utc": latest_open_time_utc,
            }
        )
    return results


def refresh_symbol_market_data(
    settings: Settings,
    *,
    symbol: str,
    symbol_id: int,
    timeframes: list[str] | None = None,
) -> dict[str, Any]:
    refresh_timeframes = timeframes or list(DEFAULT_TIMEFRAMES)
    backfill_results = _backfill_symbol_timeframes(
        settings,
        symbol=symbol,
        symbol_id=symbol_id,
        timeframes=refresh_timeframes,
    )
    indicator_results = [
        _compute_timeframe_indicators(settings, symbol_id, timeframe_code)
        for timeframe_code in refresh_timeframes
    ]
    return {
        "symbol": symbol,
        "timeframes": refresh_timeframes,
        "backfill_results": backfill_results,
        "indicator_results": indicator_results,
    }


def _run_analysis_for_symbol(
    settings: Settings,
    symbol: str,
    symbol_id: int,
    multi_summary: dict[str, Any],
    trigger_info: dict[str, Any],
) -> dict[str, Any]:
    current_price = multi_summary.get("timeframes", {}).get("5m", {}).get("latest_candle", {}).get("close_price")
    report_time_utc = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
    if settings.ai_api_key and settings.ai_model:
        report = run_real_analysis(settings, multi_summary)
        short_term_view = dict(report.get("short_term_view", {}) or {})
        mid_term_view = dict(report.get("mid_term_view", {}) or {})
        long_term_view = dict(report.get("long_term_view", {}) or {})
        short_term_view.setdefault("current_price", current_price)
        report["short_term_view"] = short_term_view
        report["mid_term_view"] = mid_term_view
        report["long_term_view"] = long_term_view
        report.setdefault("current_price", current_price)
        report.setdefault("report_time_utc", report_time_utc)
        storage_report = {
            "global_bias": report.get("global_bias"),
            "timeframe_conflict": report.get("timeframe_conflict", False),
            "market_state": report.get("market_state"),
            "summary": report.get("summary"),
            "risk_overview": report.get("risk_overview"),
            "short_term_json": json.dumps(short_term_view, ensure_ascii=False),
            "mid_term_json": json.dumps(mid_term_view, ensure_ascii=False),
            "long_term_json": json.dumps(long_term_view, ensure_ascii=False),
            "confidence": report.get("confidence"),
            "risk_level": report.get("risk_level"),
            "follow_up_focus": report.get("follow_up_focus"),
        }
        model_name = settings.ai_model
    else:
        base_summary = fetch_latest_summary(settings, symbol, "5m")
        report = analyze_summary(base_summary)
        report.setdefault("current_price", current_price)
        report.setdefault("report_time_utc", report_time_utc)
        short_term_view = dict(report.get("short_term_view", {}) or {})
        short_term_view.setdefault("current_price", current_price)
        report["short_term_view"] = short_term_view
        storage_report = report
        model_name = "local-analysis-runtime"

    run_id = create_analysis_run(
        settings,
        symbol_id=symbol_id,
        trigger_type="worker_run",
        trigger_reason=",".join(trigger_info.get("trigger_reasons", [])),
        request_payload_json=json.dumps(multi_summary, ensure_ascii=False),
        request_model=model_name,
    )
    report_id = create_analysis_report(
        settings,
        analysis_run_id=run_id,
        symbol_id=symbol_id,
        report=storage_report,
    )
    return {
        "analysis_run_id": run_id,
        "analysis_report_id": report_id,
        "report": report,
    }


def execute_data_refresh_once(
    settings: Settings,
    *,
    timeframes: list[str] | None = None,
) -> dict[str, Any]:
    refresh_timeframes = timeframes or list(DEFAULT_TIMEFRAMES)
    rows = list_symbol_runtime_settings(settings)
    results: list[dict[str, Any]] = []

    for row in rows:
        runtime_settings = dict(row)
        symbol = runtime_settings["symbol"]
        symbol_id = int(runtime_settings["resolved_symbol_id"])
        result: dict[str, Any] = {
            "symbol": symbol,
            "collect_enabled": bool(runtime_settings["collect_enabled"]),
        }

        if not result["collect_enabled"]:
            result["status"] = "skipped_collect_disabled"
            results.append(result)
            continue

        try:
            refresh_result = refresh_symbol_market_data(
                settings,
                symbol=symbol,
                symbol_id=symbol_id,
                timeframes=refresh_timeframes,
            )
            result["status"] = "ok"
            result["refresh"] = refresh_result
            written = sum(int(item.get("written", 0)) for item in refresh_result.get("backfill_results", []))
            result["written"] = written
            if written > 0:
                create_system_event(
                    settings,
                    event_type="data_refresh_completed",
                    component="data_worker",
                    level="INFO",
                    message=f"{symbol} data refresh completed with {written} rows written",
                    payload_json=json.dumps(
                        {
                            "symbol": symbol,
                            "written": written,
                            "timeframes": refresh_timeframes,
                        },
                        ensure_ascii=False,
                    ),
                )
        except Exception as exc:
            result["status"] = "error"
            result["error"] = str(exc)
            create_system_event(
                settings,
                event_type="data_refresh_failed",
                component="data_worker",
                level="ERROR",
                message=f"{symbol} data refresh failed: {str(exc)}",
                payload_json=json.dumps(
                    {
                        "symbol": symbol,
                        "error": str(exc),
                        "timeframes": refresh_timeframes,
                    },
                    ensure_ascii=False,
                ),
            )
        results.append(result)

    return {
        "timeframes": refresh_timeframes,
        "symbols": results,
        "mode": "data_refresh_only",
    }


def summarize_data_refresh_result(result: dict[str, Any]) -> dict[str, Any]:
    summaries: list[dict[str, Any]] = []
    for symbol_result in result.get("symbols", []):
        item = {
            "symbol": symbol_result.get("symbol"),
            "status": symbol_result.get("status"),
            "collect_enabled": symbol_result.get("collect_enabled"),
            "written": symbol_result.get("written", 0),
        }
        if symbol_result.get("error"):
            item["error"] = symbol_result.get("error")
        summaries.append(item)
    return {
        "timeframes": result.get("timeframes"),
        "symbols": summaries,
        "mode": result.get("mode"),
    }

def _send_report_message(settings: Settings, symbol: str, analysis_result: dict[str, Any]) -> dict[str, Any]:
    report_text = format_report_for_telegram(
        {
            "report_id": analysis_result["analysis_report_id"],
            "report_time_utc": datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S"),
            "symbol": symbol,
            "global_bias": analysis_result["report"].get("global_bias"),
            "summary_text": analysis_result["report"].get("summary"),
            "risk_overview": analysis_result["report"].get("risk_overview"),
            "short_term_view": analysis_result["report"].get("short_term_view", {}),
            "mid_term_view": analysis_result["report"].get("mid_term_view", {}),
            "long_term_view": analysis_result["report"].get("long_term_view", {}),
            "confidence": analysis_result["report"].get("confidence"),
            "risk_level": analysis_result["report"].get("risk_level"),
            "follow_up_focus": analysis_result["report"].get("follow_up_focus"),
        }
    )
    telegram_result = send_telegram_message(settings, report_text)
    log_id = log_telegram_message(
        settings,
        analysis_report_id=int(analysis_result["analysis_report_id"]),
        message_type="analysis_report",
        result=telegram_result,
    )
    return {
        "message_log_id": log_id,
        "ok": bool(telegram_result.get("ok")),
    }


def _send_ai_failure_alert_message(settings: Settings, symbol: str, scenario: str, exc: Exception) -> dict[str, Any] | None:
    try:
        telegram_result = send_telegram_message(
            settings,
            format_ai_failure_alert(settings, symbol=symbol, scenario=scenario, error=exc),
        )
        return {"ok": bool(telegram_result.get("ok"))}
    except Exception:
        return None


def _send_data_freshness_alert_message(settings: Settings, symbol: str, freshness: dict[str, Any]) -> dict[str, Any] | None:
    try:
        telegram_result = send_telegram_message(
            settings,
            _format_data_freshness_alert(settings, symbol=symbol, freshness=freshness),
        )
        return {"ok": bool(telegram_result.get("ok"))}
    except Exception:
        return None


def execute_analysis_once(
    settings: Settings,
    *,
    summary_timeframe: str = "5m",
    timeframes: list[str] | None = None,
) -> dict[str, Any]:
    selected_timeframes = timeframes or list(DEFAULT_TIMEFRAMES)
    rows = list_symbol_runtime_settings(settings)
    results: list[dict[str, Any]] = []

    for row in rows:
        runtime_settings = dict(row)
        symbol = runtime_settings["symbol"]
        symbol_id = int(runtime_settings["resolved_symbol_id"])
        result: dict[str, Any] = {
            "symbol": symbol,
            "collect_enabled": bool(runtime_settings["collect_enabled"]),
            "ai_analysis_enabled": bool(runtime_settings["ai_analysis_enabled"]),
            "notify_enabled": bool(runtime_settings["notify_enabled"]),
            "summary_enabled": bool(runtime_settings["summary_enabled"]),
            "event_enabled": bool(runtime_settings["event_enabled"]),
        }

        if not result["ai_analysis_enabled"]:
            result["status"] = "skipped_ai_disabled"
            results.append(result)
            continue

        try:
            multi_summary = build_multi_timeframe_summary(settings, symbol, selected_timeframes)
            freshness = _evaluate_data_freshness(
                settings,
                multi_summary,
                required_timeframes=[summary_timeframe, "15m", "1h"],
            )
            data_is_healthy = bool(freshness["healthy"])
            result.update(
                {
                    "status": "ready",
                    "data_freshness": freshness,
                    "data_is_healthy": data_is_healthy,
                    "mode": "manual_analysis",
                }
            )

            if not data_is_healthy:
                result["status"] = "skipped_stale_data"
                result["stale_data_skip"] = True
                create_system_event(
                    settings,
                    event_type="manual_analysis_skipped_stale_data",
                    component="analysis_worker",
                    level="WARNING",
                    message=f"{symbol} skipped manual AI analysis because local data is stale or incomplete",
                    payload_json=json.dumps(
                        {
                            "symbol": symbol,
                            "freshness": freshness,
                            "summary_timeframe": summary_timeframe,
                        },
                        ensure_ascii=False,
                    ),
                )
                if _should_send_data_freshness_alert(settings, symbol_id):
                    create_signal_event(
                        settings,
                        symbol_id=symbol_id,
                        timeframe_id=None,
                        signal_code="data_freshness_alert",
                        severity="warning",
                        payload_json=json.dumps({"symbol": symbol, "freshness": freshness}, ensure_ascii=False),
                        triggered_by_rule="freshness_gate",
                    )
                    result["data_freshness_alert"] = _send_data_freshness_alert_message(settings, symbol, freshness)
                results.append(result)
                continue

            analysis_result = _run_analysis_for_symbol(
                settings,
                symbol=symbol,
                symbol_id=symbol_id,
                multi_summary=multi_summary,
                trigger_info={"trigger_reasons": ["manual_analysis"]},
            )
            result["analysis"] = analysis_result
            create_system_event(
                settings,
                event_type="manual_analysis_completed",
                component="analysis_worker",
                level="INFO",
                message=f"{symbol} manual AI analysis completed",
                payload_json=json.dumps(
                    {
                        "symbol": symbol,
                        "global_bias": analysis_result["report"].get("global_bias"),
                        "risk_level": analysis_result["report"].get("risk_level"),
                        "analysis_report_id": analysis_result["analysis_report_id"],
                    },
                    ensure_ascii=False,
                ),
            )

            if runtime_settings.get("notify_enabled", 1):
                result["telegram"] = _send_report_message(settings, symbol, analysis_result)
        except Exception as exc:
            result["status"] = "error"
            result["error"] = str(exc)
            create_system_event(
                settings,
                event_type="manual_analysis_failed",
                component="analysis_worker",
                level="ERROR",
                message=f"{symbol} manual AI analysis failed: {str(exc)}",
                payload_json=json.dumps({"symbol": symbol, "error": str(exc)}, ensure_ascii=False),
            )
            result["ai_failure_alert"] = _send_ai_failure_alert_message(settings, symbol, "后台立即分析", exc)

        results.append(result)

    return {
        "summary_timeframe": summary_timeframe,
        "timeframes": selected_timeframes,
        "symbols": results,
        "event_batch": None,
        "mode": "analysis_only",
    }


def execute_analysis_cycle(
    settings: Settings,
    *,
    summary_timeframe: str = "5m",
    timeframes: list[str] | None = None,
) -> dict[str, Any]:
    selected_timeframes = timeframes or list(DEFAULT_TIMEFRAMES)
    rows = list_symbol_runtime_settings(settings)
    results: list[dict[str, Any]] = []
    batched_events: list[dict[str, Any]] = []

    for row in rows:
        runtime_settings = dict(row)
        symbol = runtime_settings["symbol"]
        symbol_id = int(runtime_settings["resolved_symbol_id"])
        result: dict[str, Any] = {
            "symbol": symbol,
            "collect_enabled": bool(runtime_settings["collect_enabled"]),
            "ai_analysis_enabled": bool(runtime_settings["ai_analysis_enabled"]),
            "notify_enabled": bool(runtime_settings["notify_enabled"]),
            "summary_enabled": bool(runtime_settings["summary_enabled"]),
            "event_enabled": bool(runtime_settings["event_enabled"]),
            "mode": "scheduled_cycle",
        }

        try:
            multi_summary = build_multi_timeframe_summary(settings, symbol, selected_timeframes)
            freshness = _evaluate_data_freshness(
                settings,
                multi_summary,
                required_timeframes=[summary_timeframe, "15m", "1h"],
            )
            result["data_freshness"] = freshness
            result["data_is_healthy"] = bool(freshness["healthy"])

            if not result["data_is_healthy"]:
                result["status"] = "skipped_stale_data"
                result["stale_data_skip"] = True
                create_system_event(
                    settings,
                    event_type="scheduled_analysis_skipped_stale_data",
                    component="analysis_worker",
                    level="WARNING",
                    message=f"{symbol} skipped scheduled analysis because local data is stale or incomplete",
                    payload_json=json.dumps({"symbol": symbol, "freshness": freshness}, ensure_ascii=False),
                )
                if _should_send_data_freshness_alert(settings, symbol_id):
                    create_signal_event(
                        settings,
                        symbol_id=symbol_id,
                        timeframe_id=None,
                        signal_code="data_freshness_alert",
                        severity="warning",
                        payload_json=json.dumps({"symbol": symbol, "freshness": freshness}, ensure_ascii=False),
                        triggered_by_rule="freshness_gate",
                    )
                    result["data_freshness_alert"] = _send_data_freshness_alert_message(settings, symbol, freshness)
                results.append(result)
                continue

            summary = multi_summary.get("timeframes", {}).get(summary_timeframe)
            if not summary:
                result["status"] = "missing_summary_timeframe"
                results.append(result)
                continue

            should_run_summary, current_slot = _should_run_scheduled_summary(settings, runtime_settings)
            trigger_info = evaluate_multi_timeframe_triggers_with_settings(summary, runtime_settings, multi_summary)
            should_send_event_notification = bool(runtime_settings.get("notify_enabled", 1)) and trigger_info.get("should_trigger") and _should_send_event_notification(settings, symbol_id)
            should_run_analysis = bool(runtime_settings.get("summary_enabled", 1)) and bool(runtime_settings.get("ai_analysis_enabled", 1)) and should_run_summary

            result.update(
                {
                    "status": "ready",
                    "should_run_summary": should_run_summary,
                    "scheduled_slot": current_slot,
                    "trigger": trigger_info,
                    "should_send_event_notification": should_send_event_notification,
                    "should_run_analysis": should_run_analysis,
                }
            )

            if should_send_event_notification:
                payload = {
                    "symbol": symbol,
                    "trigger_reasons": trigger_info.get("trigger_reasons", []),
                    "confirmed_timeframes": trigger_info.get("confirmed_timeframes", []),
                    "close_price": summary.get("latest_candle", {}).get("close_price"),
                }
                create_signal_event(
                    settings,
                    symbol_id=symbol_id,
                    timeframe_id=None,
                    signal_code="event_notification",
                    severity="info",
                    payload_json=json.dumps(payload, ensure_ascii=False),
                    triggered_by_rule=summary_timeframe,
                )
                batched_events.append(payload)
                result["event_notification"] = {"ok": True}

            if should_run_analysis:
                analysis_result = _run_analysis_for_symbol(
                    settings,
                    symbol=symbol,
                    symbol_id=symbol_id,
                    multi_summary=multi_summary,
                    trigger_info={"trigger_reasons": [f"scheduled_summary:{current_slot or 'rolling'}"]},
                )
                result["analysis"] = analysis_result
                update_symbol_runtime_summary_time(settings, symbol_id)
                create_system_event(
                    settings,
                    event_type="scheduled_analysis_completed",
                    component="analysis_worker",
                    level="INFO",
                    message=f"{symbol} scheduled analysis completed",
                    payload_json=json.dumps({
                        "symbol": symbol,
                        "slot": current_slot,
                        "global_bias": analysis_result["report"].get("global_bias"),
                        "risk_level": analysis_result["report"].get("risk_level"),
                        "analysis_report_id": analysis_result["analysis_report_id"],
                    }, ensure_ascii=False),
                )
                if runtime_settings.get("notify_enabled", 1):
                    result["telegram"] = _send_report_message(settings, symbol, analysis_result)
            elif should_run_summary and not bool(runtime_settings.get("ai_analysis_enabled", 1)):
                result["status"] = "skipped_ai_disabled"
                create_system_event(
                    settings,
                    event_type="scheduled_analysis_skipped_ai_disabled",
                    component="analysis_worker",
                    level="INFO",
                    message=f"{symbol} skipped scheduled analysis because AI is disabled",
                    payload_json=json.dumps({"symbol": symbol, "slot": current_slot}, ensure_ascii=False),
                )
        except Exception as exc:
            result["status"] = "error"
            result["error"] = str(exc)
            create_system_event(
                settings,
                event_type="scheduled_analysis_failed",
                component="analysis_worker",
                level="ERROR",
                message=f"{symbol} scheduled analysis failed: {str(exc)}",
                payload_json=json.dumps({"symbol": symbol, "error": str(exc)}, ensure_ascii=False),
            )
            result["ai_failure_alert"] = _send_ai_failure_alert_message(settings, symbol, "定时分析", exc)

        results.append(result)

    event_batch = None
    if batched_events:
        try:
            telegram_result = send_telegram_message(
                settings,
                _format_batched_event_notifications(settings, summary_timeframe=summary_timeframe, events=batched_events),
            )
            event_batch = {"count": len(batched_events), "ok": bool(telegram_result.get("ok"))}
        except Exception as exc:
            event_batch = {"count": len(batched_events), "ok": False, "error": str(exc)}

    return {
        "summary_timeframe": summary_timeframe,
        "timeframes": selected_timeframes,
        "symbols": results,
        "event_batch": event_batch,
        "mode": "analysis_cycle",
    }


def execute_worker_once(
    settings: Settings,
    *,
    summary_timeframe: str = "5m",
    timeframes: list[str] | None = None,
) -> dict[str, Any]:
    return execute_analysis_cycle(
        settings,
        summary_timeframe=summary_timeframe,
        timeframes=timeframes,
    )


def summarize_worker_result(result: dict[str, Any]) -> dict[str, Any]:
    summaries: list[dict[str, Any]] = []
    for symbol_result in result.get("symbols", []):
        summary = {
            "symbol": symbol_result.get("symbol"),
            "status": symbol_result.get("status"),
            "data_is_healthy": symbol_result.get("data_is_healthy"),
            "stale_data_skip": symbol_result.get("stale_data_skip"),
            "should_run_summary": symbol_result.get("should_run_summary"),
            "should_send_event_notification": symbol_result.get("should_send_event_notification"),
            "should_run_analysis": symbol_result.get("should_run_analysis"),
            "telegram_sent": bool(symbol_result.get("telegram", {}).get("ok")),
            "event_notified": bool(symbol_result.get("event_notification", {}).get("ok")),
            "freshness_alert_sent": bool(symbol_result.get("data_freshness_alert", {}).get("ok")),
            "ai_failure_alert_sent": bool(symbol_result.get("ai_failure_alert", {}).get("ok")),
        }
        trigger = symbol_result.get("trigger")
        if isinstance(trigger, dict):
            summary["trigger_reasons"] = trigger.get("trigger_reasons", [])
            summary["confirmed_timeframes"] = trigger.get("confirmed_timeframes", [])
        freshness = symbol_result.get("data_freshness")
        if isinstance(freshness, dict):
            summary["freshness"] = freshness
        analysis = symbol_result.get("analysis")
        if isinstance(analysis, dict):
            report = analysis.get("report", {})
            if isinstance(report, dict):
                summary["global_bias"] = report.get("global_bias")
                summary["risk_level"] = report.get("risk_level")
                summary["confidence"] = report.get("confidence")
        if symbol_result.get("error"):
            summary["error"] = symbol_result.get("error")
        summaries.append(summary)

    return {
        "summary_timeframe": result.get("summary_timeframe"),
        "timeframes": result.get("timeframes"),
        "symbols": summaries,
        "event_batch": result.get("event_batch"),
        "mode": result.get("mode"),
    }









