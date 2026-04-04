"""Long-running loop for independent market data refresh."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from repository_runtime import set_app_setting
from settings_runtime import Settings, load_settings
from worker_execute_runtime import execute_data_refresh_once, summarize_data_refresh_result


def _utc_now_text() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S")


def _set_data_worker_status(
    settings: Settings,
    *,
    state: str,
    started_at: str | None = None,
    finished_at: str | None = None,
    last_error: str | None = None,
    last_summary: str | None = None,
    last_success_at: str | None = None,
) -> None:
    set_app_setting(settings, "data_worker_task_state", state, value_type="string")
    if started_at is not None:
        set_app_setting(settings, "data_worker_task_started_at", started_at, value_type="string")
    if finished_at is not None:
        set_app_setting(settings, "data_worker_task_finished_at", finished_at, value_type="string")
    if last_error is not None:
        set_app_setting(settings, "data_worker_task_last_error", last_error, value_type="string")
    if last_summary is not None:
        set_app_setting(settings, "data_worker_task_last_summary", last_summary, value_type="string")
    if last_success_at is not None:
        set_app_setting(settings, "data_worker_task_last_success_at", last_success_at, value_type="string")


def run_data_worker_loop(
    settings: Settings,
    *,
    timeframes: list[str],
    interval_seconds: int,
    max_cycles: int | None = None,
) -> dict[str, Any]:
    cycle = 0
    last_result: dict[str, Any] | None = None

    while True:
        settings = load_settings()
        cycle += 1
        started_at = _utc_now_text()
        _set_data_worker_status(
            settings,
            state="running",
            started_at=started_at,
            finished_at="",
            last_error="",
        )
        try:
            refresh_result = execute_data_refresh_once(settings, timeframes=timeframes)
            compact = summarize_data_refresh_result(refresh_result)
            compact["cycle"] = cycle
            compact["started_at"] = started_at
            written_total = sum(int(item.get("written", 0)) for item in compact.get("symbols", []))
            error_items = [item for item in compact.get("symbols", []) if item.get("status") == "error"]
            last_error = "；".join(
                f"{item.get('symbol')}: {item.get('error', '刷新失败')}" for item in error_items[:3]
            )
            finished_at = _utc_now_text()
            _set_data_worker_status(
                settings,
                state="idle",
                finished_at=finished_at,
                last_error=last_error,
                last_summary=f"本轮刷新 {len(compact.get('symbols', []))} 个币种，写入 {written_total} 条，失败 {len(error_items)}",
                last_success_at=finished_at if not error_items else None,
            )
            print(compact, flush=True)
            last_result = compact
        except Exception as exc:  # noqa: BLE001
            finished_at = _utc_now_text()
            _set_data_worker_status(
                settings,
                state="idle",
                finished_at=finished_at,
                last_error=str(exc),
                last_summary="数据采集循环执行失败",
            )
            raise

        if max_cycles is not None and cycle >= max_cycles:
            break

        time.sleep(interval_seconds)

    return last_result or {}


