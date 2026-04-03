"""Polling-style Telegram follow-up handling."""

from __future__ import annotations

from typing import Any

from ai_runtime import format_ai_failure_alert
from followup_runtime import run_followup
from report_runtime import fetch_latest_analysis_report
from repository_runtime import create_followup_record
from settings_runtime import Settings
from telegram_command_runtime import (
    handle_analyze_command,
    handle_ask_command,
    handle_help_command,
    handle_list_command,
    handle_refresh_command,
    handle_status_command,
    handle_summary_command,
)
from telegram_runtime import get_telegram_updates, send_telegram_message


def _extract_text_message(update: dict[str, Any]) -> dict[str, Any] | None:
    message = update.get("message")
    if not isinstance(message, dict):
        return None
    text = message.get("text")
    chat = message.get("chat", {})
    if not isinstance(text, str):
        return None
    if str(chat.get("id")) == "":
        return None
    return message


def poll_followup_messages(
    settings: Settings,
    symbol: str,
    timeframes: list[str] | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    updates = get_telegram_updates(settings, offset=offset)
    handled: list[dict[str, Any]] = []

    for update in updates.get("result", []):
        update_id = update.get("update_id")
        message = _extract_text_message(update)
        if message is None:
            continue

        chat = message.get("chat", {})
        chat_id = str(chat.get("id"))
        if chat_id != settings.telegram_chat_id:
            continue

        text = str(message.get("text", "")).strip()
        if not text or text.startswith("/start"):
            continue

        try:
            reply_text = _dispatch_message(
                settings=settings,
                default_symbol=symbol,
                text=text,
                timeframes=timeframes,
            )
            send_telegram_message(settings, reply_text)
            handled.append(
                {
                    "update_id": update_id,
                    "question": text,
                    "answered": True,
                }
            )
        except Exception as exc:  # noqa: BLE001
            handled.append(
                {
                    "update_id": update_id,
                    "question": text,
                    "answered": False,
                    "error": str(exc),
                }
            )

    return {
        "ok": True,
        "handled": handled,
        "next_offset": (
            max((item.get("update_id", 0) for item in updates.get("result", [])), default=0) + 1
            if updates.get("result")
            else offset
        ),
    }


def _dispatch_message(
    *,
    settings: Settings,
    default_symbol: str,
    text: str,
    timeframes: list[str] | None,
) -> str:
    if not text.startswith("/"):
        try:
            result = run_followup(
                settings,
                symbol=default_symbol,
                question=text,
                timeframes=timeframes,
            )
        except Exception as exc:
            return format_ai_failure_alert(settings, symbol=default_symbol, scenario="Telegram 追问", error=exc)
        latest_report = fetch_latest_analysis_report(settings, default_symbol)
        create_followup_record(
            settings,
            analysis_report_id=int(latest_report["report_id"]),
            question=text,
            response_text=str(result.get("answer")),
            response_json=str(result),
        )
        return (
            f"{default_symbol.upper()} 追问回复\n\n"
            f"回答:\n{result.get('answer')}\n\n"
            f"观点是否改变: {result.get('stance_changed')}\n"
            f"更新方向: {result.get('updated_bias')}\n\n"
            f"风险提示:\n{result.get('risk_note')}\n\n"
            f"后续关注:\n{result.get('next_focus')}"
        )

    parts = text.split(maxsplit=2)
    command = parts[0].lower()

    if command == "/help":
        return handle_help_command()

    if command == "/status":
        return handle_status_command(settings)

    if command == "/list":
        return handle_list_command(settings)

    if command == "/refresh":
        symbol = parts[1] if len(parts) >= 2 else default_symbol
        return handle_refresh_command(settings, symbol, timeframes)

    if command == "/analyze":
        symbol = parts[1] if len(parts) >= 2 else default_symbol
        return handle_analyze_command(settings, symbol, timeframes)

    if command == "/summary":
        symbol = parts[1] if len(parts) >= 2 else default_symbol
        return handle_summary_command(settings, symbol, timeframes)

    if command == "/ask":
        if len(parts) < 3:
            return "用法: /ask BTCUSDT 现在适合追空吗"
        symbol = parts[1]
        question = parts[2]
        return handle_ask_command(settings, symbol, question, timeframes)

    return "支持的命令: /help, /status, /list, /refresh SYMBOL, /analyze SYMBOL, /summary SYMBOL, /ask SYMBOL 问题"
