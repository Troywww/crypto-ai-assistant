"""Telegram send helpers for MVP notifications."""

from __future__ import annotations

import json
import sqlite3
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from settings_runtime import Settings


def _connect(settings: Settings) -> sqlite3.Connection:
    connection = sqlite3.connect(settings.sqlite_path)
    connection.row_factory = sqlite3.Row
    return connection


def _build_opener(settings: Settings):
    proxy_url = settings.telegram_proxy or settings.global_proxy
    if proxy_url:
        return build_opener(ProxyHandler({"http": proxy_url, "https": proxy_url}))
    return build_opener()


def send_telegram_message(settings: Settings, text: str) -> dict[str, Any]:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")
    if not settings.telegram_chat_id:
        raise RuntimeError("TELEGRAM_CHAT_ID is not configured")

    body = urlencode(
        {
            "chat_id": settings.telegram_chat_id,
            "text": text,
        }
    ).encode("utf-8")

    request = Request(
        url=f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )

    opener = _build_opener(settings)
    try:
        with opener.open(request, timeout=settings.request_timeout_seconds) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Telegram HTTP error: {exc.code} {body}") from exc
    except URLError as exc:
        raise RuntimeError(f"Telegram network error: {exc}") from exc


def get_telegram_updates(settings: Settings, offset: int | None = None) -> dict[str, Any]:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")

    params = {}
    if offset is not None:
        params["offset"] = offset

    query = urlencode(params)
    suffix = f"?{query}" if query else ""
    request = Request(
        url=f"https://api.telegram.org/bot{settings.telegram_bot_token}/getUpdates{suffix}",
        method="GET",
    )
    opener = _build_opener(settings)
    try:
        with opener.open(request, timeout=settings.request_timeout_seconds) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Telegram HTTP error: {exc.code} {body}") from exc
    except URLError as exc:
        raise RuntimeError(f"Telegram network error: {exc}") from exc


def log_telegram_message(
    settings: Settings,
    analysis_report_id: int,
    message_type: str,
    result: dict[str, Any],
) -> int:
    telegram_message_id = None
    status = "sent"
    if result.get("ok") and result.get("result"):
        telegram_message_id = str(result["result"].get("message_id"))
    else:
        status = "failed"

    with _connect(settings) as connection:
        cursor = connection.execute(
            """
            INSERT INTO telegram_messages (
                analysis_report_id,
                chat_id,
                message_type,
                telegram_message_id,
                sent_at_utc,
                status,
                error_message
            )
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP, ?, ?)
            """,
            (
                analysis_report_id,
                settings.telegram_chat_id,
                message_type,
                telegram_message_id,
                status,
                None if status == "sent" else json.dumps(result, ensure_ascii=False),
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)
