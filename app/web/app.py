"""FastAPI web admin for the crypto AI assistant."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from report_runtime import fetch_latest_analysis_report, format_report_for_telegram
from repository_runtime import (
    connect,
    delete_symbol_runtime_settings,
    ensure_symbol,
    get_app_setting,
    get_symbol_runtime_settings,
    list_symbol_runtime_settings,
    set_app_setting,
    upsert_symbol_runtime_settings,
)
from settings_runtime import ENV_FILE, Settings, load_settings
from worker_execute_runtime import (
    execute_analysis_once,
    refresh_symbol_market_data,
    summarize_worker_result,
)

WEB_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = WEB_DIR / "templates"
STATIC_DIR = WEB_DIR / "static"
AUTH_COOKIE_NAME = "crypto_webui_auth"
WORKER_TASK_LOCK = threading.Lock()
SYMBOL_REFRESH_LOCK = threading.Lock()
SYMBOL_REFRESH_RUNNING: set[str] = set()


def _mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}***{value[-4:]}"


def _read_env_map() -> dict[str, str]:
    if not ENV_FILE.exists():
        return {}

    values: dict[str, str] = {}
    for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def _write_env_updates(updates: dict[str, str]) -> int:
    current = _read_env_map()
    changed = 0
    for key, value in updates.items():
        if current.get(key) != value:
            changed += 1
        current[key] = value
    lines = [f"{key}={value}" for key, value in sorted(current.items())]
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return changed


def _save_notice(changed_count: int, scope: str) -> str:
    if changed_count <= 0:
        return f"{scope}已保存，未检测到新的参数变化。"
    return f"{scope}已保存，变更 {changed_count} 项；WebUI 已立即生效，Worker 会在下一轮自动读取新配置。"


def _webui_password(settings: Settings) -> str:
    return get_app_setting(settings, "webui_password") or _read_env_map().get("WEBUI_PASSWORD", "")


def _auth_cookie_value(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def _is_authenticated(request: Request, settings: Settings) -> bool:
    password = _webui_password(settings)
    if not password:
        return True
    return request.cookies.get(AUTH_COOKIE_NAME) == _auth_cookie_value(password)


def _require_auth(request: Request, settings: Settings) -> RedirectResponse | None:
    if _is_authenticated(request, settings):
        return None
    return RedirectResponse(url="/login?flash=请先登录", status_code=303)


def _fetch_scalar(connection: sqlite3.Connection, query: str) -> int:
    row = connection.execute(query).fetchone()
    return int(row[0]) if row else 0


def _format_utc_to_timezone(value: str | None, timezone_name: str) -> str:
    if not value:
        return "-"
    try:
        if "T" in value:
            dt = datetime.fromisoformat(value)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            else:
                dt = dt.astimezone(UTC)
        else:
            dt = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        return dt.astimezone(ZoneInfo(timezone_name)).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return value


def _format_record_times(item: dict[str, Any], timezone_name: str) -> dict[str, Any]:
    formatted = dict(item)
    for key, value in item.items():
        if key.endswith("_utc") and isinstance(value, str):
            formatted[key.replace("_utc", "_local")] = _format_utc_to_timezone(value, timezone_name)
    return formatted


def _worker_interval_seconds(settings: Settings) -> int:
    raw = get_app_setting(settings, "data_worker_interval_seconds") or get_app_setting(settings, "worker_interval_seconds") or "180"
    try:
        return max(int(raw), 60)
    except ValueError:
        return 180


def _freshness_tolerance_minutes(settings: Settings) -> int:
    raw = get_app_setting(settings, "data_freshness_tolerance_minutes")
    if raw:
        try:
            return max(int(raw), 1)
        except ValueError:
            pass
    return max(int(_worker_interval_seconds(settings) / 60) + 7, 10)


def _data_health_from_close_time(settings: Settings, close_time_utc: str | None) -> dict[str, Any]:
    if not close_time_utc:
        return {"status": "missing", "label": "缺失", "lag_minutes": None}
    try:
        if "T" in close_time_utc:
            parsed = datetime.fromisoformat(close_time_utc)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            else:
                parsed = parsed.astimezone(UTC)
        else:
            parsed = datetime.strptime(close_time_utc, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
    except Exception:
        return {"status": "unknown", "label": "未知", "lag_minutes": None}

    lag_minutes = max((datetime.now(tz=UTC) - parsed).total_seconds() / 60.0, 0.0)
    tolerance = _freshness_tolerance_minutes(settings)
    if lag_minutes <= tolerance:
        return {"status": "healthy", "label": "正常", "lag_minutes": round(lag_minutes, 1)}
    if lag_minutes <= tolerance * 2:
        return {"status": "lagging", "label": "滞后", "lag_minutes": round(lag_minutes, 1)}
    return {"status": "stale", "label": "陈旧", "lag_minutes": round(lag_minutes, 1)}


def _data_worker_status(settings: Settings) -> dict[str, str]:
    return {
        "state": get_app_setting(settings, "data_worker_task_state") or "idle",
        "started_at": get_app_setting(settings, "data_worker_task_started_at") or "",
        "finished_at": get_app_setting(settings, "data_worker_task_finished_at") or "",
        "last_error": get_app_setting(settings, "data_worker_task_last_error") or "",
        "last_summary": get_app_setting(settings, "data_worker_task_last_summary") or "",
        "last_success_at": get_app_setting(settings, "data_worker_task_last_success_at") or "",
    }
def _worker_status(settings: Settings) -> dict[str, str]:
    return {
        "state": get_app_setting(settings, "worker_task_state") or "idle",
        "started_at": get_app_setting(settings, "worker_task_started_at") or "",
        "finished_at": get_app_setting(settings, "worker_task_finished_at") or "",
        "last_error": get_app_setting(settings, "worker_task_last_error") or "",
        "last_summary": get_app_setting(settings, "worker_task_last_summary") or "",
    }


def _set_worker_status(settings: Settings, *, state: str, started_at: str | None = None, finished_at: str | None = None, last_error: str | None = None, last_summary: str | None = None) -> None:
    set_app_setting(settings, "worker_task_state", state, value_type="string")
    if started_at is not None:
        set_app_setting(settings, "worker_task_started_at", started_at, value_type="string")
    if finished_at is not None:
        set_app_setting(settings, "worker_task_finished_at", finished_at, value_type="string")
    if last_error is not None:
        set_app_setting(settings, "worker_task_last_error", last_error, value_type="string")
    if last_summary is not None:
        set_app_setting(settings, "worker_task_last_summary", last_summary, value_type="string")


def _run_worker_in_background() -> None:
    settings = load_settings()
    started_at = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
    _set_worker_status(settings, state="running", started_at=started_at, finished_at="", last_error="")
    try:
        result = execute_analysis_once(
            settings,
            summary_timeframe="5m",
            timeframes=["5m", "15m", "1h", "4h", "8h", "1d", "1w", "1M"],
        )
        summary = summarize_worker_result(result)
        symbol_summaries = summary.get("symbols", [])
        ok_count = sum(1 for item in symbol_summaries if item.get("status") not in {"error", "skipped_stale_data"})
        stale_count = sum(1 for item in symbol_summaries if item.get("status") == "skipped_stale_data")
        error_items = [item for item in symbol_summaries if item.get("status") == "error"]
        error_count = len(error_items)
        batch = summary.get("event_batch") or {}
        batch_info = ""
        if batch.get("count"):
            batch_info = f"，异常汇总 {batch.get('count')} 个币种"
        last_error_message = ""
        if error_items:
            last_error_message = "；".join(
                f"{item.get('symbol')}: {item.get('error', '分析失败')}" for item in error_items[:3]
            )
        finished_at = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
        _set_worker_status(
            settings,
            state="idle",
            finished_at=finished_at,
            last_error=last_error_message,
            last_summary=f"本轮分析 {len(symbol_summaries)} 个币种，成功 {ok_count}，数据过期跳过 {stale_count}，失败 {error_count}{batch_info}",
        )
    except Exception as exc:  # noqa: BLE001
        finished_at = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
        _set_worker_status(
            settings,
            state="idle",
            finished_at=finished_at,
            last_error=str(exc),
        )
    finally:
        WORKER_TASK_LOCK.release()


def _start_worker_background(settings: Settings) -> bool:
    if not WORKER_TASK_LOCK.acquire(blocking=False):
        return False
    thread = threading.Thread(target=_run_worker_in_background, daemon=True)
    thread.start()
    return True


def _run_symbol_refresh_in_background(symbol: str) -> None:
    settings = load_settings()
    normalized = symbol.upper()
    try:
        symbol_id = ensure_symbol(settings, normalized)
        refresh_symbol_market_data(
            settings,
            symbol=normalized,
            symbol_id=symbol_id,
            timeframes=["5m", "15m", "1h", "4h", "8h", "1d", "1w", "1M"],
        )
    finally:
        with SYMBOL_REFRESH_LOCK:
            SYMBOL_REFRESH_RUNNING.discard(normalized)


def _start_symbol_refresh(symbol: str) -> bool:
    normalized = symbol.upper()
    with SYMBOL_REFRESH_LOCK:
        if normalized in SYMBOL_REFRESH_RUNNING:
            return False
        SYMBOL_REFRESH_RUNNING.add(normalized)
    thread = threading.Thread(
        target=_run_symbol_refresh_in_background,
        args=(normalized,),
        daemon=True,
    )
    thread.start()
    return True


def _load_dashboard(settings: Settings) -> dict[str, Any]:
    with connect(settings) as connection:
        total_symbols = _fetch_scalar(connection, "SELECT COUNT(*) FROM symbol_runtime_settings")
        collect_enabled = _fetch_scalar(connection, "SELECT COUNT(*) FROM symbol_runtime_settings WHERE collect_enabled = 1")
        ai_enabled = _fetch_scalar(connection, "SELECT COUNT(*) FROM symbol_runtime_settings WHERE ai_analysis_enabled = 1")
        notify_enabled = _fetch_scalar(connection, "SELECT COUNT(*) FROM symbol_runtime_settings WHERE notify_enabled = 1")
        analyses_today = _fetch_scalar(connection, "SELECT COUNT(*) FROM analysis_runs WHERE date(request_started_at_utc) = date('now')")
        telegram_today = _fetch_scalar(connection, "SELECT COUNT(*) FROM telegram_messages WHERE date(sent_at_utc) = date('now')")
        latest_worker = connection.execute("SELECT id, request_started_at_utc, request_model, trigger_reason FROM analysis_runs WHERE trigger_type = 'worker_run' ORDER BY id DESC LIMIT 1").fetchone()
        latest_report = connection.execute("SELECT ar.report_time_utc, s.symbol, ar.global_bias, ar.risk_level, ar.confidence FROM analysis_reports ar JOIN symbols s ON s.id = ar.symbol_id ORDER BY ar.id DESC LIMIT 1").fetchone()
        latest_message = connection.execute("SELECT sent_at_utc, status, telegram_message_id FROM telegram_messages ORDER BY id DESC LIMIT 1").fetchone()
        latest_followup = connection.execute("SELECT user_message_time_utc, status, user_message_text FROM telegram_followups ORDER BY id DESC LIMIT 1").fetchone()
        latest_event_batch = connection.execute("SELECT event_time_utc, payload_json FROM signal_events WHERE signal_code = 'event_notification' ORDER BY id DESC LIMIT 20").fetchall()
        recent_events = connection.execute("SELECT event_time_utc, level, component, message FROM system_events ORDER BY id DESC LIMIT 10").fetchall()

    latest_event_summary: dict[str, Any] | None = None
    data_status = _data_worker_status(settings)
    analysis_status = _worker_status(settings)
    if latest_event_batch:
        rows = [dict(row) for row in latest_event_batch]
        first_time = rows[0].get("event_time_utc")
        grouped: list[dict[str, Any]] = []
        for row in rows:
            if row.get("event_time_utc") != first_time:
                break
            try:
                payload = json.loads(row.get("payload_json") or "{}")
            except json.JSONDecodeError:
                payload = {}
            grouped.append(payload)
        latest_event_summary = {
            "event_time_local": _format_utc_to_timezone(first_time, settings.timezone),
            "count": len(grouped),
            "symbols": [item.get("symbol") for item in grouped if item.get("symbol")],
        }

    return {
        "total_symbols": total_symbols,
        "collect_enabled": collect_enabled,
        "ai_enabled": ai_enabled,
        "notify_enabled": notify_enabled,
        "analyses_today": analyses_today,
        "telegram_today": telegram_today,
        "latest_worker": _format_record_times(dict(latest_worker), settings.timezone) if latest_worker else None,
        "latest_report": _format_record_times(dict(latest_report), settings.timezone) if latest_report else None,
        "latest_message": _format_record_times(dict(latest_message), settings.timezone) if latest_message else None,
        "latest_followup": _format_record_times(dict(latest_followup), settings.timezone) if latest_followup else None,
        "latest_event_summary": latest_event_summary,
        "recent_events": [_format_record_times(dict(row), settings.timezone) for row in recent_events],
        "data_worker": {
            "state": data_status["state"],
            "started_at_local": _format_utc_to_timezone(data_status["started_at"], settings.timezone),
            "finished_at_local": _format_utc_to_timezone(data_status["finished_at"], settings.timezone),
            "last_success_at_local": _format_utc_to_timezone(data_status["last_success_at"], settings.timezone),
            "last_error": data_status["last_error"],
            "last_summary": data_status["last_summary"],
        },
        "analysis_worker": {
            "state": analysis_status["state"],
            "started_at_local": _format_utc_to_timezone(analysis_status["started_at"], settings.timezone),
            "finished_at_local": _format_utc_to_timezone(analysis_status["finished_at"], settings.timezone),
            "last_error": analysis_status["last_error"],
            "last_summary": analysis_status["last_summary"],
        },
    }


def _load_data_worker_page(settings: Settings) -> dict[str, Any]:
    data_status = _data_worker_status(settings)
    with connect(settings) as connection:
        data_refresh_events = connection.execute(
            """
            SELECT event_time_utc, level, message, payload_json
            FROM system_events
            WHERE event_type IN ('data_refresh_completed', 'data_refresh_failed')
            ORDER BY id DESC
            LIMIT 30
            """
        ).fetchall()

    refresh_outcomes: list[dict[str, Any]] = []
    for row in data_refresh_events:
        payload: dict[str, Any] = {}
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except json.JSONDecodeError:
            payload = {}
        message = str(row["message"] or "")
        failed = "failed" in message
        refresh_outcomes.append(
            {
                "event_time_local": _format_utc_to_timezone(row["event_time_utc"], settings.timezone),
                "symbol": payload.get("symbol") or "-",
                "status_label": "刷新失败" if failed else "刷新完成",
                "level": row["level"] or "-",
                "detail": str(payload.get("error") or (f"写入 {payload.get('written', 0)} 条" if not failed else message)),
            }
        )

    return {
        "status": {
            "state": data_status["state"],
            "started_at_local": _format_utc_to_timezone(data_status["started_at"], settings.timezone),
            "finished_at_local": _format_utc_to_timezone(data_status["finished_at"], settings.timezone),
            "last_success_at_local": _format_utc_to_timezone(data_status["last_success_at"], settings.timezone),
            "last_error": data_status["last_error"],
            "last_summary": data_status["last_summary"],
        },
        "worker_interval_seconds": _worker_interval_seconds(settings),
        "freshness_tolerance_minutes": _freshness_tolerance_minutes(settings),
        "refresh_outcomes": refresh_outcomes,
        "symbols": _load_symbols_page(settings),
    }


def _load_symbols_page(settings: Settings) -> list[dict[str, Any]]:
    rows = [dict(row) for row in list_symbol_runtime_settings(settings)]
    with connect(settings) as connection:
        for row in rows:
            row["last_summary_at_local"] = _format_utc_to_timezone(row.get("last_summary_at_utc"), settings.timezone)
            coverage_5m = connection.execute(
                """
                SELECT
                    MAX(c.close_time_utc) AS latest_close_time_utc,
                    MIN(c.open_time_utc) AS earliest_open_time_utc
                FROM candles c
                JOIN symbols s ON s.id = c.symbol_id
                JOIN timeframes t ON t.id = c.timeframe_id
                WHERE s.symbol = ? AND t.code = '5m'
                """,
                (row["symbol"],),
            ).fetchone()
            latest_close_time_utc = coverage_5m["latest_close_time_utc"] if coverage_5m else None
            earliest_open_time_utc = coverage_5m["earliest_open_time_utc"] if coverage_5m else None
            row["latest_data_time_utc"] = latest_close_time_utc
            row["latest_data_time_local"] = _format_utc_to_timezone(latest_close_time_utc, settings.timezone)
            row["earliest_data_time_utc"] = earliest_open_time_utc
            row["earliest_data_time_local"] = _format_utc_to_timezone(earliest_open_time_utc, settings.timezone)
            health = _data_health_from_close_time(settings, latest_close_time_utc)
            row["data_health_status"] = health["status"]
            row["data_health_label"] = health["label"]
            row["data_lag_minutes"] = health["lag_minutes"]
            latest_event = connection.execute("SELECT event_time_utc, payload_json FROM signal_events WHERE symbol_id = ? AND signal_code = 'event_notification' ORDER BY id DESC LIMIT 1", (row["resolved_symbol_id"],)).fetchone()
            if latest_event:
                row["latest_event_time_local"] = _format_utc_to_timezone(latest_event["event_time_utc"], settings.timezone)
                try:
                    payload = json.loads(latest_event["payload_json"] or "{}")
                except json.JSONDecodeError:
                    payload = {}
                row["latest_event_reasons"] = ", ".join(payload.get("trigger_reasons", [])) or "-"
                row["latest_event_confirmations"] = ", ".join(payload.get("confirmed_timeframes", [])) or "-"
            else:
                row["latest_event_time_local"] = "-"
                row["latest_event_reasons"] = "-"
                row["latest_event_confirmations"] = "-"
    return rows


def _symbol_form_defaults(settings: Settings, symbol: str | None = None) -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "symbol": "",
        "summary_interval_minutes": 60,
        "price_move_threshold": 0.5,
        "volume_ratio_threshold": 1.5,
        "collect_enabled": "true",
        "ai_analysis_enabled": "true",
        "notify_enabled": "true",
        "summary_enabled": "true",
        "event_enabled": "true",
        "rsi_trigger_enabled": "true",
        "macd_trigger_enabled": "true",
        "boll_trigger_enabled": "true",
        "editing": False,
    }
    if not symbol:
        return defaults
    row = get_symbol_runtime_settings(settings, symbol)
    if not row:
        defaults["symbol"] = symbol.upper()
        return defaults
    data = dict(row)
    defaults.update(
        {
            "symbol": data.get("symbol", symbol.upper()),
            "summary_interval_minutes": data.get("summary_interval_minutes", 60),
            "price_move_threshold": data.get("price_move_threshold", 0.5),
            "volume_ratio_threshold": data.get("volume_ratio_threshold", 1.5),
            "collect_enabled": "true" if data.get("collect_enabled") else "false",
            "ai_analysis_enabled": "true" if data.get("ai_analysis_enabled") else "false",
            "notify_enabled": "true" if data.get("notify_enabled") else "false",
            "summary_enabled": "true" if data.get("summary_enabled") else "false",
            "event_enabled": "true" if data.get("event_enabled") else "false",
            "rsi_trigger_enabled": "true" if data.get("rsi_trigger_enabled") else "false",
            "macd_trigger_enabled": "true" if data.get("macd_trigger_enabled") else "false",
            "boll_trigger_enabled": "true" if data.get("boll_trigger_enabled") else "false",
            "editing": True,
        }
    )
    return defaults


def _load_reports_page(settings: Settings) -> list[dict[str, Any]]:
    with connect(settings) as connection:
        rows = connection.execute("SELECT ar.id AS report_id, ar.report_time_utc, s.symbol, ar.global_bias, ar.risk_level, ar.confidence, ar.timeframe_conflict, tm.status AS telegram_status FROM analysis_reports ar JOIN symbols s ON s.id = ar.symbol_id LEFT JOIN telegram_messages tm ON tm.analysis_report_id = ar.id ORDER BY ar.id DESC LIMIT 50").fetchall()
    return [_format_record_times(dict(row), settings.timezone) for row in rows]


def _load_worker_page(settings: Settings) -> dict[str, Any]:
    with connect(settings) as connection:
        recent_runs = connection.execute("SELECT ar.id, ar.request_started_at_utc, ar.request_model, ar.trigger_reason, s.symbol, rep.global_bias, rep.risk_level FROM analysis_runs ar JOIN symbols s ON s.id = ar.symbol_id LEFT JOIN analysis_reports rep ON rep.analysis_run_id = ar.id WHERE ar.trigger_type = 'worker_run' ORDER BY ar.id DESC LIMIT 20").fetchall()
        latest_signal_events = connection.execute("SELECT se.event_time_utc, s.symbol, se.signal_code, se.severity, se.triggered_by_rule FROM signal_events se JOIN symbols s ON s.id = se.symbol_id ORDER BY se.id DESC LIMIT 20").fetchall()
        data_refresh_events = connection.execute(
            """
            SELECT event_time_utc, level, message, payload_json
            FROM system_events
            WHERE event_type IN ('data_refresh_completed', 'data_refresh_failed')
            ORDER BY id DESC
            LIMIT 20
            """
        ).fetchall()
        analysis_events = connection.execute(
            """
            SELECT event_time_utc, level, message, payload_json
            FROM system_events
            WHERE event_type IN (
                'manual_analysis_completed',
                'manual_analysis_skipped_stale_data',
                'manual_analysis_failed'
            )
            ORDER BY id DESC
            LIMIT 20
            """
        ).fetchall()
    status = _worker_status(settings)
    data_status = _data_worker_status(settings)
    data_refresh_outcomes: list[dict[str, Any]] = []
    for row in data_refresh_events:
        payload: dict[str, Any] = {}
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except json.JSONDecodeError:
            payload = {}
        message = str(row["message"] or "")
        if "failed" in message:
            status_label = "刷新失败"
            detail = str(payload.get("error") or message)
        else:
            status_label = "刷新完成"
            detail = f"写入 {payload.get('written', 0)} 条"
        data_refresh_outcomes.append(
            {
                "event_time_local": _format_utc_to_timezone(row["event_time_utc"], settings.timezone),
                "symbol": payload.get("symbol") or "-",
                "status_label": status_label,
                "level": row["level"] or "-",
                "detail": detail,
            }
        )
    analysis_outcomes: list[dict[str, Any]] = []
    for row in analysis_events:
        payload: dict[str, Any] = {}
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except json.JSONDecodeError:
            payload = {}
        message = str(row["message"] or "")
        if "skipped" in message:
            status_label = "数据过期跳过"
            detail = "本地关键周期数据过期或缺失，已跳过 AI 分析。"
        elif "failed" in message:
            status_label = "AI失败"
            detail = str(payload.get("error") or message)
        else:
            status_label = "成功"
            detail = f"方向={payload.get('global_bias') or '-'}；风险={payload.get('risk_level') or '-'}"
        analysis_outcomes.append(
            {
                "event_time_local": _format_utc_to_timezone(row["event_time_utc"], settings.timezone),
                "symbol": payload.get("symbol") or "-",
                "status_label": status_label,
                "level": row["level"] or "-",
                "detail": detail,
            }
        )
    return {
        "recent_runs": [_format_record_times(dict(row), settings.timezone) for row in recent_runs],
        "latest_signal_events": [_format_record_times(dict(row), settings.timezone) for row in latest_signal_events],
        "data_refresh_outcomes": data_refresh_outcomes,
        "analysis_outcomes": analysis_outcomes,
        "data_worker": {
            "state": data_status["state"],
            "started_at_local": _format_utc_to_timezone(data_status["started_at"], settings.timezone),
            "finished_at_local": _format_utc_to_timezone(data_status["finished_at"], settings.timezone),
            "last_success_at_local": _format_utc_to_timezone(data_status["last_success_at"], settings.timezone),
            "last_summary": data_status["last_summary"],
            "last_error": data_status["last_error"],
        },
        "worker_interval_seconds": get_app_setting(settings, "data_worker_interval_seconds") or get_app_setting(settings, "worker_interval_seconds") or "180",
        "summary_schedule_times": get_app_setting(settings, "summary_schedule_times") or "09:00,13:00,21:00",
        "event_notify_mode": get_app_setting(settings, "event_notify_mode") or "notify_only",
        "task_state": status["state"],
        "task_started_at_local": _format_utc_to_timezone(status["started_at"], settings.timezone),
        "task_finished_at_local": _format_utc_to_timezone(status["finished_at"], settings.timezone),
        "task_last_error": status["last_error"],
        "task_last_summary": status["last_summary"],
    }


def _load_settings_page(settings: Settings) -> dict[str, Any]:
    env_map = _read_env_map()
    return {
        "ai": {
            "ai_api_base": env_map.get("AI_API_BASE", settings.ai_api_base),
            "ai_model": env_map.get("AI_MODEL", settings.ai_model),
            "request_timeout_seconds": settings.request_timeout_seconds,
            "request_retries": settings.request_retries,
            "ai_api_key_masked": _mask_secret(env_map.get("AI_API_KEY", settings.ai_api_key)),
        },
        "telegram": {
            "telegram_chat_id": env_map.get("TELEGRAM_CHAT_ID", settings.telegram_chat_id),
            "telegram_poll_interval_seconds": get_app_setting(settings, "telegram_poll_interval_seconds") or "5",
            "followup_max_per_report": get_app_setting(settings, "followup_max_per_report") or "5",
            "followup_ttl_minutes": get_app_setting(settings, "followup_ttl_minutes") or "60",
            "telegram_followup_offset": get_app_setting(settings, "telegram_followup_offset") or "",
            "telegram_bot_token_masked": _mask_secret(env_map.get("TELEGRAM_BOT_TOKEN", settings.telegram_bot_token)),
        },
        "network": {
            "global_proxy": env_map.get("GLOBAL_PROXY", settings.global_proxy),
            "ai_proxy": env_map.get("AI_PROXY", settings.ai_proxy),
            "telegram_proxy": env_map.get("TELEGRAM_PROXY", settings.telegram_proxy),
            "binance_proxy": env_map.get("BINANCE_PROXY", settings.binance_proxy),
            "allow_direct_fallback": (env_map.get("ALLOW_DIRECT_FALLBACK", str(settings.allow_direct_fallback).lower()).strip().lower() in {"1", "true", "yes", "on"}),
        },
        "runtime": {
            "data_worker_interval_seconds": get_app_setting(settings, "data_worker_interval_seconds") or get_app_setting(settings, "worker_interval_seconds") or "180",
            "data_freshness_tolerance_minutes": get_app_setting(settings, "data_freshness_tolerance_minutes") or str(_freshness_tolerance_minutes(settings)),
            "max_ai_concurrency": get_app_setting(settings, "max_ai_concurrency") or "1",
            "summary_batch_enabled": get_app_setting(settings, "summary_batch_enabled") or "true",
            "summary_schedule_times": get_app_setting(settings, "summary_schedule_times") or "09:00,13:00,21:00",
            "event_notify_mode": get_app_setting(settings, "event_notify_mode") or "notify_only",
            "event_notify_cooldown_minutes": get_app_setting(settings, "event_notify_cooldown_minutes") or "10",
            "webui_password_masked": _mask_secret(_webui_password(settings)),
        },
    }


def _base_context(request: Request, settings: Settings, page: str) -> dict[str, Any]:
    now_local = datetime.now(tz=ZoneInfo(settings.timezone))
    return {
        "request": request,
        "page": page,
        "app_env": settings.app_env,
        "timezone": settings.timezone,
        "flash": request.query_params.get("flash", ""),
        "auth_enabled": bool(_webui_password(settings)),
        "now_local_display": now_local.strftime("%H:%M"),
        "today_local_display": now_local.strftime("%Y年%m月%d日"),
    }


def create_web_app() -> FastAPI:
    app = FastAPI(title="Crypto AI Assistant WebUI")
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    @app.get("/", response_class=HTMLResponse)
    async def home() -> RedirectResponse:
        return RedirectResponse(url="/dashboard", status_code=302)

    @app.get("/login", response_class=HTMLResponse)
    async def login_page(request: Request) -> HTMLResponse:
        settings = load_settings()
        if _is_authenticated(request, settings):
            return RedirectResponse(url="/dashboard", status_code=302)
        return templates.TemplateResponse(request, "login.html", _base_context(request, settings, "login"))

    @app.post("/login")
    async def login_action(request: Request, password: str = Form("")) -> RedirectResponse:
        settings = load_settings()
        actual_password = _webui_password(settings)
        if not actual_password:
            return RedirectResponse(url="/dashboard", status_code=303)
        if password != actual_password:
            return RedirectResponse(url="/login?flash=密码错误", status_code=303)
        response = RedirectResponse(url="/dashboard?flash=登录成功", status_code=303)
        response.set_cookie(AUTH_COOKIE_NAME, _auth_cookie_value(actual_password), httponly=True, samesite="lax")
        return response

    @app.post("/logout")
    async def logout_action() -> RedirectResponse:
        response = RedirectResponse(url="/login?flash=已退出登录", status_code=303)
        response.delete_cookie(AUTH_COOKIE_NAME)
        return response

    @app.get("/dashboard", response_class=HTMLResponse)
    async def dashboard(request: Request) -> HTMLResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        context = _base_context(request, settings, "dashboard")
        context["dashboard"] = _load_dashboard(settings)
        return templates.TemplateResponse(request, "dashboard.html", context)

    @app.post("/actions/worker-run-once")
    async def worker_run_once_action(request: Request) -> RedirectResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        if not _start_worker_background(settings):
            flash = urlencode({"flash": "分析任务正在后台运行，请稍后刷新查看状态"})
            return RedirectResponse(url=f"/worker?{flash}", status_code=303)
        flash = urlencode({"flash": "分析任务已在后台启动，页面会立即返回"})
        return RedirectResponse(url=f"/worker?{flash}", status_code=303)

    @app.get("/symbols", response_class=HTMLResponse)
    async def symbols_page(request: Request) -> HTMLResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        context = _base_context(request, settings, "symbols")
        context["symbols"] = _load_symbols_page(settings)
        context["symbol_form"] = _symbol_form_defaults(settings, request.query_params.get("symbol"))
        return templates.TemplateResponse(request, "symbols.html", context)

    @app.post("/symbols")
    async def create_or_update_symbol(request: Request, symbol: str = Form(...), collect_enabled: str = Form("true"), ai_analysis_enabled: str = Form("true"), notify_enabled: str = Form("true"), summary_enabled: str = Form("true"), event_enabled: str = Form("true"), summary_interval_minutes: int = Form(60), price_move_threshold: float = Form(0.5), volume_ratio_threshold: float = Form(1.5), rsi_trigger_enabled: str = Form("true"), macd_trigger_enabled: str = Form("true"), boll_trigger_enabled: str = Form("true")) -> RedirectResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        symbol_id = ensure_symbol(settings, symbol)
        upsert_symbol_runtime_settings(settings, symbol_id=symbol_id, collect_enabled=collect_enabled == "true", ai_analysis_enabled=ai_analysis_enabled == "true", notify_enabled=notify_enabled == "true", summary_enabled=summary_enabled == "true", event_enabled=event_enabled == "true", summary_interval_minutes=summary_interval_minutes, price_move_threshold=price_move_threshold, volume_ratio_threshold=volume_ratio_threshold, rsi_trigger_enabled=rsi_trigger_enabled == "true", macd_trigger_enabled=macd_trigger_enabled == "true", boll_trigger_enabled=boll_trigger_enabled == "true")
        flash = urlencode({"flash": f"{symbol.upper()} 配置已保存"})
        return RedirectResponse(url=f"/symbols?{flash}", status_code=303)

    
    @app.post("/symbols/delete")
    async def delete_symbol_action(request: Request, symbol: str = Form(...)) -> RedirectResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        existing = get_symbol_runtime_settings(settings, symbol)
        if not existing:
            flash = urlencode({"flash": f"{symbol.upper()} 不存在或已删除"})
            return RedirectResponse(url=f"/symbols?{flash}", status_code=303)
        delete_symbol_runtime_settings(settings, int(existing["resolved_symbol_id"]))
        flash = urlencode({"flash": f"{symbol.upper()} 已从币种管理中移除"})
        return RedirectResponse(url=f"/symbols?{flash}", status_code=303)
    @app.post("/symbols/refresh")
    async def refresh_symbol_action(request: Request, symbol: str = Form(...)) -> RedirectResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        normalized = symbol.upper().strip()
        if not normalized:
            return RedirectResponse(url="/symbols?flash=缺少币种参数", status_code=303)
        if not _start_symbol_refresh(normalized):
            flash = urlencode({"flash": f"{normalized} 正在后台补齐数据，请稍后刷新"})
            return RedirectResponse(url=f"/symbols?{flash}", status_code=303)
        flash = urlencode({"flash": f"{normalized} 已开始后台补齐数据"})
        return RedirectResponse(url=f"/symbols?{flash}", status_code=303)

    @app.get("/settings", response_class=HTMLResponse)
    async def settings_page(request: Request) -> HTMLResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        context = _base_context(request, settings, "settings")
        context["settings_page"] = _load_settings_page(settings)
        return templates.TemplateResponse(request, "settings.html", context)

    @app.post("/settings/ai")
    async def save_ai_settings(request: Request, ai_api_base: str = Form(...), ai_model: str = Form(...), ai_api_key: str = Form(""), request_timeout_seconds: int = Form(30), request_retries: int = Form(3), max_ai_concurrency: int = Form(1)) -> RedirectResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        updates = {"AI_API_BASE": ai_api_base, "AI_MODEL": ai_model, "REQUEST_TIMEOUT_SECONDS": str(request_timeout_seconds), "REQUEST_RETRIES": str(request_retries)}
        if ai_api_key.strip():
            updates["AI_API_KEY"] = ai_api_key.strip()
        changed_count = _write_env_updates(updates)
        settings = load_settings()
        set_app_setting(settings, "max_ai_concurrency", str(max_ai_concurrency), value_type="integer")
        flash = urlencode({"flash": _save_notice(changed_count, "AI 配置")})
        return RedirectResponse(url=f"/settings?{flash}", status_code=303)

    @app.post("/settings/telegram")
    async def save_telegram_settings(request: Request, telegram_chat_id: str = Form(...), telegram_bot_token: str = Form(""), telegram_poll_interval_seconds: int = Form(5), followup_max_per_report: int = Form(5), followup_ttl_minutes: int = Form(60)) -> RedirectResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        updates = {"TELEGRAM_CHAT_ID": telegram_chat_id.strip()}
        if telegram_bot_token.strip():
            updates["TELEGRAM_BOT_TOKEN"] = telegram_bot_token.strip()
        changed_count = _write_env_updates(updates)
        settings = load_settings()
        set_app_setting(settings, "telegram_poll_interval_seconds", str(telegram_poll_interval_seconds), value_type="integer")
        set_app_setting(settings, "followup_max_per_report", str(followup_max_per_report), value_type="integer")
        set_app_setting(settings, "followup_ttl_minutes", str(followup_ttl_minutes), value_type="integer")
        flash = urlencode({"flash": _save_notice(changed_count, "Telegram 配置")})
        return RedirectResponse(url=f"/settings?{flash}", status_code=303)

    @app.post("/settings/network")
    async def save_network_settings(request: Request, global_proxy: str = Form(""), ai_proxy: str = Form(""), telegram_proxy: str = Form(""), binance_proxy: str = Form(""), allow_direct_fallback: str = Form("true")) -> RedirectResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        changed_count = _write_env_updates({"GLOBAL_PROXY": global_proxy.strip(), "AI_PROXY": ai_proxy.strip(), "TELEGRAM_PROXY": telegram_proxy.strip(), "BINANCE_PROXY": binance_proxy.strip(), "ALLOW_DIRECT_FALLBACK": allow_direct_fallback.strip()})
        flash = urlencode({"flash": _save_notice(changed_count, "网络配置")})
        return RedirectResponse(url=f"/settings?{flash}", status_code=303)

    @app.post("/settings/runtime")
    async def save_runtime_settings(request: Request, data_worker_interval_seconds: int = Form(180), data_freshness_tolerance_minutes: int = Form(10), max_ai_concurrency: int = Form(1), summary_batch_enabled: str = Form("true"), summary_schedule_times: str = Form("09:00,13:00,21:00"), event_notify_mode: str = Form("notify_only"), event_notify_cooldown_minutes: int = Form(10)) -> RedirectResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        set_app_setting(settings, "data_worker_interval_seconds", str(data_worker_interval_seconds), value_type="integer")
        set_app_setting(settings, "worker_interval_seconds", str(data_worker_interval_seconds), value_type="integer")
        set_app_setting(settings, "data_freshness_tolerance_minutes", str(data_freshness_tolerance_minutes), value_type="integer")
        set_app_setting(settings, "max_ai_concurrency", str(max_ai_concurrency), value_type="integer")
        set_app_setting(settings, "summary_batch_enabled", summary_batch_enabled, value_type="string")
        set_app_setting(settings, "summary_schedule_times", summary_schedule_times.strip(), value_type="string")
        set_app_setting(settings, "event_notify_mode", event_notify_mode.strip(), value_type="string")
        set_app_setting(settings, "event_notify_cooldown_minutes", str(event_notify_cooldown_minutes), value_type="integer")
        flash = urlencode({"flash": "运行时配置已保存，Data Worker 与 Analysis Worker 会在下一轮自动读取新参数。"})
        return RedirectResponse(url=f"/settings?{flash}", status_code=303)

    @app.post("/settings/security")
    async def save_security_settings(request: Request, webui_password: str = Form("")) -> RedirectResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        if webui_password.strip():
            password = webui_password.strip()
            set_app_setting(settings, "webui_password", password, value_type="string")
            response = RedirectResponse(url="/settings?flash=登录密码已更新", status_code=303)
            response.set_cookie(AUTH_COOKIE_NAME, _auth_cookie_value(password), httponly=True, samesite="lax")
            return response
        return RedirectResponse(url="/settings?flash=未修改登录密码", status_code=303)

    @app.get("/reports", response_class=HTMLResponse)
    async def reports_page(request: Request) -> HTMLResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        context = _base_context(request, settings, "reports")
        context["reports"] = _load_reports_page(settings)
        try:
            latest_report_raw = fetch_latest_analysis_report(settings)
            context["latest_report"] = _format_record_times(latest_report_raw, settings.timezone)
            context["latest_report_telegram"] = format_report_for_telegram(context["latest_report"])
        except ValueError:
            context["latest_report"] = None
            context["latest_report_telegram"] = None
        return templates.TemplateResponse(request, "reports.html", context)

    @app.get("/data-worker", response_class=HTMLResponse)
    async def data_worker_page(request: Request) -> HTMLResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        context = _base_context(request, settings, "data-worker")
        context["data_page"] = _load_data_worker_page(settings)
        return templates.TemplateResponse(request, "data_worker.html", context)

    @app.get("/worker", response_class=HTMLResponse)
    async def worker_page(request: Request) -> HTMLResponse:
        settings = load_settings()
        redirect = _require_auth(request, settings)
        if redirect:
            return redirect
        context = _base_context(request, settings, "worker")
        context["worker_page"] = _load_worker_page(settings)
        return templates.TemplateResponse(request, "worker.html", context)

    return app


























