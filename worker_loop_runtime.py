"""Long-running loop wrapper around the single-pass worker."""

from __future__ import annotations

import time
from datetime import datetime, UTC
from typing import Any

from settings_runtime import Settings, load_settings
from telegram_followup_runtime import poll_followup_messages
from repository_runtime import get_app_setting, set_app_setting
from worker_execute_runtime import execute_worker_once, summarize_worker_result


def _utc_now_text() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def run_worker_loop(
    settings: Settings,
    *,
    summary_timeframe: str,
    timeframes: list[str],
    interval_seconds: int,
    symbol_for_followups: str | None = None,
    max_cycles: int | None = None,
) -> dict[str, Any]:
    cycle = 0
    stored_offset = get_app_setting(settings, "telegram_followup_offset")
    next_offset: int | None = int(stored_offset) if stored_offset else None
    last_result: dict[str, Any] | None = None

    while True:
        settings = load_settings()
        cycle += 1
        started_at = _utc_now_text()
        worker_result = execute_worker_once(
            settings,
            summary_timeframe=summary_timeframe,
            timeframes=timeframes,
        )
        compact = summarize_worker_result(worker_result)
        compact["cycle"] = cycle
        compact["started_at"] = started_at
        print(compact, flush=True)

        if symbol_for_followups:
            followup_result = poll_followup_messages(
                settings,
                symbol=symbol_for_followups,
                timeframes=timeframes,
                offset=next_offset,
            )
            next_offset = followup_result.get("next_offset")
            if next_offset is not None:
                set_app_setting(settings, "telegram_followup_offset", str(next_offset), value_type="integer")
            print(
                {
                    "cycle": cycle,
                    "started_at": started_at,
                    "followups": followup_result,
                },
                flush=True,
            )

        last_result = compact
        if max_cycles is not None and cycle >= max_cycles:
            break

        time.sleep(interval_seconds)

    return last_result or {}


