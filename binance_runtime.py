"""Minimal Binance futures client for historical kline backfill."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from settings_runtime import Settings


def _iso_utc_from_ms(value: int) -> str:
    return datetime.fromtimestamp(value / 1000, tz=UTC).isoformat()


def _ms_from_iso_utc(value: str) -> int:
    return int(datetime.fromisoformat(value).astimezone(UTC).timestamp() * 1000)


def _build_opener(settings: Settings):
    proxy_url = settings.binance_proxy or settings.global_proxy
    if proxy_url:
        return build_opener(ProxyHandler({"http": proxy_url, "https": proxy_url}))
    return build_opener()


def fetch_klines(
    settings: Settings,
    symbol: str,
    interval: str,
    limit: int,
    *,
    start_time_utc: str | None = None,
    end_time_utc: str | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "symbol": symbol.upper(),
        "interval": interval,
        "limit": limit,
    }
    if start_time_utc:
        params["startTime"] = _ms_from_iso_utc(start_time_utc)
    if end_time_utc:
        params["endTime"] = _ms_from_iso_utc(end_time_utc)

    query = urlencode(params)
    url = f"{settings.binance_base_url}/fapi/v1/klines?{query}"
    opener = _build_opener(settings)
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "crypto-ai-assistant/0.1",
        },
    )

    last_error: Exception | None = None
    for _ in range(max(settings.request_retries, 1)):
        try:
            with opener.open(request, timeout=settings.request_timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except URLError as exc:
            last_error = exc
    else:
        proxy_hint = settings.binance_proxy or settings.global_proxy or "not configured"
        raise RuntimeError(
            "Binance request failed after retries. "
            f"Check BINANCE_PROXY/GLOBAL_PROXY and network reachability. Current proxy: {proxy_hint}"
        ) from last_error

    normalized: list[dict[str, Any]] = []
    for item in payload:
        normalized.append(
            {
                "open_time_utc": _iso_utc_from_ms(int(item[0])),
                "close_time_utc": _iso_utc_from_ms(int(item[6])),
                "open_price": float(item[1]),
                "high_price": float(item[2]),
                "low_price": float(item[3]),
                "close_price": float(item[4]),
                "volume": float(item[5]),
                "quote_volume": float(item[7]),
                "is_closed": 1,
            }
        )
    return normalized
